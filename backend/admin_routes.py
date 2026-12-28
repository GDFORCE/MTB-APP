"""Platform-admin API — Task 6.1.

Every route on this router is admin-only: the router carries a router-level
dependency that 403s any caller whose role is not ``admin`` (fail-closed —
adding a route here can never accidentally ship unguarded). Every mutation
writes an audit row via ``server.write_audit``.

Groups (see docs/superpowers/audits/2026-07-07-admin-api-audit.md §CONSOLIDATED):
users, organizations, master-data, terms, tickets, audit, alerts,
notification-monitoring, reports, delegations, emergency (break-the-glass),
invitations, messages (broadcasts), admin trials.

Patient PII rules:
- user lists / exports pseudonymize patient names + contact details
- trial reads return AGGREGATES + masked subjects (SUBJ-xxx + initials) unless
  the caller holds an ACTIVE break-the-glass session — and every unmasked read
  during a session is itself audited with the session id.
"""
from __future__ import annotations

import asyncio
import csv
import hashlib
import io
import logging
import os
import secrets
import re
import uuid
from datetime import datetime, timedelta, timezone
from typing import Dict, List, Literal, Optional
from xml.sax.saxutils import escape

from fastapi import APIRouter, Depends, HTTPException, Query, Request
from fastapi.responses import Response
from pydantic import BaseModel, EmailStr, Field
from pymongo import ReturnDocument
from starlette.concurrency import run_in_threadpool

import audit_trail
import brief_routes
import downloads
import handover
import hospital_names
import local_day
import master_data
import notify_service
import otp_service
import pdf_pages
import push_service
import storage as file_storage
import suspended_orgs
import system_alerts
import new_terms
import trial_access
from server import (
    _set_study_status,
    LOGIN_TRIES,
    LOGIN_TRIES_EVERYWHERE,
    NOT_WORKING,
    PUBLIC_USER,
    PasswordText,
    INVITE_TTL_DAYS,
    ORG_TEAM_ROLES,
    ORG_TYPES,
    Role,
    _clear_login_tries,
    _contact_can_be_invited,
    _end_sessions,
    _invitation_status,
    _invite_link,
    _login_key,
    carry_organization_name,
    find_organization_by_name,
    normalize_phone,
    organization_for_admin,
    remove_new_organization,
    organization_name_key,
    new_invite_code,
    _parse_ymd,
    _take_login_try,
    _real_email,
    current_user,
    db,
    iso,
    now,
    pwd_ctx,
    require_roles,
    serialize,
    write_audit,
)

# Router-level guard: EVERY admin route 403s non-admin callers.
router = APIRouter(prefix='/api/admin', dependencies=[Depends(require_roles('admin'))])

USER_PROJECTION = PUBLIC_USER
PASSWORD_RESET_TTL_MIN = 30
ACCOUNT_SETUP_TTL_MIN = INVITE_TTL_DAYS * 24 * 60   # a new person may read the email days later, like an invitation


def _password_link(token: str) -> str:
    """The address in the password email. Mail apps such as Gmail do not open ``mytrialboard://`` addresses, so on the
    web the email points to a small page of this server (``/api/open/password``) whose button opens the app. The token
    comes after ``#``: a browser never sends that part, so no server log can hold it."""
    own = os.environ.get('PASSWORD_RESET_URL', '').strip()
    if own:
        return f"{own}{'&' if '?' in own else '?'}token={token}"
    server_url = os.environ.get('RENDER_EXTERNAL_URL', '').strip().rstrip('/')    # set by Render itself
    if server_url.startswith('https://'):
        return f'{server_url}/api/open/password#token={token}'
    return f'mytrialboard://reset-password?token={token}'


# ── PII masking helpers ──────────────────────────────────────────────────────
def _mask_name(name: str) -> str:
    parts = [p for p in (name or '').split() if p]
    return ' '.join(f'{p[0].upper()}***' for p in parts) or 'U***'


def _mask_email(email: str) -> str:
    email = email or ''
    if '@' not in email:
        return '***' if email else ''
    local, dom = email.split('@', 1)
    return f'{local[:1]}***@{dom}'


def _mask_phone(phone: str) -> str:
    p = (phone or '').strip()
    if not p:
        return ''
    if len(p) < 6:
        return '***'
    return p[:3] + '*' * (len(p) - 5) + p[-2:]


def _pseudonymize_patient(u: dict) -> dict:
    """Patients are pseudonymized in admin lists/exports (regulated app)."""
    if u.get('role') == 'patient':
        u = dict(u)
        u['full_name'] = _mask_name(u.get('full_name', ''))
        u['email'] = _mask_email(u.get('email', ''))
        u['phone'] = _mask_phone(u.get('phone', ''))
        u['pseudonymized'] = True
        u.pop('profile', None)          # date of birth, gender, address
        u.pop('dob', None)
    return u


def _masked_subject(p: dict) -> dict:
    """Trial subject rows carry NO PII: stable pseudo-label + initials only."""
    return {
        'subject': audit_trail.patient_number(p),
        'initials': p.get('avatar_initials', ''),
        'status': p.get('status', ''),
        'enrolled_date': p.get('enrolled_date', ''),
    }


async def _locked_accounts() -> Dict[str, dict]:
    """``{user id: lock details}`` of everyone who must wait after too many wrong passwords (``server._take_login_try``).
    The tries are counted under a hash of the email or phone typed, so the accounts are matched to it here."""
    tries, until = {}, {}
    async for row in db.otp_throttle.find({'_id': {'$regex': '^login:'}, 'expires_at': {'$gt': now()}}):
        key = ':'.join(row['_id'].split(':')[:2])
        everywhere = row['_id'] == key
        if everywhere:
            tries[key] = row.get('count', 0)
        if row.get('count', 0) >= (LOGIN_TRIES_EVERYWHERE if everywhere else LOGIN_TRIES):
            until[key] = max(row['expires_at'], until.get(key, row['expires_at']))
    out: Dict[str, dict] = {}
    if not until:
        return out
    async for u in db.users.find({'status': {'$nin': NOT_WORKING}}, {'_id': 0, 'id': 1, 'email': 1, 'phone': 1, 'role': 1}):
        keys = [k for k in (_login_key(x) for x in (u.get('email'), u.get('phone')) if x) if k in until]
        if not keys:
            continue
        lock = out[u['id']] = {'locked_until': iso(max(until[k] for k in keys)),
                               'failed_attempts': sum(tries.get(k, LOGIN_TRIES) for k in keys)}
        if u.get('role') != 'patient':
            last = await db.audit_logs.find_one({'user_id': u['id'], 'action': 'auth.login_failed'},
                                                {'_id': 0, 'ip': 1, 'device': 1}, sort=[('created_at', -1)]) or {}
            lock.update(last_ip=last.get('ip', ''), device=last.get('device', ''))
    return out


ORG_WORD = {'site': 'Hospital', 'sponsor': 'Sponsor', 'cro': 'CRO', 'smo': 'SMO'}


async def _standing() -> Dict[str, dict]:
    """What the status words need beside the person: who is locked, and the kinds of the suspended organizations."""
    kinds = {o['name']: o.get('type') async for o in db.organizations.find({'status': 'suspended'}, {'_id': 0, 'name': 1, 'type': 1})}
    return {'locked': await _locked_accounts(), 'kinds': kinds}


def _organization_suspended(u: dict, standing: Dict[str, dict]) -> str:
    """"Hospital suspended": the person's own status is not changed (owner, 2026-12-28, no. 194); '' when it does not count."""
    if not u.get('org_suspended') or (u.get('status') or 'Active') in NOT_WORKING:
        return ''
    return f"{ORG_WORD.get(standing['kinds'].get(u.get('organization')), 'Organization')} suspended"


def _with_status(u: dict, standing: Dict[str, dict]) -> dict:
    """The one status word of every list, number, export and report. A suspended or not yet verified account keeps its own:
    unlocking would not let the person in. ``own_status`` is what "Suspend" and "Activate" change."""
    locked = standing['locked']
    u['own_status'] = u['status'] = u.get('status') or 'Active'
    u.pop('lock_info', None)
    if u['id'] in locked and u['status'].lower() in ('active', 'locked'):
        u.update(status='Locked', lock_info=locked[u['id']])
    u['status'] = _organization_suspended(u, standing) or u['status']
    u['link_lives'] = _link_lives(u)
    return u


def _never_signed_in(u: dict) -> bool:
    """A new account whose person has not chosen a password yet."""
    return u.get('status') == 'Pending Verification'


def _link_lives(u: dict) -> str:
    """How long a password link sent to this person now would work, for the question before it is sent."""
    return f'{INVITE_TTL_DAYS} days' if _never_signed_in(u) else f'{PASSWORD_RESET_TTL_MIN} minutes'


async def _find_or_404(coll, doc_id: str, what: str) -> dict:
    doc = await coll.find_one({'id': doc_id}, {'_id': 0})
    if not doc:
        raise HTTPException(404, f'{what} not found')
    return doc


async def _deliver_password_reset_link(user: dict, admin: dict, purpose: str) -> dict:
    """Create and email an expiring single-use token. The raw token is never
    stored, logged, audited, or returned to the platform-admin client."""
    token = secrets.token_urlsafe(32)
    token_hash = hashlib.sha256(token.encode('utf-8')).hexdigest()
    issued_at = now()
    new_account = purpose == 'account_setup'
    ttl = ACCOUNT_SETUP_TTL_MIN if new_account else PASSWORD_RESET_TTL_MIN
    expires_at = issued_at + timedelta(minutes=ttl)
    doc = {
        'id': str(uuid.uuid4()),
        'token_hash': token_hash,
        'user_id': user['id'],
        'email': user.get('email', ''),
        'purpose': purpose,
        'requested_by': admin['id'],
        'created_at': issued_at,
        'expires_at': expires_at,
        'used_at': None,
        'revoked_at': None,
    }
    await db.password_reset_tokens.update_many(
        {'user_id': user['id'], 'used_at': None, 'revoked_at': None},
        {'$set': {'revoked_at': issued_at}})
    await db.password_reset_tokens.insert_one(doc)
    try:
        await system_alerts.sending(
            db, 'password', user, otp_service.send_password_reset_email,
            user['email'],
            _password_link(token),
            ttl,
            new_account_name=user.get('full_name') or 'there' if new_account else '',
        )
    except otp_service.OTPConfigError:
        await db.password_reset_tokens.delete_one({'id': doc['id']})
        raise HTTPException(503, 'Password-reset email delivery is not configured.')
    except otp_service.OTPDeliveryError:
        await db.password_reset_tokens.delete_one({'id': doc['id']})
        raise HTTPException(502, 'The password-reset email could not be delivered.')
    return {
        'reset_sent': True,
        'delivery_channel': 'email',
        'email': _mask_email(user.get('email', '')),
        'expires_at': iso(expires_at),
    }


# ═════════════════════════════════════════════════════════════════════════════
# USERS
# ═════════════════════════════════════════════════════════════════════════════
class AdminUserCreate(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=1)
    role: Role
    phone: Optional[str] = ''
    organization: Optional[str] = ''


class NewAdminIn(BaseModel):
    email: EmailStr
    full_name: str = Field(min_length=2, max_length=120)
    phone: Optional[str] = ''
    current_password: PasswordText


class UserStatusIn(BaseModel):
    status: Literal['Active', 'Suspended']
    reason: Optional[str] = ''


class UnlockIn(BaseModel):
    identity_checks: List[str] = Field(min_length=2)
    reason: str = Field(min_length=10)
    force_password_reset: bool = False


@router.get('/users')
async def admin_list_users(search: Optional[str] = None, role: Optional[str] = None,
                           status: Optional[str] = None, limit: Optional[int] = Query(None, ge=1)):
    """Everyone, newest first. Only a caller that asks for a ``limit`` gets fewer."""
    q: Dict = {}
    if role:
        q['role'] = role
    if search:
        rx = {'$regex': re.escape(search.strip()), '$options': 'i'}
        # Never a patient's own name or email: a match would tell the admin who takes part in a study.
        q['$or'] = [{'organization': rx}, {'role': {'$ne': 'patient'}, '$or': [{'full_name': rx}, {'email': rx}]}]
    rows = await db.users.find(q, USER_PROJECTION).sort('created_at', -1).to_list(limit)
    standing = await _standing()
    # A locked person is always listed, also when many people joined after them.
    missing = set(standing['locked']) - {u['id'] for u in rows}
    if missing:
        rows += await db.users.find({**q, 'id': {'$in': list(missing)}}, USER_PROJECTION).to_list(None)
    out = []
    for u in rows:
        _with_status(u, standing)
        if status and u['status'] != status:
            continue
        out.append(_pseudonymize_patient(u))
    await _last_sign_ins(out)
    return out


async def _last_sign_ins(people: List[dict]) -> None:
    """``last_login_at`` is written at every sign-in since 2026-12-28; an older account's comes from the audit log."""
    older = {u['id']: u for u in people if not u.get('last_login_at')}
    if older:
        async for row in db.audit_logs.aggregate([
                {'$match': {'action': 'auth.login', 'user_id': {'$in': list(older)}}},
                {'$group': {'_id': '$user_id', 'at': {'$max': '$created_at'}}}]):
            older[row['_id']]['last_login_at'] = row['at']


@router.get('/users/count')
async def admin_count_users():
    """The dashboard shows only numbers, so it does not load every person."""
    roles: Dict[str, int] = {}
    statuses: Dict[str, int] = {}
    standing = await _standing()
    async for row in db.users.aggregate([{'$group': {
            '_id': {'role': '$role', 'status': '$status', 'organization': {'$cond': ['$org_suspended', '$organization', '']},
                    'org_suspended': '$org_suspended'}, 'n': {'$sum': 1}}}]):
        role, status = row['_id'].get('role') or 'other', _organization_suspended(row['_id'], standing) or row['_id'].get('status') or 'Active'
        roles[role] = roles.get(role, 0) + row['n']
        statuses[status] = statuses.get(status, 0) + row['n']
    # Locked is worked out, not stored (see _with_status).
    async for u in db.users.find({'id': {'$in': list(standing['locked'])}, 'org_suspended': {'$ne': True}},
                                 {'_id': 0, 'id': 1, 'status': 1}):
        status = u.get('status') or 'Active'
        if status.lower() == 'active' and statuses.get(status):
            statuses[status] -= 1
            statuses['Locked'] = statuses.get('Locked', 0) + 1
    return {'total': sum(roles.values()), 'roles': roles, 'statuses': statuses}


def _csv_cell(value) -> str:
    """Text a spreadsheet shows and never runs: a cell that starts like a formula gets an apostrophe in front. A phone
    number is grouped instead ("+91 90000 00001"), which a spreadsheet keeps as text too."""
    text = '' if value is None else str(value)
    if re.fullmatch(r'\+\d{8,15}', text):
        return f'{text[:3]} {text[3:8]} {text[8:]}' if text.startswith('+91') else f'{text[:3]} {text[3:]}'
    return "'" + text if text[:1] in ('=', '+', '-', '@', '\t', '\r') else text


@router.get('/users/export')
async def admin_export_users(admin=Depends(current_user)):
    """CSV export of the user directory (patients pseudonymized)."""
    rows = await db.users.find({}, USER_PROJECTION).sort('created_at', -1).to_list(None)
    standing = await _standing()
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(['id', 'name', 'email', 'phone', 'role', 'organization', 'status', 'created_at'])
    for u in rows:
        u = _pseudonymize_patient(_with_status(u, standing))
        w.writerow([_csv_cell(x) for x in (
            u.get('id'), u.get('full_name'), u.get('email'), u.get('phone'),
            u.get('role'), u.get('organization'), u['status'], iso(u.get('created_at')))])
    await write_audit(admin, 'admin.users_export', f'Exported {len(rows)} users to CSV')
    return Response(content=buf.getvalue(), media_type='text/csv',
                    headers={'Content-Disposition': 'attachment; filename="users.csv"'})


@router.post('/users')
async def admin_create_user(body: AdminUserCreate, admin=Depends(current_user)):
    if body.role == 'admin':
        raise HTTPException(400, 'Use "Add MTB admin". It asks for your password first.')
    if body.role == 'patient':          # without a study they would see an empty app (owner, 2026-12-28, no. 195)
        raise HTTPException(400, 'Patients are added by their PI or CRC, in Add Patient.')
    return await _add_account(body, body.role, body.organization, admin)


@router.post('/admins')
async def add_mtb_admin(body: NewAdminIn, request: Request, admin=Depends(current_user)):
    """One more MTB admin (owner, 2026-12-25). The one who adds them types their own password first, so an unlocked
    phone is not enough. The new admin gets an email to set a password; the other MTB admins are told."""
    await _own_password(admin, body.current_password, request)
    made = await _add_account(body, 'admin', '', admin)
    for other in await db.users.distinct('id', {'role': 'admin', 'status': {'$nin': NOT_WORKING},
                                                'id': {'$nin': [admin['id'], made['user']['id']]}}):
        await notify_service.deliver(
            db, other, code='S22', title='New MTB admin', kind='system', urgent=True,
            body=f"{admin.get('full_name') or 'An MTB admin'} added {body.full_name.strip()} as an MTB admin. "
                 'If this is wrong, suspend them in Users.',
            key=f"S22:mtb-admin:{made['user']['id']}", route='/(app)/admin/users', params={'focus': made['user']['id']})
    return made


async def _own_password(admin: dict, password: str, request: Request) -> None:
    """The signed-in admin's own password. Wrong tries count like sign-ins: ten, then a wait."""
    key = f"confirm-{admin['id']}@mtb"
    await _take_login_try(key, request)
    row = await db.users.find_one({'id': admin['id']}, {'_id': 0, 'hashed_password': 1}) or {}
    if not row.get('hashed_password') or not pwd_ctx.verify(password, row['hashed_password']):
        await write_audit(admin, 'admin.password_check_failed', 'Wrong password before adding an MTB admin',
                          target_id=admin['id'])
        raise HTTPException(400, 'Your password is incorrect.')
    await _clear_login_tries(key)


async def _add_account(body, role: str, organization_name: Optional[str], admin: dict) -> dict:
    email = _real_email(body.email)
    phone = normalize_phone(body.phone) or ''
    if await db.users.find_one({'email': email}):
        raise HTTPException(400, 'Email already registered')
    if phone and await db.users.find_one({'phone': phone}):
        raise HTTPException(400, 'Phone number already registered')
    organization, first, made = await organization_for_admin(organization_name, role, admin)
    inaccessible_password = secrets.token_urlsafe(48)
    doc = {
        'id': str(uuid.uuid4()), 'email': email, 'full_name': body.full_name.strip(),
        'role': role, 'phone': phone, 'organization': (organization or {}).get('name', ''),
        'org_admin': first,
        'hashed_password': pwd_ctx.hash(inaccessible_password),
        'security_question': '', 'security_answer_hash': '',
        'avatar_initials': ''.join(w[0].upper() for w in body.full_name.split()[:2]) or 'U',
        'status': 'Pending Verification', 'must_reset_password': True,
        'created_at': now(), 'is_online': False, 'created_by_admin': admin['id'],
    }
    # One email with one link: set your password. An invitation code beside it never worked, the account exists.
    await db.users.insert_one(doc)
    try:
        password_setup = await _deliver_password_reset_link(doc, admin, 'account_setup')
    except HTTPException:
        await db.users.delete_one({'id': doc['id']})
        if made:
            await remove_new_organization(organization, admin)
        raise
    await write_audit(admin, 'admin.admin_create' if role == 'admin' else 'admin.user_create',
                      f"Added {'an MTB admin, ' + email if role == 'admin' else f'user {email} ({role})'} and sent a password setup link",
                      target_id=doc['id'], password_setup_sent=True)
    return {'user': serialize({**doc}), 'password_setup': password_setup}


@router.get('/users/{user_id}')
async def admin_get_user(user_id: str):
    u = await db.users.find_one({'id': user_id}, USER_PROJECTION)
    if not u:
        raise HTTPException(404, 'User not found')
    await _last_sign_ins([u])
    return _pseudonymize_patient(_with_status(u, await _standing()))


def _called(u: dict) -> str:
    """How a person is named in a text an administrator reads; a patient never by name."""
    return 'This patient' if u.get('role') == 'patient' else u.get('full_name') or u.get('email') or 'This person'


async def _other_admins(u: dict) -> List[dict]:
    """The administrators of this person's organization who are left when they are gone."""
    if u.get('role') in ('patient', 'admin') or not u.get('organization'):
        return []
    ids = [a['id'] for a in await trial_access.org_admins(db, u['organization']) if a['id'] != u['id']]
    return await db.users.find({'id': {'$in': ids}}, {'_id': 0, 'id': 1, 'full_name': 1, 'email': 1}).sort('created_at', 1).to_list(None)


@router.get('/users/{user_id}/suspending')
async def admin_before_suspending(user_id: str):
    """What the question before "Suspend" says: numbers only, and who hands the patients over (owner, 2026-12-28, no. 189)."""
    u = await _find_or_404(db.users, user_id, 'User')
    org = await db.organizations.find_one({'name': u.get('organization') or '', 'status': {'$ne': 'merged'}}, {'_id': 0, 'id': 1, 'type': 1})
    return {**await handover.counts(db, u), 'role': u.get('role'), 'organization': u.get('organization') or '',
            'org_id': (org or {}).get('id'), 'org_type': (org or {}).get('type') or '', 'is_admin': bool(u.get('org_admin')),
            'administrators': [_called(a) for a in await _other_admins(u)]}


async def _tell_who_hands_over(u: dict) -> None:
    """The administrators of a suspended PI's or CRC's organization open the hand-over sheet from their notice. The patients
    keep their PI and CRC until then."""
    has = await handover.counts(db, u)
    org = await db.organizations.find_one({'name': u.get('organization') or '', 'status': {'$ne': 'merged'}}, {'_id': 0, 'id': 1, 'type': 1})
    if not org or not (has['patients'] or has['waiting']):
        return
    word = 'PI' if u['role'] == 'pi' else 'CRC'
    what = ' and '.join(f"{n} {one if n == 1 else one + 's'}" for n, one in ((has['patients'], 'patient'), (has['waiting'], 'invited patient')) if n)
    for boss in await _other_admins(u):
        await notify_service.deliver(
            db, boss['id'], code='S22', kind='system', urgent=True, title=f'{_called(u)} was suspended by MyTrialBoard',
            body=f"{_called(u)} has {what}. Give them to another {word}.", route=f"/(app)/org-admin/{org['type'] if org['type'] in ('site', 'smo') else 'sponsor'}",
            params={'tab': 'team', 'handover': u['id'], 'at': str(int(now().timestamp()))})


@router.patch('/users/{user_id}/status')
async def admin_set_user_status(user_id: str, body: UserStatusIn, admin=Depends(current_user)):
    u = await _find_or_404(db.users, user_id, 'User')
    suspend, was = body.status == 'Suspended', u.get('status') or 'Active'
    if suspend and user_id == admin['id']:
        raise HTTPException(400, 'You cannot suspend your own account.')
    # Somebody who never chose a password goes back to waiting for one: "Active" would let nobody in.
    before = u.get('status_before_suspension') or ''
    status = 'Suspended' if suspend else 'Pending Verification' if 'Pending Verification' in (before, was) else 'Active'
    await db.users.update_one({'id': user_id}, {'$set': {'status': status, 'suspended_by_admin': suspend,
                                                         'status_before_suspension': before or was if suspend else ''}})
    if suspend and u.get('role') == 'admin' and not await db.users.find_one({'role': 'admin', 'status': {'$nin': NOT_WORKING}}):
        # Two MTB admins suspended each other at the same moment: the second one is undone.
        await db.users.update_one({'id': user_id}, {'$set': {'status': was, 'suspended_by_admin': bool(u.get('suspended_by_admin'))}})
        raise HTTPException(409, 'At least one MTB admin must stay active.')
    if suspend:
        await _end_sessions(user_id, 'account suspended')     # signed out at once, and the phone gets no more notices
        await db.password_reset_tokens.update_many({'user_id': user_id, 'used_at': None, 'revoked_at': None}, {'$set': {'revoked_at': now()}})
        if was not in NOT_WORKING:
            await _tell_who_hands_over(u)
    await write_audit(admin, 'admin.user_status',
                      f"Set {u.get('email')} status to {status}"
                      + (f" — {body.reason}" if body.reason else ''),
                      target_id=user_id)
    return {'ok': True, 'id': user_id, 'status': status}


@router.post('/users/{user_id}/unlock')
async def admin_unlock_user(user_id: str, body: UnlockIn, admin=Depends(current_user)):
    """Unlock requires ≥2 completed identity checks and a reason ≥10 chars
    (regulatory traceability). Optionally forces a password reset."""
    u = await _find_or_404(db.users, user_id, 'User')
    checks = [c.strip() for c in body.identity_checks if c and c.strip()]
    if len(checks) < 2:
        raise HTTPException(400, 'At least 2 identity checks are required to unlock')
    if u.get('status') in NOT_WORKING:
        raise HTTPException(400, f"This account is {u['status'].lower()}, not locked")
    updates: Dict = {'status': 'Active'} if (u.get('status') or '').lower() == 'locked' else {}
    if body.force_password_reset:
        # The old password stops working, so the person needs the link to set a new one.
        await _deliver_password_reset_link(u, admin, 'password_reset')
        updates['must_reset_password'] = True
    if updates:
        await db.users.update_one({'id': user_id}, {'$set': updates, '$unset': {'lock_info': ''}})
    await _clear_login_tries(u.get('email'), u.get('phone'))
    await write_audit(admin, 'admin.user_unlock',
                      f"Unlocked {u.get('email')} — {body.reason}",
                      target_id=user_id, identity_checks=checks,
                      force_password_reset=body.force_password_reset)
    return {'ok': True, 'id': user_id, 'status': 'Active'}


@router.post('/users/{user_id}/reset-password')
async def admin_reset_password(user_id: str, admin=Depends(current_user)):
    u = await _find_or_404(db.users, user_id, 'User')
    if u.get('status') in NOT_WORKING:
        raise HTTPException(409, 'To reset the password, activate this person first.')
    if u.get('org_suspended'):
        raise HTTPException(409, f"To reset the password, activate {u.get('organization') or 'the organization'} first.")
    delivery = await _deliver_password_reset_link(u, admin, 'account_setup' if _never_signed_in(u) else 'password_reset')
    await db.users.update_one({'id': user_id}, {'$set': {'must_reset_password': True}})
    await _end_sessions(user_id, 'password reset requested')
    await write_audit(admin, 'admin.user_reset_password',
                      f"Sent password reset link for {u.get('email')}",
                      target_id=user_id, delivery_channel='email')
    return {'ok': True, 'id': user_id, **delivery}


@router.post('/users/{user_id}/force-logout')
async def admin_force_logout(user_id: str, admin=Depends(current_user)):
    u = await _find_or_404(db.users, user_id, 'User')
    await _end_sessions(user_id, 'administrative force logout')
    await write_audit(admin, 'admin.user_force_logout',
                      f"Forced logout for {u.get('email')}", target_id=user_id)
    return {'ok': True, 'id': user_id}


# ═════════════════════════════════════════════════════════════════════════════
# ORGANIZATIONS
# ═════════════════════════════════════════════════════════════════════════════
def _contact_number(text: Optional[str]) -> str:
    """A contact number as it is written, also a landline or a number abroad (owner, 2026-12-28, no. 199). It is only shown;
    the mobile numbers that get codes keep their own rules (``normalize_phone``)."""
    text = ' '.join((text or '').split())
    if re.search(r'[^0-9 +()-]', text) or len(re.sub(r'\D', '', text)) > 15:
        raise HTTPException(400, 'The contact number can have digits, spaces, "+", "-" and brackets, and up to 15 digits.')
    if text and not re.search(r'\d', text):
        raise HTTPException(400, 'Enter a contact number, or leave it empty.')
    return text


class OrgCreate(BaseModel):
    name: str = Field(min_length=1)
    type: Literal['sponsor', 'cro', 'smo', 'site']
    address: Optional[str] = ''
    contact: Optional[str] = ''
    email: Optional[str] = ''
    website: Optional[str] = ''


class OrgPatch(BaseModel):
    name: Optional[str] = None
    type: Optional[Literal['sponsor', 'cro', 'smo', 'site']] = None
    address: Optional[str] = None
    contact: Optional[str] = None
    email: Optional[str] = None
    website: Optional[str] = None
    status: Optional[Literal['active', 'suspended']] = None


class OrgMergeIn(BaseModel):
    target_org_id: str
    justification: str = Field(min_length=10)
    # Who is the administrator afterwards, when both have one: the target's only, or both.
    administrator: Literal['target', 'both'] = 'target'


class NameRequestApproveIn(BaseModel):
    finalName: str = Field(min_length=1)


class NameRequestRejectIn(BaseModel):
    reason: str = Field(min_length=1)


async def _orgs_counts(orgs: List[dict]) -> List[dict]:
    """``users`` and ``trials`` of each. A trial counts for its sponsor or owner, for the organization of the person who
    added it, for a hospital named in it and for whoever has patients there (2026-12-27; a hospital had 0 before)."""
    works, users, admins, people = {}, {}, {}, {}
    async for u in db.users.find({'organization': {'$nin': [None, '']}},
                                 {'_id': 0, 'id': 1, 'organization': 1, 'role': 1, 'org_admin': 1, 'status': 1, 'full_name': 1, 'email': 1}):
        if u.get('org_admin') and u.get('role') not in ('patient', 'admin') and u.get('status') not in NOT_WORKING:
            admins.setdefault(u['organization'], []).append(_called(u))
        users[u['organization']] = users.get(u['organization'], 0) + 1
        if u.get('role') != 'patient':
            works[u['id']] = u['organization']
            if u.get('role') != 'admin' and u.get('status') not in NOT_WORKING:
                people[u['organization']] = people.get(u['organization'], 0) + 1
    trials: Dict[str, set] = {}
    names = {o['id']: o['name'] for o in orgs}
    async for t in db.trials.find({}, {'_id': 0, 'id': 1, 'sponsor_name': 1, 'sponsor_unconfirmed': 1, 'created_by': 1,
                                       'owning_organization_id': 1}):
        for name in {trial_access.sponsor_of(t), works.get(t.get('created_by')), names.get(t.get('owning_organization_id'))}:
            trials.setdefault(name, set()).add(t['id'])
    async for row in db.patients.aggregate([{'$group': {'_id': {'trial': '$trial_id', 'pi': '$pi_id', 'crc': '$crc_id'}}}]):
        for key in ('pi', 'crc'):
            trials.setdefault(works.get(row['_id'].get(key)), set()).add(row['_id'].get('trial'))
    async for site in db.org_sites.find({}, {'_id': 0, 'name': 1, 'trial_ids': 1}):
        trials.setdefault(site.get('name'), set()).update(site.get('trial_ids') or [])
    return [{**o, 'admins': admins.get(o['name'], []), 'users': users.get(o['name'], 0), 'people': people.get(o['name'], 0), 'trials': len(trials.get(o['name'], set()) - {None})} for o in orgs]


@router.get('/organizations')
async def admin_list_orgs(type: Optional[str] = None, search: Optional[str] = None,
                          status: Optional[str] = None):
    q: Dict = {}
    if type:
        q['type'] = type
    if status:
        q['status'] = status
    if search:
        q['name'] = {'$regex': re.escape(search.strip()), '$options': 'i'}
    rows = await db.organizations.find(q, {'_id': 0}).sort('name', 1).to_list(1000)
    return await _orgs_counts(rows)


@router.get('/organizations/duplicates')
async def admin_org_duplicates():
    """Groups of organizations whose normalized names collide (merge candidates)."""
    rows = await db.organizations.find({'status': {'$ne': 'merged'}}, {'_id': 0}).to_list(2000)
    groups: Dict[str, List[dict]] = {}
    for o in rows:
        key = ''.join(ch for ch in (o.get('name') or '').lower() if ch.isalnum())
        groups.setdefault(key, []).append(o)
    same = {o['id']: o for o in await _orgs_counts([o for v in groups.values() if len(v) > 1 for o in v])}
    return [{'key': k, 'organizations': [same[o['id']] for o in v]} for k, v in groups.items() if len(v) > 1]


@router.get('/organizations/name-requests')
async def admin_org_name_requests(status: Optional[str] = None):
    q: Dict = {}
    if status:
        q['status'] = status
    return await db.org_name_requests.find(q, {'_id': 0}).sort('created_at', -1).to_list(500)


async def _rename_organization(org: dict, new_name: str) -> None:
    """Its people, trials and open invitations carry the name, so they are renamed with it."""
    other = await find_organization_by_name(new_name)
    if other and other['id'] != org['id']:
        raise HTTPException(400, 'An organization with this name already exists')
    await db.organizations.update_one(
        {'id': org['id']}, {'$set': {'name': new_name, 'name_key': organization_name_key(new_name)}})
    await carry_organization_name(org, new_name)


@router.post('/organizations/name-requests/{request_id}/approve')
async def admin_approve_name_request(request_id: str, body: NameRequestApproveIn,
                                     admin=Depends(current_user)):
    req = await _find_or_404(db.org_name_requests, request_id, 'Name-correction request')
    if req.get('status') != 'pending':
        raise HTTPException(400, 'This request has already been actioned')
    org = await db.organizations.find_one({'id': req.get('org_id')}, {'_id': 0})
    final_name = ' '.join(body.finalName.split())
    if not organization_name_key(final_name):
        raise HTTPException(400, 'Enter the organization name')
    if org:
        await _rename_organization(org, final_name)
    await db.org_name_requests.update_one({'id': request_id}, {'$set': {
        'status': 'approved', 'finalName': final_name,
        'actioned_by': admin['full_name'], 'actioned_at': now()}})
    await write_audit(admin, 'admin.org_name_approve',
                      f"Approved org name correction → \"{final_name}\"",
                      target_id=request_id, org_id=req.get('org_id'))
    return {'ok': True, 'id': request_id, 'finalName': final_name}


@router.post('/organizations/name-requests/{request_id}/reject')
async def admin_reject_name_request(request_id: str, body: NameRequestRejectIn,
                                    admin=Depends(current_user)):
    req = await _find_or_404(db.org_name_requests, request_id, 'Name-correction request')
    if req.get('status') != 'pending':
        raise HTTPException(400, 'This request has already been actioned')
    await db.org_name_requests.update_one({'id': request_id}, {'$set': {
        'status': 'rejected', 'rejectReason': body.reason,
        'actioned_by': admin['full_name'], 'actioned_at': now()}})
    await write_audit(admin, 'admin.org_name_reject',
                      f"Rejected org name correction — {body.reason}", target_id=request_id)
    return {'ok': True, 'id': request_id, 'status': 'rejected'}


@router.post('/organizations')
async def admin_create_org(body: OrgCreate, admin=Depends(current_user)):
    email = _real_email(body.email) if (body.email or '').strip() else ''
    name = ' '.join(body.name.split())
    if not organization_name_key(name):
        raise HTTPException(400, 'Enter the organization name')
    if await find_organization_by_name(name):
        raise HTTPException(400, 'An organization with this name already exists')
    doc = {
        'id': str(uuid.uuid4()), 'name': name, 'name_key': organization_name_key(name), 'type': body.type,
        'address': body.address or '', 'contact': _contact_number(body.contact),
        'email': email, 'website': body.website or '',
        'status': 'active', 'created_at': now(), 'created_by': admin['id'],
    }
    await db.organizations.insert_one(doc)
    await write_audit(admin, 'admin.org_create', f'Created organization "{name}"',
                      target_id=doc['id'])
    return serialize({**doc})


@router.get('/organizations/{org_id}/suspending')
async def admin_before_suspending_org(org_id: str):
    """What the question before "Suspend" says: numbers and the sponsors and CROs that will be told (owner, 2026-12-28, no. 202)."""
    part = await suspended_orgs.takes_part(db, await _find_or_404(db.organizations, org_id, 'Organization'))
    return {'people': part['people'], 'trials': len(part['trials']), 'patients': part['patients'],
            'told': [c['org']['name'] for c in part['companies']]}


@router.patch('/organizations/{org_id}')
async def admin_patch_org(org_id: str, body: OrgPatch, admin=Depends(current_user)):
    org = await _find_or_404(db.organizations, org_id, 'Organization')
    # The page sends every field: only what is really different is changed and written down.
    updates = {k: v for k, v in body.model_dump(exclude_none=True).items() if v != (org.get(k) or ('active' if k == 'status' else ''))}
    if not updates:
        return org
    # An email saved before this check does not stop the other details from being changed.
    if updates.get('email') and updates['email'] != org.get('email'):
        updates['email'] = _real_email(updates['email'])
    if updates.get('contact'):
        updates['contact'] = _contact_number(updates['contact'])
    if updates.get('type'):
        await _type_can_change(org, updates['type'])
    new_name = ' '.join(updates.pop('name', '').split())
    if new_name and new_name != org['name'] and organization_name_key(new_name):
        await _rename_organization(org, new_name)
        updates = {'name': new_name, **updates}
    if not updates:
        return org
    await db.organizations.update_one({'id': org_id}, {'$set': updates})
    if updates.get('status') and updates['status'] != org.get('status'):
        # Its staff are signed out and stay out until it is active again. Patients keep their app.
        suspended = updates['status'] == 'suspended'
        staff = {'organization': new_name or org['name'], 'role': {'$nin': ['patient', 'admin']}}
        await db.users.update_many(staff, {'$set': {'org_suspended': suspended}})
        if suspended:
            for member in await db.users.distinct('id', staff):
                await _end_sessions(member, 'organization suspended')
        now_named = {**org, 'name': new_name or org['name']}
        await suspended_orgs.tell(db, now_named, await suspended_orgs.takes_part(db, now_named), suspended)
    await write_audit(admin, 'admin.org_update',
                      f"Updated organization \"{org['name']}\" ({', '.join(updates)})",
                      target_id=org_id, changes=updates, before={k: org.get(k) or '' for k in updates})
    return await db.organizations.find_one({'id': org_id}, {'_id': 0})


async def _type_can_change(org: dict, kind: str) -> None:
    """Refused while people, hospitals, trials or invitations hang on the old type (owner, 2026-12-28, no. 198): a sponsor or
    CRO runs trials through hospitals, a hospital or SMO treats the patients itself."""
    roles, old = ORG_TEAM_ROLES[kind] | {kind}, org.get('type') or ''
    alike = {kind, old} <= {'sponsor', 'cro'}
    people = await db.users.find({'organization': org['name'], 'role': {'$nin': ['patient', 'admin']}, 'status': {'$nin': NOT_WORKING}},
                                 {'_id': 0, 'role': 1, 'sites': 1}).to_list(None)
    waiting = [i for i in await db.invitations.find({'$or': [{'org_id': org['id']}, {'org': org['name']}], 'status': 'pending', 'role': {'$ne': 'patient'}},
                                                    {'_id': 0, 'role': 1, 'sites': 1, 'status': 1, 'expires_at': 1}).to_list(None) if _invitation_status(i) == 'pending']

    def unfit(rows: List[dict]) -> int:
        return sum(1 for r in rows if r['role'] not in roles or (old == 'smo' and r.get('sites')))
    here = await db.users.distinct('id', {'organization': org['name'], 'role': {'$nin': ['patient', 'admin']}})
    trials = set() if alike else set(await db.trials.distinct('id', {'$or': [
        {'owning_organization_id': org['id']}, trial_access.sponsored_by(org['name']), {'created_by': {'$in': here}}]}))
    if kind not in ('site', 'smo'):               # it treats patients in trials that others gave it
        trials |= {t for s in await db.org_sites.find({'site_org_id': org['id']}, {'_id': 0, 'trial_ids': 1}).to_list(None) for t in s.get('trial_ids') or []}
        if not alike:
            trials |= set(await db.patients.distinct('trial_id', {'$or': [{'pi_id': {'$in': here}}, {'crc_id': {'$in': here}}]}))
    if {kind, old} == {'site', 'smo'}:            # both treat patients: their trials fit
        trials = set()
    counts = [(unfit(people), 'person', 'people'), (0 if alike else await db.org_sites.count_documents({'org_id': org['id']}), 'hospital', 'hospitals'),
              (len(trials - {None}), 'trial', 'trials'), (unfit(waiting), 'waiting invitation', 'waiting invitations')]
    said = [f'{n} {one if n == 1 else many}' for n, one, many in counts if n]
    if said:
        words = said[0] if len(said) == 1 else f"{', '.join(said[:-1])} and {said[-1]}"
        a = {'site': 'a hospital', 'sponsor': 'a sponsor', 'cro': 'a CRO', 'smo': 'an SMO'}.get(old, 'the type it has now')
        one = len(said) == 1 and said[0].startswith('1 ')
        raise HTTPException(409, f"The type cannot be changed: {org['name']} has {words} that {'belongs' if one else 'belong'} to {a}.")


async def _settle_admins(source: dict, target: dict, choice: str) -> Dict[str, list]:
    """Before the people move: who is an administrator of the joined organization, who no longer is, and everybody to tell."""
    ours, theirs = [await db.users.find({'organization': o['name'], 'org_admin': True, 'role': {'$nin': ['patient', 'admin']}},
                                        {'_id': 0, 'id': 1, 'full_name': 1, 'email': 1, 'status': 1}).sort('created_at', 1).to_list(None)
                    for o in (target, source)]
    working = [[a for a in side if a.get('status') not in NOT_WORKING] for side in (ours, theirs)]
    lose = theirs if all(working) and choice == 'target' else []
    if lose:
        await db.users.update_many({'id': {'$in': [a['id'] for a in lose]}}, {'$set': {'org_admin': False}})
    lost = {a['id'] for a in lose}
    everyone = working[0] + working[1]
    return {'stay': [a for a in everyone if a['id'] not in lost], 'lose': [a for a in everyone if a['id'] in lost], 'lost': sorted(lost)}


async def _tell_admins_of_merge(source: dict, target: dict, admins: Dict[str, list]) -> None:
    names = {a['id']: _called(a) for a in admins['stay']}
    for who, stays in [(a, True) for a in admins['stay']] + [(a, False) for a in admins['lose']]:
        others = [n for i, n in names.items() if i != who['id']]
        body = (f"You are {'an' if others else 'the'} administrator of {target['name']}{', with ' + ' and '.join(others) if others else ''}." if stays else
                f"{' and '.join(others)} {'are the administrators' if others[1:] else 'is the administrator'} now. You stay a member of {target['name']}.")
        await notify_service.deliver(db, who['id'], code='S24', extra={'org_id': target['id']},
                                     title=f"{source['name']} is now part of {target['name']}", body=f'MyTrialBoard joined the two. {body}',
                                     route='/(app)/clinical/team' if stays else None)


@router.post('/organizations/{org_id}/merge')
async def admin_merge_orgs(org_id: str, body: OrgMergeIn, admin=Depends(current_user)):
    """Merge org {org_id} INTO target_org_id. Irreversible: users and trials are
    repointed to the target; the source is tombstoned as status='merged'."""
    source = await _find_or_404(db.organizations, org_id, 'Organization')
    target = await _find_or_404(db.organizations, body.target_org_id, 'Target organization')
    if source['id'] == target['id']:
        raise HTTPException(400, 'Cannot merge an organization into itself')
    if source.get('status') == 'merged':
        raise HTTPException(400, 'This organization has already been merged')
    if target.get('status') == 'merged':
        raise HTTPException(400, 'The target organization has itself been merged into another one')
    if source.get('type') != target.get('type'):
        raise HTTPException(400, 'Only two organizations of the same type can be merged')
    from org_routes import cancel_transfers_on_merge      # org_routes is loaded after this module
    admins = await _settle_admins(source, target, body.administrator)
    await cancel_transfers_on_merge(source, target, admin, admins['lost'])
    await hospital_names.before_merge(db, source, target)
    moved_users, moved_trials = await carry_organization_name(source, target['name'], target['id'])
    await trial_access.merge_organizations(db, source, target)
    if target.get('type') == 'smo':
        await hospital_names.settle(db, target)
    staff = {'organization': target['name'], 'role': {'$nin': ['patient', 'admin']}}
    await db.users.update_many(staff, {'$set': {'org_suspended': target.get('status') == 'suspended'}})
    if target.get('status') == 'suspended':       # the page said so before: the people who came cannot sign in either
        for member in await db.users.distinct('id', staff):
            await _end_sessions(member, 'organization suspended')
    await db.organizations.update_one({'id': source['id']}, {'$set': {
        'status': 'merged', 'merged_into': target['id'], 'merged_at': now(),
        'merge_justification': body.justification}})
    await _tell_admins_of_merge(source, target, admins)
    await write_audit(admin, 'admin.org_merge',
                      f"Merged \"{source['name']}\" into \"{target['name']}\" — {body.justification}",
                      target_id=source['id'], merged_into=target['id'],
                      moved_users=moved_users, moved_trials=moved_trials, administrators=[a['id'] for a in admins['stay']])
    return {'ok': True, 'merged': source['id'], 'into': target['id'],
            'moved_users': moved_users, 'moved_trials': moved_trials}


# ═════════════════════════════════════════════════════════════════════════════
# MASTER DATA ("Others: specify" queue + global values)
# ═════════════════════════════════════════════════════════════════════════════
class MasterDataApproveIn(BaseModel):
    value: Optional[str] = None   # edit-and-approve when provided


class MasterDataRejectIn(BaseModel):
    reason: str = Field(min_length=1)


@router.get('/master-data/submissions')
async def admin_master_data_submissions(status: Optional[str] = None,
                                        fieldType: Optional[str] = None):
    q: Dict = {}
    if status:
        q['status'] = status
    if fieldType:
        q['fieldType'] = fieldType
    return await db.master_data_submissions.find(q, {'_id': 0}) \
        .sort('dateSubmitted', -1).to_list(500)


async def _tell_decision(sub: dict, body: str) -> None:
    if sub.get('submittedById'):
        try:
            await notify_service.deliver(
                db, sub['submittedById'], code='S22', title=f"Your {sub.get('fieldType') or 'entry'} was checked",
                body=body, kind='master_data', key=f"master-data:{sub['id']}", route='/(app)/clinical/profile/edit')
        except Exception:  # noqa: BLE001 - the decision itself is saved
            logging.exception('Master data notice failed')


@router.post('/master-data/submissions/{submission_id}/approve')
async def admin_approve_master_data(submission_id: str, body: MasterDataApproveIn,
                                    admin=Depends(current_user)):
    sub = await _find_or_404(db.master_data_submissions, submission_id, 'Submission')
    if sub.get('status') != 'pending':
        raise HTTPException(400, 'This submission has already been actioned')
    typed = ' '.join((body.value or sub['value']).split())
    if not master_data.value_key(typed):
        raise HTTPException(400, 'Enter a value using letters')
    # The same entry typed another way is already in the list: use it, add nothing.
    listed = await master_data.listed_value(db, sub['fieldType'], typed)
    final_value = listed or typed
    if not listed:
        await db.master_data_values.update_one(
            {'fieldType': sub['fieldType'], 'value': final_value},
            {'$setOnInsert': {'id': str(uuid.uuid4()), 'added_by': admin['full_name'],
                              'added_at': now(), 'source_submission': submission_id}},
            upsert=True)
    # Other people waiting with the same entry get the same answer, so the admin decides it once.
    keys = {master_data.value_key(sub['value']), master_data.value_key(final_value)}
    waiting = await db.master_data_submissions.find(
        {'fieldType': sub['fieldType'], 'status': 'pending', 'id': {'$ne': submission_id}}, {'_id': 0}).to_list(5000)
    same = [row for row in waiting if master_data.value_key(row.get('value')) in keys]
    for row in (sub, *same):
        done = await db.master_data_submissions.update_one({'id': row['id'], 'status': 'pending'}, {'$set': {
            'status': 'approved', 'value': final_value, 'typed': row['value'],
            'actionBy': admin['full_name'], 'actioned_at': now()}})
        if done.modified_count:
            await _tell_decision(row, f'"{final_value}" is now in the list.' if row['value'] == final_value
                                 else f'"{row["value"]}" is listed as "{final_value}".')
        if done.modified_count and row.get('submittedById') and row.get('fieldType') == 'department':
            await master_data.settle_department(db, row['submittedById'], row['value'], {
                'department': final_value,
                'department_is_custom': False,
                'department_review_status': 'approved',
            })
    await write_audit(admin, 'admin.master_data_approve',
                      f"Approved {sub['fieldType']} value \"{final_value}\""
                      + (f' (they typed "{sub["value"]}")' if sub['value'] != final_value else '')
                      + (' (already in the list)' if listed else '')
                      + (f' for {len(same) + 1} people' if same else ''),
                      target_id=submission_id)
    return {'ok': True, 'id': submission_id, 'status': 'approved', 'value': final_value,
            'already_listed': bool(listed), 'also_approved': len(same)}


@router.post('/master-data/submissions/{submission_id}/reject')
async def admin_reject_master_data(submission_id: str, body: MasterDataRejectIn,
                                   admin=Depends(current_user)):
    sub = await _find_or_404(db.master_data_submissions, submission_id, 'Submission')
    if sub.get('status') != 'pending':
        raise HTTPException(400, 'This submission has already been actioned')
    await db.master_data_submissions.update_one({'id': submission_id}, {'$set': {
        'status': 'rejected', 'rejectReason': body.reason,
        'actionBy': admin['full_name'], 'actioned_at': now()}})
    if sub.get('submittedById') and sub.get('fieldType') == 'department':
        await master_data.settle_department(db, sub['submittedById'], sub['value'], {
            'department_is_custom': True,
            'department_review_status': 'rejected',
        })
    await _tell_decision(sub, f'"{sub["value"]}" was not added: {body.reason}')
    await write_audit(admin, 'admin.master_data_reject',
                      f"Rejected {sub['fieldType']} value \"{sub['value']}\" — {body.reason}",
                      target_id=submission_id)
    return {'ok': True, 'id': submission_id, 'status': 'rejected'}


@router.get('/master-data/values')
async def admin_master_data_values(fieldType: Optional[str] = None):
    q: Dict = {}
    if fieldType:
        q['fieldType'] = fieldType
    rows = await db.master_data_values.find(q, {'_id': 0}).sort('added_at', 1).to_list(5000)
    return sorted(master_data.without_duplicates(rows), key=lambda row: str(row.get('value') or ''))


# ═════════════════════════════════════════════════════════════════════════════
# INVITATIONS (admin-wide — no org restriction, unlike the staff endpoints)
# ═════════════════════════════════════════════════════════════════════════════
class AdminInvitationIn(BaseModel):
    email: Optional[EmailStr] = None
    phone: Optional[str] = None
    full_name: Optional[str] = ''
    designation: Optional[str] = ''
    role: Role = 'patient'
    entityType: Optional[str] = ''
    organization: Optional[str] = ''
    site: Optional[str] = ''
    trial_id: Optional[str] = None


@router.get('/invitations')
async def admin_list_invitations(status: Optional[str] = None, admin=Depends(current_user)):
    rows = await db.invitations.find({}, {'_id': 0}).sort('created_at', -1).to_list(1000)
    out = []
    for inv in rows:
        inv['status'] = _invitation_status(inv)
        if status and inv['status'] != status:
            continue
        # The code is for the person who sent it; a patient's details are for their study team.
        inv.pop('patient_data', None)
        if inv.get('invited_by') != admin['id']:
            inv.pop('token', None)
        if inv.get('role') == 'patient':
            inv.update(full_name=_mask_name(inv.get('full_name')), email=_mask_email(inv.get('email')),
                       phone=f"***{str(inv['phone'])[-2:]}" if inv.get('phone') else '')
        out.append(inv)
    return out


async def _waiting_invitation(email: str, org_id: str) -> Optional[dict]:
    """The invitation from MTB this person has not used yet: inviting again renews it, so there is one code. An
    organization's own invitation holds the workplace and PI it chose, so MTB does not write over it."""
    rows = await db.invitations.find({'email': email, 'org_id': org_id, 'status': 'pending', 'role': {'$ne': 'patient'}}) \
        .sort('created_at', -1).to_list(100)
    ours = set(await db.users.distinct('id', {'id': {'$in': [r.get('invited_by') for r in rows]}, 'role': 'admin'}))
    if any(r.get('invited_by') not in ours and _invitation_status(r) == 'pending' for r in rows):
        raise HTTPException(409, 'The organization already invited this person. Open that invitation in the list to '
                                 'send it again.')
    mine = [r for r in rows if r.get('invited_by') in ours]
    if mine[1:]:
        await db.invitations.update_many({'id': {'$in': [r['id'] for r in mine[1:]]}, 'status': 'pending'},
                                         {'$set': {'status': 'cancelled', 'cancelled_at': now()}})
    return mine[0] if mine else None


@router.post('/invitations')
async def admin_create_invitation(body: AdminInvitationIn, admin=Depends(current_user)):
    if not (body.email or '').strip():
        raise HTTPException(400, 'Email is required: the invitation code is sent there')
    if body.role == 'admin':
        raise HTTPException(400, 'A platform admin cannot be invited')
    if body.role == 'patient':
        raise HTTPException(400, 'Patients are invited by their study team, from the trial')
    email = _real_email(body.email)
    phone = normalize_phone(body.phone) or ''
    if body.trial_id:
        await _find_or_404(db.trials, body.trial_id, 'Trial')
    await _contact_can_be_invited(email, phone, None)
    organization, first, made = await organization_for_admin(body.organization, body.role, admin)
    waiting = await _waiting_invitation(email, organization['id'])
    token = waiting['token'] if waiting else new_invite_code()
    doc = {
        'id': waiting['id'] if waiting else str(uuid.uuid4()), 'token': token,
        'email': email, 'phone': phone,
        'full_name': body.full_name or '', 'designation': body.designation or '',
        'grants_org_admin': first,
        'role': body.role, 'entityType': body.entityType or '',
        'trial_id': body.trial_id, 'invited_by': admin['id'],
        'org': organization['name'], 'org_id': organization['id'], 'site': (body.site or '').strip(),
        'inviter_name': admin.get('full_name') or '',
        'inviter_organization': organization['name'],
        'status': 'pending', 'created_at': now(),
        'expires_at': now() + timedelta(days=INVITE_TTL_DAYS), 'resend_count': 0,
    }
    if waiting:
        doc.update(created_at=waiting['created_at'], last_sent_at=now(), resend_count=waiting.get('resend_count', 0) + 1)
        # Still waiting: a person may be using the code at this moment.
        renewed = await db.invitations.update_one({'id': doc['id'], 'status': 'pending'}, {'$set': doc})
        if not renewed.matched_count:
            raise HTTPException(409, 'This person has just used their invitation')
    else:
        await db.invitations.insert_one(doc)
    try:
        await system_alerts.sending(
            db, 'invitation', doc, otp_service.send_invitation_email,
            doc['email'],
            _invite_link(doc['token']),
            doc['full_name'],
            doc['inviter_name'],
            doc['inviter_organization'],
        )
    except (otp_service.OTPConfigError, otp_service.OTPDeliveryError):
        if waiting:
            await db.invitations.replace_one({'id': doc['id'], 'status': 'pending'}, waiting)
        else:
            await db.invitations.delete_one({'id': doc['id']})
            if made:
                await remove_new_organization(organization, admin)
        raise HTTPException(502, 'The invitation email could not be delivered.')
    await write_audit(admin, 'admin.invitation_resend' if waiting else 'admin.invitation_create',
                      f"{'Sent the invitation again to' if waiting else 'Invited'} {doc['email']} as {doc['role']}",
                      target_id=doc['id'])
    return {**serialize(doc), 'invite_link': _invite_link(token), 'sent_again': bool(waiting)}


@router.post('/invitations/{invitation_id}/resend')
async def admin_resend_invitation(invitation_id: str, admin=Depends(current_user)):
    inv = await _find_or_404(db.invitations, invitation_id, 'Invitation')
    if _invitation_status(inv) not in ('pending', 'expired'):
        raise HTTPException(400, 'Only pending or expired invitations can be resent')
    if inv.get('email'):
        original_inviter = await db.users.find_one(
            {'id': inv.get('invited_by')},
            {'_id': 0, 'full_name': 1, 'organization': 1},
        ) or {}
        try:
            await system_alerts.sending(
                db, 'invitation', inv, otp_service.send_invitation_email,
                inv['email'],
                _invite_link(inv['token']),
                inv.get('full_name', ''),
                inv.get('inviter_name') or original_inviter.get('full_name')
                or admin.get('full_name') or '',
                inv.get('inviter_organization')
                or original_inviter.get('organization') or inv.get('org')
                or 'My Trial Board',
            )
        except (otp_service.OTPConfigError, otp_service.OTPDeliveryError):
            raise HTTPException(502, 'The invitation email could not be delivered.')
    # Only now: an email that could not be sent leaves the invitation as it was.
    new_exp = now() + timedelta(days=INVITE_TTL_DAYS)
    renewed = await db.invitations.update_one({'id': invitation_id, 'status': {'$in': ['pending', 'expired']}}, {
        '$set': {'status': 'pending', 'expires_at': new_exp, 'last_sent_at': now()},
        '$inc': {'resend_count': 1}})
    if not renewed.matched_count:
        raise HTTPException(409, 'This invitation was used or cancelled in the meantime')
    await write_audit(admin, 'admin.invitation_resend',
                      f"Resent invitation for {inv.get('email') or inv.get('phone')}",
                      target_id=invitation_id)
    return {'ok': True, 'expires_at': iso(new_exp),
            **({} if inv.get('role') == 'patient' else {'invite_link': _invite_link(inv['token'])})}


@router.post('/invitations/{invitation_id}/cancel')
async def admin_cancel_invitation(invitation_id: str, admin=Depends(current_user)):
    inv = await _find_or_404(db.invitations, invitation_id, 'Invitation')
    changed = await db.invitations.update_one({'id': invitation_id, 'status': {'$nin': ['accepted', 'accepting']}},
                                              {'$set': {'status': 'cancelled', 'cancelled_at': now()}})
    if not changed.matched_count:
        raise HTTPException(400, 'An accepted invitation cannot be cancelled')
    await write_audit(admin, 'admin.invitation_cancel',
                      f"Cancelled invitation for {inv.get('email') or inv.get('phone')}",
                      target_id=invitation_id)
    return {'ok': True, 'status': 'cancelled'}


# ═════════════════════════════════════════════════════════════════════════════
# SUPPORT TICKETS (admin triage — the user-side endpoints stay untouched)
# ═════════════════════════════════════════════════════════════════════════════
class TicketNoteIn(BaseModel):
    text: str = Field(min_length=1, max_length=5000)
    client_id: Optional[str] = Field(None, max_length=80)       # the same when it is sent again after a lost answer


async def _notify_ticket_owner(ticket: dict, *, title: str, body: str, push_body: str, push: bool = True) -> None:
    """Tell the sender about their ticket, opening it on tap. The push never repeats what was written: it shows on a
    locked phone."""
    owner = await db.users.find_one({'id': ticket.get('user_id')}, {'_id': 0, 'role': 1})
    if not owner:
        return
    # ``at`` differs each time, so a second notice about the same ticket still opens and refreshes it.
    params = {'ticket': ticket['id'], 'at': str(int(now().timestamp()))}
    if owner.get('role') == 'patient':
        route, params = '/(app)/patient/profile', {'section': 'tickets', **params}
    elif owner.get('role') == 'admin':
        route, params = '/(app)/admin/tickets', {'focus': ticket['id']}
    else:
        route = '/(app)/clinical/profile/help'
    try:
        await notify_service.deliver(db, ticket['user_id'], code='T1', title=title, body=body, push_title=title,
                                     push_body=push_body, push=push, kind='support', route=route, params=params)
        if ticket.get('source') == 'Pre-login' and ticket.get('registered_email'):
            # The sender cannot sign in, so the answer goes to the mailbox they confirmed when they wrote.
            await notify_service.send_email(ticket['registered_email'], title, body)
    except Exception:  # noqa: BLE001 - the reply is saved and shown on the ticket
        logging.exception('Support ticket notice failed')


class TicketPatch(BaseModel):
    status: Optional[Literal['Open', 'In Progress', 'Resolved', 'Closed']] = None
    priority: Optional[Literal['low', 'medium', 'high', 'urgent']] = None


async def _enrich_ticket(t: dict) -> dict:
    t = dict(t)
    u = await db.users.find_one({'id': t.get('user_id')}, USER_PROJECTION)
    if u:
        u = _pseudonymize_patient(u)
        t['user'] = {'id': u['id'], 'name': u.get('full_name', ''),
                     'email': u.get('email', ''), 'role': u.get('role', ''), 'organization': u.get('organization', '')}
        t['userType'] = u.get('role', '')
    # The address typed on the sign-in page: a patient's own stays hidden, as everywhere here.
    if t.get('registered_email') and (not u or u.get('role') == 'patient'):
        t['registered_email'] = _mask_email(t['registered_email'])
    t['new_answer_at'] = _new_answer(t)
    t['updated_at'] = t.get('updated_at') or t.get('created_at')
    return t


def _new_answer(t: dict) -> Optional[datetime]:
    """When the sender last wrote, while MTB neither answered nor opened the ticket after it (owner, 2026-12-28, no. 181)."""
    notes = t.get('notes') or []
    theirs = max((n['at'] for n in notes if n.get('from_user') and n.get('at')), default=None)
    ours = max([n['at'] for n in notes if not n.get('from_user') and n.get('at')] + ([t['seen_at']] if t.get('seen_at') else []), default=None)
    return theirs if theirs and (not ours or theirs > ours) else None


@router.get('/tickets')
async def admin_list_tickets(status: Optional[str] = None, category: Optional[str] = None,
                             search: Optional[str] = None):
    q: Dict = {}
    if status:
        q['status'] = status
    if category:
        q['category'] = category
    if search:
        rx = {'$regex': re.escape(search.strip()), '$options': 'i'}
        # By the sender too, never a patient: a match would tell the admin who takes part in a study.
        senders = await db.users.distinct('id', {'role': {'$ne': 'patient'}, 'full_name': rx})
        q['$or'] = [{'subject': rx}, {'description': rx}, {'ticket_id': rx}, {'user_id': {'$in': senders}}]
    rows = await db.support_tickets.find(q, {'_id': 0}).to_list(None)
    rows.sort(key=lambda t: t.get('updated_at') or t['created_at'], reverse=True)       # the newest answer first
    return [await _enrich_ticket(t) for t in rows[:500]]


@router.get('/tickets/{ticket_id}')
async def admin_get_ticket(ticket_id: str):
    t = await db.support_tickets.find_one(
        {'$or': [{'id': ticket_id}, {'ticket_id': ticket_id}]}, {'_id': 0})
    if not t:
        raise HTTPException(404, 'Ticket not found')
    return await _enrich_ticket(t)


@router.post('/tickets/{ticket_id}/seen')
async def admin_ticket_seen(ticket_id: str):
    """MTB opened the ticket: its "New answer" mark goes, for every MTB admin."""
    await db.support_tickets.update_one({'id': ticket_id}, {'$set': {'seen_at': now()}})
    return {'ok': True}


@router.post('/tickets/{ticket_id}/notes')
async def admin_add_ticket_note(ticket_id: str, body: TicketNoteIn, admin=Depends(current_user)):
    t = await _find_or_404(db.support_tickets, ticket_id, 'Ticket')
    text = body.text.strip()
    if not text:
        raise HTTPException(400, 'Write a reply first.')
    sent = next((n for n in t.get('notes') or [] if body.client_id and n.get('client_id') == body.client_id), None)
    if sent:
        return {'ok': True, 'id': ticket_id, 'note': {**sent, 'at': iso(sent['at'])}}
    note = {'by': admin['full_name'], 'by_id': admin['id'], 'at': now(), 'text': text, **({'client_id': body.client_id} if body.client_id else {})}
    await db.support_tickets.update_one({'id': ticket_id}, {'$push': {'notes': note}, '$set': {'updated_at': note['at']}})
    await _notify_ticket_owner(t, title='MTB support replied', body=text, push_body='Open the app to read the reply.')
    await write_audit(admin, 'admin.ticket_note',
                      f"Added note to {t.get('ticket_id', ticket_id)}", target_id=ticket_id)
    return {'ok': True, 'id': ticket_id, 'note': {**note, 'at': iso(note['at'])}}


@router.patch('/tickets/{ticket_id}')
async def admin_patch_ticket(ticket_id: str, body: TicketPatch, admin=Depends(current_user)):
    t = await _find_or_404(db.support_tickets, ticket_id, 'Ticket')
    updates = body.model_dump(exclude_none=True)
    if not updates:
        return await _enrich_ticket(t)
    updates['updated_at'] = now()
    await db.support_tickets.update_one({'id': ticket_id}, {'$set': updates})
    if updates.get('status') and updates['status'] != t.get('status'):
        # Closed also ends a request that was refused, so it is never called solved.
        ended = {'Resolved': 'solved', 'Closed': 'closed'}.get(updates['status'])
        number = t.get('ticket_id', ticket_id)
        body_text = f"Request {number} is {ended or 'open again' if ended or updates['status'] == 'Open' else 'in progress'}."
        # The phone is only disturbed when it is over.
        await _notify_ticket_owner(t, title=f"Support request {ended or 'updated'}",
                                   body=body_text, push_body='Open the app to see it.', push=bool(ended))
    await write_audit(admin, 'admin.ticket_update',
                      f"Updated {t.get('ticket_id', ticket_id)} "
                      f"({', '.join(f'{k}={v}' for k, v in updates.items() if k != 'updated_at')})",
                      target_id=ticket_id)
    fresh = await db.support_tickets.find_one({'id': ticket_id}, {'_id': 0})
    return await _enrich_ticket(fresh)


# ═════════════════════════════════════════════════════════════════════════════
# SYSTEM ALERTS
# ═════════════════════════════════════════════════════════════════════════════
class AlertResolveIn(BaseModel):
    note: Optional[str] = ''


@router.get('/alerts')
async def admin_list_alerts(status: Optional[str] = None, severity: Optional[str] = None):
    q: Dict = {}
    if status:
        q['status'] = status
    if severity:
        q['severity'] = severity
    rows = await db.system_alerts.find(q, {'_id': 0}).to_list(None)
    rows.sort(key=lambda a: a.get('resolved_at') or a.get('last_at') or a['timestamp'], reverse=True)
    return await _present_alerts(rows[:500])


async def _present_alerts(rows: List[dict]) -> List[dict]:
    """An alert as MTB sees it: whom and which trial it concerns in words, a patient by number only, and a place only while there
    is something to put right there."""
    people = {u['id']: u async for u in db.users.find(
        {'id': {'$in': [a.get('person_id') for a in rows]}}, {'_id': 0, 'id': 1, 'full_name': 1, 'email': 1, 'role': 1, 'organization': 1, 'status': 1})}
    trials = {t['id']: trial_access.label(t) async for t in db.trials.find(
        {'id': {'$in': [a.get('trial_id') for a in rows]}}, {'_id': 0, 'id': 1, 'protocol_id': 1, 'title': 1})}
    orgs = {o['name']: o async for o in db.organizations.find(
        {'name': {'$in': [p.get('organization') for p in people.values()]}}, {'_id': 0, 'name': 1, 'contact': 1})}
    waiting = {i['id'] for i in await db.invitations.find(
        {'id': {'$in': [((a.get('place') or {}).get('params') or {}).get('focus') for a in rows]}}, {'_id': 0, 'id': 1, 'status': 1, 'expires_at': 1}).to_list(None)
        if _invitation_status(i) in ('pending', 'expired')}
    notices = {n['id']: n async for n in db.notifications.find(
        {'id': {'$in': [a.get('notice_id') for a in rows if a.get('notice_id')]}, 'withdrawn': {'$ne': True}, 'push_check_at': None},
        {'_id': 0, 'id': 1, 'day': 1})}
    out = []
    for a in rows:
        who = people.get(a.pop('person_id', None)) or {}
        notice, job = notices.get(a.pop('notice_id', None)), a.pop('job_id', None)
        a['again'] = None if a.get('status') == 'resolved' else 'reading' if job else \
            'reminder' if notice and local_day.today().isoformat() <= (notice.get('day') or '') else None
        place, is_open = a.pop('place', None) or {}, a.get('status') != 'resolved'
        for inner in ('key', 'affected'):          # an old alert's address could be a patient's
            a.pop(inner, None)
        if place.get('route') == '/(app)/admin/invitations' and (place.get('params') or {}).get('focus') not in waiting:
            place = {}
        hospital = who.get('organization') or '' if a.get('patient_id') else ''
        a.pop('patient_id', None)
        out.append({**a, 'last_at': a.get('last_at') or a.get('timestamp'), 'count': a.get('count') or 1,
                    'person': _called(who) if who else '', 'organization': who.get('organization') or '',
                    'trial': trials.get(a.get('trial_id')) or '', 'hospital': hospital, 'hospital_phone': (orgs.get(hospital) or {}).get('contact') or '',
                    'place': place if is_open and place else None,
                    'can_tell': bool(is_open and who and who.get('status') not in NOT_WORKING and a.get('notice') and not a.get('user_notified_at'))})
    return out


@router.get('/alerts/count')
async def admin_count_alerts():
    """The one number of the bell, Home and the menu."""
    return {'open': await db.system_alerts.count_documents({'status': {'$ne': 'resolved'}})}


@router.post('/alerts/{alert_id}/notify-user')
async def admin_alert_notify_user(alert_id: str, admin=Depends(current_user)):
    """The notice written for the person concerned, once for each alert."""
    alert = await _find_or_404(db.system_alerts, alert_id, 'Alert')
    [shown] = await _present_alerts([dict(alert)])
    if alert.get('user_notified_at'):
        raise HTTPException(409, 'This person was told already')
    if not shown['can_tell']:
        raise HTTPException(409, 'There is nobody to tell about this alert')
    at = now()
    first = await db.system_alerts.update_one({'id': alert_id, 'user_notified_at': None}, {'$set': {'user_notified_at': at}})
    if first.modified_count:
        await notify_service.deliver(db, alert['person_id'], code='S22', kind='system', title='A message from MyTrialBoard', body=alert['notice'],
                                     key=f'S22:alert:{alert_id}')
        await write_audit(admin, 'admin.alert_notify_user', f"Notified {shown['person']} about alert: {alert.get('type')}", target_id=alert_id)
    return {'ok': True, 'id': alert_id, 'notified': shown['person'], 'at': iso(at)}


@router.post('/alerts/{alert_id}/again')
async def admin_alert_again(alert_id: str, admin=Depends(current_user)):
    """Tries it once more: a reminder that did not reach the phone, or a protocol reading that stopped (paid: the app says so
    and asks first). The alert closes by itself when it works."""
    alert = await _find_or_404(db.system_alerts, alert_id, 'Alert')
    if alert.get('status') == 'resolved':
        raise HTTPException(409, 'This alert is closed already')
    if alert.get('notice_id'):
        refused = await notify_service.push_now(db, alert['notice_id'])
        if refused:
            raise HTTPException(409, refused)
        said, done = f"Sent the visit reminder of patient {alert.get('subject') or ''} again", 'Sent. In about 15 minutes we know whether it reached the phone.'
    elif alert.get('job_id'):
        name = await brief_routes.FOR_ADMIN['read_again'](alert['job_id'], alert.get('person_id'))
        said, done = f'Went on with the analysis of {name}', 'The protocol is being read again.'
    else:
        raise HTTPException(409, 'This cannot be tried again from here')
    await write_audit(admin, 'admin.alert_again', said, target_id=alert_id)
    return {'ok': True, 'message': done}


@router.post('/alerts/{alert_id}/resolve')
async def admin_resolve_alert(alert_id: str, body: AlertResolveIn, admin=Depends(current_user)):
    alert = await _find_or_404(db.system_alerts, alert_id, 'Alert')
    if alert.get('status') == 'resolved':
        raise HTTPException(400, 'Alert is already resolved')
    await db.system_alerts.update_one({'id': alert_id}, {'$set': {
        'status': 'resolved', 'resolved_at': now(), 'resolved_by': admin['full_name'],
        'resolution_note': body.note or ''}})
    await write_audit(admin, 'admin.alert_resolve',
                      f"Resolved alert: {alert.get('type')}"
                      + (f" — {body.note}" if body.note else ''),
                      target_id=alert_id)
    return {'ok': True, 'id': alert_id, 'status': 'resolved'}


# ═════════════════════════════════════════════════════════════════════════════
# NOTIFICATION MONITORING (delivery log + stats)
# ═════════════════════════════════════════════════════════════════════════════
def _mask_recipient(rec: str) -> str:
    rec = (rec or '').strip()
    return _mask_email(rec) if '@' in rec else _mask_phone(rec)


@router.get('/notifications/stats')
async def admin_notification_stats():
    total = await db.notification_deliveries.count_documents({})
    by_status: Dict[str, int] = {}
    for st in ('Delivered', 'Failed', 'Pending'):
        by_status[st.lower()] = await db.notification_deliveries.count_documents({'status': st})
    by_channel: Dict[str, int] = {}
    for ch in ('Push', 'In-app', 'SMS', 'Email'):
        by_channel[ch.lower()] = await db.notification_deliveries.count_documents({'channel': ch})
    failures_24h = await db.notification_deliveries.count_documents({
        'status': 'Failed', 'sentAt': {'$gte': now() - timedelta(hours=24)}})
    return {'total': total, 'by_status': by_status, 'by_channel': by_channel,
            'failures_24h': failures_24h}


@router.get('/notifications/log')
async def admin_notification_log(status: Optional[str] = None, channel: Optional[str] = None,
                                 limit: int = Query(200, le=1000)):
    q: Dict = {}
    if status:
        q['status'] = status
    if channel:
        q['channel'] = channel
    rows = await db.notification_deliveries.find(q, {'_id': 0}).sort('sentAt', -1).to_list(limit)
    people = {u['id']: _pseudonymize_patient(u) async for u in db.users.find(
        {'id': {'$in': list({r.get('recipient') for r in rows})}}, {'_id': 0, 'id': 1, 'full_name': 1, 'role': 1, 'organization': 1})}
    for r in rows:
        who = people.get(r.get('recipient')) or {}
        r['recipient'] = who.get('full_name') or _mask_recipient(r.get('recipient', ''))
        r['recipient_role'] = who.get('role') or ''
    return rows


@router.post('/notifications/{delivery_id}/retry')
async def admin_retry_notification(delivery_id: str, admin=Depends(current_user)):
    d = await _find_or_404(db.notification_deliveries, delivery_id, 'Delivery record')
    if d.get('status') != 'Failed':
        raise HTTPException(400, 'Only failed deliveries can be retried')
    await db.notification_deliveries.update_one({'id': delivery_id}, {
        '$set': {'status': 'Pending', 'retried_at': now(), 'error': ''},
        '$inc': {'retries': 1}})
    await write_audit(admin, 'admin.notification_retry',
                      f"Retried {d.get('channel', '')} delivery to "
                      f"{_mask_recipient(d.get('recipient', ''))}",
                      target_id=delivery_id)
    if d.get('broadcast_id'):
        await db.broadcast_messages.update_one({'id': d['broadcast_id'], 'status': 'sent'}, {
            '$set': {'push_state': 'waiting'}, '$unset': {'push_claim': ''}})
        _ring_soon(d['broadcast_id'])
    return {'ok': True, 'id': delivery_id, 'status': 'Pending'}


# ═════════════════════════════════════════════════════════════════════════════
# AUDIT LOG (admin scope: unrestricted view + summary + security alerts + export)
# ═════════════════════════════════════════════════════════════════════════════
def _audit_query(category: Optional[str], from_: Optional[str], to: Optional[str],
                 user_id: Optional[str], org: Optional[str], status: Optional[str]) -> Dict:
    f = _parse_ymd(from_, 'from')
    t = _parse_ymd(to, 'to')
    if f is not None and t is not None and t < f:
        raise HTTPException(400, 'to must be on or after from')
    q: Dict = {}
    if category:
        q['category'] = category
    if user_id:
        q['user_id'] = user_id
    if org:
        q['org'] = org
    if status:
        q['status'] = status
    if f is not None or t is not None:
        rng: Dict = {}
        if f is not None:
            rng['$gte'] = datetime(f.year, f.month, f.day, tzinfo=timezone.utc)
        if t is not None:
            rng['$lt'] = datetime(t.year, t.month, t.day, tzinfo=timezone.utc) + timedelta(days=1)
        q['created_at'] = rng
    return q


@router.get('/audit-logs')
async def admin_audit_logs(category: Optional[str] = None,
                           from_: Optional[str] = Query(None, alias='from'),
                           to: Optional[str] = None, user_id: Optional[str] = None,
                           org: Optional[str] = None, status: Optional[str] = None,
                           limit: int = Query(300, le=2000), admin=Depends(current_user)):
    q = _audit_query(category, from_, to, user_id, org, status)
    rows = await db.audit_logs.find(q, {'_id': 0}).sort('created_at', -1).to_list(limit)
    return await audit_trail.old_rows(db, admin, rows)


@router.get('/audit-logs/summary')
async def admin_audit_summary():
    total = await db.audit_logs.count_documents({})
    last_24h = await db.audit_logs.count_documents(
        {'created_at': {'$gte': now() - timedelta(hours=24)}})
    failures_24h = await db.audit_logs.count_documents(
        {'status': 'failure', 'created_at': {'$gte': now() - timedelta(hours=24)}})
    by_category = {g['_id'] or 'other': g['n'] async for g in db.audit_logs.aggregate(
        [{'$group': {'_id': '$category', 'n': {'$sum': 1}}}])}
    return {'total': total, 'last_24h': last_24h, 'failures_24h': failures_24h,
            'by_category': by_category}


@router.get('/audit-logs/security-alerts')
async def admin_audit_security_alerts(threshold: int = Query(3, ge=2, le=20), admin=Depends(current_user)):
    """Failed-login patterns from the audit trail: any (user, ip) with >=
    `threshold` failures in the last 24h is a security signal."""
    since = now() - timedelta(hours=24)
    rows = await db.audit_logs.find(
        {'category': 'login', 'status': 'failure', 'created_at': {'$gte': since}},
        {'_id': 0}).to_list(5000)
    rows = await audit_trail.old_rows(db, admin, rows)
    buckets: Dict[tuple, dict] = {}
    for r in rows:
        key = (r.get('user_id') or r.get('user_name') or 'unknown', r.get('ip', ''))
        b = buckets.setdefault(key, {'user_id': r.get('user_id'),
                                     'user_name': r.get('user_name', ''),
                                     'ip': r.get('ip', ''), 'count': 0,
                                     'last_at': r.get('created_at')})
        b['count'] += 1
        if r.get('created_at') and (not b['last_at'] or r['created_at'] > b['last_at']):
            b['last_at'] = r['created_at']
    alerts = [b for b in buckets.values() if b['count'] >= threshold]
    for a in alerts:
        a['last_at'] = iso(a['last_at'])
        a['pattern'] = 'repeated_failed_login'
    return sorted(alerts, key=lambda a: -a['count'])


@router.get('/audit-logs/export')
async def admin_audit_export(category: Optional[str] = None,
                             from_: Optional[str] = Query(None, alias='from'),
                             to: Optional[str] = None, user_id: Optional[str] = None,
                             org: Optional[str] = None, status: Optional[str] = None,
                             admin=Depends(current_user)):
    q = _audit_query(category, from_, to, user_id, org, status)
    rows = await db.audit_logs.find(q, {'_id': 0}).sort('created_at', -1).to_list(5000)
    rows = await audit_trail.old_rows(db, admin, rows)
    buf = io.StringIO()
    w = csv.writer(buf)
    w.writerow(['time', 'user', 'role', 'org', 'category', 'action', 'detail',
                'status', 'ip', 'device'])
    for r in rows:
        w.writerow([_csv_cell(x) for x in (
            iso(r.get('created_at')), r.get('user_name'), r.get('role'),
            r.get('org'), r.get('category'), r.get('action'), r.get('detail'),
            r.get('status'), r.get('ip'), r.get('device'))])
    await write_audit(admin, 'admin.audit_export', f'Exported {len(rows)} audit rows to CSV')
    return Response(content=buf.getvalue(), media_type='text/csv',
                    headers={'Content-Disposition': 'attachment; filename="audit-logs.csv"'})


# ═════════════════════════════════════════════════════════════════════════════
# ADMIN TRIALS (read-only aggregates; subjects masked unless an active BTG
# session — every unmasked read is audited with the session id)
# ═════════════════════════════════════════════════════════════════════════════
async def _active_btg_session(user_id: str) -> Optional[dict]:
    """The caller's newest ACTIVE break-the-glass session, enforcing the 2h TTL:
    an expired session is tombstoned on sight and never grants access."""
    s = await db.emergency_sessions.find_one(
        {'user_id': user_id, 'status': 'active'}, {'_id': 0},
        sort=[('started_at', -1)])
    if not s:
        return None
    if s['expires_at'] <= now():
        await db.emergency_sessions.update_one(
            {'id': s['id']}, {'$set': {'status': 'expired', 'ended_at': s['expires_at']}})
        return None
    return s


TRIAL_CHANGES = ['trial.create', 'trial.update', 'org.trial_edit', 'org.trial_archive', 'org.trial_unarchive', 'trial.brief_save', 'trial.schedule_approve',
                 'trial.site_add', 'trial.site_remove', 'trial.site_pi_change']


async def _trials_aggregates(trials: List[dict]) -> List[dict]:
    """The numbers of every trial in one pass. Asked trial by trial, the list of a few hundred took 12 seconds."""
    ids = [t['id'] for t in trials]
    enrolled = {r['_id']: r['n'] async for r in db.patients.aggregate([
        {'$match': {'trial_id': {'$in': ids}}}, {'$group': {'_id': '$trial_id', 'n': {'$sum': 1}}}])}
    visits = {tid: {'completed': 0, 'upcoming': 0, 'missed': 0} for tid in ids}
    async for r in db.visit_instances.aggregate([
            {'$match': {'trial_id': {'$in': ids}, 'status': {'$in': ['completed', 'upcoming', 'missed']}}},
            {'$group': {'_id': {'trial': '$trial_id', 'status': '$status'}, 'n': {'$sum': 1}}}]):
        visits[r['_id']['trial']][r['_id']['status']] = r['n']
    # Protocol-brief patients have no visit rows: add their worked-out schedules.
    brief_patients = await db.patients.find({'trial_id': {'$in': ids}, 'brief': {'$ne': None}}, {'_id': 0}).to_list(None)
    if brief_patients:
        import brief_routes
        import brief_service
        worked = await brief_routes.schedules_for(db, brief_patients, local_day.today().isoformat())
        for p in brief_patients:
            if p['id'] in worked:
                counted = brief_service.visit_counts(worked[p['id']][1])
                for status in ('completed', 'upcoming', 'missed'):
                    visits[p['trial_id']][status] += counted[status]
    people = {u['id']: u async for u in db.users.find(
        {'id': {'$in': [i for t in trials for i in (t.get('created_by'), t.get('updated_by')) if i]}},
        {'_id': 0, 'id': 1, 'full_name': 1, 'role': 1, 'organization': 1})}
    changes = {r['_id']: r['row'] async for r in db.audit_logs.aggregate([
        {'$match': {'trial_id': {'$in': ids}, 'action': {'$in': TRIAL_CHANGES}}},
        {'$sort': {'created_at': -1}},
        {'$group': {'_id': '$trial_id', 'row': {'$first': {
            'action': '$action', 'detail': '$detail', 'changes': '$changes'}}}}], allowDiskUse=True)}
    versions = {b['trial_id']: b.get('version') async for b in db.trial_briefs.find(
        {'trial_id': {'$in': ids}}, {'_id': 0, 'trial_id': 1, 'version': 1})}
    with_visits = set(await db.visits.distinct('trial_id', {'trial_id': {'$in': ids}}))
    archived_by = await trial_access.archiving_orgs(db, ids)
    return [{**_trial_row(t, enrolled.get(t['id'], 0), visits[t['id']], people, changes.get(t['id']) or {}),
             'archivedBy': archived_by.get(t['id']) or [],          # nothing is blocked for MTB; for whom it is archived
             # None: this trial has no schedule yet.
             'scheduleVersion': versions.get(t['id']) or t.get('schedule_version') or (1 if t['id'] in with_visits else None)}
            for t in trials]


async def _trial_aggregates(trial: dict) -> dict:
    return (await _trials_aggregates([trial]))[0]


def _trial_row(trial: dict, enrolled: int, visits: Dict[str, int], people: Dict[str, dict], latest_change: dict) -> dict:
    tid = trial['id']
    creator = people.get(trial.get('created_by'))
    modifier = people.get(trial.get('updated_by') or trial.get('created_by'))
    changed_fields = sorted((latest_change.get('changes') or {}).keys())
    if changed_fields:
        change_summary = 'Updated ' + ', '.join(
            field.removesuffix('_shown').replace('_', ' ') for field in changed_fields)
    elif latest_change.get('action') == 'trial.create':
        change_summary = 'Trial created'
    else:
        change_summary = audit_trail.title_of(latest_change['action']) if latest_change.get('action') else ''
    creator_role = (creator or {}).get('role', '')
    owner_type = 'CRO' if creator_role == 'cro' else 'Sponsor'
    owner_name = (
        trial.get('cro_name')
        or trial.get('sponsor_name')
        or (creator or {}).get('organization', '')
    )
    return {
        'id': tid, 'title': trial.get('title'), 'protocol_id': trial.get('protocol_id'),
        'phase': trial.get('phase'), 'condition': trial.get('condition'),
        'sponsor': owner_name, 'sponsorOrCroName': owner_name,
        'ownerType': owner_type, 'cro': owner_name if owner_type == 'CRO' else '',
        'status': trial.get('status', 'active'),
        'patients': enrolled, 'targetEnrollment': trial.get('target_enrollment'),
        'schedule_status': trial.get('schedule_status', ''),
        'visits': visits,
        'lastModified': iso(trial.get('updated_at') or trial.get('created_at')),
        'modifiedBy': (
            trial.get('updated_by_name')
            or (modifier or {}).get('full_name', '')
            or (creator or {}).get('full_name', '')
        ),
        'modifiedByRole': (modifier or {}).get('role', ''),
        'changeSummary': change_summary,
        'changedFields': changed_fields,
    }


@router.get('/trials')
async def admin_list_trials():
    """Read-only trial monitoring: metadata + enrollment aggregates ONLY —
    no subject rows, no patient PII."""
    trials = await db.trials.find({}, {'_id': 0}).sort('created_at', -1).to_list(None)
    return await _trials_aggregates(trials)


@router.get('/trials/count')
async def admin_count_trials():
    """The dashboard shows one number, so it does not work out every trial."""
    return {'total': await db.trials.count_documents({})}


@router.get('/trials/{trial_id}')
async def admin_get_trial(trial_id: str, admin=Depends(current_user)):
    """Trial detail: aggregates + subject list. Subjects are ALWAYS masked
    (SUBJ-xxx + initials) unless the caller holds an active break-the-glass
    session, in which case identified data is returned AND the read itself is
    written to the audit trail with the session id."""
    trial = await _find_or_404(db.trials, trial_id, 'Trial')
    out = await _trial_aggregates(trial)
    patients = await db.patients.find({'trial_id': trial_id}, {'_id': 0}).to_list(None)
    await _set_study_status(patients)
    session = await _active_btg_session(admin['id'])
    if session:
        out['subjects'] = [{
            'subject': audit_trail.patient_number(p),
            'full_name': p.get('full_name', ''), 'email': p.get('email', ''),
            'status': p.get('status', ''), 'enrolled_date': p.get('enrolled_date', ''),
        } for p in patients]
        out['unmasked'] = True
        out['btg_session_id'] = session['id']
        await write_audit(admin, 'emergency.read',
                          f"Break-the-glass read of identified subjects for trial "
                          f"{trial.get('protocol_id', trial_id)}",
                          category='emergency', target_id=trial_id,
                          btg_session_id=session['id'], trial_id=trial_id)
    else:
        out['subjects'] = [_masked_subject(p) for p in patients]
        out['unmasked'] = False
    return out


# ═════════════════════════════════════════════════════════════════════════════
# TERMS & PRIVACY VERSIONS
# ═════════════════════════════════════════════════════════════════════════════
TERMS_TYPE_TO_LEGAL_KEY = {'ToS': 'terms', 'Privacy': 'privacy'}


def _version_tuple(v: str) -> tuple:
    try:
        return tuple(int(x) for x in str(v).strip().split('.'))
    except (ValueError, AttributeError):
        raise HTTPException(400, 'Version must be numeric, e.g. "2.0" or "2.1.3"')


class TermsVersionIn(BaseModel):
    type: Literal['ToS', 'Privacy']
    version: str = Field(min_length=1)
    content: str = Field(min_length=1)
    effectiveDate: Optional[str] = None
    changeSummary: Optional[str] = ''


class TermsVersionPatch(BaseModel):
    content: Optional[str] = None
    changeSummary: Optional[str] = None


@router.get('/terms/versions')
async def admin_terms_versions(type: Optional[Literal['ToS', 'Privacy']] = None):
    q: Dict = {}
    if type:
        q['type'] = type
    rows = await db.terms_versions.find(q, {'_id': 0}).to_list(500)

    def _safe_tuple(r):
        try:
            return _version_tuple(r.get('version', '0'))
        except HTTPException:
            return (0,)
    rows.sort(key=lambda r: (r.get('type', ''), _safe_tuple(r)), reverse=True)
    for row in rows:
        row['acceptedBy'] = await new_terms.accepted_by(db, row)
    return rows


@router.post('/terms/versions')
async def admin_publish_terms(body: TermsVersionIn, admin=Depends(current_user)):
    """Publish a new ToS/Privacy version. The version must be strictly greater
    than every existing version of that type; the previous active version is
    superseded and what people accepted before is kept. Everyone is asked once to
    accept the new one the next time they open the app (new_terms.py). The
    user-facing /api/legal document is synced."""
    new_v = _version_tuple(body.version)
    existing = await db.terms_versions.find({'type': body.type}, {'_id': 0}).to_list(500)
    for e in existing:
        try:
            old_v = _version_tuple(e.get('version', '0'))
        except HTTPException:
            continue
        if old_v >= new_v:
            raise HTTPException(
                400, f"Version must be greater than the existing {e.get('version')}")
    n = now()
    await db.terms_versions.update_many(
        {'type': body.type, 'status': 'active'},
        {'$set': {'status': 'superseded', 'supersededAt': n}})
    doc = {
        'id': str(uuid.uuid4()), 'type': body.type, 'version': body.version.strip(),
        'status': 'active', 'content': body.content,
        'effectiveDate': body.effectiveDate or n.date().isoformat(),
        'changeSummary': body.changeSummary or '', 'asksEveryone': True,
        'createdAt': n, 'activatedAt': n, 'acceptedBy': 0, 'created_by': admin['id'],
    }
    await db.terms_versions.insert_one(doc)
    # Sync the user-facing legal document (GET /api/legal/{terms|privacy}).
    legal_key = TERMS_TYPE_TO_LEGAL_KEY[body.type]
    await db.app_content.update_one({'key': legal_key}, {'$set': {
        'version': doc['version'], 'effective_date': doc['effectiveDate'],
        'blocks': [{'heading': f"{body.type} v{doc['version']}", 'body': body.content}],
    }}, upsert=True)
    asked = await db.users.count_documents({'status': {'$nin': NOT_WORKING}})
    await write_audit(admin, 'admin.terms_publish',
                      f"Published {body.type} v{doc['version']}; everyone is asked to accept it",
                      target_id=doc['id'], asked=asked)
    return {**serialize(doc), 'asked': asked}


@router.patch('/terms/versions/{version_id}')
async def admin_patch_terms(version_id: str, body: TermsVersionPatch,
                            admin=Depends(current_user)):
    v = await _find_or_404(db.terms_versions, version_id, 'Terms version')
    updates = body.model_dump(exclude_none=True)
    if not updates:
        return v
    updates['updated_at'] = now()
    await db.terms_versions.update_one({'id': version_id}, {'$set': updates})
    if 'content' in updates and v.get('status') == 'active':
        legal_key = TERMS_TYPE_TO_LEGAL_KEY.get(v.get('type'))
        if legal_key:
            await db.app_content.update_one({'key': legal_key}, {'$set': {
                'blocks': [{'heading': f"{v.get('type')} v{v.get('version')}",
                            'body': updates['content']}]}}, upsert=True)
    await write_audit(admin, 'admin.terms_update',
                      f"Edited {v.get('type')} v{v.get('version')} "
                      f"({', '.join(k for k in updates if k != 'updated_at')})",
                      target_id=version_id)
    return await db.terms_versions.find_one({'id': version_id}, {'_id': 0})


@router.get('/terms/acceptances')
async def admin_terms_acceptances():
    rows = await new_terms.history(db)
    people = {u['id']: _pseudonymize_patient(u) async for u in db.users.find(
        {'id': {'$in': list({row['user_id'] for row in rows})}}, USER_PROJECTION)}
    out = []
    for row in rows:
        u = people.get(row['user_id']) or {'full_name': 'Removed account'}
        out.append({'user_id': row['user_id'], 'name': u.get('full_name', ''),
                    'email': u.get('email', ''), 'role': u.get('role', ''),
                    'type': row['type'], 'version': row.get('version') or '',
                    'accepted_at': iso(row['accepted_at'])})
    return out


# ═════════════════════════════════════════════════════════════════════════════
# REPORTS (approved PDF/Excel formats, stored via storage.py, admin download)
# ═════════════════════════════════════════════════════════════════════════════
class ReportGenerateIn(BaseModel):
    type: Literal['users', 'org-users', 'user-status', 'login-activity', 'trial-summary']
    format: Literal['pdf', 'xlsx'] = 'pdf'
    from_: Optional[str] = Field(None, alias='from')
    to: Optional[str] = None
    why: Optional[downloads.Why] = None

    model_config = {'populate_by_name': True}


#: These hold patients (as numbers), so they ask what the file is for.
REPORTS_OF_PATIENTS = {'users': 'Users', 'login-activity': 'Login activity'}


async def _report_rows(rtype: str, from_: Optional[str], to: Optional[str]):
    """Build (headers, rows) for a report type. Patient PII is pseudonymized."""
    if rtype == 'users':
        users = await db.users.find({}, USER_PROJECTION).sort('created_at', -1).to_list(None)
        standing = await _standing()
        rows = []
        for u in users:
            u = _pseudonymize_patient(_with_status(u, standing))
            rows.append([u.get('full_name'), u.get('email'), audit_trail.ROLE_WORDS.get(u.get('role'), u.get('role')),
                         u.get('organization'), u['status'], _day_words(u.get('created_at'))])
        return ['name', 'email', 'role', 'organization', 'status', 'created_at'], rows
    if rtype == 'org-users':
        users = await db.users.find({}, {'_id': 0, 'organization': 1, 'role': 1}).to_list(None)
        roles = ['sponsor', 'cro', 'smo', 'site', 'pi', 'crc', 'patient', 'admin']
        per_org: Dict[str, Dict[str, int]] = {}
        for u in users:
            org = u.get('organization') or '(none)'
            b = per_org.setdefault(org, {r: 0 for r in roles})
            if u.get('role') in b:
                b[u['role']] += 1
        rows = [[org, sum(counts.values())] + [counts[r] for r in roles]
                for org, counts in sorted(per_org.items())]
        return ['organization', 'total'] + roles, rows
    if rtype == 'user-status':
        users = await db.users.find({}, {'_id': 0, 'id': 1, 'status': 1, 'organization': 1, 'org_suspended': 1}).to_list(None)
        standing = await _standing()
        counts: Dict[str, int] = {}
        for u in users:
            _with_status(u, standing)
            counts[u['status']] = counts.get(u['status'], 0) + 1
        return ['status', 'count'], [[k, v] for k, v in sorted(counts.items())]
    if rtype == 'login-activity':
        # By action: only the refused ones carry the category "login". The days are the reader's own.
        zone = local_day.now().tzinfo
        first, last = (datetime.combine(d, datetime.min.time(), zone) if d else None
                       for d in (_parse_ymd(from_, 'from'), _parse_ymd(to, 'to')))
        if first and last and last < first:
            raise HTTPException(400, 'to must be on or after from')
        at = {**({'$gte': first} if first else {}), **({'$lt': last + timedelta(days=1)} if last else {})}
        q = {'action': {'$in': ['auth.login', 'auth.login_failed']}, **({'created_at': at} if at else {})}
        logs = await db.audit_logs.find(q, {'_id': 0}).sort('created_at', -1).to_list(None)
        logs = await audit_trail.old_rows(db, {'id': '', 'role': 'admin'}, logs)      # patients as numbers
        rows = [[_day_words(r.get('created_at'), time=True), r.get('user_name'), r.get('role'),
                 r.get('action'), r.get('status'), r.get('ip')] for r in logs]
        return ['time', 'user', 'role', 'action', 'status', 'ip'], rows
    # trial-summary
    trials = await db.trials.find({}, {'_id': 0}).to_list(None)
    rows = []
    for agg in await _trials_aggregates(trials):
        rows.append([agg['protocol_id'], agg['title'], agg['phase'], agg['status'],
                     agg['patients'], agg['visits']['completed'], agg['visits']['missed']])
    return ['protocol', 'title', 'phase', 'status', 'enrolled',
            'visits_completed', 'visits_missed'], rows


def _day_words(at, time: bool = False) -> str:
    """'25 Dec 2026' (or '25 Dec 2026, 18:01') by the reader's own clock."""
    if not isinstance(at, datetime):
        return str(at or '')[:10]
    at = (at if at.tzinfo else at.replace(tzinfo=timezone.utc)).astimezone(local_day.now().tzinfo)
    return f"{at.day} {at:%b %Y}" + (f', {at:%H:%M}' if time else '')


def _report_bytes(
        title: str, headers: List[str], rows: List[List], fmt: str, foot: str) -> tuple[bytes, str, str]:
    if fmt == 'xlsx':
        from openpyxl import Workbook
        from openpyxl.styles import Alignment, Font, PatternFill

        output = io.BytesIO()
        workbook = Workbook()
        sheet = workbook.active
        sheet.title = 'Report'
        sheet.append(headers)
        for cell in sheet[1]:
            cell.font = Font(bold=True, color='FFFFFF')
            cell.fill = PatternFill('solid', fgColor='A6213F')
            cell.alignment = Alignment(horizontal='center')
        for row in rows:
            sheet.append(['' if value is None else value for value in row])
        sheet.freeze_panes = 'A2'
        for column in sheet.columns:
            values = [str(cell.value or '') for cell in column]
            width = min(max(max((len(value) for value in values), default=8) + 2, 10), 42)
            sheet.column_dimensions[column[0].column_letter].width = width
        about = workbook.create_sheet('About')
        about.append([title])
        about.append([foot])
        about.column_dimensions['A'].width = 90
        workbook.save(output)
        return (
            output.getvalue(),
            'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet',
            'xlsx',
        )

    from reportlab.lib import colors
    from reportlab.lib.pagesizes import A4, landscape
    from reportlab.lib.styles import ParagraphStyle, getSampleStyleSheet
    from reportlab.lib.units import mm
    from reportlab.platypus import Paragraph, SimpleDocTemplate, Spacer, Table, TableStyle

    output = io.BytesIO()
    document = SimpleDocTemplate(
        output, pagesize=landscape(A4),
        rightMargin=10 * mm, leftMargin=10 * mm,
        topMargin=10 * mm, bottomMargin=pdf_pages.ROOM,
        title=title,
    )
    styles = getSampleStyleSheet()
    # Every cell wraps inside its own column, and a column is as wide as its texts need.
    cell = ParagraphStyle('cell', fontName='Helvetica', fontSize=7, leading=8.5)
    head = ParagraphStyle('head', parent=cell, fontName='Helvetica-Bold', textColor=colors.white)
    texts = [['' if value is None else str(value) for value in row] for row in rows]
    heads = [header.replace('_', ' ').capitalize() for header in headers]
    table_data = [[Paragraph(escape(text), head) for text in heads]] + [
        [Paragraph(escape(text), cell) for text in row] for row in texts]
    needs = [min(max(8, len(name), *(len(row[n]) for row in texts)), 40) for n, name in enumerate(heads)]
    column_width = (landscape(A4)[0] - 20 * mm) / max(sum(needs), 1)
    table = Table(
        table_data,
        repeatRows=1,
        colWidths=[column_width * need for need in needs],
    )
    table.setStyle(TableStyle([
        ('BACKGROUND', (0, 0), (-1, 0), colors.HexColor('#A6213F')),
        ('GRID', (0, 0), (-1, -1), 0.25, colors.HexColor('#E6D6C5')),
        ('VALIGN', (0, 0), (-1, -1), 'TOP'),
        ('ROWBACKGROUNDS', (0, 1), (-1, -1), [
            colors.white, colors.HexColor('#FEFAF1')]),
        ('LEFTPADDING', (0, 0), (-1, -1), 3),
        ('RIGHTPADDING', (0, 0), (-1, -1), 3),
    ]))
    document.build([
        Paragraph(title, styles['Title']),
        Spacer(1, 5 * mm),
        table,
    ])
    return pdf_pages.stamp(output.getvalue(), foot), 'application/pdf', 'pdf'


def _patients_in(rows: List[List]) -> List[str]:
    """The patient numbers in a report, where a patient stands as "Patient <number>"."""
    return sorted({cell[8:] for row in rows for cell in row if isinstance(cell, str) and cell.startswith('Patient ') and len(cell) > 8})


@router.post('/reports/generate')
async def admin_generate_report(body: ReportGenerateIn, admin=Depends(current_user)):
    why = downloads.check(body.why) if body.type in REPORTS_OF_PATIENTS else None
    headers, rows = await _report_rows(body.type, body.from_, body.to)
    n = now()
    title = f"{body.type.replace('-', ' ').title()} report"
    # A long list takes a while to draw, so other people's requests must not wait for it.
    data, content_type, extension = await run_in_threadpool(
        _report_bytes, title, headers, rows, body.format, pdf_pages.foot(admin, [title], (), downloads.purpose(why) if why else ''))
    key = f'reports/{uuid.uuid4()}.{extension}'
    await file_storage.get_storage().save(key, data, content_type)
    doc = {
        'id': str(uuid.uuid4()), 'type': body.type,
        'name': f"{body.type}-{n.strftime('%Y%m%d-%H%M%S')}.{extension}",
        'format': extension, 'content_type': content_type,
        'key': key, 'size': len(data), 'rows': len(rows),
        'params': {'from': body.from_, 'to': body.to}, **({'why': why, 'patients': _patients_in(rows)} if why else {}),
        'created_by': admin['id'], 'created_by_name': admin['full_name'],
        'created_at': n,
    }
    await db.admin_reports.insert_one(doc)
    await write_audit(admin, 'admin.report_generate',
                      f"Generated {body.type} {extension.upper()} report ({len(rows)} rows)",
                      target_id=doc['id'])
    return {**serialize(doc), 'download_url': f"/api/admin/reports/{doc['id']}/download"}


@router.get('/reports/recent')
async def admin_recent_reports():
    rows = await db.admin_reports.find({'$nor': [{'type': {'$in': list(REPORTS_OF_PATIENTS)}, 'why': None}]}, {'_id': 0, 'patients': 0}).sort('created_at', -1).to_list(20)
    for r in rows:
        r['download_url'] = f"/api/admin/reports/{r['id']}/download"
    return rows


@router.get('/reports/{report_id}/download')
async def admin_download_report(report_id: str, admin=Depends(current_user)):
    rep = await _find_or_404(db.admin_reports, report_id, 'Report')
    try:
        data, _ct = await file_storage.get_storage().open(rep['key'])
    except FileNotFoundError:
        raise HTTPException(404, 'Report file is missing')
    if rep.get('type') in REPORTS_OF_PATIENTS:
        if not rep.get('why'):
            raise HTTPException(410, 'This report is from an older version. Please make it again.')
        await downloads.keep(db, admin, rep['why'], file=REPORTS_OF_PATIENTS[rep['type']], form='Excel' if rep['format'] == 'xlsx' else 'PDF',
                             patients=rep.get('patients') or [], trials=[])
    await write_audit(admin, 'admin.report_download',
                      f"Downloaded report {rep.get('name')}", target_id=report_id)
    return Response(content=data, media_type=rep.get('content_type') or (
                        'application/pdf' if rep.get('format') == 'pdf'
                        else 'application/vnd.openxmlformats-officedocument.spreadsheetml.sheet'),
                    headers={'Content-Disposition':
                             f"attachment; filename=\"{rep.get('name', 'report')}\""})


# ═════════════════════════════════════════════════════════════════════════════
# ADMIN-STAFF DELEGATIONS
# ═════════════════════════════════════════════════════════════════════════════
DELEGATION_TASKS = ('user_management', 'support_tickets', 'invitations', 'master_data',
                    'notifications', 'reports', 'audit_review')
DelegationTask = Literal['user_management', 'support_tickets', 'invitations', 'master_data',
                         'notifications', 'reports', 'audit_review']


class DelegationIn(BaseModel):
    user_id: str
    tasks: List[DelegationTask] = Field(min_length=1)
    reason: str = Field(min_length=20)


class DelegationPatch(BaseModel):
    tasks: Optional[List[DelegationTask]] = Field(None, min_length=1)
    reason: Optional[str] = Field(None, min_length=20)


@router.get('/delegations')
async def admin_list_delegations(status: Optional[str] = None):
    q: Dict = {}
    if status:
        q['status'] = status
    return await db.admin_delegations.find(q, {'_id': 0}).sort('delegatedDate', -1).to_list(200)


@router.post('/delegations')
async def admin_create_delegation(body: DelegationIn, admin=Depends(current_user)):
    target = await db.users.find_one({'id': body.user_id}, USER_PROJECTION)
    if not target:
        raise HTTPException(404, 'User not found')
    if target['role'] == 'patient':
        raise HTTPException(400, 'Admin tasks cannot be delegated to a patient account')
    existing = await db.admin_delegations.find_one(
        {'user_id': body.user_id, 'status': {'$in': ['active', 'suspended']}})
    if existing:
        raise HTTPException(400, 'This user already has a delegation — edit it instead')
    doc = {
        'id': str(uuid.uuid4()), 'user_id': target['id'],
        'name': target.get('full_name', ''), 'email': target.get('email', ''),
        'tasks': sorted(set(body.tasks)), 'status': 'active', 'reason': body.reason,
        'delegated_by': admin['id'], 'delegatedDate': now(), 'lastActive': None,
    }
    await db.admin_delegations.insert_one(doc)
    await write_audit(admin, 'admin.delegation_create',
                      f"Delegated {', '.join(doc['tasks'])} to {doc['email']} — {body.reason}",
                      target_id=doc['id'])
    return serialize({**doc})


@router.patch('/delegations/{delegation_id}')
async def admin_patch_delegation(delegation_id: str, body: DelegationPatch,
                                 admin=Depends(current_user)):
    d = await _find_or_404(db.admin_delegations, delegation_id, 'Delegation')
    if d.get('status') == 'revoked':
        raise HTTPException(400, 'A revoked delegation cannot be edited')
    updates = body.model_dump(exclude_none=True)
    if not updates:
        return d
    if 'tasks' in updates:
        updates['tasks'] = sorted(set(updates['tasks']))
    updates['updated_at'] = now()
    await db.admin_delegations.update_one({'id': delegation_id}, {'$set': updates})
    await write_audit(admin, 'admin.delegation_update',
                      f"Updated delegation for {d.get('email')}",
                      target_id=delegation_id,
                      changes={k: v for k, v in updates.items() if k != 'updated_at'})
    return await db.admin_delegations.find_one({'id': delegation_id}, {'_id': 0})


@router.post('/delegations/{delegation_id}/suspend')
async def admin_suspend_delegation(delegation_id: str, admin=Depends(current_user)):
    d = await _find_or_404(db.admin_delegations, delegation_id, 'Delegation')
    if d.get('status') != 'active':
        raise HTTPException(400, 'Only an active delegation can be suspended')
    await db.admin_delegations.update_one(
        {'id': delegation_id}, {'$set': {'status': 'suspended', 'suspended_at': now()}})
    await write_audit(admin, 'admin.delegation_suspend',
                      f"Suspended delegation for {d.get('email')}", target_id=delegation_id)
    return {'ok': True, 'id': delegation_id, 'status': 'suspended'}


@router.delete('/delegations/{delegation_id}')
async def admin_revoke_delegation(delegation_id: str, admin=Depends(current_user)):
    d = await _find_or_404(db.admin_delegations, delegation_id, 'Delegation')
    if d.get('status') == 'revoked':
        raise HTTPException(400, 'This delegation is already revoked')
    # Revocation keeps the record (regulated audit trail) — never a hard delete.
    await db.admin_delegations.update_one(
        {'id': delegation_id}, {'$set': {'status': 'revoked', 'revoked_at': now()}})
    await write_audit(admin, 'admin.delegation_revoke',
                      f"Revoked delegation for {d.get('email')}", target_id=delegation_id)
    return {'ok': True, 'id': delegation_id, 'status': 'revoked'}


# ═════════════════════════════════════════════════════════════════════════════
# EMERGENCY ACCESS (Break-The-Glass): request → senior approval → 2h session
# ═════════════════════════════════════════════════════════════════════════════
BTG_SESSION_HOURS = 2


class EmergencyRequestIn(BaseModel):
    reason_category: Literal['patient_safety', 'regulatory_audit', 'data_correction',
                             'incident_investigation', 'other']
    reason_text: str = Field(min_length=10)
    trial_id: Optional[str] = None


class EmergencyDenyIn(BaseModel):
    reason: Optional[str] = ''


@router.post('/emergency/requests')
async def btg_create_request(body: EmergencyRequestIn, admin=Depends(current_user)):
    if await _active_btg_session(admin['id']):
        raise HTTPException(409, 'You already have emergency access. End it before you ask again.')
    if await db.emergency_requests.find_one({'requested_by': admin['id'], 'status': 'pending'}, {'_id': 1}):
        raise HTTPException(409, 'Your last request is still waiting for approval. Cancel it before you ask again.')
    doc = {
        'id': str(uuid.uuid4()), 'requested_by': admin['id'],
        'requester_name': admin['full_name'], 'reason_category': body.reason_category,
        'reason_text': body.reason_text, 'trial_id': body.trial_id,
        'status': 'pending', 'created_at': now(), 'session_id': None,
    }
    await db.emergency_requests.insert_one(doc)
    await write_audit(admin, 'emergency.request',
                      f"Requested break-the-glass access ({body.reason_category}) — "
                      f"{body.reason_text}", category='emergency', target_id=doc['id'])
    return serialize({**doc})


@router.get('/emergency/requests')
async def btg_list_requests(
        status: Optional[str] = 'pending', admin=Depends(current_user)):
    if status and status not in ('pending', 'approved', 'denied'):
        raise HTTPException(400, 'Invalid emergency-request status')
    q: Dict = {}
    if status:
        q['status'] = status
    rows = await db.emergency_requests.find(
        q, {'_id': 0}).sort('created_at', -1).to_list(500)
    return [serialize({
        **row,
        'can_action': (
            row.get('status') == 'pending'
            and row.get('requested_by') != admin['id']
        ),
        'is_own_request': row.get('requested_by') == admin['id'],
    }) for row in rows]


@router.get('/emergency/current')
async def btg_current(admin=Depends(current_user)):
    """The caller's running session, or else the request still waiting for approval, so leaving the page loses neither."""
    session = await _active_btg_session(admin['id'])
    q = {'id': session['request_id']} if session else {'requested_by': admin['id'], 'status': 'pending'}
    request = await db.emergency_requests.find_one(q, {'_id': 0}, sort=[('created_at', -1)])
    return {'request': request, 'session': session}


@router.post('/emergency/requests/{request_id}/cancel')
async def btg_cancel_request(request_id: str, admin=Depends(current_user)):
    """The person who asked takes the request back while nobody has answered it."""
    req = await _find_or_404(db.emergency_requests, request_id, 'Emergency request')
    if req.get('requested_by') != admin['id']:
        raise HTTPException(403, 'Only the person who asked can cancel this request')
    done = await db.emergency_requests.update_one(
        {'id': request_id, 'status': 'pending'}, {'$set': {'status': 'cancelled', 'cancelled_at': now()}})
    if not done.modified_count:
        raise HTTPException(400, f"This request is already {req.get('status')}")
    await write_audit(admin, 'emergency.cancel', 'Cancelled their own break-the-glass request',
                      category='emergency', target_id=request_id)
    return {'ok': True, 'id': request_id, 'status': 'cancelled'}


@router.get('/emergency/requests/{request_id}')
async def btg_get_request(request_id: str):
    req = await _find_or_404(db.emergency_requests, request_id, 'Emergency request')
    session = None
    if req.get('session_id'):
        session = await db.emergency_sessions.find_one({'id': req['session_id']}, {'_id': 0})
        if session and session.get('status') == 'active' and session['expires_at'] <= now():
            await db.emergency_sessions.update_one(
                {'id': session['id']},
                {'$set': {'status': 'expired', 'ended_at': session['expires_at']}})
            session['status'] = 'expired'
    return {**req, 'session': session}


@router.post('/emergency/requests/{request_id}/approve')
async def btg_approve_request(request_id: str, admin=Depends(current_user)):
    """Senior approval: a second admin must approve — never the requester
    (two-person rule). Opens a time-boxed 2h session."""
    req = await _find_or_404(db.emergency_requests, request_id, 'Emergency request')
    if req.get('status') != 'pending':
        raise HTTPException(400, f"This request is already {req.get('status')}")
    if req.get('requested_by') == admin['id']:
        raise HTTPException(403, 'You cannot approve your own emergency-access request')
    if await _active_btg_session(req['requested_by']):
        raise HTTPException(409, 'This person already has emergency access. Their request can be approved when it has ended.')
    n = now()
    session = {
        'id': str(uuid.uuid4()), 'request_id': request_id,
        'user_id': req['requested_by'], 'approved_by': admin['id'],
        'approver_name': admin['full_name'], 'status': 'active',
        'started_at': n, 'expires_at': n + timedelta(hours=BTG_SESSION_HOURS),
    }
    approved = await db.emergency_requests.update_one({'id': request_id, 'status': 'pending'}, {'$set': {
        'status': 'approved', 'approved_by': admin['id'], 'approved_at': n,
        'session_id': session['id']}})
    if not approved.modified_count:      # two admins pressed Approve together
        raise HTTPException(400, 'This request was already answered')
    await db.emergency_sessions.insert_one(session)
    await write_audit(admin, 'emergency.approve',
                      f"Approved break-the-glass request by {req.get('requester_name')} "
                      f"— session expires {iso(session['expires_at'])}",
                      category='emergency', target_id=request_id,
                      btg_session_id=session['id'])
    return {'ok': True, 'request_id': request_id, 'session': serialize({**session})}


@router.post('/emergency/requests/{request_id}/deny')
async def btg_deny_request(request_id: str, body: EmergencyDenyIn, admin=Depends(current_user)):
    req = await _find_or_404(db.emergency_requests, request_id, 'Emergency request')
    if req.get('status') != 'pending':
        raise HTTPException(400, f"This request is already {req.get('status')}")
    if req.get('requested_by') == admin['id']:
        raise HTTPException(403, 'You cannot action your own emergency-access request')
    await db.emergency_requests.update_one({'id': request_id}, {'$set': {
        'status': 'denied', 'denied_by': admin['id'], 'denied_at': now(),
        'deny_reason': body.reason or ''}})
    await write_audit(admin, 'emergency.deny',
                      f"Denied break-the-glass request by {req.get('requester_name')}"
                      + (f" — {body.reason}" if body.reason else ''),
                      category='emergency', target_id=request_id)
    return {'ok': True, 'request_id': request_id, 'status': 'denied'}


@router.post('/emergency/sessions/{session_id}/end')
async def btg_end_session(session_id: str, admin=Depends(current_user)):
    s = await _find_or_404(db.emergency_sessions, session_id, 'Emergency session')
    if s.get('status') != 'active':
        raise HTTPException(400, f"This session is already {s.get('status')}")
    # All of this person's: two could be open before 2026-12-27, and "End" must leave none.
    await db.emergency_sessions.update_many({'user_id': s['user_id'], 'status': 'active'}, {'$set': {
        'status': 'ended', 'ended_at': now(), 'ended_by': admin['id']}})
    await write_audit(admin, 'emergency.end',
                      'Ended break-the-glass session', category='emergency',
                      target_id=session_id, btg_session_id=session_id)
    return {'ok': True, 'id': session_id, 'status': 'ended'}


@router.get('/emergency/sessions/{session_id}/log')
async def btg_session_log(session_id: str):
    """Every audited action tied to this session (unmasked reads, approve, end)."""
    await _find_or_404(db.emergency_sessions, session_id, 'Emergency session')
    return await db.audit_logs.find({'btg_session_id': session_id}, {'_id': 0}) \
        .sort('created_at', 1).to_list(1000)


# ═════════════════════════════════════════════════════════════════════════════
# MESSAGES (admin broadcasts → fan out to the notifications collection)
# ═════════════════════════════════════════════════════════════════════════════
class BroadcastIn(BaseModel):
    type: Literal['general', 'compliance', 'system', 'targeted', 'urgent'] = 'general'
    subject: str = Field(min_length=1, max_length=120)
    body: str = Field(min_length=1, max_length=2000)
    target: str = 'all'
    allowReplies: bool = True
    scheduleAt: Optional[str] = None


class ReplyRespondIn(BaseModel):
    text: str = Field(min_length=1)


async def _resolve_recipient_ids(target: str) -> List[str]:
    """Who gets a message to ``target``: only people who can still sign in."""
    ids = await _matching_ids(target)
    away = set(await db.users.distinct('id', {'$or': [{'status': {'$in': NOT_WORKING}}, {'org_suspended': True}]}))
    return [i for i in ids if i not in away]


async def _matching_ids(target: str) -> List[str]:
    """Resolve a broadcast target expression to user ids WITHOUT sending.
    Forms: all | role:<role> | org:<name> | site:<name> | entity:<orgType> |
    trial:<trial_id> | user:<user_id>."""
    target = (target or 'all').strip()
    if target == 'all':
        rows = await db.users.find({}, {'_id': 0, 'id': 1}).to_list(None)
        return [r['id'] for r in rows]
    if ':' not in target:
        raise HTTPException(400, 'Invalid target — expected "all" or "<kind>:<value>"')
    kind, value = target.split(':', 1)
    kind, value = kind.strip().lower(), value.strip()
    if not value:
        raise HTTPException(400, 'Target value is required')
    if kind == 'role':
        rows = await db.users.find({'role': value}, {'_id': 0, 'id': 1}).to_list(None)
        return [r['id'] for r in rows]
    if kind in ('org', 'site'):
        rows = await db.users.find({'organization': value}, {'_id': 0, 'id': 1}).to_list(None)
        return [r['id'] for r in rows]
    if kind == 'entity':
        if value not in ORG_TYPES:
            raise HTTPException(400, f'Unknown entity type "{value}"')
        orgs = await db.organizations.find({'type': value, 'status': {'$ne': 'merged'}}, {'_id': 0, 'name': 1}).to_list(2000)
        names = [o['name'] for o in orgs]
        rows = await db.users.find({'organization': {'$in': names}},
                                   {'_id': 0, 'id': 1}).to_list(None)
        return [r['id'] for r in rows]
    if kind == 'trial':
        trial = await db.trials.find_one({'id': value}, {'_id': 0})
        if not trial:
            raise HTTPException(404, 'Trial not found')
        ids = set()
        if trial.get('created_by'):
            ids.add(trial['created_by'])
        async for p in db.patients.find({'trial_id': value}, {'_id': 0}):
            for k in ('user_id', 'pi_id', 'crc_id'):
                if p.get(k):
                    ids.add(p[k])
        # The PIs and study staff who have no patients there yet.
        pis = [trial_access.site_pi(site, value) for site in await db.org_sites.find({'trial_ids': value}, {'_id': 0}).to_list(None)]
        ids |= {pi['user_id'] for pi in pis if pi.get('user_id')}
        ids |= set(await db.users.distinct('id', {'role': 'pi', 'email': {'$in': [
            pi['pi_email'] for pi in pis if pi.get('pi_email') and not pi.get('user_id')]}}))
        ids |= set(await db.invitations.distinct('accepted_user_id', {'trial_id': value, 'status': 'accepted'}))
        ids |= set(await db.trial_shares.distinct('user_id', {'trial_id': value}))
        ids |= set(await db.trial_team.distinct('user_id', {'trial_id': value}))
        return sorted(await db.users.distinct('id', {'id': {'$in': [i for i in ids if i]}}))
    if kind == 'user':
        u = await db.users.find_one({'id': value}, {'_id': 0, 'id': 1})
        if not u:
            raise HTTPException(404, 'Target user not found')
        return [value]
    raise HTTPException(400, f'Unknown target kind "{kind}"')


@router.get('/messages/recipient-count')
async def broadcast_recipient_count(target: str = 'all'):
    """Recipient preview: resolves the audience WITHOUT sending anything."""
    ids = await _resolve_recipient_ids(target)
    return {'target': target, 'count': len(ids)}


@router.get('/messages/targets')
async def broadcast_targets(kind: Literal['org', 'site', 'trial', 'user'], q: str = '', limit: int = Query(20, ge=1, le=50)):
    """Organizations, trials or people to pick from, so no id is typed by hand. Patients are listed as on the Users page."""
    rx = {'$regex': re.escape(q.strip()), '$options': 'i'}
    if kind in ('org', 'site'):
        query = {'status': {'$ne': 'merged'}, 'name': rx, **({'type': 'site'} if kind == 'site' else {})}
        rows = await db.organizations.find(query, {'_id': 0, 'name': 1, 'type': 1}).sort('name', 1).to_list(limit)
        return [{'value': r['name'], 'label': r['name'], 'sub': (r.get('type') or '').upper()} for r in rows]
    if kind == 'trial':
        rows = await db.trials.find({'$or': [{'protocol_id': rx}, {'title': rx}]},
                                    {'_id': 0, 'id': 1, 'protocol_id': 1, 'title': 1}).sort('protocol_id', 1).to_list(limit)
        return [{'value': r['id'], 'label': r.get('protocol_id') or r.get('title') or 'Trial',
                 'sub': r.get('title') or '' if r.get('protocol_id') else ''} for r in rows]
    # A patient is never found by name or email: that would tell the admin who takes part in a study.
    rows = await db.users.find({'role': {'$ne': 'patient'}, '$or': [{'full_name': rx}, {'email': rx}, {'organization': rx}]},
                               {'_id': 0, 'id': 1, 'full_name': 1, 'email': 1, 'role': 1, 'organization': 1}) \
        .sort('full_name', 1).to_list(limit)
    return [{'value': r['id'], 'label': r.get('full_name') or r.get('email') or 'No name',
             'sub': ' · '.join(x for x in ((r.get('role') or '').upper(), r.get('organization'), r.get('email')) if x)} for r in rows]


@router.post('/messages')
async def create_broadcast(body: BroadcastIn, admin=Depends(current_user)):
    recipient_ids = await _resolve_recipient_ids(body.target)
    if not recipient_ids:
        raise HTTPException(400, 'Nobody matches this choice, so nothing was sent. Choose who gets the message.')
    n = now()
    schedule_at = None
    if body.scheduleAt:
        try:
            schedule_at = datetime.fromisoformat(body.scheduleAt.replace('Z', '+00:00'))
            if schedule_at.tzinfo is None:
                schedule_at = schedule_at.replace(tzinfo=timezone.utc)
        except ValueError:
            raise HTTPException(400, 'scheduleAt must be an ISO-8601 timestamp')
    doc = {
        'id': str(uuid.uuid4()), 'type': body.type, 'subject': body.subject,
        'body': body.body, 'target': body.target, 'allowReplies': body.allowReplies,
        'scheduleAt': schedule_at, 'created_by': admin['id'],
        'created_by_name': admin['full_name'], 'created_at': n,
        'recipients_count': len(recipient_ids),
    }
    if schedule_at and schedule_at > n:
        doc.update({'status': 'scheduled', 'sent_at': None})
        await db.broadcast_messages.insert_one(doc)
        await write_audit(admin, 'admin.broadcast_schedule',
                          f"Scheduled broadcast \"{body.subject}\" to {len(recipient_ids)} "
                          f"recipients at {iso(schedule_at)}", target_id=doc['id'])
        return serialize({**doc})
    doc.update({'status': 'sent', 'sent_at': n})
    await db.broadcast_messages.insert_one(doc)
    if recipient_ids:
        await _store_broadcast(doc, recipient_ids, n)
        await db.broadcast_messages.update_one({'id': doc['id']}, {'$set': {'push_state': 'waiting'}})
        _ring_soon(doc['id'])
    await write_audit(admin, 'admin.broadcast_send',
                      f"Sent broadcast \"{body.subject}\" to {len(recipient_ids)} recipients "
                      f"(target {body.target})", target_id=doc['id'])
    return serialize({**doc})


@router.get('/messages')
async def list_broadcasts(box: str = 'sent'):
    q: Dict = {}
    if box == 'sent':
        q['status'] = {'$in': ['sent', 'scheduled', 'cancelled', 'failed']}
    rows = await db.broadcast_messages.find(q, {'_id': 0}).sort('created_at', -1).to_list(200)
    for b in rows:
        total = b.get('recipients_count', 0)
        read = await db.notifications.count_documents(
            {'broadcast_id': b['id'], 'read': True}) if total else 0
        replies = await db.broadcast_replies.count_documents({'broadcast_id': b['id']})
        b['read_count'] = read
        b['replies_count'] = replies
    return rows


@router.post('/messages/{message_id}/cancel')
async def cancel_broadcast(message_id: str, admin=Depends(current_user)):
    """Stop a message that waits for its time. One already claimed by the worker is on its way."""
    message = await _find_or_404(db.broadcast_messages, message_id, 'Message')
    done = await db.broadcast_messages.update_one({'id': message_id, 'status': 'scheduled'}, {
        '$set': {'status': 'cancelled', 'cancelled_at': now(), 'cancelled_by': admin['id']}})
    if not done.modified_count:
        raise HTTPException(409, 'This message has already been sent' if message.get('status') != 'cancelled' else 'This message is already cancelled')
    await write_audit(admin, 'admin.broadcast_cancel', f"Cancelled scheduled broadcast \"{message.get('subject')}\"", target_id=message_id)
    return {'ok': True, 'id': message_id, 'status': 'cancelled'}


@router.get('/messages/{message_id}/replies')
async def broadcast_replies(message_id: str):
    await _find_or_404(db.broadcast_messages, message_id, 'Broadcast')
    return await db.broadcast_replies.find({'broadcast_id': message_id}, {'_id': 0}) \
        .sort('created_at', 1).to_list(500)


@router.post('/messages/replies/{reply_id}/respond')
async def broadcast_reply_respond(reply_id: str, body: ReplyRespondIn,
                                  admin=Depends(current_user)):
    reply = await _find_or_404(db.broadcast_replies, reply_id, 'Reply')
    response = {'by': admin['full_name'], 'by_id': admin['id'], 'at': now(),
                'text': body.text}
    await db.broadcast_replies.update_one({'id': reply_id}, {
        '$push': {'responses': response}, '$set': {'status': 'responded'}})
    if reply.get('user_id'):
        await db.notifications.insert_one({
            'id': str(uuid.uuid4()), 'user_id': reply['user_id'],
            'title': 'Reply from the MTB admin team', 'body': body.text,
            'kind': 'broadcast', 'read': False, 'created_at': now()})
    await write_audit(admin, 'admin.broadcast_respond',
                      'Responded to a broadcast reply', target_id=reply_id)
    return {'ok': True, 'id': reply_id, 'status': 'responded'}


@router.post('/messages/replies/{reply_id}/resolve')
async def broadcast_reply_resolve(reply_id: str, admin=Depends(current_user)):
    await _find_or_404(db.broadcast_replies, reply_id, 'Reply')
    await db.broadcast_replies.update_one({'id': reply_id}, {'$set': {
        'status': 'resolved', 'resolved_at': now(), 'resolved_by': admin['id']}})
    await write_audit(admin, 'admin.broadcast_resolve',
                      'Resolved a broadcast reply thread', target_id=reply_id)
    return {'ok': True, 'id': reply_id, 'status': 'resolved'}


# ── Scheduled-broadcast delivery worker ──────────────────────────────────────
# Scheduled broadcasts are stored with status='scheduled' and delivered by this
# worker when scheduleAt comes due. Delivery is exactly-once under concurrency
# and restarts:
#   * a broadcast is CLAIMED atomically (scheduled → sending) so two workers
#     can never both deliver it;
#   * fan-out is idempotent — any partial notification/delivery rows from a
#     crashed attempt are removed for that broadcast before re-inserting;
#   * a 'sending' row whose claim is older than the stale window is re-claimed,
#     so a crash mid-fan-out self-heals instead of stranding the broadcast.
BROADCAST_WORKER_INTERVAL_SEC = int(os.environ.get('BROADCAST_WORKER_INTERVAL_SEC', '30'))
BROADCAST_CLAIM_STALE_SEC = int(os.environ.get('BROADCAST_CLAIM_STALE_SEC', '300'))

_worker_log = logging.getLogger('broadcast_worker')


async def _store_broadcast(doc: dict, recipient_ids: List[str], at: datetime) -> None:
    """The message in everyone's Notifications, and one delivery row each: ``Push``/``Pending`` for people whose phone will
    ring (``ring_broadcasts`` settles it), ``In-app``/``Delivered`` for those without a registered phone or with alerts off."""
    rows = [{'id': str(uuid.uuid4()), 'user_id': uid, 'title': doc['subject'], 'body': doc['body'], 'kind': 'broadcast',
             'code': 'B1', 'broadcast_id': doc['id'], 'read': False, 'created_at': at,
             'urgent': doc.get('type') == 'urgent'} for uid in recipient_ids]
    await db.notifications.insert_many(rows)
    rings = set()
    if push_service.enabled():
        rings = {t['user_id'] for t in await db.push_tokens.find(
            {'user_id': {'$in': recipient_ids}}, {'_id': 0, 'user_id': 1, 'token': 1}).to_list(None)
            if push_service.valid_token(t.get('token'))}
        prefs = {p['user_id']: p for p in await db.preferences.find({'user_id': {'$in': list(rings)}}, {'_id': 0}).to_list(None)}
        rings = {uid for uid in rings if notify_service.push_wanted(prefs.get(uid) or {}, 'B1', doc.get('type') == 'urgent')}
    await db.notification_deliveries.insert_many([{
        'id': str(uuid.uuid4()), 'type': 'broadcast', 'channel': 'Push' if row['user_id'] in rings else 'In-app',
        'recipient': row['user_id'], 'message': doc['subject'], 'status': 'Pending' if row['user_id'] in rings else 'Delivered',
        'sentAt': at, 'deliveredAt': None if row['user_id'] in rings else at, 'error': '',
        'broadcast_id': doc['id'], 'notification_id': row['id'],
    } for row in rows])


_ringing: set = set()


def _ring_soon(broadcast_id: str) -> None:
    """Ring the phones beside the answer: a message to everyone must not keep the admin waiting."""
    async def run():
        try:
            await ring_broadcasts(broadcast_id)
        except Exception:
            _worker_log.exception('Phone alerts of broadcast %s failed; the worker tries again', broadcast_id)
            await _broadcast_failed({'id': broadcast_id}, 'The phone alerts of an MTB message could not be sent. They are tried again.')
    task = asyncio.create_task(run())
    _ringing.add(task)                           # a task nobody holds may be dropped half-way
    task.add_done_callback(_ringing.discard)


async def ring_broadcasts(only_id: Optional[str] = None) -> int:
    """Send the waiting phone alerts of admin messages, day or night (owner, 2026-12-25: they do not wait for 7 am), and
    write what really happened on their delivery rows. A claim keeps two servers from ringing the same phones; one that
    died is taken over after ``BROADCAST_CLAIM_STALE_SEC``. Returns how many people's phones were reached."""
    reached = 0
    while True:
        n, claim = now(), str(uuid.uuid4())
        query: Dict = {'status': 'sent', '$or': [
            {'push_state': 'waiting'},
            {'push_state': 'sending', 'push_claimed_at': {'$lte': n - timedelta(seconds=BROADCAST_CLAIM_STALE_SEC)}}]}
        if only_id:
            query['id'] = only_id
        doc = await db.broadcast_messages.find_one_and_update(
            query, {'$set': {'push_state': 'sending', 'push_claim': claim, 'push_claimed_at': n}},
            projection={'_id': 0}, return_document=ReturnDocument.AFTER)
        if not doc:
            return reached
        while True:
            rows = await db.notification_deliveries.find(
                {'broadcast_id': doc['id'], 'channel': 'Push', 'status': 'Pending'}, {'_id': 0}).to_list(100)
            if not rows:
                break
            reached += await _ring(doc, rows)
            await db.broadcast_messages.update_one({'id': doc['id'], 'push_claim': claim}, {'$set': {'push_claimed_at': now()}})
        await db.broadcast_messages.update_one({'id': doc['id'], 'push_claim': claim}, {'$set': {'push_state': 'done'}})
        await system_alerts.works_if_open(db, f"broadcast:{doc['id']}")


async def _ring(doc: dict, rows: List[dict]) -> int:
    urgent = doc.get('type') == 'urgent'
    owner = {t['token']: t['user_id'] for t in await db.push_tokens.find(
        {'user_id': {'$in': [r['recipient'] for r in rows]}}, {'_id': 0, 'user_id': 1, 'token': 1}).to_list(None)
        if push_service.valid_token(t.get('token'))}
    notice = {r['recipient']: r.get('notification_id') for r in rows}
    # The lock screen shows the subject only; a tap opens Notifications.
    results = await run_in_threadpool(push_service.send, [push_service.message(
        token, doc['subject'], 'Open the app to read it.',
        {'notificationId': notice[uid], 'route': '/(app)/notifications', 'params': {}, 'code': 'B1'},
        high=urgent, channel='urgent' if urgent else 'default') for token, uid in owner.items()])
    ok = {owner[r['token']] for r in results if r['ok']}
    why = {owner[r['token']]: 'The app is no longer on this phone' if r['dead'] else r['error'] for r in results if not r['ok']}
    dead = [r['token'] for r in results if r['dead']]
    if dead:
        await db.push_tokens.delete_many({'token': {'$in': dead}})
    done = now()
    for r in rows:
        uid = r['recipient']
        await db.notification_deliveries.update_one({'id': r['id']}, {'$set': (
            {'status': 'Delivered', 'deliveredAt': done, 'error': ''} if uid in ok else
            {'status': 'Failed', 'error': why.get(uid) or 'No phone is registered any more'})})
    return len(ok & set(notice))


async def _broadcast_failed(doc: dict, what: str) -> None:
    await system_alerts.failed(db, f"broadcast:{doc['id']}", 'MTB message', what, place={'route': '/(app)/admin/messages', 'params': {}})


async def _nobody_left(doc: dict) -> int:
    """A scheduled message whose people are gone by its time: it is not called sent, and the admin who wrote it hears it."""
    await db.broadcast_messages.update_one({'id': doc['id']}, {'$set': {
        'status': 'failed', 'recipients_count': 0, 'error': 'Nobody matches the chosen recipients any more'}})
    await notify_service.deliver(
        db, doc.get('created_by'), code='S22', kind='system', title='Message not sent',
        body=f"Your scheduled message \"{doc['subject']}\" was not sent: nobody matches the chosen recipients any more.",
        key=f"S22:broadcast-failed:{doc['id']}", route='/(app)/admin/messages')
    return 0


async def _fan_out_broadcast(doc: dict) -> int:
    """Deliver one claimed broadcast. Safe to re-run for the same broadcast."""
    try:
        recipient_ids = await _resolve_recipient_ids(doc.get('target') or 'all')
    except HTTPException:                        # the trial or person it was for is gone
        recipient_ids = []
    if not recipient_ids:
        return await _nobody_left(doc)
    sent_at = now()
    # Idempotency: clear any partial rows from an earlier crashed attempt.
    await db.notifications.delete_many({'broadcast_id': doc['id']})
    await db.notification_deliveries.delete_many({'broadcast_id': doc['id']})
    if recipient_ids:
        await _store_broadcast(doc, recipient_ids, sent_at)
    await db.broadcast_messages.update_one({'id': doc['id']}, {'$set': {
        'status': 'sent', 'sent_at': sent_at, 'push_state': 'waiting',
        'recipients_count': len(recipient_ids)}})
    actor = {'id': doc.get('created_by'),
             'full_name': doc.get('created_by_name', 'Platform admin'),
             'role': 'admin'}
    await write_audit(actor, 'admin.broadcast_send',
                      f"Delivered scheduled broadcast \"{doc['subject']}\" to "
                      f"{len(recipient_ids)} recipients (target {doc.get('target')})",
                      target_id=doc['id'], scheduled=True)
    return len(recipient_ids)


async def deliver_due_broadcasts(only_id: Optional[str] = None) -> int:
    """Claim and deliver every due scheduled broadcast. Returns count delivered.
    `only_id` narrows the pass to one broadcast (used by tests)."""
    delivered = 0
    while True:
        n = now()
        stale_before = n - timedelta(seconds=BROADCAST_CLAIM_STALE_SEC)
        due: Dict = {'$or': [
            {'status': 'scheduled', 'scheduleAt': {'$lte': n}},
            # self-heal: re-claim a delivery that crashed mid-fan-out
            {'status': 'sending', 'claimed_at': {'$lte': stale_before}},
        ]}
        if only_id:
            due['id'] = only_id
        doc = await db.broadcast_messages.find_one_and_update(
            due,
            {'$set': {'status': 'sending', 'claimed_at': n}},
            projection={'_id': 0},
            return_document=ReturnDocument.AFTER,
        )
        if not doc:
            return delivered
        try:
            count = await _fan_out_broadcast(doc)
            delivered += 1
            await system_alerts.works(db, f"broadcast:{doc['id']}")
            _ring_soon(doc['id'])
            _worker_log.info('Delivered scheduled broadcast %s to %d recipients',
                             doc['id'], count)
        except Exception:
            # Keep status='sending' with the current claim time — it will be
            # retried after the stale window instead of hot-looping.
            _worker_log.exception('Scheduled broadcast %s delivery failed; '
                                  'will retry after %ss', doc['id'],
                                  BROADCAST_CLAIM_STALE_SEC)
            await _broadcast_failed(doc, f"The MTB message \"{doc.get('subject') or ''}\" could not be sent. It is tried again by itself.")
            return delivered


async def broadcast_worker_loop():
    """Long-running startup task: poll for due scheduled broadcasts."""
    while True:
        await system_alerts.step(db, 'broadcasts', 'Sending MTB messages', deliver_due_broadcasts())
        await system_alerts.step(db, 'broadcast-phones', 'Phone alerts of MTB messages', ring_broadcasts())    # those a restart interrupted
        await asyncio.sleep(BROADCAST_WORKER_INTERVAL_SEC)
