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

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, EmailStr, Field
from starlette.concurrency import run_in_threadpool

import otp_service
import audit_trail
import notify_service
import handover
import trial_access
from server import (
    ORG_TEAM_ROLES,
    PUBLIC_USER,
    INVITE_TTL_DAYS,
    NOT_WORKING,
    Role,
    _account_closed,
    _can_work_on_trial,
    _close_membership,
    _contact_can_be_invited,
    _invitation_status,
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
    _set_study_status,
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
    }


def _masked_subject(p: dict) -> dict:
    """SUBJ-xxx + initials only — org consoles never see patient PII."""
    return {
        'subject': f"SUBJ-{(p.get('id') or '')[-3:]}",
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
    full_name: Optional[str] = ''
    designation: Optional[str] = ''
    role: Role = 'crc'
    site: Optional[str] = ''
    sites: Optional[List[str]] = Field(None, max_length=100)


class AssignSiteIn(BaseModel):
    site: str = ''
    sites: Optional[List[str]] = Field(None, max_length=100)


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
            'admin': False, 'status': 'invited' if _invitation_status(inv) == 'pending' else 'invite_expired',
            'you': False,
        })
    return members


@router.post('/{org_id}/members/invite')
async def org_invite_member(body: OrgInviteIn, ctx=Depends(org_admin_ctx)):
    org, user = ctx['org'], ctx['user']
    email = _real_email(body.email)
    allowed_roles = ORG_TEAM_ROLES.get((org.get('type') or '').lower(), set())
    if body.role not in allowed_roles:
        raise HTTPException(
            400,
            f'{body.role} cannot be invited to this {org.get("type") or ""} organization',
        )
    phone = normalize_phone(body.phone) or ''
    workplace = await _workplace(org, body.sites, body.site)
    await _contact_can_be_invited(email, phone, org)
    pending = await db.invitations.find_one({
        'email': email, 'org_id': org['id'], 'status': 'pending'})
    if pending and _invitation_status(pending) == 'pending':
        raise HTTPException(400, 'A pending invitation already exists for this email')
    token = new_invite_code()
    doc = {
        'id': str(uuid.uuid4()), 'token': token, 'email': email,
        'phone': phone,
        # A coordinator invited by a PI works with that PI from the first day.
        'supervising_pi_id': user['id'] if user.get('role') == 'pi' and body.role == 'crc' else '',
        'full_name': body.full_name or '', 'designation': body.designation or '',
        'role': body.role, 'trial_id': None, 'invited_by': user['id'],
        'org': org['name'], 'org_id': org['id'], **workplace,
        'inviter_name': user.get('full_name') or '',
        'inviter_organization': org['name'],
        'status': 'pending', 'created_at': now(),
        'expires_at': now() + timedelta(days=INVITE_TTL_DAYS), 'resend_count': 0,
    }
    await db.invitations.insert_one(doc)
    try:
        await run_in_threadpool(
            otp_service.send_invitation_email,
            email,
            _invite_link(token),
            doc['full_name'],
            doc['inviter_name'],
            doc['inviter_organization'],
        )
    except (otp_service.OTPConfigError, otp_service.OTPDeliveryError):
        await db.invitations.delete_one({'id': doc['id']})
        raise HTTPException(502, 'The invitation email could not be delivered.')
    await write_audit(user, 'org.member_invite',
                      f"Invited {email} to {org['name']} as {body.role}",
                      target_id=doc['id'], org_id=org['id'])
    return {**serialize(doc), 'invite_link': _invite_link(token)}


@router.delete('/{org_id}/members/{member_id}')
async def org_remove_member(member_id: str, successor_id: Optional[str] = None, ctx=Depends(org_admin_ctx)):
    """Deactivate a roster member (record retained — regulated app). ``successor_id``: who takes over their patients."""
    org, user = ctx['org'], ctx['user']
    if member_id == user['id']:
        raise HTTPException(400, 'You cannot remove yourself — transfer ownership instead')
    member = await _member_or_404(org, member_id)
    if _account_closed(member):
        raise HTTPException(400, 'This person is already deactivated')
    given = await handover.move(db, member, successor_id, user, write_audit)
    await _close_membership(member_id, user)
    await write_audit(user, 'org.member_remove',
                      f"Deactivated {member.get('email')} in {org['name']}",
                      target_id=member_id, org_id=org['id'])
    return {'ok': True, 'id': member_id, 'status': 'deactivated', **given}


class HandoverIn(BaseModel):
    successor_id: str


@router.get('/{org_id}/members/{member_id}/handover')
async def org_member_handover(member_id: str, ctx=Depends(org_admin_ctx)):
    """What this person looks after, and who can take it over."""
    member = await _member_or_404(ctx['org'], member_id)
    return {'role': member.get('role'), **await handover.counts(db, member), 'colleagues': await handover.colleagues(db, member)}


@router.post('/{org_id}/members/{member_id}/handover')
async def org_hand_over_patients(member_id: str, body: HandoverIn, ctx=Depends(org_admin_ctx)):
    """Give a person's patients to a colleague, also when that person has already left."""
    member = await _member_or_404(ctx['org'], member_id)
    return {'ok': True, **await handover.move(db, member, body.successor_id, ctx['user'], write_audit)}


@router.post('/{org_id}/members/{member_id}/make-admin')
async def org_make_admin(member_id: str, ctx=Depends(org_admin_ctx)):
    org, user = ctx['org'], ctx['user']
    member = await _member_or_404(org, member_id)
    if _account_closed(member):
        raise HTTPException(400, 'This person no longer works in the organization')
    await db.users.update_one({'id': member_id}, {'$set': {'org_admin': True}})
    await write_audit(user, 'org.member_make_admin',
                      f"Granted org-admin to {member.get('email')} in {org['name']}",
                      target_id=member_id, org_id=org['id'])
    return {'ok': True, 'id': member_id, 'admin': True}


@router.post('/{org_id}/members/{member_id}/assign-site')
async def org_assign_site(member_id: str, body: AssignSiteIn, ctx=Depends(org_admin_ctx)):
    """Cross-site staff assignment (SMO hospital networks)."""
    org, user = ctx['org'], ctx['user']
    member = await _member_or_404(org, member_id)
    workplace = await _workplace(org, body.sites, body.site)
    site_name = workplace['site']
    if not site_name:
        raise HTTPException(400, 'Choose where this person works')
    await db.users.update_one({'id': member_id}, {
        '$set': workplace, **({} if 'sites' in workplace else {'$unset': {'sites': ''}})})
    await write_audit(user, 'org.member_assign_site',
                      f"Assigned {member.get('email')} to site \"{site_name}\"",
                      target_id=member_id, org_id=org['id'])
    return {'ok': True, 'id': member_id, 'sites': [], **workplace}


# ═════════════════════════════════════════════════════════════════════════════
# OWNERSHIP TRANSFER (admin → successor, acceptance required)
# ═════════════════════════════════════════════════════════════════════════════
class OwnershipTransferIn(BaseModel):
    successor_id: str
    reason: str = Field(min_length=10)
    # What happens to the outgoing admin: the account is closed (and leaves the list), or they stay as an ordinary member.
    handover: Literal['deactivate', 'remove', 'keep'] = 'deactivate'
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
        raise HTTPException(400, 'An ownership transfer is already pending for this organization')
    outgoing_name = (outgoing or {}).get('full_name', '')
    doc = {
        'id': str(uuid.uuid4()), 'org_id': org['id'], 'org_name': org['name'],
        'from_user': (outgoing or {}).get('id'), 'from_name': outgoing_name,
        'started_by': user['id'], 'by_mtb': by_mtb,
        'to_user': successor['id'], 'to_name': successor.get('full_name', ''),
        'reason': body.reason, 'handover': body.handover,
        'status': 'pending', 'created_at': now(),
    }
    await db.ownership_transfers.insert_one(doc)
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
    words = f"{who} cancelled the request for {transfer['to_name']} to take over as the organization admin."
    await _tell_about_transfer(transfer['to_user'], transfer, 'Ownership transfer cancelled', words)
    if transfer.get('from_user') != user['id']:
        await _tell_about_transfer(transfer.get('from_user'), transfer, 'Ownership transfer cancelled', words,
                                   route='/(app)/clinical/team')
    await write_audit(user, 'org.ownership_transfer_cancel',
                      f"Cancelled the ownership transfer of {org['name']} to {transfer['to_name']}",
                      target_id=transfer_id, org_id=org['id'])
    return {'ok': True, 'id': transfer_id, 'status': 'cancelled'}


async def _end_outgoing_admin(transfer: dict, org: dict, actor: dict) -> None:
    """Only a person who still works in this organization: never an MTB admin, nor someone who moved elsewhere."""
    outgoing = await db.users.find_one({'id': transfer.get('from_user')}, USER_PROJECTION)
    if not outgoing or outgoing.get('role') == 'admin' or not _same_org(outgoing, org):
        return
    if transfer.get('handover') == 'keep':
        await db.users.update_one({'id': outgoing['id']}, {'$set': {'org_admin': False}})
        return
    # Their patients go to the new administrator when that person has the same role, else to the first colleague who has.
    # With nobody to take them the patients stay listed under the old administrator, to be moved from the Members page.
    able = [c['id'] for c in await handover.colleagues(db, outgoing)]
    if able:
        await handover.move(db, outgoing, actor['id'] if actor['id'] in able else able[0], actor, write_audit)
    # Both other choices end the old administrator's access; "remove" also takes them off the organization's list.
    await _close_membership(outgoing['id'], actor, 'Removed' if transfer.get('handover') == 'remove' else 'Deactivated')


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
    await db.users.update_one({'id': user['id']}, {'$set': {'org_admin': True}})
    handover = transfer.get('handover', 'deactivate')
    await _end_outgoing_admin(transfer, org, user)
    await _tell_transfer_answer(transfer, 'Ownership transfer accepted',
                                f"{user.get('full_name', 'The successor')} is now the organization admin.")
    await write_audit(user, 'org.ownership_transfer_accept',
                      f"Accepted ownership of {org['name']} from {transfer.get('from_name')} "
                      f"(handover: {handover})",
                      target_id=transfer_id, org_id=org['id'])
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
    name: str = Field(min_length=1)
    address: Optional[str] = ''


@router.get('/{org_id}/sites')
async def org_sites(ctx=Depends(org_admin_ctx)):
    return await db.org_sites.find({'org_id': ctx['org']['id']}, {'_id': 0}) \
        .sort('name', 1).to_list(500)


@router.post('/{org_id}/sites')
async def org_add_site(body: SiteIn, ctx=Depends(org_admin_ctx)):
    org, user = ctx['org'], ctx['user']
    name = body.name.strip()
    if await db.org_sites.find_one({'org_id': org['id'], 'name': name}):
        raise HTTPException(400, 'This site is already in the network')
    doc = {'id': str(uuid.uuid4()), 'org_id': org['id'], 'name': name,
           'address': body.address or '', 'created_at': now(), 'created_by': user['id']}
    await db.org_sites.insert_one(doc)
    await write_audit(user, 'org.site_add',
                      f"Added site \"{name}\" to {org['name']}",
                      target_id=doc['id'], org_id=org['id'])
    return serialize({**doc})


@router.delete('/{org_id}/sites/{site_id}')
async def org_remove_site(site_id: str, ctx=Depends(org_admin_ctx)):
    org, user = ctx['org'], ctx['user']
    site = await db.org_sites.find_one({'id': site_id, 'org_id': org['id']}, {'_id': 0})
    if not site:
        raise HTTPException(404, 'Site not found in this organization')
    await db.org_sites.delete_one({'id': site_id})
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
    member_rows = await db.users.find(
        {'id': {'$in': list(member_ids)}}, {'_id': 0, 'id': 1, 'site': 1, 'sites': 1}
    ).to_list(5000)
    member_sites = {row['id']: set(_workplaces(row)) for row in member_rows}

    def hospitals_of(patient: dict) -> set:
        """Where a patient is seen: the hospital the PI and the coordinator share, else both people's hospitals."""
        pi, crc = (member_sites.get(patient.get(key)) or set() for key in ('pi_id', 'crc_id'))
        return pi & crc or pi | crc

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
    extra_ids = (related_ids | granted) - {t['id'] for t in owned}
    extra = await db.trials.find({'id': {'$in': list(extra_ids)}}, {'_id': 0}).to_list(500)

    opens_own = ctx['user'].get('role') not in ('sponsor', 'cro')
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
        creator = await db.users.find_one(
            {'id': t.get('created_by')},
            {'_id': 0, 'id': 1, 'full_name': 1, 'role': 1, 'organization': 1})
        creator_role = (creator or {}).get('role', '')
        creator_org = (creator or {}).get('organization', '')
        row = {
            'id': t['id'], 'title': t.get('title'), 'protocol_id': t.get('protocol_id'),
            'phase': t.get('phase'), 'condition': t.get('condition'),
            'status': t.get('status', 'active'),
            'archived': bool(t.get('archived')),
            'duration': t.get('duration'),
            'drug': t.get('drug'),
            'recruitment_status': t.get('recruitment_status'),
            'accessLevel': 'full' if full else 'restricted',
            'accessStatus': 'full' if full else 'restricted',
            'ownPatientsOnly': own_only,
            'createdBy': t.get('created_by'),
            'enrolled': await db.patients.count_documents({'trial_id': t['id'], **own}),
            'target': t.get('target_enrollment'),
            'target_enrollment': t.get('target_enrollment'),
            'sponsor': (
                t.get('sponsor_name')
                or (creator_org if creator_role == 'sponsor' else '')
            ),
            'cro': (
                t.get('cro_name')
                or (creator_org if creator_role == 'cro' else '')
            ),
            'documentCount': await db.files.count_documents({
                'scope_type': 'trial', 'scope_id': t['id']}),
            'updatedAt': iso(t.get('updated_at') or t.get('created_at')),
            'updatedBy': {
                'id': t.get('updated_by') or t.get('created_by'),
                'name': t.get('updated_by_name') or (creator or {}).get('full_name', ''),
            },
            'permissions': {
                'canViewDetails': full,
                'canEdit': bool(owner and full),
                'canArchive': bool(owner and full),
                'canManageDocuments': bool(owner and full),
                'canRequestAccess': not full,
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
    condition: Optional[str] = Field(None, max_length=300)
    drug: Optional[str] = Field(None, max_length=300)
    duration: Optional[str] = Field(None, max_length=120)
    target_enrollment: Optional[int] = Field(None, ge=0, le=1000000)
    recruitment_status: Optional[str] = Field(None, max_length=60)
    status: Optional[Literal['active', 'completed', 'terminated']] = None


class OrgTrialArchiveIn(BaseModel):
    archived: bool = True


async def _org_owned_full_trial(org: dict, trial_id: str) -> dict:
    """Return the trial only when the org OWNS it with FULL access — the same
    rule that computes canEdit/canArchive/canManageDocuments in org_trials."""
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
    upd = {k: v for k, v in body.model_dump(exclude_unset=True).items() if v is not None}
    if not upd:
        raise HTTPException(400, 'No changes were provided')
    if trial.get('archived'):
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
    return serialize(fresh)


@router.post('/{org_id}/trials/{trial_id}/archive')
async def org_archive_trial(trial_id: str, body: OrgTrialArchiveIn,
                            ctx=Depends(org_admin_ctx)):
    org, user = ctx['org'], ctx['user']
    trial = await _org_owned_full_trial(org, trial_id)
    if bool(trial.get('archived')) == body.archived:
        raise HTTPException(409, 'This trial is already in that archive state')
    n = now()
    if body.archived:
        sets = {'archived': True, 'archived_at': n, 'archived_by': user['id'],
                'updated_by': user['id'], 'updated_by_name': user.get('full_name', ''),
                'updated_at': n}
        await db.trials.update_one({'id': trial_id}, {'$set': sets})
    else:
        await db.trials.update_one(
            {'id': trial_id},
            {'$set': {'archived': False, 'updated_by': user['id'],
                      'updated_by_name': user.get('full_name', ''), 'updated_at': n},
             '$unset': {'archived_at': '', 'archived_by': ''}})
    verb = 'archive' if body.archived else 'unarchive'
    await write_audit(user, f'org.trial_{verb}',
                      f"{verb.capitalize()}d trial {trial.get('protocol_id') or trial_id}",
                      target_id=trial_id, org_id=org['id'], trial_id=trial_id)
    return {'ok': True, 'id': trial_id, 'archived': body.archived}


# ═════════════════════════════════════════════════════════════════════════════
# TRIAL ACCESS REQUESTS — /api/trials/{id}/access-requests (+grant)
# ═════════════════════════════════════════════════════════════════════════════
class AccessRequestIn(BaseModel):
    org_id: str
    reason: Optional[str] = Field('', max_length=1000)


class AskForTrialIn(BaseModel):
    organization_id: str
    protocol_id: str = Field(min_length=1, max_length=120)
    reason: str = Field(min_length=5, max_length=1000)


class ShareWithOrgIn(BaseModel):
    org_id: str


class AccessRequestDecisionIn(BaseModel):
    reason: Optional[str] = Field('', max_length=1000)


async def _can_decide_trial_access(user: dict, trial: dict) -> bool:
    if user.get('role') == 'admin':
        return True
    if not user.get('org_admin'):
        return False
    owner_org = (await trial_access.owner_orgs(db, [trial]))[trial['id']]
    return bool(owner_org and _same_org(user, owner_org))


async def _trial_or_404(trial_id: str) -> dict:
    trial = await db.trials.find_one({'id': trial_id}, {'_id': 0})
    if not trial:
        raise HTTPException(404, 'Trial not found')
    return trial


async def _admin_ids(name: str) -> List[str]:
    return [row['id'] for row in await trial_access.org_admins(db, name)]


async def _allow(trial: dict, org_id: str, user: dict, at) -> None:
    owner = (await trial_access.owner_orgs(db, [trial]))[trial['id']] or {}
    await db.org_trial_access.update_one(
        {'org_id': org_id, 'trial_id': trial['id']},
        {'$set': {'granted': True, 'granted_by': user['id'], 'granted_at': at,
                  'owner_org_name': owner.get('name') or user.get('organization') or ''},
         '$setOnInsert': {'id': str(uuid.uuid4())}},
        upsert=True)


@router.get('/{org_id}/trial-access-requests')
async def org_trial_access_requests(
        status: Optional[str] = None, ctx=Depends(org_admin_ctx)):
    """Requests this organization decides, and the trials it shared itself."""
    if status and status not in ('pending', 'granted', 'rejected', 'revoked'):
        raise HTTPException(400, 'Invalid access-request status')
    trial_map = {trial['id']: trial for trial in await trial_access.owned_trials(db, ctx['org'])}
    q: Dict = {'trial_id': {'$in': list(trial_map)}}
    if status:
        q['status'] = status
    rows = await db.trial_access_requests.find(
        q, {'_id': 0}).sort('created_at', -1).to_list(1000)
    return [serialize({
        **row,
        'trial_title': trial_map[row['trial_id']].get('title', ''),
        'protocol_id': trial_map[row['trial_id']].get('protocol_id', ''),
    }) for row in rows]


@router.get('/{org_id}/trial-access-requests/sent')
async def org_sent_access_requests(ctx=Depends(org_admin_ctx)):
    """What this organization asked for (or was given), newest first, one row per trial."""
    rows = await db.trial_access_requests.find(
        {'org_id': ctx['org']['id']}, {'_id': 0}).sort('created_at', -1).to_list(1000)
    trials = {trial['id']: trial for trial in await db.trials.find(
        {'id': {'$in': [row['trial_id'] for row in rows]}}, {'_id': 0}).to_list(1000)}
    owners = await trial_access.owner_orgs(db, list(trials.values()))
    out, seen = [], set()
    for row in rows:
        trial = trials.get(row['trial_id'])
        if not trial or trial['id'] in seen:
            continue
        seen.add(trial['id'])
        out.append(serialize({**row, 'protocol_id': trial.get('protocol_id', ''),
                              # the title only once they may open the trial
                              'trial_title': trial.get('title', '') if row.get('status') == 'granted' else '',
                              'owner_org_name': (owners[trial['id']] or {}).get('name', '')}))
    return out


async def _request_access(trial: dict, org: dict, user: dict, reason: str) -> dict:
    trial_id = trial['id']
    if await db.trial_access_requests.find_one(
            {'trial_id': trial_id, 'org_id': org['id'], 'status': 'pending'}):
        raise HTTPException(400, 'An access request is already pending')
    if await db.org_trial_access.find_one({'trial_id': trial_id, 'org_id': org['id'], 'granted': True}):
        raise HTTPException(409, 'Your organization can already open this trial')
    doc = {
        'id': str(uuid.uuid4()), 'trial_id': trial_id, 'org_id': org['id'],
        'org_name': org['name'], 'requested_by': user['id'],
        'requester_name': user.get('full_name', ''), 'reason': (reason or '').strip(),
        'status': 'pending', 'created_at': now(),
    }
    await db.trial_access_requests.insert_one(dict(doc))
    owner_org = (await trial_access.owner_orgs(db, [trial]))[trial_id]
    if owner_org:
        await trial_access.tell_request(db, trial, doc, await _admin_ids(owner_org['name']))
    await write_audit(user, 'org.trial_access_request',
                      f"Requested access to trial {trial.get('protocol_id', trial_id)} "
                      f"for {org['name']}", target_id=doc['id'],
                      trial_id=trial_id, org_id=org['id'])
    return serialize(doc)


@router.post('/{org_id}/trial-access-requests')
async def org_ask_for_trial(body: AskForTrialIn, ctx=Depends(org_admin_ctx)):
    """Ask another organization for one trial by its protocol number: its trials are never listed."""
    org, user = ctx['org'], ctx['user']
    owner = await _get_org_or_404(body.organization_id)
    if owner['id'] == org['id']:
        raise HTTPException(400, 'This is your own organization')
    wanted = body.protocol_id.strip().casefold()
    trial = next((t for t in await trial_access.owned_trials(db, owner)
                  if (t.get('protocol_id') or '').strip().casefold() == wanted and not t.get('archived')), None)
    if not wanted or not trial:
        raise HTTPException(404, f"{owner['name']} has no trial with this protocol number. Check the number.")
    return await _request_access(trial, org, user, body.reason)


@router.get('/{org_id}/share-options')
async def org_share_options(ctx=Depends(org_admin_ctx)):
    """The trials this organization may share, and the organizations it may share them with."""
    trials = await trial_access.owned_trials(db, ctx['org'])
    organizations = await db.organizations.find(
        {'id': {'$ne': ctx['org']['id']}, 'status': {'$nin': ['merged', 'inactive', 'Inactive', 'suspended', 'Suspended']}},
        {'_id': 0, 'id': 1, 'name': 1, 'type': 1, 'city': 1}).sort('name', 1).to_list(2000)
    return {'trials': [{key: trial.get(key) for key in ('id', 'protocol_id', 'title')}
                       for trial in trials if not trial.get('archived')],
            'organizations': organizations}


@router.post('/{org_id}/trials/{trial_id}/organizations')
async def org_share_trial(trial_id: str, body: ShareWithOrgIn, ctx=Depends(org_admin_ctx)):
    """Let another organization open a trial without waiting for it to ask."""
    org, user = ctx['org'], ctx['user']
    trial = await _trial_or_404(trial_id)
    if not await _can_decide_trial_access(user, trial):
        raise HTTPException(403, 'Only the organization that owns this trial can share it')
    target = await _get_org_or_404(body.org_id)
    if target['id'] == org['id']:
        raise HTTPException(400, 'This is your own organization')
    if await db.org_trial_access.find_one({'trial_id': trial_id, 'org_id': target['id'], 'granted': True}):
        raise HTTPException(409, f"{target['name']} can already open this trial")
    n = now()
    granted = {'status': 'granted', 'granted_by': user['id'],
               'granted_by_name': user.get('full_name', ''), 'granted_at': n}
    # They may already have asked: sharing answers that request.
    asked = await db.trial_access_requests.find_one_and_update(
        {'trial_id': trial_id, 'org_id': target['id'], 'status': 'pending'}, {'$set': granted})
    request_id = asked['id'] if asked else str(uuid.uuid4())
    if not asked:
        await db.trial_access_requests.insert_one({
            'id': request_id, 'trial_id': trial_id, 'org_id': target['id'], 'org_name': target['name'],
            'reason': '', 'shared_directly': True, 'created_at': n, **granted})
    await _allow(trial, target['id'], user, n)
    await trial_access.tell_shared(db, trial, org['name'], await _admin_ids(target['name']), request_id)
    await write_audit(user, 'org.trial_access_share',
                      f"Shared trial {trial_access.label(trial)} with {target['name']}",
                      target_id=request_id, trial_id=trial_id, org_id=target['id'])
    return {'ok': True, 'id': request_id, 'status': 'granted'}


@trial_access_router.post('/{trial_id}/access-requests')
async def trial_request_access(trial_id: str, body: AccessRequestIn,
                               user=Depends(current_user)):
    """An org admin asks to open a trial their staff only has
    restricted (schedule-only) visibility of."""
    org = await _get_org_or_404(body.org_id)
    if user['role'] != 'admin':
        if not user.get('org_admin'):
            raise HTTPException(403, 'Org-admin access required')
        if not _same_org(user, org):
            raise HTTPException(403, 'You may only request access for your own organization')
    return await _request_access(await _trial_or_404(trial_id), org, user, body.reason or '')


async def _decidable(trial_id: str, request_id: str, user: dict, status: str) -> tuple:
    """The request and its trial, once the caller may decide it and it is still in ``status``."""
    req = await db.trial_access_requests.find_one({'id': request_id}, {'_id': 0})
    if not req or req.get('trial_id') != trial_id:
        raise HTTPException(404, 'Access request not found')
    if req.get('status') != status:
        raise HTTPException(400, f"This request is already {req.get('status')}")
    trial = await _trial_or_404(trial_id)
    if not await _can_decide_trial_access(user, trial):
        raise HTTPException(403, 'Only the trial-owning organization admin '
                                 'or a platform admin can decide access')
    return req, trial


async def _decide(req: dict, was: str, values: dict) -> None:
    changed = await db.trial_access_requests.update_one(
        {'id': req['id'], 'status': was}, {'$set': values})
    if not changed.modified_count:
        raise HTTPException(409, 'This request was already actioned')


async def _to_tell(req: dict) -> List[str]:
    """The person who asked and the asking organization's administrators."""
    ids = await _admin_ids(req.get('org_name') or '')
    return list(dict.fromkeys([req['requested_by'], *ids] if req.get('requested_by') else ids))


@trial_access_router.post('/{trial_id}/access-requests/{request_id}/grant')
async def trial_grant_access(trial_id: str, request_id: str, user=Depends(current_user)):
    """Granted by a platform admin OR an org-admin of the trial-owning org."""
    req, trial = await _decidable(trial_id, request_id, user, 'pending')
    n = now()
    await _decide(req, 'pending', {'status': 'granted', 'granted_by': user['id'],
                                   'granted_by_name': user.get('full_name', ''), 'granted_at': n})
    await _allow(trial, req['org_id'], user, n)
    owner = (await trial_access.owner_orgs(db, [trial]))[trial_id] or {}
    await trial_access.tell_shared(db, trial, owner.get('name') or user.get('organization') or 'The trial owner',
                                   await _to_tell(req), request_id)
    await write_audit(user, 'org.trial_access_grant',
                      f"Allowed {req.get('org_name')} to open trial "
                      f"{trial.get('protocol_id', trial_id)}",
                      target_id=request_id, trial_id=trial_id, org_id=req['org_id'])
    return {'ok': True, 'id': request_id, 'status': 'granted'}


@trial_access_router.post('/{trial_id}/access-requests/{request_id}/reject')
async def trial_reject_access(
        trial_id: str, request_id: str, body: AccessRequestDecisionIn,
        user=Depends(current_user)):
    req, trial = await _decidable(trial_id, request_id, user, 'pending')
    reason = (body.reason or '').strip()
    await _decide(req, 'pending', {
        'status': 'rejected', 'rejected_by': user['id'], 'rejected_by_name': user.get('full_name', ''),
        'rejected_at': now(), 'decision_reason': reason})
    await trial_access.tell_ended(
        db, trial, 'Trial access declined',
        f"Your request to open {trial_access.label(trial)} was declined." + (f' {reason}' if reason else ''),
        await _to_tell(req), request_id)
    await write_audit(
        user, 'org.trial_access_reject',
        f"Declined {req.get('org_name')} access to trial "
        f"{trial.get('protocol_id', trial_id)}" + (f' — {reason}' if reason else ''),
        target_id=request_id, trial_id=trial_id, org_id=req['org_id'])
    return {'ok': True, 'id': request_id, 'status': 'rejected'}


@trial_access_router.post('/{trial_id}/access-requests/{request_id}/revoke')
async def trial_revoke_access(trial_id: str, request_id: str, user=Depends(current_user)):
    """Take back access that was allowed or shared."""
    req, trial = await _decidable(trial_id, request_id, user, 'granted')
    values = {'status': 'revoked', 'revoked_by': user['id'],
              'revoked_by_name': user.get('full_name', ''), 'revoked_at': now()}
    # Access first: a failure after this line must never leave the trial open.
    await db.org_trial_access.update_one(
        {'org_id': req['org_id'], 'trial_id': trial_id}, {'$set': {'granted': False, 'revoked_at': values['revoked_at']}})
    picked = await _end_picked_people(trial_id, req['org_id'])
    await _decide(req, 'granted', values)
    await db.trial_access_requests.update_many(
        {'org_id': req['org_id'], 'trial_id': trial_id, 'status': 'granted'}, {'$set': values})
    await trial_access.tell_ended(db, trial, 'Trial access removed',
                                  f'{trial_access.label(trial)} is no longer shared with your organization.',
                                  await _to_tell(req), request_id)
    await trial_access.tell_ended(db, trial, 'Trial access removed',
                                  f'{trial_access.label(trial)} is no longer shared with you.', picked, personal=True)
    await write_audit(user, 'org.trial_access_revoke',
                      f"Removed {req.get('org_name')} access to trial {trial.get('protocol_id', trial_id)}",
                      target_id=request_id, trial_id=trial_id, org_id=req['org_id'])
    return {'ok': True, 'id': request_id, 'status': 'revoked'}


# ═════════════════════════════════════════════════════════════════════════════
# SHARING INSIDE THE ORGANIZATION — picked PIs and CRCs, view only
# ═════════════════════════════════════════════════════════════════════════════
class ShareTrialIn(BaseModel):
    user_ids: List[str] = Field(min_length=1, max_length=200)


def _person(row: dict) -> dict:
    return {'id': row['id'], 'full_name': row.get('full_name', ''), 'role': row.get('role', ''),
            'designation': row.get('designation') or (row.get('profile') or {}).get('designation') or ''}


async def _colleagues(user: dict) -> List[dict]:
    org = trial_access.org_name(user)
    return await db.users.find(
        {'organization': org, 'role': {'$in': ['pi', 'crc']}, 'id': {'$ne': user['id']},
         'status': {'$nin': list(trial_access.INACTIVE)}}, {'_id': 0}).sort('full_name', 1).to_list(2000) if org else []


async def _end_picked_people(trial_id: str, org_id: str) -> List[str]:
    """The trial another organization gave is taken back: the PIs and CRCs its administrator had picked lose it too.
    Returns who they were."""
    org = await db.organizations.find_one({'id': org_id}, {'_id': 0, 'name': 1})
    if not org:
        return []
    query = {'trial_id': trial_id, 'organization': org['name']}
    people = await db.trial_shares.distinct('user_id', query)
    await db.trial_shares.delete_many(query)
    return people


async def _given_trials(user: dict) -> Dict[str, str]:
    """{trial id: the organization that shared it}: trials other organizations opened for this administrator's
    organization. The administrator picks which of its PIs and CRCs may see them (owner, 2026-12-25)."""
    org = await db.organizations.find_one({'name': trial_access.org_name(user)}, {'_id': 0, 'id': 1}) \
        if user.get('org_admin') and trial_access.org_name(user) else None
    rows = await db.org_trial_access.find({'org_id': org['id'], 'granted': True}, {'_id': 0}).to_list(2000) if org else []
    return {r['trial_id']: r.get('owner_org_name') or 'Another organization' for r in rows}


async def _shareable_trials(user: dict, trial_id: Optional[str] = None) -> List[dict]:
    """Trials this person may share inside their organization: the ones they added; an administrator, all of its and
    those another organization shared with it."""
    org = trial_access.org_name(user)
    if not org or user['role'] in ('patient', 'admin'):
        return []
    ties: List[dict] = [{'created_by': user['id']}]
    if user.get('org_admin'):
        ties += [trial_access.sponsored_by(org), {'created_by': {'$in': await db.users.distinct('id', {'organization': org})}},
                 {'id': {'$in': list(await _given_trials(user))}}]
    return await db.trials.find({'$or': ties, 'archived': {'$ne': True}, **({'id': trial_id} if trial_id else {})},
                                {'_id': 0}).sort('created_at', -1).to_list(1000)


async def _shareable_or_403(user: dict, trial_id: str) -> dict:
    found = await _shareable_trials(user, trial_id)
    if not found:
        raise HTTPException(403, 'Only the person who added this trial or an organization admin can share it')
    return found[0]


@trial_share_router.get('/trial-shares')
async def list_trial_shares(user=Depends(current_user)):
    """The caller's shareable trials, who each is shared with, and who could still be added."""
    if user['role'] == 'patient':
        return {'people': [], 'trials': []}
    trials, people, given = await _shareable_trials(user), await _colleagues(user), await _given_trials(user)
    ids = [trial['id'] for trial in trials]
    by_id = {row['id']: row for row in people}
    shared: Dict[str, List[str]] = {}
    for row in await db.trial_shares.find(
            {'trial_id': {'$in': ids}, 'user_id': {'$in': list(by_id)}}, {'_id': 0}).sort('created_at', 1).to_list(10000):
        shared.setdefault(row['trial_id'], []).append(row['user_id'])
    # People who work on the trial already have it, so they are not offered.
    works: Dict[str, set] = {trial['id']: {trial.get('created_by')} for trial in trials}
    for row in await db.patients.find({'trial_id': {'$in': ids}}, {'_id': 0, 'trial_id': 1, 'pi_id': 1, 'crc_id': 1}).to_list(50000):
        works[row['trial_id']] |= {row.get('pi_id'), row.get('crc_id')}
    for row in await db.invitations.find({'trial_id': {'$in': ids}, 'status': 'accepted'},
                                         {'_id': 0, 'trial_id': 1, 'email': 1, 'phone': 1}).to_list(10000):
        works[row['trial_id']] |= {p['id'] for p in people if (row.get('email') and row['email'] == (p.get('email') or '').lower())
                                   or (row.get('phone') and row['phone'] == p.get('phone'))}
    return serialize({
        'people': [_person(row) for row in people],
        'trials': [{'id': trial['id'], 'protocol_id': trial.get('protocol_id', ''), 'title': trial.get('title', ''),
                    'shared_by': given.get(trial['id'], ''),
                    'shared': [_person(by_id[uid]) for uid in shared.get(trial['id'], [])],
                    'people_ids': [row['id'] for row in people if row['id'] not in shared.get(trial['id'], [])
                                   and row['id'] not in works[trial['id']] and not row.get('org_admin')]}
                   for trial in trials]})


@trial_access_router.post('/{trial_id}/shares')
async def share_trial(trial_id: str, body: ShareTrialIn, user=Depends(current_user)):
    trial = await _shareable_or_403(user, trial_id)
    colleagues = {row['id']: row for row in await _colleagues(user)}
    wanted = list(dict.fromkeys(body.user_ids))
    if any(uid not in colleagues for uid in wanted):
        raise HTTPException(400, 'You can only share with active PIs and CRCs of your organization')
    added = []
    for uid in wanted:
        if await _can_work_on_trial(colleagues[uid], trial):
            continue
        # The key names the organization too: a share left from an earlier organization must not hide this one.
        result = await db.trial_shares.update_one(
            {'trial_id': trial_id, 'user_id': uid, 'organization': trial_access.org_name(user)},
            {'$setOnInsert': {'id': str(uuid.uuid4()), 'shared_by': user['id'],
                              'shared_by_name': user.get('full_name', ''), 'created_at': now()}}, upsert=True)
        if result.upserted_id is not None:
            added.append(uid)
    await trial_access.tell_shared(db, trial, user.get('full_name') or 'A colleague', added)
    if added:
        await write_audit(user, 'trial.share',
                          f"Shared trial {trial_access.label(trial)} with "
                          + ', '.join(colleagues[uid].get('full_name') or uid for uid in added),
                          target_id=trial_id, trial_id=trial_id, shared_with=added,
                          title='Trial shared with ' + (colleagues[added[0]].get('full_name') or 'a colleague'
                                                        if len(added) == 1 else f'{len(added)} people'))
    return {'ok': True, 'added': added}


@trial_access_router.delete('/{trial_id}/shares/{user_id}')
async def stop_sharing_trial(trial_id: str, user_id: str, user=Depends(current_user)):
    trial = await _shareable_or_403(user, trial_id)
    removed = await db.trial_shares.delete_many(
        {'trial_id': trial_id, 'user_id': user_id, 'organization': trial_access.org_name(user)})
    if not removed.deleted_count:
        raise HTTPException(404, 'This trial is not shared with this person')
    person = await db.users.find_one({'id': user_id}, {'_id': 0, 'full_name': 1}) or {}
    await trial_access.tell_ended(db, trial, 'Trial access removed',
                                  f'{trial_access.label(trial)} is no longer shared with you.', [user_id], personal=True)
    await write_audit(user, 'trial.unshare',
                      f"Stopped sharing trial {trial_access.label(trial)} with {person.get('full_name') or user_id}",
                      target_id=trial_id, trial_id=trial_id)
    return {'ok': True}


@trial_share_router.get('/trial-access/attention')
async def trial_access_attention(user=Depends(current_user)):
    return await trial_access.attention(db, user)


# ═════════════════════════════════════════════════════════════════════════════
# TRIAL-CREATION DELEGATION (gate for new/edit/delete trial in org consoles)
# ═════════════════════════════════════════════════════════════════════════════
class OrgDelegationRequestIn(BaseModel):
    reason: str = Field(min_length=10)


@router.get('/{org_id}/delegation-status')
async def org_delegation_status(ctx=Depends(org_admin_ctx)):
    org = ctx['org']
    latest = await db.org_delegation_requests.find_one(
        {'org_id': org['id']}, {'_id': 0}, sort=[('created_at', -1)])
    return {'delegated': bool(org.get('trial_creation_delegated')),
            'request': latest}


@router.post('/{org_id}/delegation-requests')
async def org_request_delegation(body: OrgDelegationRequestIn, ctx=Depends(org_admin_ctx)):
    org, user = ctx['org'], ctx['user']
    if org.get('trial_creation_delegated'):
        raise HTTPException(400, 'Trial creation is already delegated to this organization')
    pending = await db.org_delegation_requests.find_one(
        {'org_id': org['id'], 'status': 'pending'})
    if pending:
        raise HTTPException(400, 'A delegation request is already pending')
    doc = {
        'id': str(uuid.uuid4()), 'org_id': org['id'], 'org_name': org['name'],
        'requested_by': user['id'], 'requester_name': user.get('full_name', ''),
        'reason': body.reason, 'status': 'pending', 'created_at': now(),
    }
    await db.org_delegation_requests.insert_one(doc)
    await write_audit(user, 'org.delegation_request',
                      f"Requested trial-creation delegation for {org['name']} — {body.reason}",
                      target_id=doc['id'], org_id=org['id'])
    return serialize({**doc})
