"""Routes of the trial team (``trial_team.py`` holds the rules; 2026-12-28, owner): who can be added, adding, removing,
and a PI or CRC asking the administrator to invite somebody new. Only the administrator lets people into the organization:
the invitation itself is always sent through ``org_routes.send_member_invitation``."""
from __future__ import annotations

import asyncio
import uuid
from typing import List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr, Field

import member_trials
import trial_access
import trial_team
from org_routes import OrgInviteIn, already_here, chosen_trials, send_member_invitation
from server import (
    ORG_TEAM_ROLES, _can_access_trial, _contact_can_be_invited, _invitation_status, _real_email, _working_trials, current_user, db,
    find_organization_by_name, list_patients, normalize_phone, now, require_roles, write_audit,
)

router = APIRouter(prefix='/api')


async def _own(user: dict) -> dict:
    """The caller's organization. Sponsor and CRO people use Add Site."""
    organization = await find_organization_by_name(user.get('organization')) if user.get('role') in trial_access.HOSPITAL_ROLES else None
    if not organization:
        raise HTTPException(403, 'Only a hospital’s or SMO’s own people have a trial team')
    return organization


async def _trial(user: dict, trial_id: str) -> dict:
    trial = await db.trials.find_one({'id': trial_id}, {'_id': 0})
    if not trial:
        raise HTTPException(404, 'Trial not found')
    if not await _can_access_trial(user, trial):
        raise HTTPException(403, 'You do not have access to this trial')
    return trial


async def _may_add(user: dict, trial_id: str) -> tuple:
    """(organization, trial) for whoever may put people on it: the administrator, and the PIs and CRCs who work on it."""
    organization, trial = await _own(user), await _trial(user, trial_id)
    if await trial_access.is_archived(db, trial_id, organization['name']):
        raise HTTPException(409, 'Your organization archived this trial. Bring it back to change its team.')
    if trial_access.closed(trial):
        raise HTTPException(409, f'This trial is {trial_access.closed(trial)}. Nobody can be added to it.')
    if not await trial_access.has_trial(db, organization['name'], trial):
        raise HTTPException(403, 'Your organization does not work on this trial')
    if not user.get('org_admin') and user['id'] not in await trial_team.at_work(db, trial, [user]):
        raise HTTPException(403, 'Only people who work on this trial can add others')
    return organization, trial


async def _administrator(organization: dict) -> Optional[dict]:
    rows = await trial_access.org_admins(db, organization['name'])
    return await db.users.find_one({'id': {'$in': [r['id'] for r in rows]}}, {'_id': 0, 'id': 1, 'full_name': 1, 'email': 1}) if rows else None


def _candidate(p: dict, smo: bool, **more) -> dict:
    return {'id': p['id'], 'name': p.get('full_name') or p.get('email') or '', 'role': p['role'],
            'hospitals': trial_access.workplaces(p) if smo else [], **more}


async def _candidates(user: dict, organization: dict, trial: Optional[dict]) -> dict:
    """Who can still be put on this trial (or on a new one). In an SMO a PI or CRC picks only people of their hospitals."""
    away, smo = await trial_team.hidden(db, user), organization.get('type') == 'smo'
    everyone = await trial_team.staff(db, organization['name'])
    how = await trial_team.at_work(db, trial, everyone) if trial else {}
    waiting = await trial_team.invited(db, organization['name'])
    # Inside an SMO one hospital can be removed from the trial while the others go on.
    gone = await trial_access.removed_people(db, trial['id'], [*everyone, *({**i, 'organization': organization['name']} for i in waiting)]) if trial else set()
    people = [_candidate(p, smo, invited=False) for p in everyone if p['id'] not in away and p['id'] not in how and p['id'] not in gone]
    for inv in waiting:
        if inv['id'] not in gone and _invitation_status(inv) == 'pending' and trial_team.at_my_hospitals(user, trial_access.workplaces(inv)) \
                and not (trial and trial['id'] in (inv.get('team_trials') or [])):
            people.append(_candidate(inv, smo, invited=True))
    admin = await _administrator(organization)
    return {'organization': organization['name'], 'smo': smo, 'people': people, 'nobody_works_here': not everyone and not people,
            'hospitals': sorted({h for p in people for h in p['hospitals']}) if smo else [],
            'invite': 'send' if user.get('org_admin') else 'ask' if admin else 'none',
            'administrator': (admin or {}).get('full_name') or ''}


@router.get('/crc/pis')
async def my_pis(user=Depends(require_roles('crc'))):
    """The PIs this coordinator works with (``trial_team.pis_of``): how to reach them, the trials they share, and the
    coordinator's own patients of each, with the next and the late visit."""
    trials = {t['id']: t for t in (await _working_trials(user))[0]}
    return await _pi_cards(user, trials, await trial_team.pis_of(db, user, list(trials.values())))


@router.get('/site/pis')
async def hospital_pis(user=Depends(require_roles('site'))):
    """The PIs of a hospital for its office (``trial_team.pis_at``): the same page, with all their patients there by number
    and the trials they work on."""
    trials = {t['id']: t for t in (await _working_trials(user))[0]}
    pis = await trial_team.pis_at(db, trial_access.org_name(user))
    works: dict = {p['id']: set() for p in pis}
    gate = asyncio.Semaphore(8)

    async def on(trial: dict) -> dict:
        async with gate:
            return await trial_team.at_work(db, trial, pis)
    for trial_id, how in zip(trials, await asyncio.gather(*map(on, trials.values()))):
        for who in how:
            works[who].add(trial_id)
    return await _pi_cards(user, trials, works)


async def _pi_cards(user: dict, trials: dict, works: dict) -> list:
    people = await db.users.find({'id': {'$in': list(works)}}, trial_team.SHOWN).sort('full_name', 1).to_list(None)
    smo = bool(await trial_access.smo_names(db, [user]))
    patients: dict = {}
    for p in await list_patients(user) if works else []:
        trial = trials.get(p.get('trial_id')) or {}
        patients.setdefault(p.get('pi_id'), []).append({
            **{key: p.get(key) for key in ('id', 'subject_id', 'trial_id', 'next_visit', 'overdue_visit')},
            'full_name': p.get('full_name') if user['role'] == 'crc' else None,          # the office reads numbers only
            'overdue_count': p.get('overdue_count') or 0, 'status': p.get('left') or p.get('status') or '',
            'protocol_id': trial.get('protocol_id') or '', 'archived': bool(trial.get('archived')), 'brief': bool(p.get('brief_schedule') or p.get('brief') is not None)})
    out = []
    for person in people:
        here = trial_access.org_name(person) == trial_access.org_name(user) and person.get('status') not in trial_access.INACTIVE
        out.append({
            'id': person['id'], 'name': trial_team.name_of(person), 'works_here': here,
            'designation': (person.get('profile') or {}).get('designation') or '',
            'hospital': ', '.join(trial_access.workplaces(person)) if smo else '',
            **({'email': person.get('email') or '', 'phone': person.get('phone') or ''} if here else {'email': '', 'phone': ''}),
            'trials': [{key: trials[i].get(key) for key in ('id', 'protocol_id', 'title', 'status', 'recruitment_status', 'archived')}
                       for i in trials if i in works[person['id']]],
            'patients': sorted(patients.get(person['id'], []), key=lambda p: (not p['overdue_count'], str(p['subject_id'] or '')))})
    return sorted(out, key=lambda p: (not p['works_here'], -len(p['patients']), p['name'].casefold()))


@router.get('/trial-team/candidates')
async def candidates_for_new_trial(user=Depends(current_user)):
    """The last page of Add Trial: every PI and coordinator of the administrator's organization."""
    organization = await _own(user)
    if not user.get('org_admin'):
        raise HTTPException(403, 'Organization-admin access is required')
    return await _candidates(user, organization, None)


@router.get('/trials/{trial_id}/team/candidates')
async def candidates(trial_id: str, user=Depends(current_user)):
    if user.get('role') in member_trials.ROLES:
        return await member_trials.candidates(db, user, await _of_sponsor(user, trial_id), _can_be_used)
    return await _candidates(user, *await _may_add(user, trial_id))


def _can_be_used(invitation: dict) -> bool:
    return _invitation_status(invitation) == 'pending'


async def _of_sponsor(user: dict, trial_id: str) -> dict:
    """The trial, when this administrator of a sponsor may choose who of the company works on it."""
    trial = await _trial(user, trial_id)
    await member_trials.allowed(db, user, trial)
    return trial


class TeamIn(BaseModel):
    people: List[str] = Field(default_factory=list, max_length=500)
    invitations: List[str] = Field(default_factory=list, max_length=500)


async def pick(user: dict, organization: dict, trial: Optional[dict], body: TeamIn) -> tuple:
    """(people, invitations) that were ticked, each checked again: they work here, and the caller may pick them."""
    able = {p['id']: p for p in (await _candidates(user, organization, trial))['people']}
    everyone = {p['id']: p for p in await trial_team.staff(db, organization['name'])}
    already = await trial_team.at_work(db, trial, list(everyone.values())) if trial else {}
    asked = [i for i in dict.fromkeys(body.people) if i not in already]
    if any(i not in able or able[i]['invited'] for i in asked):
        raise HTTPException(403, 'Choose people of your own hospital' if organization.get('type') != 'smo' else 'Choose people of your hospitals')
    waiting = {i['id']: i for i in await trial_team.invited(db, organization['name'])}
    guests = list(dict.fromkeys(body.invitations))
    if any(i not in waiting or i not in able and not (trial and trial['id'] in (waiting[i].get('team_trials') or [])) for i in guests):
        raise HTTPException(409, 'One of the invitations was used or cancelled meanwhile. Look again.')
    return [everyone[i] for i in asked], [waiting[i] for i in guests]


async def put_on(user: dict, trial: dict, people: List[dict], guests: List[dict], tell: bool = True) -> List[str]:
    """The names of those who were not on the team before."""
    added, label = [], trial_access.label(trial)
    for person in people:
        if await trial_team.add(db, trial, person, user):
            added.append(trial_team.name_of(person))
            await write_audit(user, 'trial.team_add', f'{trial_team.name_of(person)} was put on the team of {label}', target_id=person['id'],
                              trial_id=trial['id'])
            if tell and person['id'] != user['id']:
                await trial_team.tell_added(db, trial, person, user)
    for inv in guests:
        changed = await db.invitations.update_one({'id': inv['id'], 'status': 'pending', 'team_trials': {'$ne': trial['id']}}, {
            '$push': {'team_trials': trial['id']}, '$set': {'team_by': inv.get('team_by') or user['id']}})
        if changed.modified_count:
            added.append(trial_team.name_of(inv))
            await write_audit(user, 'trial.team_add', f'{trial_team.name_of(inv)}, not joined yet, was put on the team of {label}',
                              target_id=inv['id'], trial_id=trial['id'])
    return added


@router.post('/trials/{trial_id}/team')
async def add_to_team(trial_id: str, body: TeamIn, user=Depends(current_user)):
    if not body.people and not body.invitations:
        raise HTTPException(422, 'Choose at least one person')
    if user.get('role') in member_trials.ROLES:
        trial = await _of_sponsor(user, trial_id)
        return {'added': await put_on(user, trial, *await member_trials.pick(db, user, trial, body.people, body.invitations, _can_be_used))}
    organization, trial = await _may_add(user, trial_id)
    people, guests = await pick(user, organization, trial, body)
    return {'added': await put_on(user, trial, people, guests)}


@router.delete('/trials/{trial_id}/team/{person_id}')
async def remove_from_team(trial_id: str, person_id: str, user=Depends(current_user)):
    """For the administrator and for whoever added them. Never somebody with patients there, the hospital's PI, whoever
    added the trial, or the last person of the organization that added it."""
    if user.get('role') in member_trials.ROLES:
        await member_trials.take(db, user, await _of_sponsor(user, trial_id), person_id, write_audit)
        return {'ok': True}
    organization, trial = await _own(user), await _trial(user, trial_id)
    everyone = await trial_team.staff(db, organization['name'])
    person = next((p for p in everyone if p['id'] == person_id), None)
    if not person:
        raise HTTPException(404, 'This person is not on the team')
    if await trial_access.is_archived(db, trial_id, organization['name']):
        raise HTTPException(409, 'Your organization archived this trial. Bring it back to change its team.')
    row = await db.trial_team.find_one({'trial_id': trial_id, 'user_id': person_id, 'organization': organization['name']}, {'_id': 0})
    share = await db.trial_shares.find_one({'trial_id': trial_id, 'user_id': person_id, 'organization': organization['name']}, {'_id': 0})
    if not user.get('org_admin') and user['id'] not in ((row or {}).get('added_by'), (share or {}).get('shared_by')):
        raise HTTPException(403, 'Only the administrator and whoever added this person can remove them')
    how, name, label = await trial_team.at_work(db, trial, everyone), trial_team.name_of(person), trial_access.label(trial)
    if person_id not in how and not share:
        raise HTTPException(404, 'This person is not on the team')
    patients, waiting = await trial_team.held(db, trial_id, person)
    if patients or waiting:
        what = ' and '.join(f'{n} {word}{"" if n == 1 else "s"}' for n, word in ((patients, 'patient'), (waiting, 'waiting invitation')) if n)
        raise HTTPException(409, f'{name} has {what} in {label}. Move them to a colleague first.')
    if how.get(person_id) == 'pi':
        raise HTTPException(409, f'{name} is the PI of your hospital in this trial. Only the sponsor or CRO changes the PI.')
    if how.get(person_id) == 'added':
        raise HTTPException(409, f'{name} added this trial and stays on its team.')
    if person_id in how and len(how) == 1 and (await trial_access.added_by(db, trial)).casefold() == organization['name'].casefold():
        raise HTTPException(409, f'{name} is the last person on this trial. Add somebody else first.')
    await db.trial_team.delete_many({'trial_id': trial_id, 'user_id': person_id})
    await db.trial_shares.delete_many({'trial_id': trial_id, 'user_id': person_id, 'organization': organization['name']})
    if how.get(person_id) == 'invited':       # an older invitation to this one trial, which opened it for good
        await db.invitations.update_many({'trial_id': trial_id, 'accepted_user_id': person_id, 'status': 'accepted', 'role': {'$in': ['pi', 'crc']}},
                                         {'$set': {'status': 'cancelled', 'cancelled_at': now(), 'cancel_reason': 'taken off the trial team'}})
    await write_audit(user, 'trial.team_remove', f'{name} was taken off the team of {label}', target_id=person_id, trial_id=trial_id)
    if person_id != user['id']:
        await trial_team.tell_removed(db, trial, person, user)
    return {'ok': True}


# ── Somebody new: a PI or CRC asks, the administrator answers ────────────────
@router.get('/trial-team/invite-options')
async def invite_options(user=Depends(current_user)):
    """For the invite page: the running trials the new person can work on, the hospitals of an SMO, and who sends it."""
    if user.get('role') in member_trials.ROLES:
        if not user.get('org_admin'):
            raise HTTPException(403, 'Only your administrator invites people')
        return {'organization': trial_access.org_name(user), 'smo': False, 'administrator': user.get('full_name') or '', 'can_send': True, 'hospitals': [],
                'trials': [{'id': t['id'], 'protocol_id': t.get('protocol_id') or '', 'title': t.get('title') or ''}
                           for t in (await _working_trials(user))[0] if await member_trials.may_give(db, user, t)]}
    organization = await _own(user)
    smo, admin = organization.get('type') == 'smo', await _administrator(organization)
    out = []
    for trial in await db.trials.find({'id': {'$nin': await trial_access.archived_trials(db, user)}}, {'_id': 0}).sort('created_at', -1).to_list(None):
        if trial_access.closed(trial) or not await _can_access_trial(user, trial) or not await trial_access.has_trial(db, organization['name'], trial):
            continue
        if user.get('org_admin') or user['id'] in await trial_team.at_work(db, trial, [user]):
            out.append({'id': trial['id'], 'protocol_id': trial.get('protocol_id') or '', 'title': trial.get('title') or ''})
    mine = trial_access.workplaces(user)
    names = sorted(await db.org_sites.distinct('name', {'org_id': organization['id']})) if smo else []
    return {'organization': organization['name'], 'smo': smo, 'trials': out, 'administrator': (admin or {}).get('full_name') or '',
            'can_send': bool(user.get('org_admin')), 'hospitals': names if user.get('org_admin') or not mine else [n for n in names if n in mine]}


@router.get('/trial-team/person')
async def who_has_this_email(email: str, trial_id: Optional[str] = None, user=Depends(current_user)):
    """Before inviting or asking: somebody who already works here, or was invited already, is offered to be ticked."""
    organization, email = await _own(user), email.strip().lower()
    trial = await _trial(user, trial_id) if trial_id else None
    who = await db.users.find_one({'email': email, 'organization': organization['name'], 'role': {'$ne': 'patient'},
                                   'status': {'$nin': list(trial_access.INACTIVE)}}, trial_team.SHOWN) if email else None
    shown = {p['id']: p for p in (await _candidates(user, organization, trial))['people']}
    if who:
        return {'works_here': {'name': trial_team.name_of(who), 'id': who['id'] if who['id'] in shown else None}, 'invited': None}
    inv = next((i for i in await trial_team.invited(db, organization['name'], roles=(*trial_team.ROLES, *trial_team.OFFICE)) if i['email'] == email and _invitation_status(i) == 'pending'), None)
    return {'works_here': None, 'invited': {'name': trial_team.name_of(inv), 'id': inv['id'] if inv['id'] in shown else None} if inv else None}


class AskIn(BaseModel):
    role: Literal['pi', 'crc'] = 'crc'
    full_name: str = Field(min_length=1, max_length=120)
    designation: Optional[str] = Field('', max_length=120)
    email: EmailStr
    phone: Optional[str] = ''
    sites: Optional[List[str]] = Field(None, max_length=100)
    trials: List[str] = Field(min_length=1, max_length=50)


@router.post('/trial-team/requests')
async def ask_administrator(body: AskIn, user=Depends(current_user)):
    organization = await _own(user)
    if user.get('org_admin'):
        raise HTTPException(409, 'You are the administrator: send the invitation yourself')
    if user.get('role') not in trial_team.ROLES:
        raise HTTPException(403, 'Only a PI or coordinator can ask for a new person')
    if body.role not in ORG_TEAM_ROLES.get(organization.get('type') or '', set()):
        raise HTTPException(400, f'{body.role.upper()} is not a role in this kind of organization')
    admins = await trial_access.org_admins(db, organization['name'])
    if not admins:
        raise HTTPException(409, f"{organization['name']} has no administrator who could send the invitation")
    trials = [(await _may_add(user, trial_id))[1] for trial_id in dict.fromkeys(body.trials)]
    sites = []
    if organization.get('type') == 'smo':
        options = (await invite_options(user))['hospitals']
        sites = [s for s in dict.fromkeys(body.sites or []) if s in options]
        if not sites or len(sites) != len(set(body.sites or [])):
            raise HTTPException(422, 'Choose the hospital this person will work at')
    email, phone = _real_email(body.email), normalize_phone(body.phone) or ''
    await already_here(organization, email)
    await _contact_can_be_invited(email, phone, organization)
    if await db.team_requests.find_one({'org_id': organization['id'], 'email': email, 'status': {'$in': ['waiting', 'sending']}}, {'_id': 1}):
        raise HTTPException(409, 'The administrator was already asked to invite this person')
    name = ' '.join(body.full_name.split())
    ask = {'id': str(uuid.uuid4()), 'org_id': organization['id'], 'org_name': organization['name'], 'role': body.role, 'full_name': name,
           'designation': (body.designation or '').strip(), 'email': email, 'phone': phone, 'sites': sites, 'site': ', '.join(sites),
           'trial_ids': [t['id'] for t in trials], 'asked_by': user['id'], 'asked_by_name': trial_team.name_of(user), 'status': 'waiting',
           'created_at': now()}
    await db.team_requests.insert_one({**ask})
    labels = trial_team.joined_words([trial_access.label(t) for t in trials])
    await write_audit(user, 'trial.team_ask', f'Asked the administrator to invite {name} for {labels}', target_id=ask['id'],
                      trial_id=trials[0]['id'], org_id=organization['id'])
    for admin in admins:
        await trial_team.tell(db, admin['id'], f"S17:ask:{ask['id']}", f"{ask['asked_by_name']} wants to invite {name}",
                              f"{trial_team.WORD[body.role]}, for {labels}. {email}", push_body='A colleague wants to invite a new person.',
                              route='/(app)/clinical/team-request', params={'id': ask['id']}, request_id=ask['id'])
    return {'ok': True, 'id': ask['id']}


async def _request(request_id: str, user: dict) -> dict:
    ask = await db.team_requests.find_one({'id': request_id}, {'_id': 0})
    if not ask or ask['org_name'] != trial_access.org_name(user) or not (user.get('org_admin') or ask['asked_by'] == user['id']):
        raise HTTPException(404, 'This request is not there any more')
    return ask


@router.get('/trial-team/requests/{request_id}')
async def one_request(request_id: str, user=Depends(current_user)):
    ask = await _request(request_id, user)
    trials = await db.trials.find({'id': {'$in': ask['trial_ids']}}, {'_id': 0, 'id': 1, 'protocol_id': 1, 'title': 1}).to_list(None)
    return {**ask, 'trials': trials, 'created_at': ask['created_at'], 'can_answer': bool(user.get('org_admin')) and ask['status'] == 'waiting'}


async def _claim(ask: dict, status: str, values: dict) -> None:
    """The first answer counts."""
    done = await db.team_requests.update_one({'id': ask['id'], 'status': 'waiting'}, {'$set': {'status': status, **values}})
    if not done.modified_count:
        now_is = await db.team_requests.find_one({'id': ask['id']}, {'_id': 0}) or {}
        who = f" by {now_is['answered_by_name']}" if now_is.get('answered_by_name') else ''
        raise HTTPException(409, {'sent': f'The invitation was already sent{who}.', 'declined': f'This was already answered with No{who}.',
                                  'cancelled': f"{ask['asked_by_name']} took this request back."}.get(now_is.get('status'), 'This is being answered right now.'))


async def _answered(ask: dict) -> None:
    """The other administrators' notices no longer ask for anything."""
    await db.notifications.update_many({'request_id': ask['id'], 'code': 'S17', 'read': False}, {'$set': {'read': True, 'push_pending': False}})


@router.post('/trial-team/requests/{request_id}/cancel')
async def take_back(request_id: str, user=Depends(current_user)):
    ask = await _request(request_id, user)
    if ask['asked_by'] != user['id']:
        raise HTTPException(403, 'Only the person who asked can take it back')
    await _claim(ask, 'cancelled', {'cancelled_at': now()})
    await _answered(ask)
    await write_audit(user, 'trial.team_ask_cancel', f"Request to invite {ask['full_name']} taken back", target_id=ask['id'],
                      trial_id=ask['trial_ids'][0], org_id=ask['org_id'])
    return {'ok': True}


class NoIn(BaseModel):
    reason: str = Field(min_length=1, max_length=300)


@router.post('/trial-team/requests/{request_id}/decline')
async def say_no(request_id: str, body: NoIn, user=Depends(current_user)):
    ask, reason = await _request(request_id, user), ' '.join(body.reason.split())
    if not user.get('org_admin'):
        raise HTTPException(403, 'Organization-admin access is required')
    if not reason:
        raise HTTPException(422, 'Give a short reason')
    await _claim(ask, 'declined', {'answered_at': now(), 'answered_by': user['id'], 'answered_by_name': trial_team.name_of(user), 'reason': reason})
    await _answered(ask)
    await write_audit(user, 'trial.team_ask_decline', f"{ask['full_name']} was not invited: {reason}", target_id=ask['id'],
                      trial_id=ask['trial_ids'][0], org_id=ask['org_id'])
    await trial_team.tell(db, ask['asked_by'], f"S17:ask-no:{ask['id']}", f"{ask['full_name']} was not invited",
                          f'{trial_team.name_of(user)}: {reason}', push_body='Your administrator answered.', trial_id=ask['trial_ids'][0])
    return {'ok': True}


@router.post('/trial-team/requests/{request_id}/send')
async def send_it(request_id: str, user=Depends(current_user)):
    """Exactly the administrator's own invitation, with the name of the person who asked. When the email cannot be sent the
    request stays open and says why."""
    ask = await _request(request_id, user)
    if not user.get('org_admin'):
        raise HTTPException(403, 'Organization-admin access is required')
    organization, by = await _own(user), {'answered_by': user['id'], 'answered_by_name': trial_team.name_of(user), 'answered_at': now()}
    await _claim(ask, 'sending', by)
    try:
        running = await chosen_trials(organization, ask['trial_ids'], skip=True)
        if not running:
            raise HTTPException(409, 'Your organization no longer works on this trial')
        inv = await send_member_invitation(organization, user, OrgInviteIn(
            email=ask['email'], phone=ask['phone'], full_name=ask['full_name'], designation=ask['designation'], role=ask['role'],
            sites=ask['sites'] or None, trials=[t['id'] for t in running]), asked=ask)
    except Exception as error:
        why = error.detail if isinstance(error, HTTPException) else 'The invitation could not be sent.'
        await db.team_requests.update_one({'id': ask['id'], 'status': 'sending'}, {
            '$set': {'status': 'waiting', 'problem': why if isinstance(why, str) else why.get('message', '')},
            '$unset': {k: '' for k in by}})
        raise
    await db.team_requests.update_one({'id': ask['id']}, {'$set': {'status': 'sent', 'invitation_id': inv['id']}, '$unset': {'problem': ''}})
    await _answered(ask)
    await trial_team.tell(db, ask['asked_by'], f"S17:ask-yes:{ask['id']}", f"{ask['full_name']} was invited",
                          f'{trial_team.name_of(user)} sent the invitation.', push_body='Your administrator answered.', trial_id=running[0]['id'])
    return {'ok': True, 'email': ask['email'], 'invitation_id': inv['id']}

