"""One spelling per department (2026-12-23): "Cardiology", " cardiology " and "CARDIO-LOGY" are the same entry.

The sign-up form follows the same rule (frontend/src/lib/departments.ts); change both together.
"""
from __future__ import annotations

import unicodedata
from typing import Iterable, Optional

# The list the sign-up form always offers (frontend/src/lib/departments.ts).
BUILT_IN = {'department': (
    'Emergency Medicine', 'Internal Medicine', 'General Surgery', 'Critical Care / Intensive Care',
    'Cardiology', 'Gastroenterology', 'Pulmonology', 'Nephrology', 'Neurology', 'Endocrinology',
    'Haematology', 'Infectious Diseases', 'Allergy & Immunology', 'Clinical Pharmacology', 'Medical Genetics',
    'Orthopaedic Surgery', 'Neurosurgery', 'Cardiothoracic Surgery', 'Urology', 'Otolaryngology (ENT)',
    'Vascular Surgery', 'Plastic & Reconstructive Surgery', 'Colorectal Surgery', 'Transplant Surgery', 'Paediatric Surgery',
    'Paediatrics', 'Obstetrics & Gynaecology (OB/GYN)', 'Geriatrics', 'Family Medicine',
    'Oncology', 'Dermatology', 'Psychiatry', 'Rheumatology', 'Ophthalmology', 'Physical Medicine & Rehabilitation',
    'Radiology', 'Nuclear Medicine', 'Pathology', 'Anaesthesiology', 'Pain Medicine', 'Palliative Care', 'Sleep Medicine',
)}


def value_key(value: Optional[str]) -> str:
    """What two entries are compared by: no capitals, spaces or punctuation, and "&" read as "and"."""
    text = unicodedata.normalize('NFKC', str(value or '')).lower().replace('&', 'and')
    # Letters, their marks (Indian scripts write vowels as marks) and digits.
    return ''.join(ch for ch in text if unicodedata.category(ch)[0] in 'LMN')


def find_same(value: str, listed: Iterable[Optional[str]]) -> Optional[str]:
    """The entry of ``listed`` that is the same as ``value``, as it is written there."""
    key = value_key(value)
    return next((v for v in listed if v and value_key(v) == key), None) if key else None


def without_duplicates(rows: list[dict]) -> list[dict]:
    """The first row of each entry; copies saved before the check existed are left out."""
    seen: dict = {}
    for row in rows:
        seen.setdefault((row.get('fieldType'), value_key(row.get('value')) or row.get('value')), row)
    return list(seen.values())


async def listed_value(db, field_type: str, value: str) -> Optional[str]:
    """The entry everyone already sees that is the same as ``value``, or None when it is new."""
    rows = await db.master_data_values.find(
        {'fieldType': field_type}, {'_id': 0, 'value': 1}).sort('added_at', 1).to_list(5000)
    return find_same(value, [*BUILT_IN.get(field_type, ()), *(r.get('value') for r in rows)])


async def settle_department(db, user_id: str, typed: str, fields: dict) -> None:
    """Set `fields` wherever this person's profile holds the department they typed: the profile
    itself or, for an SMO user, every hospital with it (their departments can differ)."""
    user = await db.users.find_one({'id': user_id}, {'_id': 0, 'profile': 1}) or {}
    profile, key = user.get('profile') or {}, value_key(typed)
    places = [('profile', profile)] + [
        (f'profile.hospitals.{n}', hospital) for n, hospital in enumerate(profile.get('hospitals') or [])]
    updates = {f'{path}.{name}': value for path, entry in places
               if len(places) == 1 or value_key(entry.get('department')) == key for name, value in fields.items()}
    if updates:
        await db.users.update_one({'id': user_id}, {'$set': updates})
