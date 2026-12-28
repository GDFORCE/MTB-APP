"""What becomes of a notice after it was handed over: tried again when it did not go out, and for a patient's visit reminder an
alert for MTB when it did not reach the phone (2026-12-28, owner; screens 274 and 309). The PI and CRC are not told.

- A push or email that surely did not go out for a passing reason is tried up to ``TRIES`` times, with time between, and only while
  it is of use: a visit reminder never after its visit. What may have arrived is never sent twice.
- Expo taking a push is not yet an arrival. Its receipt is asked for later; only a real refusal counts as "did not reach".
- One alert for each patient. It closes by itself when a later reminder arrives, or when the patient chose to have no notices."""
from __future__ import annotations

import logging
from datetime import datetime, timedelta, timezone
from typing import Any, List, Optional

from starlette.concurrency import run_in_threadpool

import push_service
import system_alerts

log = logging.getLogger(__name__)

#: A patient's reminders of a visit; other notices to a patient are news, not reminders.
REMINDERS = {"P2", "P3", "P4", "P5", "P7"}
TRIES, WAITS = 3, (timedelta(minutes=10), timedelta(minutes=45))
RECEIPT_AFTER, RECEIPT_KEPT = timedelta(minutes=15), timedelta(hours=24)
USEFUL = timedelta(hours=14)              # for a notice that names no day

NO_PHONE = "No phone is registered for notices."
OFF = "The app was removed from the phone, or its notices are switched off."
NO_ANSWER = "The push service did not answer."
REFUSED = "The push service refused it."
LATE = "It could not be sent in time."
#: Expo's words for a mistake in our own set-up: nobody gets a push then.
OURS = {"InvalidCredentials", "MismatchSenderId", "InvalidProviderToken"}
PUSHES = "service:push"


def _utc(at: Any) -> datetime:
    return at if at.tzinfo else at.replace(tzinfo=timezone.utc)


def is_reminder(row: dict) -> bool:
    return row.get("code") in REMINDERS and bool(row.get("patient_id"))


def of_use(row: dict, at: datetime, today: str) -> bool:
    """``today``: the person's own day."""
    return today <= row["day"] if row.get("day") else at - _utc(row["created_at"]) <= USEFUL


def words(error: str) -> str:
    return OFF if error == "DeviceNotRegistered" else REFUSED


async def arrived(db: Any, row: dict) -> None:
    if is_reminder(row):
        await system_alerts.works_if_open(db, f"reminder:{row['patient_id']}")


async def not_wanted(db: Any, row: dict) -> None:
    """The patient chose to have no notices: that is no failure."""
    await arrived(db, row)


async def lost(db: Any, row: dict, why: str, tries: int) -> None:
    """A reminder did not reach the phone."""
    if not is_reminder(row):
        return
    patient = await db.patients.find_one({"id": row["patient_id"]}, {"_id": 0, "subject_id": 1, "pi_id": 1, "trial_id": 1}) or {}
    await system_alerts.failed(
        db, f"reminder:{row['patient_id']}", "Visit reminder", f"The reminder for {row.get('visit') or 'a visit'} did not reach the phone.",
        person=patient.get("pi_id"), patient_id=row["patient_id"], subject=str(patient.get("subject_id") or ""), trial_id=patient.get("trial_id"),
        why=why, tries=tries, notice_id=row["id"], place={"route": "/(app)/admin/trials", "params": {"focus": patient.get("trial_id")}})


async def after_push(db: Any, row: dict, outcome: dict, at: datetime, today: str) -> dict:
    """What to write on the notice after a try. ``outcome``: notify_service.send_push."""
    tries = int(row.get("push_tries") or 0) + 1
    done = {"push_pending": False, "push_result": {k: v for k, v in outcome.items() if k != "tickets"}, "pushed_at": at, "push_tries": tries}
    if outcome.get("off"):
        return done
    if outcome["sent"]:
        return done | ({"push_tickets": outcome["tickets"], "push_check_at": at + RECEIPT_AFTER} if outcome.get("tickets") else {})
    if not outcome["failed"]:
        await lost(db, row, NO_PHONE, tries)
        return done
    if outcome.get("maybe"):              # it did not answer in time: the push may be on the phone, so it is neither sent again nor called lost
        return done
    if outcome.get("again") and tries < TRIES:
        later = at + WAITS[tries - 1]
        if of_use(row, later, today):
            return done | {"push_pending": True, "push_next_at": later}
    if outcome.get("error") in OURS:
        await _ours(db, outcome["error"])
    else:
        await lost(db, row, NO_ANSWER if outcome.get("again") else words(outcome.get("error") or ""), tries)
    return done


async def _ours(db: Any, error: str) -> None:
    await system_alerts.failed(db, PUSHES, "Phone notices", "Notices cannot be sent to the phones. The push service refused our account.",
                               severity="critical", why=error)


async def check_receipts(db: Any, at: Optional[datetime] = None, ask: Any = None) -> int:
    """Asks Expo what became of the pushes it took. How many notices are settled."""
    at = at or datetime.now(timezone.utc)
    rows: List[dict] = await db.notifications.find({"push_check_at": {"$lte": at}}, {"_id": 0}).to_list(5000)
    if not rows:
        return 0
    answers = await run_in_threadpool(ask or push_service.receipts, [t["id"] for r in rows for t in r["push_tickets"]])
    settled = 0
    for row in rows:
        got = [(t, answers[t["id"]]) for t in row["push_tickets"] if t["id"] in answers]
        if not got and at - _utc(row["pushed_at"]) < RECEIPT_KEPT:
            continue                       # not known yet, or Expo did not answer: asked again in the next round
        errors = [(t, (r.get("details") or {}).get("error") or "refused") for t, r in got if r.get("status") != "ok"]
        for ticket, error in errors:
            if error == "DeviceNotRegistered":
                await db.push_tokens.delete_many({"token": ticket["token"]})
        if len(errors) < len(got):
            await arrived(db, row)
            await system_alerts.works_if_open(db, PUSHES)
        elif errors and len(got) == len(row["push_tickets"]):
            worst = errors[0][1]
            if worst in OURS:
                await _ours(db, worst)
            else:
                await lost(db, row, words(worst), int(row.get("push_tries") or 1))
        await db.notifications.update_one({"id": row["id"]}, {"$unset": {"push_check_at": "", "push_tickets": ""},
                                                              "$set": {"push_receipt": errors[0][1] if errors and len(errors) == len(got) else "ok" if got else "unknown"}})
        settled += 1
    return settled


def after_email(row: dict, outcome: dict, at: datetime, today: str) -> dict:
    tries = int(row.get("email_tries") or 0) + 1
    done = {"email_result": outcome, "email_tries": tries, "email_next_at": None}
    if outcome.get("again") and tries < TRIES and of_use(row, at + WAITS[tries - 1], today):
        done["email_next_at"] = at + WAITS[tries - 1]
    return done
