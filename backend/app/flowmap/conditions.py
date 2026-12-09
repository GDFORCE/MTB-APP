"""Conditions on arrows, checks and lanes.

Every condition returns True, False or Unknown, and an Unknown says what is missing. A condition about a period that has
not ended yet stays Unknown until the period ends, unless the answer is already decided: one qualifying entry already
makes "at least one" true.
"""

from __future__ import annotations

from typing import Any

from . import timing as T
from .timing import Point, Unknown, is_unknown, merge_unknown, unknown

OPS = {
    "<": lambda a, b: a < b, "<=": lambda a, b: a <= b, ">": lambda a, b: a > b, ">=": lambda a, b: a >= b,
    "==": lambda a, b: a == b, "!=": lambda a, b: a != b, "in": lambda a, b: a in b,
}
FINAL_STATES = {None, "final"}


class ConditionMixin:
    """Mixed into the Follower; uses its cal, as_of, statuses, entries_of, resolve, pieces and empty_ctx."""

    cal: T.Calendar
    as_of: Any
    statuses: dict
    pieces: Any

    def cond(self, c: dict | None, entry=None, at: Point | None = None) -> bool | Unknown:
        if c is None:
            return True
        if not isinstance(c, dict):  # a sentence the checker blocks (condition_not_object); never crash on it
            return unknown("a condition written as a sentence, which the program cannot read")
        if "pending" in c:
            return unknown(f"reviewer question {c['pending']}")
        kind = c.get("kind")
        handler = getattr(self, "_c_" + str(kind).lower().replace("-", "_"), None)
        if handler is None:
            return unknown(f"condition {kind!r} is not built")
        return handler(c, entry, at)

    # ----- combining -----

    def _combine(self, c: dict, entry, at, need: int) -> bool | Unknown:
        values = [self.cond(x, entry, at) for x in c.get("of", [])]
        yes = sum(v is True for v in values)
        maybe = [v for v in values if is_unknown(v)]
        if yes >= need:
            return True
        if yes + len(maybe) < need:
            return False
        return merge_unknown(*maybe)

    def _c_all(self, c, entry, at):
        return self._combine(c, entry, at, len(c.get("of", [])))

    def _c_any(self, c, entry, at):
        return self._combine(c, entry, at, 1)

    def _c_k_of_n(self, c, entry, at):
        return self._combine(c, entry, at, c.get("k", len(c.get("of", []))))

    def _c_not(self, c, entry, at):
        v = self.cond(c.get("of"), entry, at)
        return v if is_unknown(v) else not v

    # ----- values -----

    def _c_compare(self, c, entry, at):
        if c.get("which") in ("any", "all"):
            return self._compare_entries(c, at)
        source = self._source_entry(c, entry, at)
        if is_unknown(source):
            return source
        value = source.fields.get(c.get("field", "value"))
        if value is None:
            return unknown(f"{source.input}.{c.get('field', 'value')}")
        return OPS[c.get("op", "==")](value, c.get("value"))

    def _c_times_normal(self, c, entry, at):
        source = self._source_entry(c, entry, at)
        if is_unknown(source):
            return source
        value = source.fields.get(c.get("field", "value"))
        normal = c.get("normal", source.fields.get(c.get("normalField", "uln")))
        if value is None or normal is None:
            return unknown(f"{source.input} value and normal limit")
        return OPS[c.get("op", ">")](value, c.get("times", 1) * normal)

    def _c_change_from_baseline(self, c, entry, at):
        items = self._upto(c["input"], at)
        if not items:
            return unknown(f"{c['input']} not recorded yet")
        baseline = c.get("baseline", "first")
        if baseline == "first":
            base = items[0][1]
        else:
            matches = [e for t, e in items if self.cond(baseline.get("where"), e, t) is True]
            if not matches:
                return unknown(f"{c['input']} baseline not recorded yet")
            base = matches[0]
        field = c.get("field", "value")
        b, v = base.fields.get(field), items[-1][1].fields.get(field)
        if b is None or v is None:
            return unknown(f"{c['input']}.{field}")
        change = v - b
        if c.get("as") == "percent":
            if b == 0:
                return unknown("a percent change from a baseline of 0")
            change = (v - b) / b * 100
        return OPS[c.get("op", ">=")](change, c.get("value"))

    def _c_value_state(self, c, entry, at):
        items = self._upto(c["input"], at)
        if not items:
            state = "missing"
        else:
            e = items[-1][1]
            if e.state not in FINAL_STATES:
                state = e.state
            elif c.get("field") and e.fields.get(c["field"]) is None:
                state = "missing"
            else:
                state = "known"
        return state == c.get("is", "known")

    # ----- time and history -----

    def _c_within_period(self, c, entry, at):
        start = at
        if c.get("from"):
            start, _ = self.resolve(c["from"], self.empty_ctx(entry))
        end = None
        if c.get("within"):
            if start is None or is_unknown(start):
                return start if is_unknown(start) else unknown("start of the period")
            end = T.shift(start, c["within"], self.cal)
            if is_unknown(end):
                return end
        found = False
        for t, e in self.entries_of(c["input"], c.get("date")):
            if entry is not None and e.id == entry.id:
                continue
            if start is not None and not is_unknown(start) and T.compare(t, start, self.cal) < 0:
                continue
            if end is not None and T.compare(t, end, self.cal) > 0:
                continue
            if self.cond(c.get("where"), e, t) is True:
                found = True
                break
        expect = c.get("happened", True)
        if found:
            return expect
        if end is not None and T.compare(self.as_of, end, self.cal) <= 0:
            return unknown(f"{c['input']}: the period ends {T.iso(end)}")
        return not expect

    def _period(self, c: dict, entry, at) -> tuple[Point, Point] | Unknown:
        """[lo, hi]: `from` + `within` forward, or `within` back from `before` (default: the moment evaluated)."""
        if c.get("from"):
            lo, _ = self.resolve(c["from"], self.empty_ctx(entry))
            if is_unknown(lo):
                return lo
            hi = T.shift(lo, c["within"], self.cal)
            return hi if is_unknown(hi) else (lo, hi)
        hi = at if at is not None else self.as_of
        if c.get("before"):
            hi, _ = self.resolve(c["before"], self.empty_ctx(entry))
            if is_unknown(hi):
                return hi
        lo = T.shift(hi, c["within"], self.cal, -1)
        return lo if is_unknown(lo) else (lo, hi)

    def _matching_in(self, c: dict, lo: Point, hi: Point, exclude=None) -> int:
        count = 0
        for t, e in self.entries_of(c["input"], c.get("date")):
            if exclude is not None and e.id == exclude.id:
                continue
            if T.compare(t, lo, self.cal) >= 0 and T.compare(t, hi, self.cal) <= 0 \
                    and self.cond(c.get("where"), e, t) is True:
                count += 1
        return count

    def _c_lookback(self, c, entry, at):
        period = self._period(c, entry, at)
        if is_unknown(period):
            return period
        lo, hi = period
        if self._matching_in(c, lo, hi, entry if c.get("excludeSelf") else None):
            return True
        if T.compare(self.as_of, hi, self.cal) < 0:
            return unknown(f"{c['input']}: can still be recorded until {T.iso(hi)}")
        return False

    def _c_count_in_period(self, c, entry, at):
        period = self._period(c, entry, at)
        if is_unknown(period):
            return period
        lo, hi = period
        count = self._matching_in(c, lo, hi)
        op, value = c.get("op", ">="), c.get("value", 1)
        result = OPS[op](count, value)
        if T.compare(self.as_of, hi, self.cal) >= 0:
            return result
        if op in (">=", ">") and result:
            return True  # more entries cannot undo it
        if op in ("<", "<=") and not result:
            return False
        return unknown(f"{c['input']}: the period ends {T.iso(hi)}")

    def _c_in_a_row(self, c, entry, at):
        n = c.get("n", 2)
        if c.get("step"):
            rows = sorted((T.parse_point(s["date"], self.cal), s.get("status")) for key, s in self.statuses.items()
                          if key.startswith(c["step"] + "#") and s.get("date"))
            if at is not None:
                rows = [r for r in rows if T.compare(r[0], at, self.cal) <= 0]
            last = rows[-n:]
            return len(last) == n and all(status == c.get("is", "missed") for _, status in last)
        items = self._upto(c["input"], at)[-n:]
        return len(items) == n and all(self.cond(c.get("where"), e, t) is True for t, e in items)

    def _c_sustained(self, c, entry, at):
        ref = at if at is not None else self.as_of
        run_start = None
        for t, e in self._upto(c["input"], ref):
            if self.cond(c.get("where"), e, t) is True:
                run_start = run_start or t
            else:
                run_start = None
        if run_start is None:
            return False
        need = T.shift(ref, c["for"], self.cal, -1)
        if is_unknown(need):
            return need
        return T.compare(run_start, need, self.cal) <= 0

    def _c_min_gap(self, c, entry, at):
        a, _ = self.resolve(c["from"], self.empty_ctx(entry))
        b = at if not c.get("to") else self.resolve(c["to"], self.empty_ctx(entry))[0]
        b = self.as_of if b is None else b
        if is_unknown(a) or is_unknown(b):
            return merge_unknown(a, b)
        need = T.shift(a, c["atLeast"], self.cal)
        return need if is_unknown(need) else T.compare(b, need, self.cal) >= 0

    # ----- status, answers, pieces -----

    def _c_step_status(self, c, entry, at):
        key = c.get("key") or f"{c['step']}#{c.get('occurrence', 1)}"
        status = self.statuses.get(key)
        if not status:
            return unknown(f"status of {key}")
        return status.get("status") == c.get("is", "done")

    def _c_answer(self, c, entry, at):
        answers = self._upto(c["ask"], at)
        if not answers:
            return unknown(f"answer to {c['ask']}")
        value = answers[-1][1].fields.get("value")
        return value in c["in"] if "in" in c else value == c.get("equals")

    def _c_formula(self, c, entry, at):
        return self.pieces.value(c["id"], "boolean", {"at": T.as_date(at, self.cal) if at is not None else self.as_of})

    _c_code = _c_formula

    # ----- helpers -----

    def _upto(self, input_id: str, at: Point | None) -> list:
        items = self.entries_of(input_id)
        if at is not None:
            items = [(t, e) for t, e in items if T.compare(t, at, self.cal) <= 0]
        return items

    def _compare_entries(self, c: dict, at) -> bool | Unknown:
        """COMPARE with which "any" / "all": an input recorded more than once (one FFR per lesion, one value per
        visit) is read entry by entry up to `at`, instead of only its latest entry."""
        input_id, field_name = c.get("input"), c.get("field", "value")
        if input_id is None:
            return unknown("which input the condition reads")
        items = self._upto(input_id, at)
        if not items:
            return unknown(f"{input_id} not recorded yet")
        results = []
        for _, e in items:
            value = e.fields.get(field_name)
            results.append(unknown(f"{input_id}.{field_name}") if value is None
                           else OPS[c.get("op", "==")](value, c.get("value")))
        maybe = [r for r in results if is_unknown(r)]
        if c["which"] == "any":
            if any(r is True for r in results):
                return True
            return merge_unknown(*maybe) if maybe else False
        if any(r is False for r in results):
            return False
        return merge_unknown(*maybe) if maybe else True

    def _source_entry(self, c: dict, entry, at):
        input_id = c.get("input")
        if entry is not None and (input_id is None or input_id == entry.input):
            return entry
        if input_id is None:
            return unknown("which input the condition reads")
        items = self._upto(input_id, at)
        return items[-1][1] if items else unknown(f"{input_id} not recorded yet")

    # provided by the Follower
    def entries_of(self, input_id: str, role: str | None = None) -> list:  # pragma: no cover
        raise NotImplementedError

    def resolve(self, ref, ctx):  # pragma: no cover
        raise NotImplementedError

    def empty_ctx(self, entry=None):  # pragma: no cover
        raise NotImplementedError
