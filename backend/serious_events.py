"""Serious adverse events (2026-12-28, owner; screen 263): a record with two deadlines, always possible under "+ Event", also
after the patient has left. It changes no visit. When the protocol has its own event for it, the app logs that event in the
patient's record as always and names it here (``event``), so there is one entry for one thing.

Both deadlines count from when the study team heard of it: 24 hours for the first report to the sponsor and the ethics
committee, 14 days for the full one. The app reminds; it sends no report. "Reported on" ends the reminders of that deadline.
Only the patient's PI and CRC see it. Something entered by mistake is taken off with a reason and stays stored."""
from __future__ import annotations

from datetime import date, datetime, time, timedelta, timezone
from typing import Any, Callable, List, Literal, Optional

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field

import audit_trail
import local_day
import notify_service
import visit_reasons

FIRST, FULL = timedelta(hours=24), timedelta(days=14)
#: (deadline, how long before it a reminder goes); 0 = when it has passed.
REMIND = (("first", timedelta(hours=6)), ("first", timedelta(0)), ("full", timedelta(days=3)), ("full", timedelta(days=1)), ("full", timedelta(0)))
CALLED = {"first": "first report", "full": "full report"}


def _aware(at: datetime) -> datetime:
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def deadlines(event: dict) -> dict:
    """The first report to the minute, the full one until the end of its day, both in the zone of the person who entered it."""
    zone = local_day.zone(event.get("zone")) or timezone.utc
    heard = _aware(event["heard_at"]).astimezone(zone)
    last = heard.date() + FULL
    return {"first": _aware(event["heard_at"]) + FIRST, "full": datetime.combine(last + timedelta(days=1), time(), zone).astimezone(timezone.utc) - timedelta(minutes=1)}


def shown(event: dict) -> dict:
    """What the app shows; the times are said in the zone they were typed in."""
    zone, due = local_day.zone(event.get("zone")) or timezone.utc, deadlines(event)
    said = event.get("reported") or {}
    return {"id": event["id"], "happened": event["happened"], "event": event.get("event"), "by": event.get("by_name") or "",
            "heard": _aware(event["heard_at"]).astimezone(zone).strftime("%Y-%m-%dT%H:%M"),
            "first": {"due": due["first"].astimezone(zone).strftime("%Y-%m-%dT%H:%M"), "reported": (said.get("first") or {}).get("day")},
            "full": {"due": due["full"].astimezone(zone).date().isoformat(), "reported": (said.get("full") or {}).get("day")}}


class EventIn(BaseModel):
    id: str = Field(min_length=8, max_length=64)            # made by the app: sending it twice makes one entry
    happened: date
    heard_day: date
    heard_time: str = Field(pattern=r"^([01]\d|2[0-3]):[0-5]\d$")
    event: Optional[str] = Field(None, max_length=100)      # the protocol's own event, logged in the record


class ReportedIn(BaseModel):
    which: Literal["first", "full"]
    day: Optional[date] = None                              # None: it was not reported after all


class RemoveIn(BaseModel):
    reason: str = Field("", max_length=1000)


def _words(day: date) -> str:
    return visit_reasons.words(day.isoformat())


def create_router(current_user: Callable, require_roles: Callable, db: Any, tools: Any) -> APIRouter:
    """``tools``: the server module, for its patient check and the audit trail."""
    router = APIRouter(prefix="/api")
    treats = Depends(require_roles("pi", "crc"))

    async def own(user: dict, event_id: str) -> tuple:
        event = await db.serious_events.find_one({"id": event_id, "removed": None}, {"_id": 0})
        if not event:
            raise HTTPException(404, "This entry is not there any more")
        return event, await tools._require_patient(user, event["patient_id"])

    async def write(user: dict, patient: dict, what: str, diff: List[dict], **more: Any) -> None:
        # The words name an illness, so the action has a plain name too: only the patient's PI and CRC read them.
        await tools.write_audit(user, "patient.entry", "The patient's record was changed", target_id=patient["id"], patient_id=patient["id"],
                                trial_id=patient["trial_id"], private_title=what, diff=[{**d, "private": True} for d in diff], **more)

    @router.get("/patients/{patient_id}/serious-events")
    async def listed(patient_id: str, user=treats):
        await tools._require_patient(user, patient_id)
        rows = await db.serious_events.find({"patient_id": patient_id, "removed": None}, {"_id": 0}).to_list(None)
        return [shown(r) for r in sorted(rows, key=lambda r: str(r["heard_at"]), reverse=True)]

    @router.post("/patients/{patient_id}/serious-events")
    async def add(patient_id: str, body: EventIn, user=treats):
        patient = await tools._require_patient(user, patient_id)
        now = local_day.now()
        heard = datetime.combine(body.heard_day, time.fromisoformat(body.heard_time), now.tzinfo)
        if heard > now + timedelta(minutes=2):
            raise HTTPException(422, "The time you heard of it is still to come")
        if body.happened > body.heard_day:
            raise HTTPException(422, "It cannot have happened after you heard of it")
        was = await db.serious_events.find_one({"id": body.id}, {"_id": 0})
        if was:
            if was["patient_id"] != patient_id or was.get("removed"):
                raise HTTPException(409, "This was already entered. Open the page again.")
            return shown(was)
        row = {"id": body.id, "patient_id": patient_id, "trial_id": patient["trial_id"], "happened": body.happened.isoformat(),
               "heard_at": heard.astimezone(timezone.utc), "zone": getattr(now.tzinfo, "key", "UTC"), "event": body.event, "reported": {}, "reminded": [], "removed": None,
               "by": user["id"], "by_name": user.get("full_name") or "", "at": datetime.now(timezone.utc)}
        await db.serious_events.insert_one(dict(row))
        await write(user, patient, "Serious adverse event entered", [{"what": "Happened on", "from": "", "to": row["happened"]},
                                                                     {"what": "Heard of it on", "from": "", "to": heard.strftime("%Y-%m-%d, %H:%M")}])
        due = deadlines(row)["first"].astimezone(now.tzinfo)
        for uid in {patient.get("pi_id"), patient.get("crc_id")} - {None, "", user["id"]}:
            await notify_service.deliver(
                db, uid, code="S31", urgent=True, title="Serious adverse event",
                body=f"Patient {audit_trail.patient_number(patient)}: entered by {user.get('full_name') or 'your colleague'}. Report it to the sponsor and the ethics committee before {_words(due.date())}, {due:%H:%M}.",
                push_body="Open the app: a report is due within 24 hours.", route="/(app)/clinical/brief-patient", params={"id": patient_id}, key=f"S31:{row['id']}")
        return shown(row)

    @router.put("/serious-events/{event_id}/reported")
    async def reported(event_id: str, body: ReportedIn, user=treats):
        event, patient = await own(user, event_id)
        if body.day and (body.day > local_day.today() or body.day.isoformat() < event["happened"]):
            raise HTTPException(422, "Enter the day the report was really sent")
        was = ((event.get("reported") or {}).get(body.which) or {}).get("day") or ""
        now = {"day": body.day.isoformat(), "by": user["id"], "by_name": user.get("full_name") or "", "at": datetime.now(timezone.utc)} if body.day else None
        event["reported"] = {**(event.get("reported") or {}), body.which: now}
        await db.serious_events.update_one({"id": event_id}, {"$set": {"reported": event["reported"]}})
        if was != (now or {}).get("day", ""):
            await write(user, patient, f"Serious adverse event: {CALLED[body.which]} " + ("sent" if now else "not sent after all"),
                        [{"what": f"{CALLED[body.which].capitalize()} sent on", "from": was, "to": (now or {}).get("day", "")}])
        return shown(event)

    @router.post("/serious-events/{event_id}/remove")
    async def remove(event_id: str, body: RemoveIn, user=treats):
        event, patient = await own(user, event_id)
        why = body.reason.strip()
        if sum(c.isalpha() for c in why) < visit_reasons.MIN_LETTERS:
            raise HTTPException(422, "Please write why. A few words are enough.")
        await db.serious_events.update_one({"id": event_id}, {"$set": {"removed": {"by": user["id"], "by_name": user.get("full_name") or "", "at": datetime.now(timezone.utc), "reason": why}}})
        await write(user, patient, "Serious adverse event taken off: entered by mistake", [{"what": "Happened on", "from": event["happened"], "to": ""}], reason=why)
        await db.notifications.update_many({"dedupe_key": {"$regex": f"^S3[12]:{event_id}"}}, {"$set": {"withdrawn": True, "read": True, "push_pending": False}})
        return {"ok": True}

    return router


async def remind(db: Any, at: Optional[datetime] = None) -> int:
    """Reminds the patient's PI and CRC of a report that is still to send: once for each step of ``REMIND``."""
    at, sent = at or datetime.now(timezone.utc), 0
    rows = await db.serious_events.find({"removed": None, "heard_at": {"$gte": at - timedelta(days=60)}}, {"_id": 0}).to_list(None)
    for row in rows:
        due, zone = deadlines(row), local_day.zone(row.get("zone")) or timezone.utc
        for which in ("first", "full"):
            if ((row.get("reported") or {}).get(which) or {}).get("day"):
                continue
            steps = [before for name, before in REMIND if name == which and at >= due[which] - before]
            key = f"{which}:{min(steps).total_seconds():.0f}" if steps else ""
            if not key or key in (row.get("reminded") or []):
                continue
            patient = await db.patients.find_one({"id": row["patient_id"]}, {"_id": 0, "id": 1, "subject_id": 1, "pi_id": 1, "crc_id": 1, "trial_id": 1})
            if not patient:
                continue
            until = due[which].astimezone(zone)
            late = at >= due[which]
            when = f"{_words(until.date())}, {until:%H:%M}" if which == "first" else _words(until.date())
            for uid in {patient.get("pi_id"), patient.get("crc_id")} - {None, ""}:
                sent += bool(await notify_service.deliver(
                    db, uid, code="S32", urgent=which == "first" or late, title=f"Serious adverse event: {CALLED[which]} {'is late' if late else 'due'}",
                    body=f"Patient {audit_trail.patient_number(patient)}: the {CALLED[which]} to the sponsor and the ethics committee {'was' if late else 'is'} due {'on' if which == 'full' or late else 'before'} {when}. Enter the day once it is sent.",
                    push_body="Open the app: a report to the sponsor and the ethics committee is still to send.",
                    route="/(app)/clinical/brief-patient", params={"id": patient["id"]}, key=f"S32:{row['id']}:{key}", at=at))
            await db.serious_events.update_one({"id": row["id"]}, {"$addToSet": {"reminded": key}})
            row.setdefault("reminded", []).append(key)
    return sent
