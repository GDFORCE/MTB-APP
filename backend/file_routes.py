"""Routes for what leaves the app as a file, and for the list behind one of them (2026-12-28, owner): why a file was
downloaded (``downloads.py``), the visits that did not go as the protocol asks (``visit_lists.py``) and the number a
hospital has in a trial (``hospital_numbers.py``)."""
from __future__ import annotations

from typing import Optional

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel, Field

import audit_trail
import downloads
import hospital_numbers
import trial_access
import visit_lists
import visit_reasons
from server import (
    ROLE_REPORT_ROLES, _can_access_trial, _role_report_scope, _sponsor_site, _visits_of, current_user, db, require_roles, write_audit,
)

router = APIRouter(prefix='/api')


@router.post('/downloads/why')
async def why_download(body: downloads.Why, user=Depends(current_user)):
    """What a file is for, before a download that is a plain link. The answer's id goes with that link."""
    return {'why': await downloads.ask(db, user, body)}


@router.get('/downloads')
async def list_downloads(before: Optional[str] = None, limit: int = Query(40, ge=1, le=100), user=Depends(current_user)):
    return await downloads.listed(db, user, before, limit)


@router.get('/reports/patients')
async def report_patients(user=Depends(require_roles(*ROLE_REPORT_ROLES))):
    """The patients a person may choose for "Next 30 days", by number."""
    trials = {t['id']: t.get('protocol_id') or t.get('title') or '' for t in await _role_report_scope(user)}
    rows = await db.patients.find(await trial_access.patients_seen(db, user, list(trials)),
                                  {'_id': 0, 'id': 1, 'subject_id': 1, 'trial_id': 1}).to_list(None) if trials else []
    return sorted(({'id': p['id'], 'label': audit_trail.patient_number(p), 'trial_id': p['trial_id'], 'trial': trials[p['trial_id']]} for p in rows),
                  key=lambda p: (p['trial'].lower(), p['label']))


async def _deviations(user: dict, trial_id: str) -> tuple:
    trial = await db.trials.find_one({'id': trial_id}, {'_id': 0})
    if not trial:
        raise HTTPException(404, 'Trial not found')
    if user['role'] == 'patient' or not await _can_access_trial(user, trial):
        raise HTTPException(403, 'You do not have access to this trial')
    patients = await db.patients.find(await trial_access.patients_seen(db, user, [trial_id]), {'_id': 0}).to_list(None)
    rows = visit_lists.deviating(await _visits_of(user, patients))
    return trial, {p['id']: p for p in patients}, rows


@router.get('/trials/{trial_id}/deviations')
async def deviations(trial_id: str, user=Depends(current_user)):
    """The visits done outside their days or missed, the newest first. ``can_add``: this person writes the reason."""
    trial, patients, rows = await _deviations(user, trial_id)
    archived = await trial_access.is_archived(db, trial_id, trial_access.org_name(user))
    rows.sort(key=lambda r: r['real'] or r['last'] or r['planned'], reverse=True)
    return {'trial': trial.get('protocol_id') or trial.get('title') or '', 'items': [{
        'patient_id': r['patient_id'], 'key': r['key'], 'patient': audit_trail.patient_number(patients[r['patient_id']]), 'visit': r['name'],
        'what': visit_lists.what_happened(r), **visit_lists.told_apart(r), 'reason': r['reason'], 'reason_by': r['reason_by'],
        'can_add': _treats(user, patients[r['patient_id']]) and not archived} for r in rows]}


def _treats(user: dict, patient: dict) -> bool:
    return user['role'] in ('pi', 'crc') and patient.get(f"{user['role']}_id") == user['id']


class ReasonIn(BaseModel):
    patient_id: str
    key: str = Field(max_length=120)
    reason: str = Field(max_length=visit_reasons.MAX_LENGTH)


@router.post('/trials/{trial_id}/deviations/reason')
async def add_reason(trial_id: str, body: ReasonIn, user=Depends(current_user)):
    """The reason of one deviation, by the patient's own PI or CRC. Written again, the newest one counts and the earlier
    ones are kept (``visit_reasons``)."""
    _, patients, rows = await _deviations(user, trial_id)
    row = next((r for r in rows if (r['patient_id'], r['key']) == (body.patient_id, body.key)), None)
    if not row:
        raise HTTPException(409, 'This visit was changed in the meantime. Look at the list again.')
    if not _treats(user, patients[body.patient_id]):
        raise HTTPException(403, "Only the patient's own PI and CRC can write the reason")
    if await trial_access.is_archived(db, trial_id, trial_access.org_name(user)):
        raise HTTPException(409, 'Your organization archived this trial. It can only be read.')
    said = body.reason.strip()
    if sum(c.isalpha() for c in said) < visit_reasons.MIN_LETTERS:
        raise HTTPException(422, 'Please write why. A few words are enough.')
    if said != row['reason']:
        await visit_reasons.keep(db, visit_lists.asks(row), said, user, patient_id=body.patient_id, trial_id=trial_id)
        await write_audit(user, 'visit.deviation_reason', row['name'], target_id=body.patient_id, patient_id=body.patient_id, trial_id=trial_id, reason=said)
    return {'ok': True}


@router.get('/sponsor/trials/{trial_id}/site-numbers')
async def site_numbers(trial_id: str, user=Depends(require_roles('sponsor', 'cro'))):
    """{site id: {number, fixed}} of the caller's own list."""
    trial = await db.trials.find_one({'id': trial_id}, {'_id': 0})
    if not trial or not await _can_access_trial(user, trial):
        raise HTTPException(404, 'Trial not found')
    return await hospital_numbers.of_sites(db, trial)


class NumberIn(BaseModel):
    number: str = Field(min_length=1, max_length=40)


@router.put('/sponsor/trials/{trial_id}/sites/{site_id}/number')
async def type_site_number(trial_id: str, site_id: str, body: NumberIn, user=Depends(require_roles('sponsor', 'cro'))):
    trial, site = await _sponsor_site(trial_id, site_id, user)
    was = (await hospital_numbers.of_sites(db, trial)).get(site_id, {}).get('number')
    number = await hospital_numbers.type_own(db, trial, site, body.number)
    if was != number:
        await write_audit(user, 'trial.site_number', f"Number of {site['name']} in {trial.get('protocol_id') or trial_id}", target_id=site_id,
                          trial_id=trial_id, diff=[{'what': 'Number', 'from': was or '', 'to': number}])
    return {'number': number}
