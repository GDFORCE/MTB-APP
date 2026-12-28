"""What went wrong by itself, for the MTB admin's System alerts page (owner, 2026-12-28, no. 182).

One open alert per problem (``key``): it counts how often and says when last, and closes by itself when the same thing
works later. Never a code, a link, a key or a patient's name or address in it: a patient is a number. ``notice`` is what the
person concerned is told when MTB presses "Tell ..."; without somebody concerned there is no notice.
Writing an alert never stops the work that failed.
"""
from __future__ import annotations

import hashlib
import logging
import uuid
from datetime import datetime, timedelta, timezone
from typing import Any, Optional

from pymongo.errors import DuplicateKeyError
from starlette.concurrency import run_in_threadpool

import otp_service

log = logging.getLogger(__name__)

EMAILS, SMS = "service:email", "service:sms"
#: Reading a list works out the same schedule again and again: one failure of it is counted at most this often.
QUIET = timedelta(minutes=15)
_counted: dict = {}
#: The keys of open alerts that are asked about on every read (schedules), so a schedule that works costs no question.
_open: dict = {"at": None, "keys": set()}


def _now() -> datetime:
    return datetime.now(timezone.utc)


async def failed(db: Any, key: str, kind: str, description: str, *, severity: str = "high", person: Optional[str] = None,
                 notice: str = "", place: Optional[dict] = None, quiet: Optional[timedelta] = None, **about: Any) -> None:
    """``person``: the user it concerns. ``place``: ``{route, params}`` where it can be put right. ``about``: subject,
    patient_id, trial, trial_id ... shown on the card."""
    try:
        at = _now()
        if quiet and at - _counted.get(key, at - 2 * quiet) < quiet:
            return
        words = {"type": kind, "description": description, "severity": severity, "last_at": at, "person_id": person,
                    "notice": notice if person else "", "place": place, **about}
        for _ in range(2):
            try:
                await db.system_alerts.update_one(
                    {"key": key, "status": "open"},
                    {"$set": words, "$inc": {"count": 1}, "$setOnInsert": {"id": str(uuid.uuid4()), "timestamp": at}}, upsert=True)
                break
            except DuplicateKeyError:            # two at the same moment: the second one counts on the first
                continue
        if quiet:
            _counted[key] = at
        _open["keys"].add(key)
    except Exception:  # noqa: BLE001 - see the module's text
        log.exception("A system alert could not be written")


async def works(db: Any, *keys: str) -> None:
    """The same thing worked: its alert closes by itself."""
    try:
        await db.system_alerts.update_many({"key": {"$in": list(keys)}, "status": "open"}, {"$set": {
            "status": "resolved", "resolved_at": _now(), "resolved_by": "", "closed_itself": True}})
        for key in keys:
            _open["keys"].discard(key)
            _counted.pop(key, None)
    except Exception:  # noqa: BLE001
        log.exception("A system alert could not be closed")


async def works_if_open(db: Any, key: str) -> None:
    """``works`` for what runs all the time: the database is asked only when an alert may be open."""
    try:
        if _open["at"] is None or _now() - _open["at"] > QUIET:
            _open["keys"] = set(await db.system_alerts.distinct("key", {"status": "open"}))
            _open["at"] = _now()
    except Exception:  # noqa: BLE001
        return
    if key in _open["keys"]:
        await works(db, key)


async def ensure_indexes(db: Any) -> None:
    await db.system_alerts.create_index("key", unique=True, partialFilterExpression={"status": "open", "key": {"$type": "string"}},
                                        name="one_open_alert")


# ── Emails and SMS ───────────────────────────────────────────────────────────
def _hidden(to: str) -> str:
    name, at, rest = (to or "").partition("@")
    return f"{name[:1]}***@{rest}" if at else f"number ending in {to[-2:]}" if len(to or "") > 4 else ""


#: what is sent -> how the alert names it, and what the person concerned is told
KINDS = {
    "invitation": ("Invitation", "The invitation email", "The invitation email you sent did not go out. Please check the email address "
                                                         "and send the invitation again."),
    "invitation sms": ("Invitation", "The invitation SMS", "The invitation SMS you sent did not go out. Please check the phone number, or "
                                                           "give the code yourself."),
    "code email": ("Code", "The email with a code", ""),
    "code sms": ("Code", "The SMS with a code", ""),
    "password": ("Password", "The email to set a password", ""),
}


async def sending(db: Any, kind: str, about: Optional[dict], send: Any, *args: Any, **more: Any) -> None:
    """Sends an email or SMS (``send``, whose first argument is the address) and raises as before when it fails. ``about``: the
    invitation or user it is for."""
    about, to = about or {}, str(args[0] if args else "")
    key = f"send:{kind}:{hashlib.sha256(to.strip().lower().encode()).hexdigest()[:20]}"
    service = SMS if kind.endswith("sms") else EMAILS
    try:
        await run_in_threadpool(send, *args, **more)
    except (otp_service.OTPConfigError, otp_service.OTPDeliveryError) as error:
        if isinstance(error, otp_service.OTPConfigError) or getattr(error, "whole", False):
            await service_failed(db, service, error)
            raise
        label, what, notice = KINDS[kind]
        patient = about.get("role") == "patient"
        subject = str((about.get("patient_data") or {}).get("subject_id") or about.get("subject_id") or "").strip()
        who = (f" to patient {subject}" if subject else " to a patient") if patient else f" to {_hidden(to)}" if _hidden(to) else ""
        await failed(db, key, label, f"{what}{who} could not be sent: the {'phone number' if service == SMS else 'address'} was refused.",
                     severity="high" if label != "Code" else "medium", person=about.get("invited_by"), notice=notice,
                     place={"route": "/(app)/admin/invitations", "params": {"focus": about["id"]}} if about.get("invited_by") else None)
        raise
    await works(db, key, service)


async def service_failed(db: Any, service: str, error: Exception) -> None:
    """Nothing can be sent at all: one alert, however many people wait for an email."""
    name = "SMS" if service == SMS else "Emails"
    why = "it is not set up on this server" if isinstance(error, otp_service.OTPConfigError) else "it did not answer or refused our account"
    await failed(db, service, "SMS" if service == SMS else "Email", f"{name} cannot be sent. The {'SMS' if service == SMS else 'email'} service: {why}.",
                 severity="critical")


# ── Background work ──────────────────────────────────────────────────────────
async def step(db: Any, key: str, what: str, work: Any) -> None:
    """One step of a background worker: a failure is written down and never stops the next step."""
    try:
        await work
    except Exception:  # noqa: BLE001 - the worker goes on
        log.exception("%s failed", what)
        await failed(db, f"worker:{key}", "Background work", f"{what} failed. It is tried again by itself.", severity="high")
    else:
        await works_if_open(db, f"worker:{key}")
