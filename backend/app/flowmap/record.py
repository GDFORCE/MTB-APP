"""Checks a participant record (and a site's settings) against a flow map before it is stored.

The follower reads whatever it is given; this module decides what may be stored for a real participant:
- every entry, answer, step status and booking refers to something the map defines;
- dates are real dates (``YYYY-MM-DD``) or local clock times (``YYYY-MM-DDTHH:MM``);
- values have the type the map gives them, and nothing is filled in;
- the record only grows: an entry or answer once stored is never changed or removed. A correction is a new entry
  that ``supersedes`` the earlier one, with a reason (the follower keeps both);
- only the roles the map names record an input or answer an ask.

Problems raise ``RecordError`` with a message that can be shown to staff."""

from __future__ import annotations

import json
import re
from datetime import date, datetime
from typing import Any
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from .check import STATUSES
from .library import expand
from .participation import END_INPUT
from .shapes import PARTICIPANT_ROLES
from .timing import WEEKDAYS

ID = re.compile(r"^[A-Za-z0-9_.:-]{1,80}$")
DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
CLOCK = re.compile(r"^\d{4}-\d{2}-\d{2}T\d{2}:\d{2}(:\d{2})?$")
STATES = {"final", "preliminary", "pending", "indeterminate", "invalid"}
STAFF = set(PARTICIPANT_ROLES)
LIMITS = {"entries": 5000, "steps": 5000, "answers": 2000, "bookings": 2000}


class RecordError(ValueError):
    """A record or site setting that cannot be stored; the message is safe to show."""


def _point(text: Any, what: str) -> str:
    if not isinstance(text, str) or not (DAY.match(text) or CLOCK.match(text)):
        raise RecordError(f"{what}: use YYYY-MM-DD, or YYYY-MM-DDTHH:MM for a clock time")
    try:
        (datetime.fromisoformat(text) if "T" in text else date.fromisoformat(text))
    except ValueError as error:
        raise RecordError(f"{what}: {text} is not a real date") from error
    return text


def _day(text: Any, what: str) -> str:
    if not isinstance(text, str) or not DAY.match(text):
        raise RecordError(f"{what}: use YYYY-MM-DD")
    return _point(text, what)


def _value(value: Any, spec: dict, what: str) -> Any:
    kind = (spec or {}).get("valueType") or "text"
    if kind == "boolean":
        if not isinstance(value, bool):
            raise RecordError(f"{what}: yes or no")
    elif kind in ("number", "quantity"):
        if isinstance(value, bool) or not isinstance(value, (int, float)) or value != value:  # NaN
            raise RecordError(f"{what}: a number")
    elif kind == "choice":
        choices = spec.get("choices")
        if not isinstance(value, str) or (choices and value not in choices):
            raise RecordError(f"{what}: one of {', '.join(choices or [])}")
    elif kind in ("date", "instant", "time"):
        _point(value, what)
    else:
        if not isinstance(value, str) or not value.strip() or len(value) > 2000:
            raise RecordError(f"{what}: text of 1 to 2000 characters")
    return value


def _fields_of(spec: dict) -> dict[str, dict]:
    if spec.get("fields"):
        return dict(spec["fields"])
    if spec.get("kind") != "INPUT-EVENT" and spec.get("valueType"):
        return {"value": {"valueType": spec["valueType"], "choices": spec.get("choices"), "unit": spec.get("unit")}}
    return {}


def _list(record: dict, key: str) -> list:
    items = record.get(key) or []
    if not isinstance(items, list):
        raise RecordError(f"{key} must be a list")
    if len(items) > LIMITS[key]:
        raise RecordError(f"Too many {key} (at most {LIMITS[key]})")
    for item in items:
        if not isinstance(item, dict):
            raise RecordError(f"Every item in {key} must be an object")
    return items


def _same(a: Any, b: Any) -> bool:
    return json.dumps(a, sort_keys=True, default=str) == json.dumps(b, sort_keys=True, default=str)


def _may_record(spec: dict, role: str | None, what: str) -> None:
    named = {r for r in (spec.get("recordedBy") or spec.get("roles") or []) if r in STAFF}
    if role and named and role not in named:
        raise RecordError(f"{what} is recorded by {', '.join(sorted(named)).upper()} only")


def clean_site(fmap: dict, site: Any) -> dict:
    """A site's settings: a real IANA time zone, working days from mon–sun, holidays as dates. Nothing is assumed."""
    if site in (None, {}):
        return {}
    if not isinstance(site, dict):
        raise RecordError("Site settings must be an object")
    unknown = set(site) - {"timezone", "workingDays", "holidays"}
    if unknown:
        raise RecordError(f"Unknown site setting {sorted(unknown)[0]}")
    out: dict[str, Any] = {}
    zone = site.get("timezone")
    if zone not in (None, ""):
        try:
            ZoneInfo(str(zone))
        except (ZoneInfoNotFoundError, ValueError) as error:
            raise RecordError(f"{zone} is not a time zone name (for example Asia/Kolkata)") from error
        out["timezone"] = str(zone)
    days = site.get("workingDays")
    if days not in (None, []):
        if not isinstance(days, list) or any(d not in WEEKDAYS for d in days):
            raise RecordError("Working days are mon, tue, wed, thu, fri, sat or sun")
        out["workingDays"] = [d for d in WEEKDAYS if d in days]
    holidays = site.get("holidays")
    if holidays not in (None, []):
        if not isinstance(holidays, list) or len(holidays) > 500:
            raise RecordError("Holidays must be a list of at most 500 dates")
        out["holidays"] = sorted({_day(h, "A holiday") for h in holidays})
    return out


def clean_record(fmap: dict, record: Any, *, previous: dict | None = None, role: str | None = None,
                 stamp: dict | None = None) -> dict:
    """The record as it may be stored. ``previous`` is the stored record (it may only grow); ``role`` is who is
    saving (``pi``/``crc``); ``stamp`` (``{"at", "by", "role"}``) is added to every new entry and answer."""
    if not isinstance(record, dict):
        raise RecordError("The record must be an object")
    m, _ = expand(fmap)
    inputs = {i["id"]: i for i in m.get("inputs", [])}
    asks = {a["id"]: a for a in m.get("asks", [])}
    step_ids = {s["id"] for s in m.get("steps", [])}
    previous = previous or {}
    old_entries = {e.get("id"): e for e in previous.get("entries") or []}
    old_answers = list(previous.get("answers") or [])

    entries: list[dict] = []
    seen: set[str] = set()
    for e in _list(record, "entries"):
        eid = e.get("id")
        if not isinstance(eid, str) or not ID.match(eid):
            raise RecordError("Every entry needs an id of letters, digits, _ . : or - (at most 80)")
        if eid in seen:
            raise RecordError(f"Entry {eid} appears twice")
        seen.add(eid)
        if eid in old_entries:
            if not _same(e, old_entries[eid]):
                raise RecordError(f"Entry {eid} was already saved and cannot be changed; record a correction instead")
            entries.append(old_entries[eid])
            continue
        spec = inputs.get(e.get("input"))
        if spec is None:
            raise RecordError(f"Entry {eid}: {e.get('input')!r} is not an input of this protocol")
        if spec.get("scope") == "study":
            raise RecordError(f"{spec.get('name') or spec['id']} is a study-level event: record it on the trial")
        what = spec.get("name") or spec["id"]
        _may_record(spec, role, what)
        roles = list(spec.get("dates") or ["effective"])
        dates = e.get("dates") or {}
        if not isinstance(dates, dict) or set(dates) - set(roles):
            raise RecordError(f"{what}: its dates are {', '.join(roles)}")
        if not dates.get(roles[0]):
            raise RecordError(f"{what}: the {roles[0]} date is required")
        clean_dates = {r: _point(v, f"{what}, {r} date") for r, v in dates.items() if v not in (None, "")}
        fields = e.get("fields") or {}
        allowed = _fields_of(spec)
        if not isinstance(fields, dict) or set(fields) - set(allowed):
            extra = sorted(set(fields) - set(allowed)) if isinstance(fields, dict) else ["?"]
            raise RecordError(f"{what}: {extra[0]} is not one of its values")
        clean_fields = {k: _value(v, allowed[k], f"{what}, {k}") for k, v in fields.items() if v is not None}
        for k, field_spec in allowed.items():
            if (field_spec or {}).get("required") and k not in clean_fields:
                raise RecordError(f"{what}: {k} is required")
        if spec["id"] == END_INPUT and clean_fields.get("reason") == "other" and not clean_fields.get("details"):
            raise RecordError(f"{what}: give the details when the reason is other")
        out: dict[str, Any] = {"id": eid, "input": spec["id"], "dates": clean_dates, "fields": clean_fields}
        if e.get("state") not in (None, ""):
            if e["state"] not in STATES:
                raise RecordError(f"{what}: state is one of {', '.join(sorted(STATES))}")
            out["state"] = e["state"]
        if e.get("supersedes"):
            target = e["supersedes"]
            if target == eid or target not in seen:
                raise RecordError(f"{what}: a correction replaces an earlier entry of this record")
            replaced = next(x for x in entries if x["id"] == target)
            if replaced["input"] != spec["id"]:
                raise RecordError(f"{what}: a correction replaces an entry of the same input")
            reason = str(e.get("reason") or "").strip()
            if not reason or len(reason) > 500:
                raise RecordError(f"{what}: a correction needs a reason (at most 500 characters)")
            out["supersedes"], out["reason"] = target, reason
        if stamp:
            out["recorded"] = dict(stamp)
        entries.append(out)
    missing = set(old_entries) - seen
    if missing:
        raise RecordError(f"Entry {sorted(missing)[0]} was saved before and cannot be removed; record a correction instead")
    replaced_ids = {e["supersedes"] for e in entries if e.get("supersedes")}
    live: dict[str, int] = {}
    for e in entries:
        if e["id"] not in replaced_ids:
            live[e["input"]] = live.get(e["input"], 0) + 1
    for input_id, count in live.items():
        if count > 1 and not inputs[input_id].get("repeatable"):
            name = inputs[input_id].get("name") or input_id
            raise RecordError(f"{name} happens once: correct the earlier entry instead of adding another")

    answers = _list(record, "answers")
    if len(answers) < len(old_answers) or any(not _same(a, b) for a, b in zip(answers, old_answers)):
        raise RecordError("Saved answers cannot be changed or removed; answer again to replace one")
    clean_answers = list(old_answers)
    for a in answers[len(old_answers):]:
        ask = asks.get(a.get("ask"))
        if ask is None:
            raise RecordError(f"{a.get('ask')!r} is not a question of this protocol")
        text = ask.get("text") or ask["id"]
        if role and ask.get("roles") and role not in ask["roles"]:
            raise RecordError(f"“{_short(text)}” is answered by {', '.join(ask['roles']).upper()} only")
        spec = ask.get("answer") or {"valueType": "text"}
        if spec.get("valueType") in ("date", "instant", "time"):
            raise RecordError("A question is for a judgment or a doubt, never a date")
        out = {"ask": ask["id"], "value": _value(a.get("value"), spec, _short(text)),
               "date": _point(a.get("date"), f"The date of the answer to “{_short(text)}”"),
               "by": role or str(a.get("by") or "")[:40]}
        if stamp:
            out["recorded"] = dict(stamp)
        clean_answers.append(out)

    steps, keys = [], set()
    for s in _list(record, "steps"):
        key = s.get("key")
        if not isinstance(key, str) or len(key) > 200 or key.split("#")[0] not in step_ids or "#" not in key:
            raise RecordError(f"{key!r} is not a visit or task of this protocol")
        if key in keys:
            raise RecordError(f"{key} has two statuses")
        keys.add(key)
        if s.get("status") not in STATUSES:
            raise RecordError(f"{key}: status is one of {', '.join(sorted(STATUSES))}")
        out = {"key": key, "status": s["status"]}
        if s.get("date") not in (None, ""):
            out["date"] = _point(s["date"], f"{key}, its date")
        elif s["status"] == "done":
            raise RecordError(f"{key}: a done visit or task needs the date it was done")
        steps.append(out)

    bookings, booked = [], set()
    for b in _list(record, "bookings"):
        key = b.get("key")
        if not isinstance(key, str) or len(key) > 200 or key.split("#")[0] not in step_ids or "#" not in key:
            raise RecordError(f"{key!r} is not a visit or task of this protocol")
        if key in booked:
            raise RecordError(f"{key} is booked twice")
        booked.add(key)
        bookings.append({"key": key, "date": _day(b.get("date"), f"{key}, its appointment")})

    out = {"entries": entries, "steps": steps, "answers": clean_answers, "bookings": bookings}
    version = (m.get("protocol") or {}).get("version")
    if version:
        out["protocolVersion"] = str(version)
    return out


def clean_study_record(fmap: dict, record: Any, *, previous: dict | None = None, role: str | None = None,
                       stamp: dict | None = None) -> dict:
    """The trial's study-level record: entries of the map's study-level inputs only, append-only like a
    participant's."""
    if not isinstance(record, dict):
        raise RecordError("The record must be an object")
    m, _ = expand(fmap)
    study = {i["id"]: i for i in m.get("inputs", []) if i.get("scope") == "study" and i["id"] != END_INPUT}
    if any(isinstance(e, dict) and e.get("input") == END_INPUT for e in record.get("entries") or []):
        raise RecordError("Participation ends for one participant: record it on the patient")
    if not study and (record.get("entries") or []):
        raise RecordError("This protocol has no study-level events")
    only_study = {**m, "inputs": [{**i, "scope": "participant"} for i in study.values()], "asks": []}
    cleaned = clean_record(only_study, {"entries": record.get("entries") or []}, previous=previous, role=None,
                           stamp=stamp)
    return {"entries": cleaned["entries"]}


def _short(text: str, n: int = 80) -> str:
    text = " ".join(str(text).split())
    return text if len(text) <= n else text[: n - 1] + "…"
