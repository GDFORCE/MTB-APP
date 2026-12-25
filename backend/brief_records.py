"""Checking a participant's brief record and summing up their schedule for patient lists.

Moved here from the retired schedule-program engine (app/protocol_v3/schedule/service.py) when the old
pipelines were removed; the behaviour is unchanged."""

from __future__ import annotations

from datetime import date
import re
from typing import Any

DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
CLOCK = re.compile(r"^\d{1,2}:\d{2}$")
YES = {"yes", "y", "true"}
NO = {"no", "n", "false"}
DATE_TYPES = {"date", "date_time", "datetime"}
CHOICE_TYPES = {"choice", "choices", "select", "option", "options", "category", "categorical"}
YES_NO_TYPES = {"yes_no", "yesno", "boolean", "bool"}
NUMBER_TYPES = {"number", "numeric", "integer", "quantity", "value"}
LIMITS = {"entries": 500, "occurrences": 200, "text": 2000}
LIVE = {"done", "planned", "waiting", "missed"}  # result statuses still on the schedule


class RecordError(ValueError):
    """A participant record that cannot be stored; the message is safe to show to staff."""


def ids(vmap: dict[str, Any], kind: str) -> set[str]:
    return {k for k, v in (vmap.get(kind) or {}).items() if not v.get("removed")}


def _day(value: Any, what: str) -> str:
    if not isinstance(value, str) or not DAY.match(value):
        raise RecordError(f"{what}: use YYYY-MM-DD")
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as error:
        raise RecordError(f"{what}: {value} is not a real date") from error


def _value(value: Any, spec: dict[str, Any], what: str) -> Any:
    kind = str(spec.get("type") or "").strip().lower()
    if kind in DATE_TYPES:
        return _day(str(value or "")[:10], what)
    if kind in CHOICE_TYPES or spec.get("choices"):
        choices = spec.get("choices") or []
        match = next((c for c in choices if str(c).strip().lower() == str(value).strip().lower()), None)
        if match is None:
            raise RecordError(f"{what}: choose one of {', '.join(str(c) for c in choices)}")
        return match
    if kind in YES_NO_TYPES:
        text = str(value).strip().lower()
        if text in YES:
            return "yes"
        if text in NO:
            return "no"
        raise RecordError(f"{what}: yes or no")
    if kind in NUMBER_TYPES:
        try:
            number = float(value)
        except (TypeError, ValueError) as error:
            raise RecordError(f"{what}: a number") from error
        return int(number) if number.is_integer() else number
    if value in (None, ""):
        raise RecordError(f"{what}: a value is needed")
    text = str(value)
    if len(text) > LIMITS["text"]:
        raise RecordError(f"{what}: at most {LIMITS['text']} characters")
    return text


def clean_record(vmap: dict[str, Any], raw: Any) -> dict[str, Any]:
    """What may be stored for a participant: only the rule book's inputs and visits, real dates, values of the input's
    type (a choice from its choices), nothing filled in. The day the schedule is worked out for ("asOf") is never
    stored: it is the day of each read."""
    if not isinstance(raw, dict):
        raise RecordError("The record must be an object")
    inputs = {k: v for k, v in (vmap.get("inputs") or {}).items() if not v.get("removed")}
    visit_ids = ids(vmap, "visits")
    out: dict[str, Any] = {"inputs": {}, "visits": {}}
    for iid, entries in (raw.get("inputs") or {}).items():
        if iid not in inputs:
            raise RecordError(f"{iid} is not something this protocol records")
        if not isinstance(entries, list) or len(entries) > LIMITS["entries"]:
            raise RecordError(f"{iid}: a list of at most {LIMITS['entries']} entries")
        name = inputs[iid].get("name") or iid
        clean = []
        for n, entry in enumerate(entries, 1):
            if not isinstance(entry, dict):
                raise RecordError(f"{name} #{n}: an entry is {{value, date}}")
            value = _value(entry.get("value"), inputs[iid], f"{name} #{n}")
            when = value if str(inputs[iid].get("type") or "").lower() in DATE_TYPES and not entry.get("date") \
                else _day(entry.get("date"), f"{name} #{n}: the day it happened or was decided")
            item = {"value": value, "date": when}
            if entry.get("time"):
                if not CLOCK.match(str(entry["time"])):
                    raise RecordError(f"{name} #{n}: time as HH:MM")
                item["time"] = str(entry["time"])
            clean.append(item)
        if clean:
            out["inputs"][iid] = clean
    for vid, occurrences in (raw.get("visits") or {}).items():
        if vid not in visit_ids:
            raise RecordError(f"{vid} is not a visit of this protocol")
        if not isinstance(occurrences, list) or len(occurrences) > LIMITS["occurrences"]:
            raise RecordError(f"{vid}: a list of at most {LIMITS['occurrences']} occurrences")
        seen: set[int] = set()
        clean = []
        for i, occ in enumerate(occurrences, 1):
            if not isinstance(occ, dict):
                raise RecordError(f"{vid} #{i}: an occurrence is {{n, date, status}}")
            try:
                n = int(occ.get("n") or i)
            except (TypeError, ValueError) as error:
                raise RecordError(f"{vid} #{i}: n is a whole number") from error
            if n < 1 or n in seen:
                raise RecordError(f"{vid}: occurrence {n} is given twice or is not positive")
            seen.add(n)
            status = occ.get("status") or "done"
            if status not in ("done", "missed"):
                raise RecordError(f"{vid} #{n}: status is done or missed")
            item = {"n": n, "date": _day(occ.get("date"), f"{vid} #{n}"), "status": status}
            if occ.get("time"):
                if not CLOCK.match(str(occ["time"])):
                    raise RecordError(f"{vid} #{n}: time as HH:MM")
                item["time"] = str(occ["time"])
            clean.append(item)
        if clean:
            out["visits"][vid] = sorted(clean, key=lambda o: o["n"])
    return out


def summary(result: dict[str, Any]) -> dict[str, Any]:
    """Status and next visit in the shape every patient list shows."""
    if result.get("error"):
        return {"status": "no_visits", "next_visit": None, "error": result["error"]}
    as_of = result.get("asOf") or date.today().isoformat()
    entries = [e for e in result.get("visits") or [] if e.get("status") in LIVE]

    def last_day(e: dict[str, Any]) -> str:
        return str(e.get("latest") or e.get("date") or "")

    planned = sorted((e for e in entries if e.get("status") == "planned" and (e.get("date") or e.get("earliest"))),
                     key=lambda e: str(e.get("date") or e.get("earliest")))
    overdue = [e for e in planned if last_day(e) and last_day(e) < as_of]
    upcoming = [e for e in planned if not (last_day(e) and last_day(e) < as_of)]
    if result.get("ended"):
        still = any(e.get("status") in ("planned", "waiting") for e in entries)
        status = "completed" if result.get("finished") and not still else "ended"
    elif overdue:
        status = "overdue"
    elif not entries:
        status = "no_visits"
    elif not any(e.get("status") in ("planned", "waiting") for e in entries):
        status = "completed"
    else:
        status = "active"
    nxt = (upcoming or overdue or [None])[0]
    order = [e for e in result.get("visits") or [] if e.get("status") in LIVE]
    return {"status": status, "next_visit": {
        "id": f"{nxt['visit']}#{nxt.get('n') or 1}", "name": nxt.get("name") or nxt["visit"],
        "seq": order.index(nxt) + 1 if nxt in order else 1,
        "scheduled_date": nxt.get("date") or nxt.get("earliest") or "", "status": "scheduled",
        "window_start": nxt.get("earliest"), "window_end": nxt.get("latest"),
    } if nxt else None}
