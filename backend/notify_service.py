"""Delivering notifications: the in-app row and the phone push (2026-12-21).

``deliver`` is the one place every new notification goes through:
- it writes the in-app row (the Notifications screen and the bell) unless ``in_app=False`` (chat, which has its own
  unread badge);
- the same ``key`` is never delivered twice to the same person (unique index on user_id + dedupe_key);
- it sends a push to every phone the person registered, unless they turned push off (``preferences.
  notifications_push`` false; visit reminders also honour ``visit_push``), or the person is in quiet hours
  (21:00-07:00 in their own time zone) and the notice is not urgent: the push is then kept (``push_pending``) and
  ``flush_pending`` sends it from 07:00; a held push older than ``HOLD_HOURS`` is dropped (the in-app row stays);
- a token Expo reports as no longer registered is removed;
- the person's notification settings (Profile -> Notifications) decide push and email per kind of notice
  (``category``): visit notices follow ``visit_push`` / ``visit_email``, chat ``pi_messages``, trial news
  ``trial_updates``, the rest ``system_notifs``; ``notifications_push`` off stops every push. An urgent notice
  (safety event) ignores the per-kind switches. The in-app row is always written - it is the record;
- email (2026-12-22, through Brevo, the sender the sign-up emails use) goes only for notices worth an email: visit
  notices when the person turned ``visit_email`` on, and for staff (``notifications_email``, on unless turned off)
  urgent notices, the daily/weekly summaries and protocol-analysis results. The email carries the same
  privacy-safe text as the push (no trial, condition or patient name). ``NOTIFY_EMAIL=0`` turns email off.

A person's time zone is the one their phone reported when it registered for push (``users.timezone``); without
one, UTC.
"""

from __future__ import annotations

import logging
import os
import uuid
from html import escape
from datetime import datetime, timedelta, timezone
from typing import Any, Optional
from zoneinfo import ZoneInfo

from starlette.concurrency import run_in_threadpool

import notice_tries
import push_service
import system_alerts

log = logging.getLogger(__name__)

QUIET_START, QUIET_END = 21, 7
HOLD_HOURS = 14
VISIT_CODES = {"P2", "P3", "P4", "P5", "P6", "P7", "P8", "P9", "P10", "P11", "P16"}
# Staff notices about visits (window closing, overdue, outcome to record, tomorrow's visits, a date to enter):
# the staff "Visit alerts" switch (``visit_push``) covers them.
STAFF_VISIT_CODES = {"S2", "S3", "S4", "S5", "S7"}
MESSAGE_CODES = {"P13", "S16"}
TRIAL_CODES = {"P1", "P14", "P15", "S8", "S13", "S14", "S15", "S17", "S19", "S20", "S25", "S27", "S29", "S30", "S34"}
# Staff email: only these (plus urgent notices) - an email for every notice would bury the ones that matter.
STAFF_EMAIL_CODES = {"S1", "S13", "S14", "S21"}
# About the account itself: everybody gets it by email too, whatever kinds they switched off.
ACCOUNT_CODES = {"S28"}
PATIENT_EMAIL_CODES = {"P2", "P3", "P5", "P9", "P10", "P14"}


def category(code: str) -> str:
    if code in VISIT_CODES or code in STAFF_VISIT_CODES:
        return "visit"
    if code in MESSAGE_CODES:
        return "messages"
    if code in TRIAL_CODES:
        return "trial"
    return "system"


_SWITCH = {"messages": "pi_messages", "trial": "trial_updates", "system": "system_notifs"}


def _kind_allowed(prefs: dict, code: str, urgent: bool) -> bool:
    """The per-kind switch for ``code``; urgent notices are never switched off by kind."""
    if urgent:
        return True
    switch = _SWITCH.get(category(code))
    return switch is None or prefs.get(switch) is not False


def push_wanted(prefs: dict, code: str, urgent: bool = False) -> bool:
    if prefs.get("notifications_push") is False:
        return False
    if category(code) == "visit" and prefs.get("visit_push") is False:
        return False
    return _kind_allowed(prefs, code, urgent)


def email_wanted(prefs: dict, user: dict, code: str, urgent: bool = False) -> bool:
    if code in ACCOUNT_CODES:
        return bool(user.get("email"))
    if not user.get("email") or not _kind_allowed(prefs, code, urgent):
        return False
    if user.get("role") == "patient":
        return code in PATIENT_EMAIL_CODES and prefs.get("visit_email") is True
    return prefs.get("notifications_email") is not False and (urgent or code in STAFF_EMAIL_CODES)


def email_enabled() -> bool:
    return (os.getenv("NOTIFY_EMAIL", "1").strip().lower() not in ("0", "false", "no", "off")
            and bool(os.getenv("BREVO_API_KEY") and os.getenv("BREVO_FROM_EMAIL")))


def _email_parts(title: str, body: str) -> tuple[str, str, str]:
    text = f"{body}\n\nOpen the My Trial Board app for details.\n\nYou can change which emails you get in the app: Profile > Notifications."
    html = (f"<div style=\"font-family:Arial,sans-serif;max-width:520px;margin:auto;padding:24px;color:#1f2937\">"
            f"<h2 style=\"color:#1B5FC1;margin:0 0 12px\">{escape(title)}</h2>"
            f"<p style=\"font-size:15px;line-height:1.5\">{escape(body)}</p>"
            f"<p style=\"font-size:15px\">Open the My Trial Board app for details.</p>"
            f"<p style=\"font-size:12px;color:#6b7280;margin-top:24px\">You can change which emails you get in the app: "
            f"Profile &gt; Notifications.</p></div>")
    return title, text, html


async def send_email(to: str, title: str, body: str) -> dict:
    if not email_enabled():
        return {"sent": False, "off": True}
    import otp_service  # the Brevo sender the sign-up emails use
    subject, text, html = _email_parts(title, body)
    try:
        await run_in_threadpool(otp_service._send_brevo_email, to_email=to, subject=subject,
                                text_content=text, html_content=html)
        return {"sent": True}
    except Exception as error:  # noqa: BLE001 - the in-app row is already there
        log.warning("Notification email failed: %s", error)
        return {"sent": False, "error": str(error)[:200], "whole": getattr(error, "whole", False),
                "again": push_service.not_sent(error.__cause__ or error) is True}


def zone(name: Any) -> ZoneInfo:
    try:
        return ZoneInfo(str(name)) if name else ZoneInfo("UTC")
    except Exception:  # noqa: BLE001 - an unknown zone name is treated as UTC
        return ZoneInfo("UTC")


def local_now(user: Optional[dict], at: datetime) -> datetime:
    return at.astimezone(zone((user or {}).get("timezone")))


def in_quiet_hours(local: datetime) -> bool:
    return local.hour >= QUIET_START or local.hour < QUIET_END


async def _prefs(db, user_id: str) -> dict:
    return await db.preferences.find_one({"user_id": user_id}, {"_id": 0}) or {}


async def _push_allowed(db, user_id: str, code: str, urgent: bool = False) -> bool:
    return push_wanted(await _prefs(db, user_id), code, urgent)


async def send_push(db, user_id: str, title: str, body: str, data: dict, *, urgent: bool = False) -> dict:
    """Push to every phone of ``user_id``; {"sent": n, "failed": n}. Dead tokens are removed."""
    if not push_service.enabled():
        return {"sent": 0, "failed": 0, "off": True}
    tokens = [t["token"] for t in await db.push_tokens.find({"user_id": user_id}, {"_id": 0, "token": 1}).to_list(20)
              if push_service.valid_token(t.get("token"))]
    if not tokens:
        return {"sent": 0, "failed": 0}
    messages = [push_service.message(t, title, body, data, high=urgent, channel="urgent" if urgent else "default")
                for t in tokens]
    results = await run_in_threadpool(push_service.send, messages)
    for r in results:
        if r["dead"]:
            await db.push_tokens.delete_many({"token": r["token"]})
    bad = [r for r in results if not r["ok"]]
    return {"sent": len(results) - len(bad), "failed": len(bad), "tickets": [{"id": r["id"], "token": r["token"]} for r in results if r.get("id")],
            **({"error": bad[0]["error"], "again": all(r.get("again") for r in bad), "maybe": any(r.get("maybe") for r in bad)} if bad else {})}


# Set by the server: tells the person's open apps that a new notice is there, so the bell counts it at once.
tell: Optional[Any] = None


async def deliver(db, user_id: Optional[str], *, code: str, title: str, body: str,
                  push_title: Optional[str] = None, push_body: Optional[str] = None, key: Optional[str] = None,
                  push: bool = True, in_app: bool = True, urgent: bool = False, respect_quiet: bool = True,
                  route: Optional[str] = None, params: Optional[dict] = None, kind: Optional[str] = None,
                  extra: Optional[dict] = None, at: Optional[datetime] = None) -> Optional[dict]:
    """Deliver one notification to one person; the stored row, or None when it was already delivered (same key)."""
    if not user_id:
        return None
    at = at or datetime.now(timezone.utc)
    if key and await db.notifications.find_one({"user_id": user_id, "dedupe_key": key}, {"_id": 0, "id": 1}):
        return None
    doc = {
        "id": str(uuid.uuid4()), "user_id": user_id, "title": title, "body": body,
        "kind": kind or ("reminder" if code in VISIT_CODES else "alert"), "type": "notice", "code": code,
        "route": route, "params": params or {}, "urgent": urgent, "read": False, "withdrawn": False,
        "in_app": in_app, "created_at": at, **(extra or {}),
    }
    if key:
        doc["dedupe_key"] = key
    prefs = await _prefs(db, user_id)
    wants_push = push and push_wanted(prefs, code, urgent)
    user = await db.users.find_one({"id": user_id}, {"_id": 0, "timezone": 1, "email": 1, "role": 1}) or {}
    hold = False
    if wants_push and respect_quiet and not urgent:
        hold = in_quiet_hours(local_now(user, at))
    if wants_push:
        doc["push"] = {"title": push_title or title, "body": push_body or body}
        doc["push_pending"] = True
    try:
        await db.notifications.insert_one(dict(doc))
    except Exception as error:  # noqa: BLE001 - a duplicate key (a concurrent pass) means it was delivered
        if "duplicate" in str(error).lower() or "E11000" in str(error):
            return None
        raise
    if in_app and tell:
        await tell(user_id, {"type": "notices:changed"})
    if wants_push and not hold:
        await _push_row(db, doc, at)
    if push and not wants_push:
        await notice_tries.not_wanted(db, doc)
    if push and email_wanted(prefs, user, code, urgent) and email_enabled():
        doc["mail"] = {"title": push_title or title, "body": push_body or body}
        await _email_row(db, doc, user, at)
    return doc


async def _email_row(db, doc: dict, user: dict, at: datetime) -> None:
    outcome = await send_email(user["email"], doc["mail"]["title"], doc["mail"]["body"])
    if outcome.get("whole"):
        await system_alerts.service_failed(db, system_alerts.EMAILS, RuntimeError())
    elif outcome["sent"]:
        await system_alerts.works_if_open(db, system_alerts.EMAILS)
    await db.notifications.update_one({"id": doc["id"]}, {"$set": {
        "mail": doc["mail"], **notice_tries.after_email(doc, outcome, at, local_now(user, at).date().isoformat())}})


async def try_again(db, at: Optional[datetime] = None) -> None:
    """The worker's step for what did not go out before: pushes are in ``flush_pending``, emails here, then Expo's receipts."""
    at = at or datetime.now(timezone.utc)
    for row in await db.notifications.find({"email_next_at": {"$lte": at}}, {"_id": 0}).to_list(2000):
        # Taken first: a second server, or a stop in the middle, never sends it twice.
        mine = await db.notifications.update_one({"id": row["id"], "email_next_at": row["email_next_at"]}, {"$set": {"email_next_at": None}})
        user = await db.users.find_one({"id": row["user_id"]}, {"_id": 0, "timezone": 1, "email": 1, "role": 1}) or {}
        if mine.modified_count and not row.get("withdrawn") and email_enabled() and notice_tries.of_use(row, at, local_now(user, at).date().isoformat()) \
                and email_wanted(await _prefs(db, row["user_id"]), user, row["code"], bool(row.get("urgent"))):
            await _email_row(db, row, user, at)
    await notice_tries.check_receipts(db, at)


async def _push_row(db, doc: dict, at: datetime) -> dict:
    data = {"notificationId": doc["id"], "route": doc.get("route"), "params": doc.get("params") or {},
            "code": doc.get("code")}
    try:
        outcome = await send_push(db, doc["user_id"], doc["push"]["title"], doc["push"]["body"], data,
                                  urgent=bool(doc.get("urgent")))
    except Exception as error:  # noqa: BLE001 - the in-app row is already there
        log.warning("Push for notification %s failed: %s", doc["id"], error)
        outcome = {"sent": 0, "failed": 1, "error": str(error)[:200], "maybe": True}
    user = await db.users.find_one({"id": doc["user_id"]}, {"_id": 0, "timezone": 1})
    result = await notice_tries.after_push(db, doc, outcome, at, local_now(user, at).date().isoformat())
    await db.notifications.update_one({"id": doc["id"]}, {"$set": result})
    return outcome


async def push_now(db, notice_id: str) -> str:
    """An MTB administrator sends a reminder again that did not reach the phone; "" when it went out, else why it did not."""
    row = await db.notifications.find_one({"id": notice_id}, {"_id": 0})
    if not row or row.get("withdrawn"):
        return "This reminder is no longer needed: the visit was changed or recorded."
    at, user = datetime.now(timezone.utc), await db.users.find_one({"id": row["user_id"]}, {"_id": 0, "timezone": 1})
    local = local_now(user, at)
    if not notice_tries.of_use(row, at, local.date().isoformat()):
        return "The day of this visit is over, so the reminder is not sent again."
    if row.get("push_check_at") or row.get("push_pending"):
        return "It is on its way already. In about 15 minutes we know whether it reached the phone."
    if not await _push_allowed(db, row["user_id"], row["code"], bool(row.get("urgent"))):
        return "This patient chose to have no notices on the phone."
    if in_quiet_hours(local):
        return "It is night for this patient. Try again after 7 in the morning."
    outcome = await _push_row(db, row, at)
    if outcome["sent"]:
        return ""
    return "No phone is registered for this patient, so nothing was sent." if not outcome["failed"] else "It did not go out again. The reason is on the alert."


async def flush_pending(db, at: Optional[datetime] = None) -> int:
    """Send held pushes whose person is now outside quiet hours; drop those older than ``HOLD_HOURS``."""
    at = at or datetime.now(timezone.utc)
    rows = await db.notifications.find({"push_pending": True, "$or": [{"push_next_at": None}, {"push_next_at": {"$lte": at}}]}, {"_id": 0}).to_list(2000)
    users: dict[str, Optional[dict]] = {}
    sent = 0
    for row in rows:
        created = row.get("created_at")
        if isinstance(created, datetime):
            created = created if created.tzinfo else created.replace(tzinfo=timezone.utc)
            if at - created > timedelta(hours=HOLD_HOURS):
                await notice_tries.lost(db, row, notice_tries.LATE, int(row.get("push_tries") or 0))
                await db.notifications.update_one({"id": row["id"]}, {"$set": {"push_pending": False,
                                                                                "push_result": {"dropped": "too old"}}})
                continue
        uid = row["user_id"]
        if uid not in users:
            users[uid] = await db.users.find_one({"id": uid}, {"_id": 0, "timezone": 1})
        local = local_now(users[uid], at)
        if not row.get("urgent") and in_quiet_hours(local):
            continue
        if not await _push_allowed(db, uid, row.get("code") or "", bool(row.get("urgent"))):   # switched off while it waited
            await notice_tries.not_wanted(db, row)
            await db.notifications.update_one({"id": row["id"]}, {"$set": {"push_pending": False, "push_result": {"dropped": "switched off"}}})
            continue
        if row.get("day") and local.date().isoformat() > row["day"]:        # a visit reminder never after its visit
            await notice_tries.lost(db, row, notice_tries.LATE, int(row.get("push_tries") or 0))
            await db.notifications.update_one({"id": row["id"]}, {"$set": {"push_pending": False, "push_result": {"dropped": "after the visit"}}})
            continue
        await _push_row(db, row, at)
        sent += 1
    return sent


async def deliver_notice(db, n: dict, user_id: Optional[str], *, at: Optional[datetime] = None,
                         respect_quiet: bool = True, extra: Optional[dict] = None) -> Optional[dict]:
    """A ``brief_notices`` notice to one person."""
    return await deliver(db, user_id, code=n["kind"], title=n["title"], body=n["body"], push_title=n.get("push_title"),
                         push_body=n.get("push_body"), key=n.get("key"), push=n.get("push", True),
                         urgent=n.get("urgent", False), respect_quiet=respect_quiet, route=n.get("route"),
                         params=n.get("params"), at=at,
                         extra={**(extra or {}), **{k: n[k] for k in ("visit", "day") if n.get(k)}})


async def ensure_indexes(db) -> None:
    await db.notifications.create_index(
        [("user_id", 1), ("dedupe_key", 1)], unique=True,
        partialFilterExpression={"dedupe_key": {"$type": "string"}}, name="notice_dedupe")
    await db.notifications.create_index([("push_check_at", 1)], partialFilterExpression={"push_check_at": {"$type": "date"}}, name="notice_receipts")
    await db.notifications.create_index([("email_next_at", 1)], partialFilterExpression={"email_next_at": {"$type": "date"}}, name="notice_emails")
    await db.notifications.create_index([("push_pending", 1)], partialFilterExpression={"push_pending": True},
                                        name="notice_push_pending")
    await db.push_tokens.create_index([("token", 1)], name="push_token")
