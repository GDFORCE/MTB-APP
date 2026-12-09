"""Step 3's contract: the record a protocol's program reads, the result it returns, and the date arithmetic the program
(never an AI) uses to work out a test's expected dates.

Record (what the site has entered so far; it grows during the study)::

    {"asOf": "2027-03-01",
     "inputs": {"I01": [{"value": "yes", "date": "2027-01-04"}],
                "I03": [{"value": "2027-03-01", "date": "2027-03-01"}]},
     "visits": {"V03": [{"n": 1, "date": "2027-02-11", "time": "09:00", "status": "done"}]}}

- ``inputs``: the rule book's inputs (I##), each a list of entries in the order they were entered. ``value`` is what was
  entered (a date for a date input, one of the choices, true/false or "yes"/"no", a number); ``date`` is the day it
  happened or was decided.
- ``visits``: the visits that took place (``done``) or were ``missed``, each occurrence with its actual date.

Result::

    {"visits": [{"visit": "V05", "n": 1, "status": "planned", "date": "2027-01-18", "earliest": null, "latest": null,
                 "time": null, "waiting": null, "because": "Day 0 + 14 days (p27)", "rules": ["R004"],
                 "activities": ["Physical exam"]}],
     "ended": null or {"date": "2027-03-01", "why": "withdrawal", "rules": ["R003"]},
     "notes": []}

A test's expected date is never computed by an AI: it is written as ``{"from": <anchor in the record>, "add": {...}}``
and worked out here, with the counting rules the project uses everywhere (calendar days; a calendar month keeps the day
of the month; a day that does not exist in the target month, or a fraction of a month, is not guessed).
"""

from __future__ import annotations

import calendar
from datetime import date, datetime, timedelta
import re
from typing import Any

STATUSES = {"done", "planned", "waiting", "cancelled", "not_applicable", "missed"}
#: On the participant's schedule.
LIVE = {"done", "planned", "waiting", "missed"}
#: What a test may expect of a visit.
EXPECT = {"dated", "waiting", "present", "absent", "cancelled"}
UNITS = {"day": "days", "days": "days", "week": "weeks", "weeks": "weeks", "month": "months", "months": "months",
         "year": "years", "years": "years", "hour": "hours", "hours": "hours"}
ISO = re.compile(r"^\d{4}-\d{2}-\d{2}$")
REF = re.compile(r"^(?P<id>[VI]\d+)(?:#(?P<n>\d+))?$")


def parse_day(value: Any) -> date | None:
    if isinstance(value, str) and ISO.match(value[:10]):
        try:
            return date.fromisoformat(value[:10])
        except ValueError:
            return None
    return None


def add(day: date, amounts: dict[str, Any], time: str | None = None) -> tuple[date | None, str | None]:
    """``day`` plus the amounts ({"days": 14}, {"months": 1}, {"hours": 24}...); (None, why) when it cannot be known
    without a rule the protocol must give."""
    total = {"days": 0.0, "weeks": 0.0, "months": 0.0, "years": 0.0, "hours": 0.0}
    for key, value in (amounts or {}).items():
        unit = UNITS.get(str(key).lower())
        if unit is None:
            return None, f"unknown unit {key!r}"
        try:
            total[unit] += float(value)
        except (TypeError, ValueError):
            return None, f"{key}: {value!r} is not a number"
    months = total["months"] + 12 * total["years"]
    if months != int(months):
        return None, "a fraction of a month needs the protocol's definition of a month"
    result = day
    if months:
        m = result.month - 1 + int(months)
        y, m = result.year + m // 12, m % 12 + 1
        if result.day > calendar.monthrange(y, m)[1]:
            return None, f"{y}-{m:02d} has no day {result.day}: the protocol's month-end rule is needed"
        result = result.replace(year=y, month=m)
    days = total["days"] + 7 * total["weeks"]
    if days != int(days):
        return None, "a fraction of a day is not a date"
    result = result + timedelta(days=int(days))
    hours = total["hours"]
    if hours:
        if hours % 24 == 0:
            result = result + timedelta(days=int(hours // 24))
        elif time and re.match(r"^\d{1,2}:\d{2}$", time):
            h, mnt = (int(x) for x in time.split(":"))
            moment = datetime(result.year, result.month, result.day, h, mnt) + timedelta(hours=hours)
            result = moment.date()
        else:
            return None, "hours need an entered time"
    return result, None


def anchor(record: dict[str, Any], ref: Any) -> tuple[date | None, str | None, str | None]:
    """(date, time, why not) of an anchor in the record: "V03" (its first occurrence), "V03#2", "I03" (its first entry:
    the value when it is a date, else the entry's date), "I03#2"."""
    m = REF.match(str(ref or ""))
    if not m:
        return None, None, f"{ref!r} is not a visit or input id"
    n = int(m.group("n") or 1)
    if m.group("id").startswith("V"):
        entries = (record.get("visits") or {}).get(m.group("id")) or []
        chosen = next((e for e in entries if isinstance(e, dict) and int(e.get("n") or 0) == n), None)
        if chosen is None and len(entries) >= n:
            chosen = entries[n - 1]
        if not isinstance(chosen, dict):
            return None, None, f"{ref} is not in the record"
        return parse_day(chosen.get("date")), chosen.get("time"), None if parse_day(chosen.get("date")) else \
            f"{ref} has no date in the record"
    entries = (record.get("inputs") or {}).get(m.group("id")) or []
    if len(entries) < n or not isinstance(entries[n - 1], dict):
        return None, None, f"{ref} is not in the record"
    entry = entries[n - 1]
    day = parse_day(entry.get("value")) or parse_day(entry.get("date"))
    return day, entry.get("time"), None if day else f"{ref} has no date in the record"


def resolve(expr: Any, record: dict[str, Any]) -> tuple[str | None, str | None]:
    """An expected date: a literal "YYYY-MM-DD", or {"from": anchor, "add": {...}}. (iso date, why not)."""
    if isinstance(expr, str):
        day = parse_day(expr)
        return (day.isoformat(), None) if day else (None, f"{expr!r} is not a date")
    if not isinstance(expr, dict):
        return None, "an expected date is a 'YYYY-MM-DD' or {\"from\": ..., \"add\": {...}}"
    if expr.get("date"):
        return resolve(expr["date"], record)
    start, time, problem = anchor(record, expr.get("from"))
    if problem:
        return None, problem
    day, problem = add(start, expr.get("add") or {}, time)  # type: ignore[arg-type]
    return (day.isoformat(), None) if day else (None, problem)


def live(value: dict[str, Any], visit: str) -> list[dict[str, Any]]:
    """The entries of a visit that are on the participant's schedule."""
    return [e for e in value.get("visits") or [] if isinstance(e, dict) and e.get("visit") == visit
            and e.get("status") in LIVE]


def result_problems(value: Any, visit_ids: set[str] | None = None, rule_ids: set[str] | None = None) -> list[str]:
    """What is wrong with a result's shape; empty when it is right."""
    if not isinstance(value, dict) or not isinstance(value.get("visits"), list):
        return ['the result must be {"visits": [...], "ended": ..., "notes": [...]}']
    problems: list[str] = []
    for i, e in enumerate(value["visits"]):
        if not isinstance(e, dict) or not isinstance(e.get("visit"), str):
            problems.append(f"visits[{i}] must be an object with a visit id")
            continue
        where = f"visits[{i}] ({e.get('visit')})"
        if visit_ids is not None and e["visit"] not in visit_ids:
            problems.append(f"{where}: {e['visit']} is not a visit of the rule book")
        if e.get("status") not in STATUSES:
            problems.append(f"{where}: status must be one of {sorted(STATUSES)}")
        if e.get("status") == "waiting" and not e.get("waiting"):
            problems.append(f"{where}: a waiting visit must say what it waits for")
        if e.get("status") == "cancelled" and not e.get("because"):
            problems.append(f"{where}: a cancelled visit must say why in 'because'")
        for key in ("date", "earliest", "latest"):
            if e.get(key) is not None and not parse_day(e.get(key)):
                problems.append(f"{where}: {key} must be YYYY-MM-DD or null")
        rules = e.get("rules") or []
        if not isinstance(rules, list):
            problems.append(f"{where}: rules must be a list of rule ids")
        elif rule_ids is not None:
            problems += [f"{where}: {r!r} is not a rule of the rule book" for r in rules if r not in rule_ids]
    ended = value.get("ended")
    if ended is not None and not (isinstance(ended, dict) and (ended.get("date") is None or parse_day(ended.get("date")))):
        problems.append('"ended" must be null or {"date": "YYYY-MM-DD", "why": ..., "rules": [...]}')
    return problems[:20]
