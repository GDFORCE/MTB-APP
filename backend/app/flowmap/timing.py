"""Date and time arithmetic for flow maps.

Python's datetime, calendar and zoneinfo do only the raw counting: adding days, the length of each month, which
weekday a date is, and when clocks change in a time zone. Every rule about HOW to count comes from the protocol
(the map's `conventions`, each with its page quote) or from the site (`site` settings: time zone, working days,
holidays), never from a default here:
- days are plain calendar days, and weekends or holidays are skipped only for OFFSET-BUSINESS;
- holidays are skipped only if the protocol says so;
- a month is a calendar month unless the protocol defines it as a number of days;
- the month-end rule, the working days, the Day 0/Day 1 numbering and the time zone are used only when stated.

A value that cannot be worked out without one of them is returned as `Unknown`, naming what is missing.
"""

from __future__ import annotations

import calendar as _calendar
from dataclasses import dataclass
from datetime import date, datetime, timedelta, timezone
from typing import Union
from zoneinfo import ZoneInfo

from typing_extensions import TypeIs

Point = Union[date, datetime]
WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]
MONTH_END = {"last_day_of_month", "first_day_of_next_month"}
DAY_NUMBERING = {"day1", "day0"}
CONVENTIONS = {"monthLength", "monthEnd", "workingDays", "holidays", "dayNumbering", "timezone"}


@dataclass(frozen=True)
class Unknown:
    needs: tuple[str, ...] = ()


def unknown(*needs: str) -> Unknown:
    return Unknown(tuple(dict.fromkeys(n for n in needs if n)))


def is_unknown(value: object) -> TypeIs[Unknown]:
    return isinstance(value, Unknown)


def merge_unknown(*values: object) -> Unknown:
    needs: list[str] = []
    for value in values:
        if isinstance(value, Unknown):
            needs.extend(value.needs)
    return unknown(*needs)


def convention(conventions: dict | None, name: str):
    """A protocol convention's value: `{"value": ..., "source": ...}`; None when unstated or pending (also a pending
    marker written inside the value, `{"value": {"pending": "Q1"}}`, which the checker reports as a shape slip)."""
    item = (conventions or {}).get(name)
    if isinstance(item, dict):
        if "pending" in item:
            return None
        value = item.get("value")
        return None if isinstance(value, dict) and "pending" in value else value
    return item


def _zone(name: object) -> ZoneInfo | None:
    if not isinstance(name, str) or not name:
        return None
    try:
        return ZoneInfo(name)
    except (ValueError, KeyError, OSError):  # ZoneInfoNotFoundError is a KeyError
        return None


def _weekdays(value: object) -> frozenset[int] | None:
    if isinstance(value, (list, tuple)) and value and all(isinstance(d, str) and d in WEEKDAYS for d in value):
        return frozenset(WEEKDAYS.index(d) for d in value)
    return None


def _dates(value: object) -> frozenset[date] | None:
    if not isinstance(value, (list, tuple)):
        return None
    try:
        return frozenset(date.fromisoformat(h) for h in value)
    except (TypeError, ValueError):
        return None


@dataclass(frozen=True)
class Calendar:
    """How to count, for one protocol at one site. None means "not stated"."""
    tz: ZoneInfo | None = None
    working: frozenset[int] | None = None
    holidays: frozenset[date] | None = frozenset()  # None: the protocol skips holidays but the site list is missing
    month_days: int | None = None  # None: calendar months; a number: the protocol defines a month as that many days
    month_end: str | None = None
    day_numbering: str | None = None

    @classmethod
    def build(cls, conventions: dict | None = None, site: dict | None = None) -> "Calendar":
        """A value that cannot be read counts as not stated, so the dates that need it wait instead of the build
        failing; the checker reports such a convention (bad_convention / convention_shape) for correction."""
        site = site or {}
        zone = site.get("timezone") or convention(conventions, "timezone")
        working = convention(conventions, "workingDays") or site.get("workingDays")
        holidays_rule = convention(conventions, "holidays")
        if holidays_rule in (None, "none"):
            holidays: frozenset[date] | None = frozenset()
        elif holidays_rule == "site":
            listed = site.get("holidays")
            holidays = _dates(listed) if listed is not None else None
        else:
            holidays = _dates(holidays_rule)
        month = convention(conventions, "monthLength")
        month_days = month.get("days") if isinstance(month, dict) else month if isinstance(month, int) else None
        if not isinstance(month_days, int) or isinstance(month_days, bool) or month_days <= 0:
            month_days = None
        month_end = convention(conventions, "monthEnd")
        day_numbering = convention(conventions, "dayNumbering")
        return cls(
            tz=_zone(zone),
            working=_weekdays(working),
            holidays=holidays,
            month_days=month_days,
            month_end=month_end if isinstance(month_end, str) and month_end in MONTH_END else None,
            day_numbering=day_numbering if isinstance(day_numbering, str) and day_numbering in DAY_NUMBERING else None,
        )


def parse_point(text: str, cal: Calendar) -> Point:
    """'2026-01-05' is a date. '2026-01-05T09:30' is a local clock time at the site (in the site's time zone when it is
    set). An explicit offset ('+01:00') is kept."""
    if "T" not in text:
        return date.fromisoformat(text)
    value = datetime.fromisoformat(text)
    if value.tzinfo is None and cal.tz is not None:
        return value.replace(tzinfo=cal.tz)
    return value


def iso(point: Point | Unknown | None) -> str | None:
    if point is None or isinstance(point, Unknown):
        return None
    if isinstance(point, datetime):
        return point.isoformat(timespec="minutes")
    return point.isoformat()


def as_date(point: Point, cal: Calendar) -> date:
    if isinstance(point, datetime):
        if point.tzinfo is not None and cal.tz is not None:
            return point.astimezone(cal.tz).date()
        return point.date()
    return point


def compare(a: Point, b: Point, cal: Calendar) -> int:
    """-1, 0 or 1. A date and a time, or a local time and one with an offset, are compared by calendar date."""
    if isinstance(a, datetime) and isinstance(b, datetime) and (a.tzinfo is None) == (b.tzinfo is None):
        x, y = a, b
    else:
        x, y = as_date(a, cal), as_date(b, cal)
    return (x > y) - (x < y)


def earliest(points: list[Point], cal: Calendar) -> Point:
    best = points[0]
    for p in points[1:]:
        if compare(p, best, cal) < 0:
            best = p
    return best


def latest(points: list[Point], cal: Calendar) -> Point:
    best = points[0]
    for p in points[1:]:
        if compare(p, best, cal) > 0:
            best = p
    return best


def days_between(a: Point, b: Point, cal: Calendar) -> int:
    return (as_date(b, cal) - as_date(a, cal)).days


def add_days(point: Point, days: int) -> Point:
    """Plain calendar days; weekends and holidays are NOT skipped. A clock time keeps its wall-clock reading."""
    return point + timedelta(days=days)


def add_months(point: Point, months: int, month_end: str | None, cal: Calendar | None = None) -> Point | Unknown:
    """Months as the protocol defines them.

    If the protocol defines a month as N days, this adds N days per month. Otherwise it is a calendar month that keeps
    the day of the month; a day that does not exist (31 April) follows the protocol's month-end rule, and is unknown
    if the rule is not stated."""
    if cal is not None and cal.month_days:
        return add_days(point, cal.month_days * months)
    y, m = divmod(point.month - 1 + months, 12)
    y += point.year
    m += 1
    last = _calendar.monthrange(y, m)[1]
    if point.day <= last:
        return point.replace(year=y, month=m)
    if month_end == "last_day_of_month":
        return point.replace(year=y, month=m, day=last)
    if month_end == "first_day_of_next_month":
        return point.replace(year=y, month=m, day=last) + timedelta(days=1)
    return unknown("month-end rule (the protocol's convention)")


def add_elapsed(point: Point, hours: float, minutes: float = 0) -> Point | Unknown:
    """Exact elapsed time, counted in UTC so that a daylight-saving change is counted correctly. Needs a time of day,
    and the site's time zone (or an explicit offset on the recorded time)."""
    if not isinstance(point, datetime):
        return unknown("time of day")
    if point.tzinfo is None:
        return unknown("site time zone")
    moved = point.astimezone(timezone.utc) + timedelta(hours=hours, minutes=minutes)
    return moved.astimezone(point.tzinfo)


def add_business(point: Point, days: int, cal: Calendar) -> Point | Unknown:
    """Working days. Which days are working days comes from the protocol or the site; holidays are skipped only when
    the protocol says so."""
    if cal.working is None:
        return unknown("working days (protocol or site setting)")
    if cal.holidays is None:
        return unknown("site holiday list (the protocol skips holidays)")
    step = 1 if days >= 0 else -1
    current, left = point, abs(days)
    while left:
        current = current + timedelta(days=step)
        d = as_date(current, cal)
        if d.weekday() in cal.working and d not in cal.holidays:
            left -= 1
    return current


def study_day_offset(day: int, numbering: str | None) -> int | Unknown:
    """Day N as days after the anchor. With 'day1' the anchor is Day 1 and there is no Day 0."""
    if numbering == "day0":
        return day
    if numbering == "day1":
        if day == 0:
            return unknown("Day 0 does not exist when the anchor is Day 1")
        return day - 1 if day > 0 else day
    return unknown("study-day numbering (Day 0 or Day 1)")


def shift(point: Point, span: dict, cal: Calendar, times: int = 1) -> Point | Unknown:
    """Move a point by a span (an OFFSET-* or STUDY-DAY keyword), `times` times over."""
    if "pending" in span:
        return unknown(f"reviewer question {span['pending']}")
    kind = span.get("kind")
    if kind == "OFFSET-DAYS":
        days = span.get("days", 0) + 7 * span.get("weeks", 0)
        return add_days(point, days * times)
    if kind == "OFFSET-MONTHS":
        month_end = span.get("monthEnd")
        if not isinstance(month_end, str):  # absent, or {"pending": ...}: use the protocol's convention
            month_end = cal.month_end
        months = span.get("months", 0) + 12 * span.get("years", 0)
        return add_months(point, months * times, month_end, cal)
    if kind == "OFFSET-ELAPSED":
        return add_elapsed(point, span.get("hours", 0) * times, span.get("minutes", 0) * times)
    if kind == "OFFSET-BUSINESS":
        return add_business(point, span.get("days", 0) * times, cal)
    if kind == "STUDY-DAY":
        offset = study_day_offset(span.get("day", 0), span.get("numbering") or cal.day_numbering)
        return offset if isinstance(offset, Unknown) else add_days(point, offset * times)
    return unknown(f"span {kind!r} is not built")


def align(point: Point, spec: dict, cal: Calendar) -> Point | Unknown:
    """ALIGN: move a date to a stated weekday, to the n-th weekday of its month, or to a working day.

    {"weekday": "mon", "direction": "next" | "previous" | "nearest"} (the same day counts);
    {"nthWeekday": {"n": 1 | 2 | ... | -1, "weekday": "tue"}} in the date's own month (-1 = the last one);
    {"workingDay": "next" | "previous"} using the protocol's or the site's working days and holidays."""
    d = as_date(point, cal)
    if "weekday" in spec:
        target = WEEKDAYS.index(spec["weekday"])
        forward = (target - d.weekday()) % 7
        backward = (d.weekday() - target) % 7
        direction = spec.get("direction", "next")
        if direction == "nearest":
            delta = forward if forward <= backward else -backward
        else:
            delta = forward if direction == "next" else -backward
        return add_days(point, delta)
    if "nthWeekday" in spec:
        n = spec["nthWeekday"]["n"]
        target = WEEKDAYS.index(spec["nthWeekday"]["weekday"])
        last = _calendar.monthrange(d.year, d.month)[1]
        days = [day for day in range(1, last + 1) if date(d.year, d.month, day).weekday() == target]
        if n == 0 or abs(n) > len(days):
            return unknown(f"there is no weekday number {n} in {d.strftime('%B %Y')}")
        return point.replace(day=days[n - 1] if n > 0 else days[n])
    if "workingDay" in spec:
        if cal.working is None:
            return unknown("working days (protocol or site setting)")
        if cal.holidays is None:
            return unknown("site holiday list (the protocol skips holidays)")
        step = 1 if spec["workingDay"] == "next" else -1
        current = point
        for _ in range(366):
            cd = as_date(current, cal)
            if cd.weekday() in cal.working and cd not in cal.holidays:
                return current
            current = current + timedelta(days=step)
        return unknown("no working day within a year")
    return unknown("alignment rule")


def window(target: Point, spec: dict | None, cal: Calendar) -> tuple[Point | Unknown | None, Point | Unknown | None,
                                                                    str | None]:
    """(earliest, latest, pending question) for a WINDOW or WINDOW-ONE-SIDED keyword. Window days are calendar days
    unless the window says `"business": true`."""
    if not spec or spec.get("none"):
        return target, target, None
    if "pending" in spec:
        return None, None, spec["pending"]
    kind = "OFFSET-BUSINESS" if spec.get("business") else "OFFSET-DAYS"
    before = spec.get("before")
    after = spec.get("after")
    lo = shift(target, {"kind": kind, **before}, cal, -1) if before else target
    hi = shift(target, {"kind": kind, **after}, cal) if after else target
    return lo, hi, None
