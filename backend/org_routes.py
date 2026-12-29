"""Org-admin console API — Task 6.1.

Routes live under ``/api/org/{org_id}/…`` and are gated fail-closed by
``org_admin_ctx``: the caller must be a platform admin, OR carry the
``org_admin`` flag AND belong to that exact organization (an org-admin of
org A can never touch org B → 403). A softer ``org_member_ctx`` gate exists
only for the ownership-transfer ACCEPT step, which is performed by the
successor (who is not yet an org admin).

Trial reads return aggregates + masked subjects only (SUBJ-xxx + initials) —
no raw patient PII ever leaves these endpoints. Every mutation is audited.
"""
from __future__ import annotations

import uuid
from datetime import timedelta
from typing import Dict, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, EmailStr, Field
from pymongo.errors import DuplicateKeyError

import otp_service
import audit_trail
import notify_service
import change_reason
import handover
import hospital_names
import cro_sponsor
import system_alerts
import trial_access
import removed_sites
import trial_team
import pi_work
from handover import Choice
from server import (
    ORG_TEAM_ROLES,
    PUBLIC_USER,
    INVITE_TTL_DAYS,
    NOT_WORKING,
    Role,
    _account_closed,
    _close_membership,
    _contact_can_be_invited,
    _ensure_pi_remains,
    _invitation_status,
    _invitation_work,
    _invite_link,
    _real_email,
    new_invite_code,
    current_user,
    db,
    iso,
    normalize_phone,
    now,
    organization_name_key,
    serialize,
    write_audit,
    _is_enrolled,
    _set_study_status,
    _trial_files,
)

router = APIRouter(prefix='/api/org')
# access-requests live on the trial resource per the audit doc (§CONSOLIDATED):
# POST /api/trials/{id}/access-requests (+grant)
trial_access_router = APIRouter(prefix='/api/trials')
# a trial shared inside the organization, and the trial-access rows of Needs attention
trial_share_router = APIRouter(prefix='/api')


# ── Guards ───────────────────────────────────────────────────────────────────
async def _get_org_or_404(org_id: str) -> dict:
    org = await db.organizations.find_one({'id': org_id}, {'_id': 0})
    if not org:
        raise HTTPException(404, 'Organization not found')
    return org


def _same_org(user: dict, org: dict) -> bool:
    return organization_name_key(user.get('organization')) == organization_name_key(org['name'])


async def org_admin_ctx(org_id: str, user=Depends(current_user)) -> dict:
    """Fail-closed org-admin gate: platform admin passes; otherwise the caller
    must hold the org_admin flag AND be a member of THIS org."""
    org = await _get_org_or_404(org_id)
    if user['role'] == 'admin':
        return {'org': org, 'user': user, 'platform_admin': True}
    if not user.get('org_admin'):
        raise HTTPException(403, 'Org-admin access required')
    if not _same_org(user, org):
        raise HTTPException(403, 'You may only administer your own organization')
    return {'org': org, 'user': user, 'platform_admin': False}


async def org_member_ctx(org_id: str, user=Depends(current_user)) -> dict:
    """Membership gate (ownership-transfer accept only): the successor is a
    member of the org but not yet its admin."""
    org = await _get_org_or_404(org_id)
    if user['role'] != 'admin' and not _same_org(user, org):
        raise HTTPException(403, 'You are not a member of this organization')
    return {'org': org, 'user': user}


USER_PROJECTION = PUBLIC_USER


def _member_row(u: dict, caller_id: str) -> dict:
    status = (u.get('status') or 'active').lower()
    return {
        'id': u['id'], 'name': u.get('full_name', ''), 'email': u.get('email', ''),
        'designation': (u.get('profile') or {}).get('designation', ''),
        'role': u.get('role', ''), 'site': u.get('site', ''), 'sites': u.get('sites') or [],
        'department': (u.get('profile') or {}).get('department', ''),
        'admin': bool(u.get('org_admin')), 'status': status,
        'you': u['id'] == caller_id,
        **({'invited_at': iso(u.get('created_at'))} if status == 'pending verification' else {}),
    }


def _masked_subject(p: dict) -> dict:
    """Subject number + initials only — org consoles never see patient PII."""
    return {
        'subject': audit_trail.patient_number(p),
        'initials': p.get('avatar_initials', ''),
        'status': p.get('status') or 'active',
        'enrolled_date': p.get('enrolled_date', ''),
    }


async def _org_member_ids(org: dict) -> List[str]:
    rows = await db.users.find({'organization': org['name'], 'role': {'$ne': 'patient'}},
                               {'_id': 0, 'id': 1}).to_list(5000)
    return [r['id'] for r in rows]


async def _member_or_404(org: dict, member_id: str) -> dict:
    """A person who works in this organization. Patients of the hospital are not its members."""
    member = await db.users.find_one({'id': member_id}, USER_PROJECTION)
    if not member or member.get('role') == 'patient' or not _same_org(member, org):
        raise HTTPException(404, 'Member not found in this organization')
    return member


# ═════════════════════════════════════════════════════════════════════════════
# TEAM ROSTER
# ═════════════════════════════════════════════════════════════════════════════
class OrgInviteIn(BaseModel):
    email: EmailStr
    phone: Optional[str] = ''
    full_name: Optional[str] = Field('', max_length=120)
    designation: Optional[str] = Field('', max_length=120)
    role: Role = 'crc'
    site: Optional[str] = ''
    sites: Optional[List[str]] = Field(None, max_length=100)
    trials: List[str] = Field(default_factory=list, max_length=100)      # the trials this person is on the team of from the first day


class AssignSiteIn(BaseModel):
    site: str = ''
    sites: Optional[List[str]] = Field(None, max_length=100)
    # Who takes over at the hospitals this person leaves.
    choices: Optional[List[Choice]] = Field(None, max_length=200)


# The choice for an SMO's own people who work at no particular hospital (the app sends the same words).
SMO_OFFICE = trial_access.SMO_OFFICE


async def _workplace(org: dict, sites: Optional[List[str]], site: str = '') -> dict:
    """Where a member works: ``sites`` holds every hospital, ``site`` is the same as one line to show. It
    opens no trial or patient; in an SMO it keeps the patients of different hospitals apart (trial_access.own_patients)."""
    if sites is None:
        return {'site': (site or '').strip()}
    names = list(dict.fromkeys(x.strip() for x in sites if x.strip()))
    if not names:
        raise HTTPException(400, 'Choose where this person works')
    if SMO_OFFICE in names and len(names) > 1:
        raise HTTPException(400, 'Choose hospitals or the SMO office, not both')
    known = set(await db.org_sites.distinct('name', {'org_id': org['id']})) | {SMO_OFFICE}
    unknown = [x for x in names if x not in known]
    if unknown:
        raise HTTPException(400, f'{unknown[0]} is not in your network')
    return {'sites': names, 'site': ', '.join(names)}


_workplaces = trial_access.workplaces


@router.get('/{org_id}/members')
async def org_members(ctx=Depends(org_admin_ctx)):
    org, user = ctx['org'], ctx['user']
    rows = await db.users.find({'organization': org['name'], 'role': {'$ne': 'patient'}}, USER_PROJECTION) \
        .sort('created_at', 1).to_list(2000)
    has = await handover.patients_by_person(db, rows)
    members = [{**_member_row(u, user['id']), 'patients': has.get(u['id'], 0)} for u in rows]
    # pending invitations show as "invited" roster rows
    invites = await db.invitations.find(
        {'org': org['name'], 'status': 'pending', 'role': {'$ne': 'patient'}}, {'_id': 0}).to_list(500)
    working = {u.get('email') for u in rows if not _account_closed(u)}
    for inv in invites:
        if inv.get('email') in working:
            continue   # joined another way
        members.append({
            'id': f"invite:{inv['id']}", 'invitation_id': inv['id'], 'name': inv.get('full_name', ''),
            'email': inv.get('email', ''), 'designation': inv.get('designation', ''),
            'role': inv.get('role', ''), 'site': inv.get('site', ''), 'sites': inv.get('sites') or [], 'department': '',
            'admin': False, 'will_be_admin': bool(inv.get('grants_org_admin')), 'invited_at': iso(inv.get('created_at')),
            'status': 'invited' if _invitation_status(inv) == 'pending' else 'invite_expired',
            'you': False,
        })
    return members


async def already_here(org: dict, email: str) -> None:
    """Somebody who works here already is put on the trial's team, not invited again."""
    who = await db.users.find_one({'email': email, 'role': {'$ne': 'patient'}, 'status': {'$nin': NOT_WORKING}}, USER_PROJECTION)
    if who and _same_org(who, org):
        raise HTTPException(409, f"{trial_team.name_of(who)} already works at {org['name']}")
    pending = await db.invitations.find_one({'email': email, 'org_id': org['id'], 'status': 'pending'})
    if pending and _invitation_status(pending) == 'pending':
        raise HTTPException(400, 'A pending invitation already exists for this email')


async def chosen_trials(org: dict, trial_ids: List[str], skip: bool = False) -> List[dict]:
    """The trials somebody new is invited onto: running ones that this organization really has (``skip``: leave out the
    others instead of refusing)."""
    out = []
    for trial_id in dict.fromkeys(trial_ids):
        trial = await db.trials.find_one({'id': trial_id}, {'_id': 0})
        if trial and not trial_access.closed(trial) and not await trial_access.is_archived(db, trial_id, org['name']) \
                and await trial_access.has_trial(db, org['name'], trial):
            out.append(trial)
        elif not skip:
            raise HTTPException(409, f"{trial_access.label(trial) if trial else 'A trial you chose'} is not a running trial of your organization")
    return out


@router.post('/{org_id}/members/invite')
async def org_invite_member(body: OrgInviteIn, ctx=Depends(org_admin_ctx)):
    return await send_member_invitation(ctx['org'], ctx['user'], body)


async def send_member_invitation(org: dict, user: dict, body: OrgInviteIn, asked: Optional[dict] = None) -> dict:
    """The one way a new person gets into an organization, always by its administrator. ``asked``: the request of a PI or
    CRC that is answered with it (``trial_team_routes``); the invitation names them."""
    email = _real_email(body.email)
    allowed_roles = ORG_TEAM_ROLES.get((org.get('type') or '').lower(), set())
    if body.role not in allowed_roles:
        raise HTTPException(
            400,
            f'{body.role} cannot be invited to this {org.get("type") or ""} organization',
        )
    phone = normalize_phone(body.phone) or ''
    # An SMO's office person works at no hospital of their own.
    workplace = await _workplace(org, [SMO_OFFICE] if body.role == 'smo' else body.sites, body.site)
    await _contact_can_be_invited(email, phone, org)
    pending = await db.invitations.find_one({
        'email': email, 'org_id': org['id'], 'status': 'pending'})
    if pending and _invitation_status(pending) == 'pending':
        raise HTTPException(400, 'A pending invitation already exists for this email')
    trials = await chosen_trials(org, body.trials) if body.role in (*trial_team.ROLES, *trial_access.OWN_TRIALS_ONLY) else []
    asker = await db.users.find_one({'id': asked['asked_by']}, {'_id': 0, 'id': 1, 'role': 1}) if asked else None
    token = new_invite_code()
    doc = {
        'id': str(uuid.uuid4()), 'token': token, 'email': email,
        'phone': phone,
        # A coordinator invited by a PI works with that PI from the first day.
        'supervising_pi_id': (asker or user)['id'] if (asker or user).get('role') == 'pi' and body.role == 'crc' else '',
        'full_name': body.full_name or '', 'designation': body.designation or '',
        'role': body.role, 'trial_id': None, 'invited_by': user['id'],
        'org': org['name'], 'org_id': org['id'], **workplace,
        'inviter_name': (asked or {}).get('asked_by_name') or user.get('full_name') or '',
        'inviter_organization': org['name'],
        'status': 'pending', 'created_at': now(),
        'expires_at': now() + timedelta(days=INVITE_TTL_DAYS), 'resend_count': 0,
        **({'team_trials': [t['id'] for t in trials], 'team_by': (asked or {}).get('asked_by') or user['id']} if trials else {}),
        **({'asked_by': asked['asked_by'], 'request_id': asked['id']} if asked else {}),
    }
    await db.invitations.insert_one(doc)
    try:
        await system_alerts.sending(
            db, 'invitation', doc, otp_service.send_invitation_email,
            email,
            _invite_link(token),
            doc['full_name'],
            doc['inviter_name'],
            doc['inviter_organization'],
            await _invitation_work(doc),
        )
    except (otp_service.OTPConfigError, otp_service.OTPDeliveryError):
        await db.invitations.delete_one({'id': doc['id']})
        raise HTTPException(502, 'The invitation email could not be delivered.')
    # One row and one working code per person: an expired invitation is replaced by this one.
    await db.invitations.update_many(
        {'email': email, 'org_id': org['id'], 'status': 'pending', 'role': {'$ne': 'patient'}, 'id': {'$ne': doc['id']}},
        {'$set': {'status': 'cancelled', 'cancelled_at': now()}})
    await write_audit(user, 'org.member_invite',
                      f"Invited {email} to {org['name']} as {body.role}"
                      + (f", for {trial_team.joined_words([trial_access.label(t) for t in trials])}" if trials else ''),
                      target_id=doc['id'], org_id=org['id'])
    return {**serialize(doc), 'invite_link': _invite_link(token)}


@router.delete('/{org_id}/members/{member_id}')
async def org_remove_member(member_id: str, body: Optional[handover.HandoverIn] = None, successor_id: Optional[str] = None,
                            ctx=Depends(org_admin_ctx)):
    """Deactivate a roster member (record retained — regulated app). ``body``: who takes over their patients and trials."""
    org, user = ctx['org'], ctx['user']
    if member_id == user['id']:
        raise HTTPException(400, 'You cannot remove yourself — transfer ownership instead')
    member = await _member_or_404(org, member_id)
    if _account_closed(member):
        raise HTTPException(400, 'This person is already deactivated')
    reason = change_reason.why(body.reason if body else None)
    given = await handover.settle(db, member, body or handover.HandoverIn(successor_id=successor_id), True)
    await _ensure_pi_remains(member)           # the same rule as on the Members page, for a PI without patients
    given = await handover.carry_out(db, member, given, user, write_audit)
    await _close_membership(member_id, user)
    await write_audit(user, 'org.member_remove',
                      f"Deactivated {member.get('email')} in {org['name']}",
                      target_id=member_id, org_id=org['id'], reason=reason)
    return {'ok': True, 'id': member_id, 'status': 'deactivated', **given}


@router.get('/{org_id}/members/{member_id}/handover')
async def org_member_handover(member_id: str, leaving: bool = False, sites: Optional[List[str]] = Query(None, max_length=100), ctx=Depends(org_admin_ctx)):
    """What this person looks after at each hospital, and who can take it over there. ``sites``: where they will work from now
    on; then only the hospitals they leave."""
    member = await _member_or_404(ctx['org'], member_id)
    if sites is not None:
        return await handover.plan(db, member, True, [s for s in _workplaces(member) if s not in sites])
    return await handover.plan(db, member, leaving)


@router.post('/{org_id}/members/{member_id}/handover')
async def org_hand_over_patients(member_id: str, body: handover.HandoverIn, ctx=Depends(org_admin_ctx)):
    """Give a person's patients to colleagues, also when that person has already left."""
    member = await _member_or_404(ctx['org'], member_id)
    return {'ok': True, **await handover.move(db, member, body, ctx['user'], write_audit, leaving=False)}


@router.get('/{org_id}/no-coordinator/handover')
async def org_patients_without_coordinator(ctx=Depends(org_admin_ctx)):
    """The patients nobody coordinates, and the coordinators who work at their hospital."""
    return await handover.plan(db, handover.nobody(ctx['org']), False)


@router.post('/{org_id}/no-coordinator/handover')
async def org_give_coordinator(body: handover.HandoverIn, ctx=Depends(org_admin_ctx)):
    return {'ok': True, **await handover.move(db, handover.nobody(ctx['org']), body, ctx['user'], write_audit, leaving=False)}


@router.post('/{org_id}/members/{member_id}/make-admin')
async def org_make_admin(member_id: str, body: Optional[change_reason.WhyIn] = None, ctx=Depends(org_admin_ctx)):
    org, user = ctx['org'], ctx['user']
    member = await _member_or_404(org, member_id)
    if _account_closed(member):
        raise HTTPException(400, 'This person no longer works in the organization')
    reason = change_reason.why(body.reason if body else None)
    await db.users.update_one({'id': member_id}, {'$set': {'org_admin': True}})
    await write_audit(user, 'org.member_make_admin',
                      f"Granted org-admin to {member.get('email')} in {org['name']}",
                      target_id=member_id, org_id=org['id'], reason=reason)
    await _tell_admin_rights(org, user, member, True)
    return {'ok': True, 'id': member_id, 'admin': True}


@router.post('/{org_id}/members/{member_id}/remove-admin')
async def org_remove_admin(member_id: str, ctx=Depends(org_admin_ctx)):
    """Take the administrator's rights away again; the person stays a member. Never one's own (that is Transfer ownership),
    so an organization always keeps one."""
    org, user = ctx['org'], ctx['user']
    if member_id == user['id']:
        raise HTTPException(400, 'You cannot remove your own admin rights. Use Transfer ownership instead.')
    member = await _member_or_404(org, member_id)
    if not member.get('org_admin'):
        raise HTTPException(400, 'This person is not an admin')
    await db.users.update_one({'id': member_id}, {'$set': {'org_admin': False}})
    # Two administrators may do this to each other at the same moment: the second one is undone.
    if not [a for a in await trial_access.org_admins(db, org['name']) if a['id'] != member_id]:
        await db.users.update_one({'id': member_id}, {'$set': {'org_admin': True}})
        raise HTTPException(409, 'An organization needs at least one admin')
    await write_audit(user, 'org.member_remove_admin',
                      f"Removed org-admin from {member.get('email')} in {org['name']}",
                      target_id=member_id, org_id=org['id'],
                      diff=[{'what': member.get('full_name') or member.get('email'), 'from': 'Organization admin', 'to': 'Member'}])
    await _tell_admin_rights(org, user, member, False)
    return {'ok': True, 'id': member_id, 'admin': False}


async def _tell_admin_rights(org: dict, by: dict, member: dict, given: bool) -> None:
    who = by.get('full_name') or 'An administrator'
    await notify_service.deliver(
        db, member['id'], code='S24', extra={'org_id': org['id']},
        title=f"You are now an admin of {org['name']}" if given else f"You are no longer an admin of {org['name']}",
        body=f'{who} made you an administrator. You can invite people and manage the trials.' if given
        else f'{who} removed your administrator rights. You still work here.',
        route='/(app)/clinical/team' if given else None)


@router.post('/{org_id}/members/{member_id}/assign-site')
async def org_assign_site(member_id: str, body: AssignSiteIn, ctx=Depends(org_admin_ctx)):
    """Cross-site staff assignment (SMO hospital networks)."""
    org, user = ctx['org'], ctx['user']
    member = await _member_or_404(org, member_id)
    workplace = await _workplace(org, body.sites, body.site)
    site_name = workplace['site']
    if not site_name:
        raise HTTPException(400, 'Choose where this person works')
    left = [s for s in _workplaces(member) if s not in (workplace.get('sites') or [])] if 'sites' in workplace else []
    given = await handover.settle(db, member, handover.HandoverIn(choices=body.choices or []), True, left) if left else []
    given = await handover.carry_out(db, member, given, user, write_audit)
    await db.users.update_one({'id': member_id}, {
        '$set': workplace, **({} if 'sites' in workplace else {'$unset': {'sites': ''}})})
    await write_audit(user, 'org.member_assign_site',
                      f"Assigned {member.get('email')} to site \"{site_name}\"",
                      target_id=member_id, org_id=org['id'],
                      diff=[{'what': f"Workplace of {member.get('full_name') or member.get('email')}",
                             'from': member.get('site') or '', 'to': site_name}])
    return {'ok': True, 'id': member_id, 'sites': [], **workplace, **given}


# ═════════════════════════════════════════════════════════════════════════════
# OWNERSHIP TRANSFER (admin → successor, acceptance required)
# ═════════════════════════════════════════════════════════════════════════════
class OwnershipTransferIn(BaseModel):
    successor_id: str
    reason: str = Field(min_length=10)
    # What happens to the outgoing admin: the account is closed (and leaves the list), or they stay as an ordinary member.
    handover: Literal['deactivate', 'remove', 'keep'] = 'keep'
    # Who takes over the outgoing admin's patients and trials when their account closes, chosen on the handover sheet.
    choices: Optional[List[Choice]] = Field(default=None, max_length=200)
    from_id: Optional[str] = None     # MTB admin only: whose admin work moves, when the organization has several admins


class OwnershipTransferDeclineIn(BaseModel):
    reason: Optional[str] = Field('', max_length=1000)


async def _waiting_transfer(org: dict) -> Optional[dict]:
    """The transfer still waiting for an answer. One whose chosen person has left can never be answered, so it is closed
    here and a new one can start."""
    async for waiting in db.ownership_transfers.find(
            {'org_id': org['id'], 'status': 'pending'}, {'_id': 0}).sort('created_at', -1):
        successor = await db.users.find_one({'id': waiting['to_user']}, USER_PROJECTION)
        if successor and _same_org(successor, org) and successor.get('status') not in NOT_WORKING:
            return waiting
        await db.ownership_transfers.update_one({'id': waiting['id'], 'status': 'pending'}, {'$set': {
            'status': 'cancelled', 'cancelled_at': now(), 'cancel_reason': 'The chosen person left'}})
    return None


async def _outgoing_admin(org: dict, from_id: Optional[str]) -> Optional[dict]:
    """Whose admin work MTB moves. None when the organization has no admin left."""
    if org.get('status') in ('suspended', 'merged'):
        raise HTTPException(400, f"{org['name']} is {org['status']}. Its admin cannot be changed now.")
    admins = [u for u in await db.users.find(
        {'organization': org['name'], 'org_admin': True, 'role': {'$nin': ['patient', 'admin']}},
        USER_PROJECTION).to_list(500) if not _account_closed(u)]
    if from_id:
        admins = [u for u in admins if u['id'] == from_id]
        if not admins:
            raise HTTPException(400, 'This person is not an admin of the organization')
    if len(admins) > 1:
        raise HTTPException(400, 'Choose which admin hands over')
    return admins[0] if admins else None


async def _tell_about_transfer(user_id: Optional[str], transfer: dict, title: str, body: str, **target) -> None:
    await notify_service.deliver(
        db, user_id, code='S24', kind='ownership_transfer', title=f"{title} · {transfer['org_name']}", body=body,
        extra={'org_id': transfer['org_id'], 'transfer_id': transfer['id']}, **target)


TRANSFER_WAITS = 'An ownership transfer is already pending for this organization'


async def _transfer_answered(transfer: dict) -> None:
    """The request's own notice leaves the bell once it was answered, also when it was answered from Needs attention."""
    await db.notifications.update_many({'transfer_id': transfer['id'], 'user_id': transfer['to_user']},
                                       {'$set': {'read': True, 'push_pending': False}})


async def _tell_transfer_cancelled(transfer: dict, successor_words: str, admin_words: str, by: Optional[str]) -> None:
    """The request is off: its own notice goes, so nobody opens an empty page, and both people are told."""
    await db.notifications.update_many(
        {'transfer_id': transfer['id'], 'user_id': transfer['to_user']},
        {'$set': {'withdrawn': True, 'read': True, 'push_pending': False}})
    title = 'Ownership transfer cancelled'
    if transfer['to_user'] != by:
        await _tell_about_transfer(transfer['to_user'], transfer, title, successor_words)
    if transfer.get('from_user') != by:
        await _tell_about_transfer(transfer.get('from_user'), transfer, title, admin_words, route='/(app)/clinical/team')


async def cancel_transfers_on_merge(source: dict, target: dict, admin: dict, lost: List[str]) -> None:
    """The merged organization is gone, so a request waiting in it can no longer be answered; nor one of the target whose
    administrator lost the rights in the merge (``lost``). Asked before its people move."""
    for transfer in await db.ownership_transfers.find({'status': 'pending', '$or': [
            {'org_id': source['id']}, {'org_id': target['id'], 'from_user': {'$in': lost}}]}, {'_id': 0}).to_list(None):
        changed = await db.ownership_transfers.update_one(
            {'id': transfer['id'], 'status': 'pending'},
            {'$set': {'status': 'cancelled', 'cancelled_at': now(), 'cancelled_by': admin['id'],
                      'cancel_reason': f"Merged into {target['name']}"}})
        if not changed.modified_count:
            continue
        merged = f"{source['name']} was merged into {target['name']}, so the request for "
        await _tell_transfer_cancelled(
            transfer, merged + 'you to take over as the organization admin was cancelled.',
            merged + f"{transfer['to_name']} to take over as the organization admin was cancelled. "
                     'Start a new one if it is still needed.', by=None)
        await write_audit(admin, 'org.ownership_transfer_cancel',
                          f"Cancelled the ownership transfer of {transfer['org_name']} to {transfer['to_name']}: merged into "
                          f"{target['name']}", target_id=transfer['id'], org_id=target['id'])


async def _tell_transfer_answer(transfer: dict, title: str, body: str) -> None:
    """The answer goes to the outgoing admin, and to MTB when MTB started it."""
    await _tell_about_transfer(transfer.get('from_user'), transfer, title, body, route='/(app)/clinical/team')
    if transfer.get('by_mtb'):
        await _tell_about_transfer(transfer['started_by'], transfer, title, body,
                                   route='/(app)/admin/organizations', params={'focus': transfer['org_id']})


@router.post('/{org_id}/ownership-transfer')
async def org_start_ownership_transfer(body: OwnershipTransferIn, ctx=Depends(org_admin_ctx)):
    """Ask a member to take over as admin. Started by an admin of the organization for themselves, or by MTB for one of
    the organization's admins: MTB's own account is never part of it."""
    org, user, by_mtb = ctx['org'], ctx['user'], ctx['platform_admin']
    outgoing = await _outgoing_admin(org, body.from_id) if by_mtb else user
    if outgoing and body.successor_id == outgoing['id']:
        raise HTTPException(400, 'This person is already the admin' if by_mtb else 'You already administer this organization')
    successor = await db.users.find_one({'id': body.successor_id}, USER_PROJECTION)
    if not successor or not _same_org(successor, org):
        raise HTTPException(404, 'Successor not found in this organization')
    if successor.get('role') == 'patient':
        raise HTTPException(400, 'A patient account cannot receive ownership')
    if _account_closed(successor):
        raise HTTPException(400, 'This person no longer works in the organization')
    if by_mtb and successor.get('org_admin'):
        raise HTTPException(400, 'This person is already an admin of the organization')
    if await _waiting_transfer(org):
        raise HTTPException(400, TRANSFER_WAITS)
    settled = []
    if outgoing and body.handover != 'keep':
        settled = await handover.settle(db, outgoing, handover.HandoverIn(choices=body.choices or []), True)
    outgoing_name = (outgoing or {}).get('full_name', '')
    doc = {
        'id': str(uuid.uuid4()), 'org_id': org['id'], 'org_name': org['name'],
        'from_user': (outgoing or {}).get('id'), 'from_name': outgoing_name,
        'started_by': user['id'], 'by_mtb': by_mtb,
        'to_user': successor['id'], 'to_name': successor.get('full_name', ''),
        'reason': body.reason, 'handover': body.handover,
        # One person for each hospital, whoever is treated there on the day it is accepted.
        'choices': [{'group': g['key'], 'to': g['to'] and g['to']['id']} for g in settled],
        'status': 'pending', 'created_at': now(),
    }
    try:
        await db.ownership_transfers.insert_one(doc)
    except DuplicateKeyError:          # another admin asked at the same moment (index one_waiting_transfer)
        raise HTTPException(400, TRANSFER_WAITS)
    asker = 'My Trial Board' if by_mtb else user.get('full_name') or 'The current admin'
    await _tell_about_transfer(
        successor['id'], doc, 'Ownership transfer',
        f'{asker} has asked you to take over as the organization admin'
        + (f' from {outgoing_name}' if by_mtb and outgoing_name else '')
        + '. Review the transfer to accept or decline.', route='/(app)/ownership-transfer')
    if by_mtb and outgoing:
        await _tell_about_transfer(
            outgoing['id'], doc, 'Admin change',
            f"My Trial Board has asked {doc['to_name']} to take over as the organization admin from you. "
            'You stay the admin until they accept.', route='/(app)/clinical/team')
    await write_audit(user, 'org.ownership_transfer_start',
                      f"Proposed ownership transfer of {org['name']}"
                      + (f' from {outgoing_name}' if by_mtb and outgoing_name else '')
                      + f" to {successor.get('email')} — {body.reason}",
                      target_id=doc['id'], org_id=org['id'])
    return serialize({**doc})


@router.get('/{org_id}/ownership-transfer/pending')
async def org_pending_ownership_transfer(ctx=Depends(org_member_ctx)):
    """Return only the signed-in successor's pending transfer for this org."""
    org, user = ctx['org'], ctx['user']
    transfer = await db.ownership_transfers.find_one({
        'org_id': org['id'], 'to_user': user['id'], 'status': 'pending',
    }, {'_id': 0}, sort=[('created_at', -1)])
    return serialize(transfer) if transfer else None


def _may_cancel_transfer(transfer: dict, ctx: dict) -> bool:
    """What MTB started only MTB can cancel: the outgoing admin must not be able to stop their own replacement."""
    return ctx['platform_admin'] or not transfer.get('by_mtb')


@router.get('/{org_id}/ownership-transfer/waiting')
async def org_waiting_ownership_transfer(ctx=Depends(org_admin_ctx)):
    """The organization's transfer that waits for an answer, for its admins and MTB."""
    transfer = await _waiting_transfer(ctx['org'])
    return {**serialize(transfer), 'can_cancel': _may_cancel_transfer(transfer, ctx)} if transfer else None


@router.post('/{org_id}/ownership-transfer/{transfer_id}/cancel')
async def org_cancel_ownership_transfer(transfer_id: str, ctx=Depends(org_admin_ctx)):
    """Take the request back before it is answered. Nobody's rights change."""
    org, user = ctx['org'], ctx['user']
    transfer = await db.ownership_transfers.find_one({'id': transfer_id, 'org_id': org['id']}, {'_id': 0})
    if not transfer:
        raise HTTPException(404, 'Transfer not found')
    if not _may_cancel_transfer(transfer, ctx):
        raise HTTPException(403, 'My Trial Board started this transfer. Contact them to cancel it.')
    changed = await db.ownership_transfers.update_one(
        {'id': transfer_id, 'status': 'pending'},
        {'$set': {'status': 'cancelled', 'cancelled_at': now(), 'cancelled_by': user['id']}})
    if not changed.modified_count:
        raise HTTPException(409, 'This transfer was already answered')
    who = 'My Trial Board' if ctx['platform_admin'] else user.get('full_name') or 'The admin'
    words = f'{who} cancelled the request for %s to take over as the organization admin.'
    await _tell_transfer_cancelled(transfer, words % 'you', words % transfer['to_name'], by=user['id'])
    await write_audit(user, 'org.ownership_transfer_cancel',
                      f"Cancelled the ownership transfer of {org['name']} to {transfer['to_name']}",
                      target_id=transfer_id, org_id=org['id'])
    return {'ok': True, 'id': transfer_id, 'status': 'cancelled'}


async def _end_outgoing_admin(transfer: dict, org: dict, actor: dict) -> str:
    """Only a person who still works in this organization: never an MTB admin, nor someone who moved elsewhere.
    Returns what became of them, in words ('' when nothing changed)."""
    outgoing = await db.users.find_one({'id': transfer.get('from_user')}, USER_PROJECTION)
    if not outgoing or outgoing.get('role') == 'admin' or not _same_org(outgoing, org):
        return ''
    if transfer.get('handover') == 'keep':
        await db.users.update_one({'id': outgoing['id']}, {'$set': {'org_admin': False}})
        return 'Member without admin rights'
    # Their patients go to the people chosen when the transfer was asked for. Where nobody was chosen, or the person no
    # longer works there, they stay listed under the old administrator and the new one is asked to move them.
    settled, left = await handover.still_fits(db, outgoing, transfer.get('choices') or [])
    await handover.carry_out(db, outgoing, settled, actor, write_audit)
    if left:
        await _tell_about_transfer(
            actor['id'], transfer, 'Patients still to move',
            f"{left} of {outgoing.get('full_name') or 'the administrator before you'} could not be handed over. "
            'Move them in Organization admin, Members.', route='/(app)/clinical/team')
    # Both other choices end the old administrator's access; "remove" also takes them off the organization's list.
    removed = transfer.get('handover') == 'remove'
    await _close_membership(outgoing['id'], actor, 'Removed' if removed else 'Deactivated', keep_trial_pis=True)
    return 'Removed from the organization' if removed else 'Account deactivated'


@router.post('/{org_id}/ownership-transfer/{transfer_id}/accept')
async def org_accept_ownership_transfer(transfer_id: str, ctx=Depends(org_member_ctx)):
    """Accepted by the SUCCESSOR (a member who is not yet org admin)."""
    org, user = ctx['org'], ctx['user']
    transfer = await db.ownership_transfers.find_one({'id': transfer_id}, {'_id': 0})
    if not transfer or transfer.get('org_id') != org['id']:
        raise HTTPException(404, 'Transfer not found')
    if transfer.get('status') != 'pending':
        raise HTTPException(400, f"This transfer is already {transfer.get('status')}")
    if transfer.get('to_user') != user['id']:
        raise HTTPException(403, 'Only the designated successor can accept this transfer')
    n = now()
    changed = await db.ownership_transfers.update_one(
        {'id': transfer_id, 'status': 'pending'}, {'$set': {
            'status': 'accepted', 'accepted_at': n, 'accepted_by': user['id']}})
    if not changed.modified_count:
        raise HTTPException(409, 'This transfer was already actioned')
    # Two could wait at once before 2026-12-27: accepting one ends the other.
    await db.ownership_transfers.update_many(
        {'org_id': org['id'], 'status': 'pending'},
        {'$set': {'status': 'cancelled', 'cancelled_at': n, 'cancel_reason': 'Another transfer was accepted'}})
    await db.users.update_one({'id': user['id']}, {'$set': {'org_admin': True}})
    await _transfer_answered(transfer)
    handover = transfer.get('handover', 'deactivate')
    became = await _end_outgoing_admin(transfer, org, user)
    await _tell_transfer_answer(transfer, 'Ownership transfer accepted',
                                f"{user.get('full_name', 'The successor')} is now the organization admin.")
    await write_audit(user, 'org.ownership_transfer_accept',
                      f"Accepted ownership of {org['name']}"
                      + (f" from {transfer['from_name']}" if transfer.get('from_name') else ''),
                      target_id=transfer_id, org_id=org['id'],
                      diff=[{'what': user.get('full_name') or 'New admin', 'from': 'Member', 'to': 'Organization admin'}]
                      + ([{'what': transfer.get('from_name') or 'Admin before', 'from': 'Organization admin', 'to': became}]
                         if became else []))
    return {'ok': True, 'id': transfer_id, 'status': 'accepted', 'handover': handover}


@router.post('/{org_id}/ownership-transfer/{transfer_id}/decline')
async def org_decline_ownership_transfer(
        transfer_id: str, body: OwnershipTransferDeclineIn,
        ctx=Depends(org_member_ctx)):
    """Declined by the designated successor; no account privileges change."""
    org, user = ctx['org'], ctx['user']
    transfer = await db.ownership_transfers.find_one(
        {'id': transfer_id}, {'_id': 0})
    if not transfer or transfer.get('org_id') != org['id']:
        raise HTTPException(404, 'Transfer not found')
    if transfer.get('status') != 'pending':
        raise HTTPException(400, f"This transfer is already {transfer.get('status')}")
    if transfer.get('to_user') != user['id']:
        raise HTTPException(403, 'Only the designated successor can decline this transfer')
    n = now()
    changed = await db.ownership_transfers.update_one(
        {'id': transfer_id, 'status': 'pending'}, {'$set': {
            'status': 'declined', 'declined_at': n, 'declined_by': user['id'],
            'decline_reason': (body.reason or '').strip(),
        }})
    if not changed.modified_count:
        raise HTTPException(409, 'This transfer was already actioned')
    await _transfer_answered(transfer)
    await _tell_transfer_answer(
        transfer, 'Ownership transfer declined',
        f"{user.get('full_name', 'The successor')} declined organization ownership."
        + (f" {(body.reason or '').strip()}" if (body.reason or '').strip() else ''))
    await write_audit(
        user, 'org.ownership_transfer_decline',
        f"Declined ownership of {org['name']} from {transfer.get('from_name')}"
        + (f" — {(body.reason or '').strip()}" if (body.reason or '').strip() else ''),
        target_id=transfer_id, org_id=org['id'])
    return {'ok': True, 'id': transfer_id, 'status': 'declined'}


# ═════════════════════════════════════════════════════════════════════════════
# AUDIT TRAIL (org-scoped)
# ═════════════════════════════════════════════════════════════════════════════
@router.get('/{org_id}/audit-trail')
async def org_audit_trail(kind: Optional[str] = None, limit: int = 300,
                          ctx=Depends(org_admin_ctx)):
    org = ctx['org']
    member_ids = await _org_member_ids(org)
    q: Dict = {'role': {'$ne': 'patient'}, '$or': [{'org': org['name']}, {'user_id': {'$in': member_ids}},
                                                   {'org_id': org['id']}]}
    if org.get('type') == 'sponsor':                 # only what its own people did there, as on the Audit Trail (2026-12-28)
        q = await audit_trail.own_people(db, org['name'])
    if kind:
        q['category'] = kind
    rows = await db.audit_logs.find(q, {'_id': 0}).sort('created_at', -1) \
        .to_list(max(1, min(limit, 1000)))

    def words(r: dict) -> str:
        # Free text about a patient or a chat may carry names: the administrator gets what was done, as on the screens.
        action = r.get('action') or ''
        plain = audit_trail.SAFE_DETAIL.match(action) and not audit_trail.patient_id_of(r)
        return r.get('detail', '') if plain else audit_trail.title_of(action)
    return [{
        'id': r.get('id'), 'at': iso(r.get('created_at')), 'actor': r.get('user_name', ''),
        'action': r.get('action', ''), 'detail': words(r),
        'kind': r.get('category', ''), 'trial': r.get('trial_id'),
        'status': r.get('status', ''),
    } for r in rows]


# ═════════════════════════════════════════════════════════════════════════════
# SITES (SMO hospital network)
# ═════════════════════════════════════════════════════════════════════════════
class SiteIn(BaseModel):
    name: str = Field(min_length=1, max_length=200)
    address: Optional[str] = Field('', max_length=400)


@router.get('/{org_id}/sites')
async def org_sites(ctx=Depends(org_admin_ctx)):
    rows = await db.org_sites.find({'org_id': ctx['org']['id']}, {'_id': 0}).sort('name', 1).to_list(None)
    return [{k: v for k, v in row.items() if k != 'ended_trials'} for row in rows if not trial_access.only_ended(row)]


@router.post('/{org_id}/sites')
async def org_add_site(body: SiteIn, ctx=Depends(org_admin_ctx)):
    org, user = ctx['org'], ctx['user']
    name, address = await _hospital_typed(org, body)
    doc = {'id': str(uuid.uuid4()), 'org_id': org['id'], 'name': name, 'plain_name': name,
           'address': address, 'created_at': now(), 'created_by': user['id']}
    await db.org_sites.insert_one(doc)
    if org.get('type') == 'smo':
        await hospital_names.settle(db, org)
        doc = await db.org_sites.find_one({'id': doc['id']}, {'_id': 0})
        name = doc['name']
    await write_audit(user, 'org.site_add',
                      f"Added site \"{name}\" to {org['name']}",
                      target_id=doc['id'], org_id=org['id'])
    return serialize({**doc})


async def _hospital_typed(org: dict, body: SiteIn, skip: str = '') -> tuple:
    """(name, address) of a hospital that is added or corrected. The same name at another place is another hospital
    (hospital_names.py); without an address nobody could tell the two apart."""
    name, address = ' '.join(body.name.split()), (body.address or '').strip()
    if not organization_name_key(name):
        raise HTTPException(400, 'Enter the name of the hospital')
    if organization_name_key(name) == organization_name_key(SMO_OFFICE):
        raise HTTPException(400, f'{SMO_OFFICE} is already a choice for people without a fixed hospital')
    rows = [r for r in await db.org_sites.find({'org_id': org['id'], 'id': {'$ne': skip}}, {'_id': 0}).to_list(None)
            if organization_name_key(name) in (organization_name_key(r['name']), organization_name_key(r.get('plain_name')))]
    if any(org.get('type') != 'smo' or hospital_names.same_place({'address': address}, r) or organization_name_key(r['name']) == organization_name_key(name) != organization_name_key(hospital_names.plain(r))
           for r in rows):
        raise HTTPException(400, f'{rows[0]["name"]} is already in the network')
    if rows and not (address and all(hospital_names.parts(r.get('address')) for r in rows)):
        raise HTTPException(400, 'Another hospital in your network has this name. '
                                 + ('Enter the address, so that the two can be told apart.' if not address
                                    else 'Add the address of that one first, so that the two can be told apart.'))
    return name, address


async def _hospital_or_404(org: dict, site_id: str) -> dict:
    site = await db.org_sites.find_one({'id': site_id, 'org_id': org['id']}, {'_id': 0})
    if not site:
        raise HTTPException(404, 'Site not found in this organization')
    return site


@router.patch('/{org_id}/sites/{site_id}')
async def org_edit_site(site_id: str, body: SiteIn, ctx=Depends(org_admin_ctx)):
    """Correct the name or address of an SMO's hospital. Everybody who works there follows the new name; nobody is moved."""
    org, user = ctx['org'], ctx['user']
    if org.get('type') != 'smo':
        raise HTTPException(400, 'Only an SMO keeps its hospitals here')
    site = await _hospital_or_404(org, site_id)
    name, address = await _hospital_typed(org, body, site_id)
    if name in (site['name'], hospital_names.plain(site)) and address == (site.get('address') or ''):
        return serialize(site)
    if name == site['name']:                    # the place behind the name is ours, not typed
        name = hospital_names.plain(site)
    # A place Google named is not the typed one any more.
    await db.org_sites.update_one({'id': site_id}, {'$set': {
        'plain_name': name, 'address': address, 'updated_at': now(), 'updated_by': user['id'],
        **({'google_place_id': ''} if address != (site.get('address') or '') else {})}})
    await hospital_names.settle(db, org)
    after = await _hospital_or_404(org, site_id)
    await write_audit(user, 'org.site_edit', f"Corrected the hospital \"{after['name']}\" of {org['name']}", target_id=site_id, org_id=org['id'],
                      diff=[{'what': what, 'from': site.get(key) or '', 'to': after.get(key) or ''}
                            for what, key in (('Name', 'name'), ('Address', 'address')) if (site.get(key) or '') != (after.get(key) or '')])
    return serialize(after)


@router.get('/{org_id}/sites/{site_id}/removal')
async def org_site_removal(site_id: str, ctx=Depends(org_admin_ctx)):
    """What removing this hospital means: {patients, waiting, people, only_here}. It is refused while patients are treated there."""
    return await _removal(ctx['org'], await _hospital_or_404(ctx['org'], site_id))


async def _removal(org: dict, site: dict) -> dict:
    people = await db.users.find({'organization': org['name'], 'role': {'$ne': 'patient'}},
                                 {'_id': 0, 'id': 1, 'full_name': 1, 'email': 1, 'status': 1, 'organization': 1, 'site': 1, 'sites': 1, 'role': 1}).to_list(None)
    staff, smos = {p['id']: p for p in people}, {org['name']}
    ids = list(staff)
    everyone = await db.patients.find({'$or': [{'pi_id': {'$in': ids}}, {'crc_id': {'$in': ids}}]}, {'_id': 0, 'pi_id': 1, 'crc_id': 1}).to_list(None)
    waiting = [trial_access.invited_patient(i) for i in await db.invitations.find(
        {'role': 'patient', 'status': 'pending', 'expires_at': {'$gt': now()},
         '$or': [{'patient_data.pi_id': {'$in': ids}}, {'patient_data.crc_id': {'$in': ids}}]}, {'_id': 0}).to_list(None)]

    def here(rows: list) -> int:
        return sum(trial_access.hospital_of(staff.get(r.get('pi_id')) or {}, staff.get(r.get('crc_id')) or {}, smos) == site['name'] for r in rows)
    working = [p for p in people if not _account_closed(p) and site['name'] in _workplaces(p)]
    named = lambda rows: sorted(p.get('full_name') or p.get('email') or '' for p in rows)      # noqa: E731
    return {'patients': here(everyone), 'waiting': here(waiting), 'people': named(working),
            'only_here': named(p for p in working if len(_workplaces(p)) == 1)}


@router.delete('/{org_id}/sites/{site_id}')
async def org_remove_site(site_id: str, ctx=Depends(org_admin_ctx)):
    """An SMO's hospital: not while patients are treated there. A sponsor's: each of its trials ends there as with "Remove
    from trial" (``removed_sites.py``), and the row stays only when somebody was ever treated or invited there."""
    org, user = ctx['org'], ctx['user']
    site = await _hospital_or_404(org, site_id)
    if org.get('type') == 'smo':
        left = await _removal(org, site)
        if left['patients'] or left['waiting']:
            n, w = left['patients'], left['waiting']
            raise HTTPException(409, (f"{n} {'patient is' if n == 1 else 'patients are'} treated here. Move them first." if n else
                                      f"{w} {'patient is' if w == 1 else 'patients are'} invited here. Move or cancel the invitations first."))
    else:
        ended = {'cancelled': 0, 'closed': 0, 'kept': 0}
        for trial in await db.trials.find({'id': {'$in': site.get('trial_ids') or []}}, {'_id': 0}).to_list(None):
            now_there = await db.org_sites.find_one({'id': site_id, 'trial_ids': trial['id']}, {'_id': 0})
            done = await removed_sites.remove(db, org, trial, now_there, user, write_audit) if now_there else {}
            for key, n in (done.get('access') or {}).items():
                ended[key] += n
        kept = await db.org_sites.find_one({'id': site_id}, {'_id': 0})
        if kept and trial_access.only_ended(kept):
            return {'ok': True, 'id': site_id, 'access': ended}
    await db.org_sites.delete_one({'id': site_id})
    if org.get('type') == 'smo':
        # Whoever works at other hospitals too goes on there. Whoever worked only here keeps the old name until the
        # administrator chooses: without any hospital they would see the patients of all.
        for p in await db.users.find({'organization': org['name'], 'sites': site['name'], 'sites.1': {'$exists': True}}, {'_id': 0, 'id': 1, 'sites': 1}).to_list(None):
            sites = [s for s in p['sites'] if s != site['name']]
            await db.users.update_one({'id': p['id']}, {'$set': {'sites': sites, 'site': ', '.join(sites)}})
        await hospital_names.settle(db, org)
    if org.get('type') == 'smo':
        ended = await trial_access.end_site_access(db, site)
    said = [text for text in (
        f"{ended['cancelled']} unused PI invitation(s) cancelled" if ended['cancelled'] else '',
        f"{ended['closed']} PI trial access ended" if ended['closed'] else '',
        f"{ended['kept']} kept (the PI has patients there)" if ended['kept'] else '') if text]
    await write_audit(user, 'org.site_remove',
                      f"Removed site \"{site.get('name')}\" from {org['name']}" + (f" - {', '.join(said)}" if said else ''),
                      target_id=site_id, org_id=org['id'])
    return {'ok': True, 'id': site_id, 'access': ended}


# ═════════════════════════════════════════════════════════════════════════════
# TRIALS (access-keyed: full for created/granted; also open, view only and with
# the organization's own patients only, where its people have patients; restricted
# = schedule-only, for a sponsor/CRO account that cannot open such a trial;
# subjects ALWAYS masked — org consoles never see patient PII)
# ═════════════════════════════════════════════════════════════════════════════
async def _org_trial_ids_with_grant(org_id: str) -> set:
    rows = await db.org_trial_access.find(
        {'org_id': org_id, 'granted': True}, {'_id': 0, 'trial_id': 1}).to_list(500)
    return {r['trial_id'] for r in rows}


@router.get('/{org_id}/trials')
async def org_trials(ctx=Depends(org_admin_ctx)):
    org = ctx['org']
    member_ids = set(await _org_member_ids(org))
    granted = await _org_trial_ids_with_grant(org['id'])
    members = {row['id']: row async for row in db.users.find(
        {'id': {'$in': list(member_ids)}}, {'_id': 0, 'id': 1, 'organization': 1, 'site': 1, 'sites': 1})}
    smos = {org['name']} if org.get('type') == 'smo' else set()

    def treats(patient: dict) -> tuple:
        return members.get(patient.get('pi_id')) or {}, members.get(patient.get('crc_id')) or {}

    def hospitals_of(patient: dict) -> set:
        """Where a patient may be looked for: the one hospital that treats them, else every hospital of their PI and CRC."""
        at = trial_access.hospital_of(*treats(patient), smos) if smos else ''
        return {at} if at else {name for person in treats(patient) for name in _workplaces(person)}

    # candidate trials: owned by the org (sponsor_name / creator) or worked by
    # its staff (a patient at this org's site), or explicitly granted.
    owned = await db.trials.find(
        {'$or': [trial_access.sponsored_by(org['name']),
                 {'created_by': {'$in': list(member_ids)}}]}, {'_id': 0}).to_list(500)
    related_ids = set()
    async for p in db.patients.find(
            trial_access.patients_of(list(member_ids)),
            {'_id': 0, 'trial_id': 1}):
        if p.get('trial_id'):
            related_ids.add(p['trial_id'])
    related_ids |= set(await trial_access.named_trials(db, list(member_ids)))      # given to its PI, no patient yet
    extra_ids = (related_ids | granted) - {t['id'] for t in owned}
    extra = await db.trials.find({'id': {'$in': list(extra_ids)}}, {'_id': 0}).to_list(500)

    archived = await trial_access.archived_for(db, org['id'], [t['id'] for t in owned + extra])
    opens_own = ctx['user'].get('role') not in ('sponsor', 'cro')
    by_cro = await cro_sponsor.names(db, owned + extra)
    out = []
    for t in owned + extra:
        full = (trial_access.is_sponsor(org['name'], t)
                or t.get('created_by') in member_ids
                or t['id'] in granted)
        own_only = not full and opens_own      # listed only because the organization's people have patients in it
        full = full or own_only
        # A hospital or SMO sees its own patients and staff, also in a trial it added itself that others work on too.
        own = trial_access.patients_of(list(member_ids)) if own_only or (
            org.get('type') in ('site', 'smo') and t['id'] not in granted) else {}
        owner = (trial_access.is_sponsor(org['name'], t)
                 or t.get('owning_organization_id') == org['id']
                 or t.get('created_by') in member_ids)
        # Of its own people: a patient counts at the one hospital that treats them (2026-12-28; before, a hospital's page
        # of an SMO printed the patients of the whole SMO). ``unclear``: their PI and CRC share no one hospital.
        ours = [p for p in await db.patients.find(
            {'trial_id': t['id'], **trial_access.patients_of(list(member_ids))},
            {'_id': 0, 'status': 1, 'brief.record.left.how': 1, 'pi_id': 1, 'crc_id': 1}).to_list(None) if _is_enrolled(p)]
        at_hospital: Dict[str, int] = {}
        for p in ours:
            name = trial_access.hospital_of(*treats(p), smos)
            at_hospital[name] = at_hospital.get(name, 0) + 1
        creator = await db.users.find_one(
            {'id': t.get('created_by')},
            {'_id': 0, 'id': 1, 'full_name': 1, 'role': 1, 'organization': 1})
        creator_role = (creator or {}).get('role', '')
        creator_org = (creator or {}).get('organization', '')
        row = {
            'id': t['id'], 'title': t.get('title'), 'protocol_id': t.get('protocol_id'),
            'phase': t.get('phase'), 'condition': t.get('condition'),
            'status': t.get('status', 'active'),
            'archived': t['id'] in archived,
            'duration': t.get('duration'),
            'drug': t.get('drug'),
            'ctri_number': t.get('ctri_number') or '', 'trial_kind': t.get('trial_kind') or '', 'cdsco_number': t.get('cdsco_number') or '',
            'recruitment_status': t.get('recruitment_status'),
            'accessLevel': 'full' if full else 'restricted',
            'accessStatus': 'full' if full else 'restricted',
            'ownPatientsOnly': own_only,
            'createdBy': t.get('created_by'),
            'enrolled': sum([_is_enrolled(p) async for p in db.patients.find(
                {'trial_id': t['id'], **own}, {'_id': 0, 'status': 1, 'brief.record.left.how': 1})]),
            'ownEnrolled': len(ours),
            'unclearHospital': at_hospital.pop('', 0) if smos else 0,
            'enrolledAt': at_hospital if smos else {},
            'target': t.get('target_enrollment'),
            'target_enrollment': t.get('target_enrollment'),
            'sponsor': (
                named['sponsor_name'] if (named := by_cro.get(t['id'])) else t.get('sponsor_name')
                or (creator_org if creator_role == 'sponsor' else '')
            ),
            'cro': (
                (named or {}).get('cro_name')
                or (creator_org if creator_role == 'cro' else '')
            ),
            'documentCount': len(await _trial_files(ctx['user'], t)),
            'updatedAt': iso(t.get('updated_at') or t.get('created_at')),
            'updatedBy': {
                'id': t.get('updated_by') or t.get('created_by'),
                'name': t.get('updated_by_name') or (creator or {}).get('full_name', ''),
            },
            'permissions': {
                'canViewDetails': full,
                'canEdit': bool(owner and full),
                'canArchive': bool(owner and full) or t['id'] in related_ids,
                'canManageDocuments': bool(owner and full),
                'canRequestAccess': False,        # read by older versions of the app
            },
        }
        assigned_staff = await db.patients.find(
            {'trial_id': t['id'], **own}, {'_id': 0, 'pi_id': 1, 'crc_id': 1}
        ).to_list(1000)
        pi_ids = sorted({
            patient.get('pi_id') for patient in assigned_staff
            if patient.get('pi_id')
        })
        crc_ids = sorted({
            patient.get('crc_id') for patient in assigned_staff
            if patient.get('crc_id')
        })
        clinical_ids = sorted(set(pi_ids + crc_ids))
        clinical_rows = await db.users.find(
            {'id': {'$in': clinical_ids}},
            {'_id': 0, 'id': 1, 'full_name': 1, 'organization': 1},
        ).to_list(1000) if clinical_ids else []
        clinical_map = {member['id']: member for member in clinical_rows}
        row['pis'] = [{
            'id': staff_id,
            'name': clinical_map.get(staff_id, {}).get('full_name', ''),
            'organization': clinical_map.get(staff_id, {}).get('organization', ''),
        } for staff_id in pi_ids]
        row['crcs'] = [{
            'id': staff_id,
            'name': clinical_map.get(staff_id, {}).get('full_name', ''),
            'organization': clinical_map.get(staff_id, {}).get('organization', ''),
        } for staff_id in crc_ids]
        row['sites'] = sorted({name for patient in assigned_staff for name in hospitals_of(patient)})
        visits = await db.visits.find({'trial_id': t['id']}, {'_id': 0}) \
            .sort('visit_number', 1).to_list(200)
        timing_fields = (
            'visit_number', 'name', 'day_offset', 'day_end', 'source_day_label',
            'anchor_study_day', 'includes_day_zero', 'hour_offset',
            'hour_offset_basis', 'hour_end', 'relative_to',
            'relative_offset_days', 'period', 'arm_label', 'arm', 'window_days',
            'window_before', 'window_after',
        )
        row['schedule'] = [
            {field: v.get(field) for field in timing_fields if field in v}
            for v in visits
        ]
        if full:
            patients = await db.patients.find({'trial_id': t['id'], **own}, {'_id': 0}).to_list(None)
            await _set_study_status(patients)
            row['subjects'] = [_masked_subject(p) for p in patients]
        out.append(row)
    return out


# ── Org-admin trial edit & archive (owner + full access only) ────────────────
class OrgTrialPatch(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=300)
    phase: Optional[str] = Field(None, max_length=60)
    condition: Optional[str] = Field(None, max_length=300)
    ctri_number: Optional[str] = Field(None, max_length=60)
    trial_kind: Optional[Literal['regulatory', 'academic', '']] = None
    cdsco_number: Optional[str] = Field(None, max_length=60)
    drug: Optional[str] = Field(None, max_length=300)
    duration: Optional[str] = Field(None, max_length=120)
    target_enrollment: Optional[int] = Field(None, ge=0, le=1000000)
    recruitment_status: Optional[str] = Field(None, max_length=60)
    status: Optional[Literal['active', 'completed', 'terminated']] = None


class OrgTrialArchiveIn(BaseModel):
    archived: bool = True


async def _org_owned_full_trial(org: dict, trial_id: str) -> dict:
    """Return the trial only when the org OWNS it with FULL access — the same
    rule that computes canEdit/canManageDocuments in org_trials."""
    trial = await db.trials.find_one({'id': trial_id}, {'_id': 0})
    if not trial:
        raise HTTPException(404, 'Trial not found')
    member_ids = set(await _org_member_ids(org))
    granted = await _org_trial_ids_with_grant(org['id'])
    full = (trial_access.is_sponsor(org['name'], trial)
            or trial.get('created_by') in member_ids
            or trial['id'] in granted)
    owner = (trial_access.is_sponsor(org['name'], trial)
             or trial.get('owning_organization_id') == org['id']
             or trial.get('created_by') in member_ids)
    if not (owner and full):
        raise HTTPException(403, 'Only the owning organization can modify this trial')
    return trial


@router.patch('/{org_id}/trials/{trial_id}')
async def org_edit_trial(trial_id: str, body: OrgTrialPatch, ctx=Depends(org_admin_ctx)):
    org, user = ctx['org'], ctx['user']
    trial = await _org_owned_full_trial(org, trial_id)
    # An emptied field is stored empty; a trial is never without its title or status.
    upd = {k: v.strip() if isinstance(v, str) else v for k, v in body.model_dump(exclude_unset=True).items()}
    upd = {k: v for k, v in upd.items() if v or k not in ('title', 'status')}
    upd = {k: v for k, v in upd.items() if v != trial.get(k) and not (v in (None, '') and trial.get(k) in (None, ''))}
    if not upd:
        if body.model_fields_set:
            return serialize((await trial_access.with_archive(db, user, [trial]))[0])          # saved without a change
        raise HTTPException(400, 'No changes were provided')
    if await trial_access.is_archived(db, trial_id, org['name']):
        raise HTTPException(409, 'Unarchive this trial before editing it')
    upd['updated_by'] = user['id']
    upd['updated_by_name'] = user.get('full_name', '')
    upd['updated_at'] = now()
    await db.trials.update_one({'id': trial_id}, {'$set': upd})
    changed = sorted(set(upd) - {'updated_by', 'updated_by_name', 'updated_at'})
    await write_audit(user, 'org.trial_edit',
                      f"Edited trial {trial.get('protocol_id') or trial_id}: "
                      f"{', '.join(changed)}",
                      target_id=trial_id, org_id=org['id'], trial_id=trial_id,
                      changes={k: upd[k] for k in changed},
                      before={k: trial.get(k) for k in changed})
    fresh = await db.trials.find_one({'id': trial_id}, {'_id': 0})
    return serialize((await trial_access.with_archive(db, user, [fresh]))[0])


@router.post('/{org_id}/trials/{trial_id}/archive')
async def org_archive_trial(trial_id: str, body: OrgTrialArchiveIn,
                            ctx=Depends(org_admin_ctx)):
    """For this organization only (owner, 2026-12-28): one that owns the trial or whose people have patients in it, not one
    that was given it to look at. The trial itself does not change, so nobody else sees it."""
    org, user = ctx['org'], ctx['user']
    if await db.patients.find_one({'trial_id': trial_id, **trial_access.patients_of(await _org_member_ids(org))}, {'_id': 1}):
        trial = await db.trials.find_one({'id': trial_id}, {'_id': 0})
        if not trial:
            raise HTTPException(404, 'Trial not found')
    else:
        trial = await _org_owned_full_trial(org, trial_id)
    if await trial_access.is_archived(db, trial_id, org['name']) == body.archived:
        raise HTTPException(409, 'This trial is already in that archive state')
    if body.archived:
        await trial_access.archive(db, trial_id, org['id'], user['id'])
    else:
        if trial_access.old_mark(trial):
            await _org_owned_full_trial(org, trial_id)
        await trial_access.bring_back(db, trial, org['id'])
    verb = 'archive' if body.archived else 'unarchive'
    await write_audit(user, f'org.trial_{verb}',
                      f"{verb.capitalize()}d trial {trial.get('protocol_id') or trial_id} for {org['name']}",
                      target_id=trial_id, org_id=org['id'], trial_id=trial_id)
    return {'ok': True, 'id': trial_id, 'archived': body.archived}


# ═════════════════════════════════════════════════════════════════════════════
# NO SHARING WITH ANOTHER ORGANIZATION
# ═════════════════════════════════════════════════════════════════════════════
# No trial is shared with another organization any more, and inside one the trial team took its place (2026-12-28, owner;
# ``trial_team.py``). Older versions of the app still ask here and get a plain answer. Access given before stays until the
# owner has said yes to the list (``old_access.py``).
NO_SHARING = 'Trials are no longer shared between organizations.'
USE_THE_TEAM = "Add the person to the trial's team."


@router.get('/{org_id}/trial-access-requests')
@router.get('/{org_id}/trial-access-requests/sent')
async def org_trial_access_requests(ctx=Depends(org_admin_ctx)):
    return []


@router.get('/{org_id}/share-options')
@router.post('/{org_id}/trial-access-requests')
async def org_ask_for_trial(ctx=Depends(org_admin_ctx)):
    raise HTTPException(410, NO_SHARING)


@router.post('/{org_id}/trials/{trial_id}/organizations')
async def org_share_trial(trial_id: str, ctx=Depends(org_admin_ctx)):
    raise HTTPException(410, NO_SHARING)


@trial_access_router.post('/{trial_id}/access-requests')
async def trial_request_access(trial_id: str, user=Depends(current_user)):
    raise HTTPException(410, NO_SHARING)


@trial_access_router.post('/{trial_id}/access-requests/{request_id}/{answer}')
async def trial_answer_access(trial_id: str, request_id: str, answer: Literal['grant', 'reject', 'revoke'], user=Depends(current_user)):
    raise HTTPException(410, NO_SHARING)


@trial_share_router.get('/trial-shares')
async def list_trial_shares(user=Depends(current_user)):
    return {'people': [], 'trials': []}


@trial_access_router.post('/{trial_id}/shares')
async def share_trial(trial_id: str, user=Depends(current_user)):
    raise HTTPException(410, USE_THE_TEAM)


@trial_share_router.get('/trial-access/attention')
async def trial_access_attention(user=Depends(current_user)):
    """The requests for new people that wait for this administrator, and the new schedules a PI has to look at (the address
    is older than both), and an ownership transfer that waits for this person's answer (2026-12-28, owner)."""
    return [*await trial_team.attention(db, user), *await pi_work.tasks(db, user), *await _transfers_to_answer(user)]


async def _transfers_to_answer(user: dict) -> list:
    """The bell drops a notice once it was opened; the request stays under Needs attention until it is answered."""
    waiting = await db.ownership_transfers.find(
        {'to_user': user['id'], 'status': 'pending'}, {'_id': 0}).sort('created_at', -1).to_list(20)
    asked_by = {u['id']: u.get('full_name') for u in await db.users.find(
        {'id': {'$in': [t.get('started_by') for t in waiting]}}, {'_id': 0, 'id': 1, 'full_name': 1}).to_list(None)}
    return [{'id': f"transfer:{t['id']}", 'type': 'ownership_transfer', 'title': 'Ownership transfer',
             'subtitle': ('My Trial Board' if t.get('by_mtb') else asked_by.get(t.get('started_by')) or t.get('from_name') or 'The administrator')
             + f" asks you to become the administrator of {t.get('org_name') or 'your organization'}.", 'due': None} for t in waiting]


@router.get('/{org_id}/delegation-status')
async def org_delegation_status(ctx=Depends(org_admin_ctx)):
    """Every administrator adds trials without asking MTB (owner, 2026-12-25). Phones with an older app still ask this
    before they open Add Trial, so the answer stays."""
    return {'delegated': True, 'request': None}
