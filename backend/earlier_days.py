"""How a patient's schedule looked on an earlier day (2026-12-28, owner; screen 273).

Every record that a save replaced is kept in ``patient_brief_revisions`` with the moment it was replaced. The record of a day
is the one that stood at the end of that day; with the patient's own version of the schedule it gives the dates as they were.
When something between was not kept, the day is not shown: never a guess."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone, tzinfo
from typing import Any, List, Optional

NOT_JOINED = "This patient had not joined the study yet."
NOT_KEPT = "How the schedule looked on this day was not kept, so it cannot be shown."


def _aware(at: datetime) -> datetime:
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def _moment(value: Any) -> Optional[datetime]:
    if isinstance(value, str):
        try:
            value = datetime.fromisoformat(value.replace("Z", "+00:00"))
        except ValueError:
            return None
    return _aware(value) if isinstance(value, datetime) else None


def end_of(day: date, zone: tzinfo) -> datetime:
    return datetime.combine(day + timedelta(days=1), time(), zone).astimezone(timezone.utc)


async def _kept(db: Any, patient: dict) -> List[dict]:
    rows = await db.patient_brief_revisions.find({"patient_id": patient["id"]}, {"_id": 0}).to_list(None)
    for r in rows:
        r["at"] = _moment(r.get("replaced_at"))
    return sorted((r for r in rows if r["at"]), key=lambda r: int(r["revision"]))


async def record_on(db: Any, patient: dict, day: date, zone: tzinfo) -> tuple:
    """(the record at the end of that day, ""), or (None, why it cannot be shown)."""
    end, joined = end_of(day, zone), _moment(patient.get("created_at"))
    if joined and end <= joined:
        return None, NOT_JOINED
    rows = await _kept(db, patient)
    later = next((r for r in rows if r["at"] >= end), None)
    number = int(later["revision"]) if later else int(patient.get("brief_revision") or 0)
    # It stood on that day only when the one before it was already replaced by then.
    before = next((r for r in rows if int(r["revision"]) == number - 1), None)
    if number > 0 and (before is None or before["at"] >= end):
        return None, NOT_KEPT
    record = later["record"] if later else (patient.get("brief") or {}).get("record")
    return record or {"inputs": {}, "visits": {}}, ""


async def days_with_changes(db: Any, patient: dict, zone: tzinfo) -> List[str]:
    """The day the patient joined and every day the record changed, oldest first."""
    moments = [_moment(patient.get("created_at")), *(r["at"] for r in await _kept(db, patient))]
    return sorted({m.astimezone(zone).date().isoformat() for m in moments if m})
