"""Points in time that may be a range, values that are not known yet, and calendar arithmetic.

A Moment is [lo, hi]: exact when lo == hi, otherwise "somewhere in this range" (Day 1 not given yet,
but within 7 days after randomization). Its ends are both dates (day precision) or both aware
datetimes (clock precision). Arithmetic keeps the range, so later dates show the same uncertainty.
Unknown says what is missing instead of guessing.
"""

from __future__ import annotations

import calendar as _cal
from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta, timezone
import math
from typing import Union
from zoneinfo import ZoneInfo

WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"]


@dataclass(frozen=True)
class Unknown:
    needs: tuple[str, ...] = ()


def unknown(*needs: str) -> Unknown:
    return Unknown(tuple(dict.fromkeys(n for n in needs if n)))


def merged(*values: object) -> Unknown:
    needs: list[str] = []
    for value in values:
        if isinstance(value, Unknown):
            needs.extend(value.needs)
    return unknown(*needs)


Point = Union[date, datetime]


@dataclass(frozen=True)
class Moment:
    lo: Point
    hi: Point
    provisional: bool = False
    basis: tuple[str, ...] = field(default=(), compare=False)  # what an estimate rests on

    @staticmethod
    def at(point: Point, provisional: bool = False) -> "Moment":
        return Moment(point, point, provisional)

    @property
    def exact(self) -> bool:
        return self.lo == self.hi

    @property
    def timed(self) -> bool:
        return isinstance(self.lo, datetime)

    def iso(self) -> str:
        lo, hi = _iso(self.lo), _iso(self.hi)
        return lo if lo == hi else f"{lo}/{hi}"


def _iso(point: Point) -> str:
    return point.isoformat(timespec="minutes") if isinstance(point, datetime) else point.isoformat()


@dataclass
class Calendar:
    tz: ZoneInfo | timezone
    non_working: set[int]
    holidays: set[date]
    holidays_known: bool = True


def to_date(point: Point, cal: Calendar) -> date:
    return point.astimezone(cal.tz).date() if isinstance(point, datetime) else point


def same_kind(a: Point, b: Point, cal: Calendar) -> tuple[Point, Point]:
    """Compare a date with a datetime on the local date."""
    if isinstance(a, datetime) != isinstance(b, datetime):
        return to_date(a, cal), to_date(b, cal)
    return a, b


def compare(a: Moment, b: Moment, cal: Calendar) -> int | None:
    """-1, 0, 1, or None when the ranges overlap and the order is not known."""
    a_hi, b_lo = same_kind(a.hi, b.lo, cal)
    if a_hi < b_lo:
        return -1
    a_lo, b_hi = same_kind(a.lo, b.hi, cal)
    if a_lo > b_hi:
        return 1
    if a.exact and b.exact:
        x, y = same_kind(a.lo, b.lo, cal)
        return 0 if x == y else (-1 if x < y else 1)
    return None


def earliest(moments: list[Moment], cal: Calendar) -> Moment:
    lo = min((m.lo for m in moments), key=lambda p: _key(p, cal))
    hi = min((m.hi for m in moments), key=lambda p: _key(p, cal))
    return _fit(lo, hi, any(m.provisional for m in moments), cal)


def latest(moments: list[Moment], cal: Calendar) -> Moment:
    lo = max((m.lo for m in moments), key=lambda p: _key(p, cal))
    hi = max((m.hi for m in moments), key=lambda p: _key(p, cal))
    return _fit(lo, hi, any(m.provisional for m in moments), cal)


def _key(point: Point, cal: Calendar):
    if isinstance(point, datetime):
        return (point.astimezone(timezone.utc).replace(tzinfo=None),)
    return (datetime.combine(point, time(0)),)


def _fit(lo: Point, hi: Point, provisional: bool, cal: Calendar) -> Moment:
    if isinstance(lo, datetime) != isinstance(hi, datetime):
        lo, hi = to_date(lo, cal), to_date(hi, cal)
    return Moment(lo, hi, provisional)


# ---------------------------------------------------------------------------------------------
# Spans: ("elapsed", seconds) | ("calendar", amount, unit, missing_day) | ("business", days)
def add_months(d: date, months: int, missing_day: str) -> date | Unknown:
    month0 = d.month - 1 + months
    year, month = d.year + month0 // 12, month0 % 12 + 1
    last = _cal.monthrange(year, month)[1]
    if d.day <= last:
        return d.replace(year=year, month=month, day=d.day)
    if missing_day == "clamp":
        return date(year, month, last)
    if missing_day == "next_month":
        return date(year, month, last) + timedelta(days=1)
    return unknown(f"how a month counts from the {d.day}th (no {d.day}th in {year}-{month:02d})")


def _add_calendar_date(d: date, amount: int, unit: str, missing_day: str) -> date | Unknown:
    if unit == "day":
        return d + timedelta(days=amount)
    if unit == "week":
        return d + timedelta(days=7 * amount)
    if unit == "month":
        return add_months(d, amount, missing_day)
    return add_months(d, 12 * amount, missing_day)


def is_working(d: date, cal: Calendar) -> bool:
    return d.weekday() not in cal.non_working and d not in cal.holidays


def add_business(d: date, days: int, cal: Calendar) -> date:
    step = 1 if days >= 0 else -1
    remaining = abs(days)
    while remaining:
        d += timedelta(days=step)
        if is_working(d, cal):
            remaining -= 1
    return d


def shift_point(point: Point, span: tuple, cal: Calendar, sign: int = 1) -> "Point | Unknown | tuple":
    kind = span[0]
    if isinstance(point, datetime):
        if kind == "elapsed":
            moved = point.astimezone(timezone.utc) + timedelta(seconds=sign * span[1])
            return moved.astimezone(cal.tz)
        local = point.astimezone(cal.tz)
        if kind == "calendar":
            new_date = _add_calendar_date(local.date(), sign * span[1], span[2], span[3])
        else:
            new_date = add_business(local.date(), sign * span[1], cal)
        if isinstance(new_date, Unknown):
            return new_date
        wall = datetime.combine(new_date, local.timetz().replace(tzinfo=None), tzinfo=cal.tz)
        return wall.astimezone(timezone.utc).astimezone(cal.tz)
    if kind == "elapsed":
        seconds = sign * span[1]
        if seconds % 86400 == 0:
            return point + timedelta(days=seconds // 86400)
        # A clock duration added to a date without a time: only the day range is known.
        return ("range", point + timedelta(days=math.floor(seconds / 86400)), point + timedelta(days=math.ceil(seconds / 86400)))
    if kind == "calendar":
        return _add_calendar_date(point, sign * span[1], span[2], span[3])
    return add_business(point, sign * span[1], cal)


def shift(moment: Moment, span: tuple, cal: Calendar, sign: int = 1) -> Moment | Unknown:
    lo = shift_point(moment.lo, span, cal, sign)
    hi = shift_point(moment.hi, span, cal, sign)
    if isinstance(lo, Unknown) or isinstance(hi, Unknown):
        return merged(lo, hi)
    lo_point = lo[1] if isinstance(lo, tuple) else lo
    hi_point = hi[2] if isinstance(hi, tuple) else hi
    return Moment(lo_point, hi_point, moment.provisional, moment.basis)


def span_days(span: tuple) -> float | None:
    """A span's length in days when it has a fixed length (for percent windows)."""
    if span[0] == "elapsed":
        return span[1] / 86400
    if span[0] == "calendar" and span[2] in ("day", "week"):
        return span[1] * (7 if span[2] == "week" else 1)
    if span[0] == "business":
        return float(span[1])
    return None


def between(a: Point, b: Point, unit: str, cal: Calendar) -> float:
    """b - a in unit (months and years in whole calendar months)."""
    if unit in ("month", "year"):
        da, db = to_date(a, cal), to_date(b, cal)
        months = (db.year - da.year) * 12 + db.month - da.month - (1 if db.day < da.day else 0)
        return months if unit == "month" else months // 12
    a, b = same_kind(a, b, cal)
    if isinstance(a, datetime) and isinstance(b, datetime):
        seconds = (b.astimezone(timezone.utc) - a.astimezone(timezone.utc)).total_seconds()
    else:
        seconds = (to_date(b, cal) - to_date(a, cal)).days * 86400
    return seconds / {"second": 1, "minute": 60, "hour": 3600, "day": 86400, "week": 604800}[unit]


def parse_point(text: str, cal: Calendar) -> Point:
    if "T" in text:
        value = datetime.fromisoformat(text.replace("Z", "+00:00"))
        if value.tzinfo is None:
            value = value.replace(tzinfo=cal.tz)
        return value.astimezone(cal.tz)
    return date.fromisoformat(text[:10])
