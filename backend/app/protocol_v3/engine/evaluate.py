"""Evaluating schema v3 expressions: Span, Time, Value and Condition.

Conditions are three-valued: True, False, or Unknown (with what is missing). Nothing is guessed:
a value that is not recorded yet, a day numbering that is not stated, or an open item gives Unknown.
"""

from __future__ import annotations

import calendar as _cal
from dataclasses import dataclass, replace
from datetime import date, datetime, time, timedelta
from typing import Any, TypeGuard

from . import moments as M
from .moments import Moment, Unknown, unknown, merged
from .records import FactRec

UNIT_SECONDS = {"second": 1, "minute": 60, "hour": 3600, "day": 86400, "week": 604800}
OPS = {"eq": lambda a, b: a == b, "ne": lambda a, b: a != b, "lt": lambda a, b: a < b,
       "lte": lambda a, b: a <= b, "gt": lambda a, b: a > b, "gte": lambda a, b: a >= b}


@dataclass(frozen=True)
class Ctx:
    asof: Any                        # facts recorded up to this point are visible
    candidate: Any = None            # the occurrence or record being evaluated
    candidate_time: Moment | None = None
    track_occ: Any = None            # the current occurrence of a repeating track
    parent: Any = None               # the parent occurrence of a child activity
    trigger: Any = None              # the rule instance being applied
    offset_days: float | None = None # nominal offset, for percentage windows

    def but(self, **changes: Any) -> "Ctx":
        return replace(self, **changes)


def is_unknown(value: Any) -> TypeGuard[Unknown]:
    return isinstance(value, Unknown)


class Evaluator:
    """Mixed into the schedule builder, which supplies the data access methods used here."""

    definition: dict
    facts: Any
    cal: M.Calendar

    # ---- provided by the builder -------------------------------------------------------
    def calendar(self, cal_id: str | None) -> M.Calendar: raise NotImplementedError
    def occs(self, activity: str) -> list: raise NotImplementedError
    def track_occs(self, track: str) -> list: raise NotImplementedError
    def anchor(self, anchor: str) -> Moment | Unknown: raise NotImplementedError
    def track_state(self, track: str, at: Moment) -> str | Unknown: raise NotImplementedError
    def dose_level(self, dose: str, which: str, at: Any) -> dict | Unknown: raise NotImplementedError
    def numbering_for(self, node: dict) -> dict | None: raise NotImplementedError
    def label(self, kind: str, item_id: str) -> str: raise NotImplementedError

    # ---- spans --------------------------------------------------------------------------
    def span(self, node: dict, ctx: Ctx) -> tuple | Unknown:
        kind = node.get("kind")
        if kind == "elapsed":
            return ("elapsed", node["amount"] * UNIT_SECONDS[node["unit"]])
        if kind == "calendar":
            return ("calendar", int(node["amount"]), node["unit"], node.get("missingDay", "clamp"), node.get("calendar"))
        if kind == "business":
            return ("business", int(node["amount"]), node.get("calendar"))
        if kind == "percent_of_offset":
            if ctx.offset_days is None:
                return unknown("the nominal interval a percentage window is measured on")
            return ("elapsed", abs(ctx.offset_days) * 86400 * node["percent"] / 100)
        if kind == "computed":
            amount = self.value(node["amount"], ctx)
            if is_unknown(amount):
                return amount
            if not isinstance(amount, (int, float)):
                return unknown(f"a number for a computed span (got {amount!r})")
            unit = node["unit"]
            if node["arithmetic"] == "elapsed" and unit in UNIT_SECONDS:
                return ("elapsed", amount * UNIT_SECONDS[unit])
            if float(amount) != int(amount):
                return unknown(f"a whole number of {unit}s (got {amount})")
            if unit in ("day", "week", "month", "year"):
                return ("calendar", int(amount), unit, "clamp", node.get("calendar"))
            return ("elapsed", amount * UNIT_SECONDS[unit])
        return self._pending(node)

    def _pending(self, node: dict) -> Unknown:
        if node.get("kind") == "pending":
            return unknown(f"open item {node.get('issue')}")
        return unknown(f"unsupported expression {node.get('kind')!r}")

    def shift(self, moment: Moment, span: tuple, sign: int = 1) -> Moment | Unknown:
        cal_id = span[4] if span[0] == "calendar" else (span[2] if span[0] == "business" else None)
        return M.shift(moment, span, self.calendar(cal_id), sign)

    # ---- times --------------------------------------------------------------------------
    def time(self, node: dict, ctx: Ctx) -> Moment | Unknown:
        kind = node.get("kind")
        method = getattr(self, f"_t_{kind}", None)
        if method is None:
            return self._pending(node)
        return method(node, ctx)

    def _t_as_of(self, node, ctx):
        return Moment.at(ctx.asof)

    def _t_candidate_time(self, node, ctx):
        basis = node["basis"]
        if ctx.candidate_time is not None and basis == "target":
            return ctx.candidate_time
        cand = ctx.candidate
        if cand is None:
            return unknown("the occurrence being evaluated")
        if isinstance(cand, FactRec):
            point = cand.time({"effective": "effective", "recorded": "recorded"}.get(basis, "occurred"))
            return Moment.at(point) if point else unknown(f"{basis} time of {cand.fact}")
        return self.occ_time(cand, basis)

    def _t_date(self, node, ctx):
        return Moment.at(date.fromisoformat(node["value"]))

    def _t_instant(self, node, ctx):
        return Moment.at(M.parse_point(node["value"], self.cal))

    def _t_anchor(self, node, ctx):
        return self.anchor(node["anchor"])

    def _t_fact_time(self, node, ctx):
        recs = self.fact_records(node["fact"], ctx, node.get("where"))
        if is_unknown(recs):
            return recs
        rec = self.pick(recs, node["select"], ctx, fact=node["fact"])
        if is_unknown(rec):
            return rec
        if rec is None:
            return unknown(f"{self.label('facts', node['fact'])} ({node['field']}) not recorded yet")
        if node["field"] == "value":
            try:
                return Moment.at(M.parse_point(str(rec.value), self.cal))
            except ValueError:
                return unknown(f"{node['fact']} value is not a date")
        point = rec.time(node["field"])
        if point is None:
            return unknown(f"{self.label('facts', node['fact'])} {node['field']} time not recorded")
        moment = Moment.at(point, provisional=node["field"] in rec.estimated)
        return moment

    def _t_occurrence_time(self, node, ctx):
        direct = self._recorded_occurrence_time(node)
        if direct is not None:
            return direct
        occ = self.pick_occurrence(node["activity"], node["select"], ctx, node.get("where"))
        if is_unknown(occ):
            return occ
        if occ is None:
            return unknown(f"{self.label('activities', node['activity'])} ({node['select'] if isinstance(node['select'], str) else 'nth'}) does not exist yet")
        return self.occ_time(occ, node["basis"])

    def _recorded_occurrence_time(self, node: dict) -> Moment | None:
        """'Actual date of the first (or nth) dose' straight from the record, without building the plan."""
        select = node["select"]
        if node.get("where") or node["basis"] not in ("actual_start", "actual_end", "completed"):
            return None
        index = 1 if select == "first" else (select["nth"] if isinstance(select, dict) else None)
        if index is None:
            return None
        rec = self.recorded(node["activity"], index)
        if rec is None:
            return None
        point = rec.actual_end if node["basis"] in ("actual_end", "completed") and rec.actual_end else rec.actual_start
        if node["basis"] == "actual_end" and rec.actual_end is None:
            return None
        return Moment.at(point) if point is not None else None

    def recorded(self, activity: str, index: int) -> Any:
        raise NotImplementedError

    def occ_time(self, occ: Any, basis: str) -> Moment | Unknown:
        name = f"{self.label('activities', occ.activity)} #{occ.index}"
        if basis == "target":
            return occ.target if occ.target is not None else unknown(f"target date of {name}")
        if basis == "booked":
            return Moment.at(occ.booked) if occ.booked else unknown(f"booked date of {name}")
        if basis in ("actual_start", "completed") and occ.actual_start is not None:
            point = occ.actual_end if basis == "completed" and occ.actual_end is not None else occ.actual_start
            return Moment.at(point)
        if basis == "actual_end" and occ.actual_end is not None:
            return Moment.at(occ.actual_end)
        return unknown(f"{basis.replace('_', ' ')} of {name}")

    def _t_track_time(self, node, ctx):
        occs = [o for o in self.track_occs(node["track"]) if not o.cancelled]
        select = node["select"]
        if select == "current":
            occ = ctx.track_occ if ctx.track_occ is not None and ctx.track_occ.track == node["track"] else self.containing(occs, ctx)
        elif select == "next" and ctx.track_occ is not None and ctx.track_occ.track == node["track"]:
            occ = next((o for o in occs if o.index == ctx.track_occ.index + 1), None)
        elif select == "previous" and ctx.track_occ is not None and ctx.track_occ.track == node["track"]:
            occ = next((o for o in occs if o.index == ctx.track_occ.index - 1), None)
        else:
            occ = self.pick(occs, select, ctx)
        if is_unknown(occ):
            return occ
        if occ is None:
            return unknown(f"{self.label('tracks', node['track'])} has not started")
        name = f"{self.label('tracks', node['track'])}" + (f" {occ.index}" if occ.repeating else "")
        if node["edge"] == "start":
            if node["basis"] == "actual":
                return Moment.at(occ.actual_start) if occ.actual_start is not None else unknown(f"actual start of {name}")
            return occ.start
        if node["basis"] == "actual":
            return Moment.at(occ.actual_end) if occ.actual_end is not None else unknown(f"actual end of {name}")
        return occ.end if occ.end is not None else unknown(f"end of {name}")

    def containing(self, occs: list, ctx: Ctx) -> Any:
        point = Moment.at(ctx.asof) if ctx.candidate_time is None else ctx.candidate_time
        found = None
        for occ in occs:
            if is_unknown(occ.start):
                continue
            if M.compare(occ.start, point, self.cal) in (-1, 0):
                found = occ
        return found

    def _t_trigger_time(self, node, ctx):
        if ctx.trigger is None:
            return unknown("the event that starts this")
        if node["basis"] == "recorded" and isinstance(ctx.trigger.record, FactRec):
            return Moment.at(ctx.trigger.record.times["recorded"])
        return ctx.trigger.time

    def _t_shift(self, node, ctx):
        base = self.time(node["from"], ctx)
        span = self.span(node["by"], ctx)
        if is_unknown(base) or is_unknown(span):
            return merged(base, span)
        return self.shift(base, span)

    def _t_choose(self, node, ctx):
        known: list[Moment] = []
        missing: list[Unknown] = []
        for cand in node["candidates"]:
            if "when" in cand:
                ok = self.cond(cand["when"], ctx)
                if ok is False:
                    continue
                if is_unknown(ok):
                    missing.append(ok)
                    continue
            value = self.time(cand["time"], ctx)
            if is_unknown(value):
                missing.append(value)
                if node["pick"] == "first_available":
                    continue
            else:
                known.append(value)
                if node["pick"] == "first_available":
                    return value
        if node["pick"] == "first_available" or not known:
            return merged(*missing) if missing else unknown("none of the candidate dates applies")
        if missing and node["availability"] == "require_all":
            return merged(*missing)
        pick = M.earliest(known, self.cal) if node["pick"] == "earliest" else M.latest(known, self.cal)
        if missing and node["availability"] == "use_known_provisional":
            needs = merged(*missing).needs
            return Moment(pick.lo, pick.hi, True, needs)
        return pick

    def _t_estimate(self, node, ctx):
        value = self.time(node["required"], ctx)
        if not is_unknown(value):
            return value
        guess = self.time(node["provisional"], ctx)
        if is_unknown(guess):
            return merged(value, guess)
        return Moment(guess.lo, guess.hi, True, value.needs)

    def _t_study_day(self, node, ctx):
        base = self.time(node["from"], ctx)
        if is_unknown(base):
            return base
        numbering = node.get("numbering") or self.numbering_for(node["from"])
        offset = day_offset(node["day"], numbering)
        if is_unknown(offset):
            return offset
        return self.shift(base, ("calendar", offset, "day", "clamp", node.get("calendar")))

    def _t_local_clock(self, node, ctx):
        base = self.time(node["date"], ctx)
        if is_unknown(base):
            return base
        cal = self.calendar(node.get("calendar"))
        at = node["at"]
        if isinstance(at, str):
            clock = time.fromisoformat(at)
        else:
            source = self.time(at["clockOf"], ctx)
            if is_unknown(source):
                return source
            if not source.timed or not source.exact:
                return unknown("the clock time of the reference (recorded without a time)")
            clock = source.lo.astimezone(cal.tz).time().replace(tzinfo=None)

        def on(point):
            day = M.to_date(point, cal)
            return datetime.combine(day, clock, tzinfo=cal.tz)

        return Moment(on(base.lo), on(base.hi), base.provisional, base.basis)

    def _t_calendar_date(self, node, ctx):
        base = self.time(node["from"], ctx)
        if is_unknown(base):
            return base
        cal = self.calendar(node.get("calendar"))
        lo = find_calendar_date(M.to_date(base.lo, cal), node)
        hi = find_calendar_date(M.to_date(base.hi, cal), node)
        if is_unknown(lo) or is_unknown(hi):
            return merged(lo, hi)
        return Moment(lo, hi, base.provisional)

    def _t_align_weekday(self, node, ctx):
        base = self.time(node["from"], ctx)
        if is_unknown(base):
            return base
        cal = self.calendar(node.get("calendar"))
        target = M.WEEKDAYS.index(node["weekday"])
        return self._align(base, cal, lambda d: d.weekday() == target, node["direction"])

    def _t_align_business_day(self, node, ctx):
        base = self.time(node["from"], ctx)
        if is_unknown(base):
            return base
        cal = self.calendar(node.get("calendar"))
        return self._align(base, cal, lambda d: M.is_working(d, cal), node["direction"])

    def _align(self, base: Moment, cal: M.Calendar, ok, direction: str) -> Moment:
        def move(point):
            d = M.to_date(point, cal)
            if ok(d):
                return d
            for step in range(1, 370):
                after, before = d + timedelta(days=step), d - timedelta(days=step)
                if direction in ("on_or_after", "next") and ok(after):
                    return after
                if direction in ("on_or_before", "previous") and ok(before):
                    return before
                if direction == "nearest":
                    if ok(before):
                        return before
                    if ok(after):
                        return after
            return d
        return Moment(move(base.lo), move(base.hi), base.provisional)

    def _t_weekday_in_month(self, node, ctx):
        base = self.time(node["month"], ctx)
        if is_unknown(base):
            return base
        cal = self.calendar(node.get("calendar"))
        weekday = M.WEEKDAYS.index(node["weekday"])

        def nth(point):
            d = M.to_date(point, cal)
            days = [date(d.year, d.month, n) for n in range(1, _cal.monthrange(d.year, d.month)[1] + 1)
                    if date(d.year, d.month, n).weekday() == weekday]
            return days[-1] if node["ordinal"] == "last" else (days[node["ordinal"] - 1] if node["ordinal"] <= len(days) else None)

        lo, hi = nth(base.lo), nth(base.hi)
        if lo is None or hi is None:
            return unknown(f"a {node['ordinal']}th {node['weekday']} in that month")
        return Moment(lo, hi, base.provisional)

    def _t_counted_days(self, node, ctx):
        base = self.time(node["from"], ctx)
        if is_unknown(base):
            return base
        if not base.exact:
            return unknown("the exact start date for counting days")
        cal = self.calendar(node.get("calendar"))
        day = M.to_date(base.lo, cal)
        limit = M.to_date(ctx.asof, cal)
        counted = 0
        while day <= limit:
            ok = self.cond(node["counts"], ctx.but(candidate_time=Moment.at(day)))
            if is_unknown(ok):
                return ok
            if ok:
                counted += 1
                if counted == node["count"]:
                    return Moment.at(day)
            day += timedelta(days=1)
        return unknown(f"{node['count'] - counted} more qualifying days")

    # ---- values -------------------------------------------------------------------------
    def value(self, node: dict, ctx: Ctx) -> Any:
        kind = node.get("kind")
        if kind == "literal":
            return node["value"]
        if kind == "fact_value":
            at_ctx = ctx
            if "at" in node:
                at = self.time(node["at"], ctx)
                if is_unknown(at):
                    return at
                at_ctx = ctx.but(asof=at.hi)
            recs = self.fact_records(node["fact"], at_ctx, node.get("where"))
            if is_unknown(recs):
                return recs
            rec = self.pick(recs, node["select"], at_ctx, fact=node["fact"])
            if is_unknown(rec):
                return rec
            if rec is None:
                return unknown(f"{self.label('facts', node['fact'])} not recorded yet")
            return self.read(rec, node.get("field"))
        if kind == "candidate_value":
            cand = ctx.candidate
            if isinstance(cand, FactRec):
                return self.read(cand, node.get("field"))
            return unknown("a recorded value for the item being evaluated")
        if kind == "metric":
            return self._metric(node, ctx)
        if kind == "duration":
            a, b = self.time(node["from"], ctx), self.time(node["to"], ctx)
            if is_unknown(a) or is_unknown(b):
                return merged(a, b)
            if not (a.exact and b.exact):
                return unknown("exact dates to measure a duration")
            return M.between(a.lo, b.lo, node["unit"], self.cal)
        if kind == "math":
            left, right = self.value(node["left"], ctx), self.value(node["right"], ctx)
            if is_unknown(left) or is_unknown(right):
                return merged(left, right)
            try:
                left, right = float(left), float(right)
            except (TypeError, ValueError):
                return unknown(f"numbers for {node['op']}")
            op = node["op"]
            if op in ("divide", "percent_change") and right == 0:
                return unknown("a non-zero divisor")
            return {"add": left + right, "subtract": left - right, "multiply": left * right,
                    "divide": left / right if right else 0, "minimum": min(left, right), "maximum": max(left, right),
                    "percent_change": (left - right) / right * 100 if right else 0}[op]
        if kind == "case":
            pending: list[Unknown] = []
            for case in node["cases"]:
                ok = self.cond(case["when"], ctx)
                if ok is True:
                    return self.value(case["value"], ctx) if not pending else merged(*pending)
                if is_unknown(ok):
                    pending.append(ok)
            if pending:
                return merged(*pending)
            return self.value(node["else"], ctx) if "else" in node else unknown("a matching case")
        if kind == "dose_level":
            level = self.dose_level(node["dose"], node["which"], ctx)
            if is_unknown(level):
                return level
            return level.get(node["field"]) if level else unknown("a dose level")
        return self._pending(node)

    def read(self, rec: FactRec, field: str | None) -> Any:
        if rec.state != "known":
            return unknown(f"{self.label('facts', rec.fact)} is {rec.state}")
        if field:
            if field not in rec.fields:
                return unknown(f"{self.label('facts', rec.fact)} {field} not recorded")
            return rec.fields[field]
        return rec.value

    def _metric(self, node: dict, ctx: Ctx) -> Any:
        series = node["series"]
        lo = self.time(node["from"], ctx) if "from" in node else None
        hi = self.time(node["to"], ctx) if "to" in node else None
        if is_unknown(lo) or is_unknown(hi):
            return merged(lo, hi)
        if series["kind"] == "facts":
            items = list(self.facts.visible(series["fact"], ctx.asof))
            when = lambda item: Moment.at(item.main_time)  # noqa: E731
        else:
            items = [o for o in self.occs(series["activity"]) if not o.cancelled and o.settled(ctx.asof, self.cal)]
            when = lambda item: item.target if item.actual_start is None else Moment.at(item.actual_start)  # noqa: E731
        kept = []
        now = Moment.at(ctx.asof)
        for item in items:
            t = when(item)
            if is_unknown(t) or t is None:
                if isinstance(item, FactRec) or item.record is None:
                    continue
                t = Moment.at(item.record.recorded)
            if M.compare(t, now, self.cal) == 1:
                continue
            if lo is not None and M.compare(t, lo, self.cal) == -1:
                continue
            if hi is not None and M.compare(t, hi, self.cal) == 1:
                continue
            kept.append(item)
        tests = []
        for item in kept:
            sub = ctx.but(candidate=item)
            results = [self.cond(w, sub) for w in (series.get("where"), node.get("where")) if w]
            if any(r is False for r in results):
                tests.append(False)
            elif any(is_unknown(r) for r in results):
                tests.append(merged(*results))
            else:
                tests.append(True)
        op = node["op"]
        if op == "consecutive":
            run = 0
            for t in reversed(tests):
                if is_unknown(t):
                    return t
                if not t:
                    break
                run += 1
            return run
        if any(is_unknown(t) for t in tests):
            return merged(*tests)
        chosen = [item for item, t in zip(kept, tests) if t]
        if op == "count":
            return len(chosen)
        field = series.get("field")
        values = []
        for item in chosen:
            v = self.read(item, field) if isinstance(item, FactRec) else None
            if is_unknown(v):
                return v
            if v is not None:
                values.append(v)
        if op in ("first", "last"):
            return (values[0] if op == "first" else values[-1]) if values else unknown("a recorded value")
        numbers = [float(v) for v in values]
        if not numbers:
            return unknown("recorded values")
        return {"sum": sum(numbers), "minimum": min(numbers), "maximum": max(numbers),
                "average": sum(numbers) / len(numbers)}[op]

    # ---- conditions ---------------------------------------------------------------------
    def cond(self, node: dict, ctx: Ctx) -> Any:
        kind = node.get("kind")
        if kind == "literal":
            return bool(node["value"])
        if kind == "all":
            results = [self.cond(c, ctx) for c in node["conditions"]]
            if any(r is False for r in results):
                return False
            return True if all(r is True for r in results) else merged(*results)
        if kind == "any":
            results = [self.cond(c, ctx) for c in node["conditions"]]
            if any(r is True for r in results):
                return True
            return False if all(r is False for r in results) else merged(*results)
        if kind == "not":
            r = self.cond(node["condition"], ctx)
            return r if is_unknown(r) else not r
        if kind == "at_least":
            results = [self.cond(c, ctx) for c in node["conditions"]]
            yes = sum(r is True for r in results)
            maybe = sum(is_unknown(r) for r in results)
            top = node.get("max")
            if yes >= node["min"] and (top is None or yes + maybe <= top):
                return True
            if yes + maybe < node["min"] or (top is not None and yes > top):
                return False
            return merged(*results)
        if kind == "compare":
            a, b = self.value(node["left"], ctx), self.value(node["right"], ctx)
            if is_unknown(a) or is_unknown(b):
                return merged(a, b)
            return compare_values(a, node["op"], b)
        if kind == "in":
            a = self.value(node["value"], ctx)
            if is_unknown(a):
                return a
            values = [self.value(v, ctx) for v in node["values"]]
            if any(compare_values(a, "eq", v) is True for v in values if not is_unknown(v)):
                return True
            return merged(*values) if any(is_unknown(v) for v in values) else False
        if kind == "between":
            v, lo, hi = (self.value(node[k], ctx) for k in ("value", "low", "high"))
            if any(is_unknown(x) for x in (v, lo, hi)):
                return merged(v, lo, hi)
            inc = node["inclusive"]
            low_ok = v >= lo if inc in ("both", "low") else v > lo
            high_ok = v <= hi if inc in ("both", "high") else v < hi
            return bool(low_ok and high_ok)
        if kind == "time_compare":
            a, b = self.time(node["left"], ctx), self.time(node["right"], ctx)
            if is_unknown(a) or is_unknown(b):
                return merged(a, b)
            order = M.compare(a, b, self.cal)
            if order is None:
                return unknown("which of two dates comes first")
            return OPS[node["op"]](order, 0)
        if kind == "occurrence_status":
            occ = self.pick_occurrence(node["activity"], node["select"], ctx, None)
            if is_unknown(occ):
                return occ
            if occ is None:
                return unknown(f"{self.label('activities', node['activity'])} occurrence")
            return occ.status_is(node["status"])
        if kind == "candidate_status":
            cand = ctx.candidate
            if cand is None or not hasattr(cand, "status_is"):
                return unknown("the occurrence being evaluated")
            return cand.status_is(node["status"])
        if kind == "event_presence":
            frm, through = self.time(node["from"], ctx), self.time(node["through"], ctx)
            if is_unknown(frm) or is_unknown(through):
                return merged(frm, through)
            want_present = node["expects"] == "present"
            future = M.compare(through, Moment.at(ctx.asof), self.cal) != -1
            pending = []
            for rec in self.facts.visible(node["fact"], ctx.asof):
                t = Moment.at(rec.main_time)
                if M.compare(t, frm, self.cal) == -1 or M.compare(t, through, self.cal) == 1:
                    continue
                if "where" in node:
                    ok = self.cond(node["where"], ctx.but(candidate=rec))
                    if is_unknown(ok):
                        pending.append(ok)
                        continue
                    if not ok:
                        continue
                return want_present
            if pending:
                return merged(*pending)
            if future:
                return unknown(f"whether {self.label('facts', node['fact'])} happens by then")
            return not want_present
        if kind == "fact_state":
            recs = self.facts.visible(node["fact"], ctx.asof)
            rec = self.pick(recs, node["select"], ctx, fact=node["fact"])
            if is_unknown(rec):
                return rec
            return rec is not None and rec.state == node["state"]
        if kind == "holds_for":
            return self._holds_for(node, ctx)
        if kind == "track_state":
            at = self.time(node["at"], ctx)
            if is_unknown(at):
                return at
            state = self.track_state(node["track"], at)
            if is_unknown(state):
                return state
            return state == node["state"]
        return self._pending(node)

    def _holds_for(self, node: dict, ctx: Ctx) -> Any:
        if "span" in node:
            span = self.span(node["span"], ctx)
            if is_unknown(span):
                return span
            now = Moment.at(ctx.asof)
            start = self.shift(now, span, -1)
            if is_unknown(start):
                return start
            points = [p for p in self.facts.change_times() if M.compare(Moment.at(p), start, self.cal) != -1
                      and M.compare(Moment.at(p), now, self.cal) != 1]
            for point in [start.lo] + points:
                ok = self.cond(node["condition"], ctx.but(asof=point))
                if ok is not True:
                    return ok if is_unknown(ok) else False
            return True
        series = node["series"]
        if series["kind"] == "facts":
            items = list(self.facts.visible(series["fact"], ctx.asof))
        else:
            now = Moment.at(ctx.asof)
            items = [o for o in self.occs(series["activity"]) if not o.cancelled and o.settled(ctx.asof, self.cal)
                     and not (isinstance(o.target, Moment) and o.actual_start is None and M.compare(o.target, now, self.cal) == 1)]
        need = node["assessments"]
        results = [self.cond(node["condition"], ctx.but(candidate=item)) for item in items]
        if node["consecutive"]:
            run = 0
            for r in reversed(results):
                if is_unknown(r):
                    return r
                if not r:
                    break
                run += 1
            return run >= need
        if any(is_unknown(r) for r in results):
            return merged(*results)
        return sum(1 for r in results if r) >= need

    # ---- selection ----------------------------------------------------------------------
    def fact_records(self, fact: str, ctx: Ctx, where: dict | None) -> list | Unknown:
        recs = self.facts.visible(fact, ctx.asof)
        if not where:
            return recs
        out = []
        for rec in recs:
            ok = self.cond(where, ctx.but(candidate=rec))
            if is_unknown(ok):
                return ok
            if ok:
                out.append(rec)
        return out

    def pick(self, items: list, select: Any, ctx: Ctx, fact: str | None = None) -> Any:
        if isinstance(select, dict):
            n = select["nth"]
            return items[n - 1] if len(items) >= n else None
        if select == "first":
            return items[0] if items else None
        if select in ("last", "current"):
            return items[-1] if items else None
        if select == "triggering":
            record = ctx.trigger.record if ctx.trigger is not None else None
            if isinstance(record, FactRec) and fact is not None:
                if record.fact == fact:
                    return self.facts.latest_version(fact, record.index, ctx.asof) or record
            if record is not None and record in items:
                return record
            return unknown("the record that started this rule")
        if select in ("previous", "next", "same_index"):
            cand = ctx.candidate
            if cand is not None and cand in items:
                i = items.index(cand)
                if select == "same_index":
                    return cand
                j = i - 1 if select == "previous" else i + 1
                return items[j] if 0 <= j < len(items) else None
            if select == "previous":
                return items[-2] if len(items) >= 2 else None
            return None
        return None

    def pick_occurrence(self, activity: str, select: Any, ctx: Ctx, where: dict | None) -> Any:
        occs = [o for o in self.occs(activity) if not o.cancelled]
        if where:
            kept = []
            for occ in occs:
                ok = self.cond(where, ctx.but(candidate=occ))
                if is_unknown(ok):
                    return ok
                if ok:
                    kept.append(occ)
            occs = kept
        if select == "same_index":
            if ctx.parent is not None and ctx.parent.activity == activity:
                return ctx.parent
            if ctx.parent is not None:  # a sibling at the same visit (the biopsy this monitoring follows)
                siblings = [o for o in occs if o.parent is ctx.parent]
                if siblings:
                    return siblings[0]
            if ctx.track_occ is not None:
                same = [o for o in occs if o.track_occ is ctx.track_occ]
                if same:
                    return same[0]
            cand = ctx.candidate
            if cand is not None and hasattr(cand, "index"):
                return next((o for o in occs if o.index == cand.index), None)
            return None
        if select == "current":
            if ctx.track_occ is not None:
                same = [o for o in occs if o.track_occ is ctx.track_occ]
                if same:
                    return same[0]
            if ctx.candidate_time is not None:
                day = M.to_date(ctx.candidate_time.lo, self.cal)
                return next((o for o in occs if not is_unknown(o.target) and o.target is not None
                             and M.to_date(o.target.lo, self.cal) == day), None)
            return self.containing_occ(occs, ctx)
        if select == "triggering":
            record = ctx.trigger.record if ctx.trigger is not None else None
            return record if record in occs else unknown("the occurrence that started this rule")
        if select in ("previous", "next") and ctx.candidate is not None and getattr(ctx.candidate, "activity", None) == activity:
            i = next((k for k, o in enumerate(occs) if o is ctx.candidate), None)
            if i is not None:
                j = i - 1 if select == "previous" else i + 1
                return occs[j] if 0 <= j < len(occs) else None
        if select in ("last", "first", "previous") or isinstance(select, dict):
            # "last" and "first" mean of the occurrences that exist; planned ones count only with a target.
            return self.pick(occs, select, ctx)
        return self.pick(occs, select, ctx)

    def containing_occ(self, occs: list, ctx: Ctx) -> Any:
        now = Moment.at(ctx.asof)
        found = None
        for occ in occs:
            if occ.target is None or is_unknown(occ.target):
                continue
            if M.compare(occ.target, now, self.cal) in (-1, 0):
                found = occ
        return found


def compare_values(a: Any, op: str, b: Any) -> Any:
    if isinstance(a, bool) or isinstance(b, bool):
        if op not in ("eq", "ne"):
            return unknown("an order between yes/no values")
        return OPS[op](bool(a), bool(b))
    if isinstance(a, (int, float)) or isinstance(b, (int, float)):
        try:
            return OPS[op](float(a), float(b))
        except (TypeError, ValueError):
            return unknown(f"numbers to compare ({a!r}, {b!r})")
    if op in ("eq", "ne"):
        return OPS[op](str(a).strip().lower(), str(b).strip().lower())
    return OPS[op](str(a), str(b))


def day_offset(day: int, numbering: dict | None) -> int | Unknown:
    """Calendar days from the anchor to study day N, using the protocol's numbering."""
    if numbering is None:
        return unknown("how study days count from this anchor (Day 0 or Day 1)")
    anchor_day = numbering["anchorDay"]
    if anchor_day == 0:
        return day
    if day >= 1:
        return day - 1
    if numbering["beforeAnchor"] == "skip_zero":
        return day
    if numbering["beforeAnchor"] == "continuous":
        return day - 1
    return unknown("how study days before Day 1 are counted")


def find_calendar_date(start: date, node: dict) -> date | Unknown:
    month, day, direction = node["month"], node["day"], node["direction"]
    forward = direction in ("on_or_after", "after")
    inclusive = direction in ("on_or_after", "on_or_before")
    for step in range(0, 800):
        probe_month = start.month + (step if forward else -step) if month is None else None
        if month is None:
            year = start.year + (probe_month - 1) // 12
            m = (probe_month - 1) % 12 + 1
        else:
            year = start.year + (step if forward else -step)
            m = month
        last = _cal.monthrange(year, m)[1]
        if day == "last":
            candidate = date(year, m, last)
        elif day <= last:
            candidate = date(year, m, day)
        elif node["missingDay"] == "clamp":
            candidate = date(year, m, last)
        elif node["missingDay"] == "next_month":
            candidate = date(year, m, last) + timedelta(days=1)
        elif node["missingDay"] == "skip":
            continue
        else:
            return unknown(f"what happens to day {day} in a month without it")
        if (candidate > start) if forward else (candidate < start):
            return candidate
        if inclusive and candidate == start:
            return candidate
    return unknown("a matching calendar date")
