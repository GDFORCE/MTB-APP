"""Formulas (keyword creation step 3) and code tools (step 5), as a flow map uses them.

**A formula** is a JSON expression in the language of kit calc v1 (`app/kit/calc.py`). It is evaluated by that same
interpreter, with its step budget, so a formula cannot loop, read files or call out. On top of calc v1, flow maps add:
- facts:
  - `{"fact": "today"}`;
  - `{"fact": "entries", "id": <input>}`: oldest first, each `{id, date, dates, fields, state}`;
  - `{"fact": "occurrences", "id": <step>}`: each `{key, n, planned, actual, status, window_start, window_end}`;
  - `{"fact": "anchor", "id": <anchor>}`;
  - `{"fact": "answer", "id": <ask>}`;
- operations that follow the protocol's conventions: `add_months(date, n[, monthEnd])` and `add_business(date, n)`;
- `{"var": "this.anchor"}` / `{"var": "this.at"}`: what the place that uses the formula passes in.

A map lists formulas in `formulas`: `{id, returns: date|number|boolean, expr, tests, source, meaning?}`.

**A code tool** is listed in `codeTools`: `{id, returns, code, reads, tests, testsWrittenBy, origin, developerReviewed,
meaning?}`. It runs in `sandbox.py`.

**Where both can be used:**
- as an anchor: `{"kind": "FORMULA" | "CODE", "id": ...}`;
- as a condition: the same, returning yes/no;
- in an `OFFSET-COMPUTED` span: `{"formula": id}` or `{"code": id}`, returning a number.

**A piece only has to be exactly right for its own protocol** (owner's decision, 28 November 2026). A formula or code
tool made for one protocol is not required to be general or reusable. Reuse through the library is optional.

A piece is used only if it is valid and all its tests (at least 2) pass; otherwise the checker blocks the map until the
piece is fixed. Staff are **never asked to supply a schedule value** (a date, an interval) in place of a calculation
(owner's decision, 28 November 2026). If a piece fails while running, for example on data its tests did not foresee:
- the affected dates are `waiting`, with the reason;
- the result lists a **clarification**: a question about the doubt, with the rule's page quote, for the study team.
  The answer is used to correct the piece, not as a date.
"""

from __future__ import annotations

from datetime import date
from typing import Any, Callable

from app.kit import calc as _calc

from . import sandbox
from . import timing as T
from .timing import Unknown, is_unknown, unknown

FACT_KINDS = {"today", "entries", "occurrences", "anchor", "answer"}
EXTRA_OPS = {"add_months": -2, "add_business": 2}
RETURNS = {"date", "number", "boolean"}
CalcError = _calc.CalcError


def validate_formula(expr: Any) -> list[str]:
    problems: list[str] = []
    nodes = 0
    ops = {**_calc.OPS, **EXTRA_OPS}

    def walk(n: Any, depth: int) -> None:
        nonlocal nodes
        nodes += 1
        if depth > _calc.MAX_DEPTH:
            problems.append("the expression is nested too deeply")
            return
        if n is None or isinstance(n, (bool, int, float)):
            return
        if not isinstance(n, dict):
            problems.append(f"not an expression: {n!r}")
            return
        if "op" in n:
            arity = ops.get(n["op"])
            args = n.get("args", [])
            if arity is None:
                problems.append(f"unknown operation {n['op']!r}")
            elif arity >= 0 and len(args) != arity:
                problems.append(f"{n['op']} takes {arity} arguments")
            elif arity < 0 and len(args) < -arity:
                problems.append(f"{n['op']} takes at least {-arity} arguments")
            for a in args:
                walk(a, depth + 1)
        elif "fact" in n:
            if n["fact"] not in FACT_KINDS:
                problems.append(f"unknown fact {n['fact']!r}")
            elif n["fact"] != "today" and not isinstance(n.get("id"), str):
                problems.append(f"fact {n['fact']} needs an id")
        elif "map" in n or "filter" in n:
            if not _calc.NAME.match(str(n.get("as", ""))):
                problems.append("map/filter needs 'as', a short lower-case name")
            walk(n.get("map", n.get("filter")), depth + 1)
            walk(n.get("do", n.get("where")), depth + 1)
        elif "let" in n:
            for value in n["let"].values():
                walk(value, depth + 1)
            walk(n.get("in"), depth + 1)
        elif "record" in n:
            for value in n["record"].values():
                walk(value, depth + 1)
        elif not ("var" in n or "str" in n or ("date" in n and len(n) == 1)):
            problems.append("unknown expression")

    walk(expr, 0)
    if nodes > _calc.MAX_NODES:
        problems.append(f"the expression has more than {_calc.MAX_NODES} parts")
    return problems


class FlowRun(_calc._Run):
    """kit calc v1's interpreter, reading flow-map facts and counting months and business days the protocol's way."""

    def __init__(self, source: Callable[[str, Any], Any], cal: T.Calendar):
        super().__init__({})
        self.source = source
        self.cal = cal

    def fact(self, kind: str, fid: Any) -> Any:
        return self.source(kind, fid)

    def op(self, op: str, args: list, env: dict[str, Any]) -> Any:
        if op in EXTRA_OPS:
            v = [self.ev(a, env) for a in args]
            if any(x is None for x in v):
                return None
            d, n = _calc._d(v[0]), _calc._num(v[1])
            if d is None or n is None or n != int(n):
                raise CalcError(f"{op} needs a date and a whole number")
            if op == "add_months":
                result = T.add_months(d, int(n), v[2] if len(v) > 2 else self.cal.month_end, self.cal)
            else:
                result = T.add_business(d, int(n), self.cal)
            if isinstance(result, Unknown):
                raise CalcError(", ".join(result.needs))
            return result
        return super().op(op, args, env)


def _d(value: Any) -> date | None:
    return date.fromisoformat(value) if isinstance(value, str) else value


def test_source(facts: dict) -> Callable[[str, Any], Any]:
    """Facts for a formula's own tests, written as JSON (dates as YYYY-MM-DD)."""
    def source(kind: str, fid: Any) -> Any:
        if kind == "today":
            return _d(facts.get("today"))
        if kind == "entries":
            return [{**e, "date": _d(e.get("date")), "dates": {k: _d(v) for k, v in (e.get("dates") or {}).items()}}
                    for e in (facts.get("entries") or {}).get(fid, [])]
        if kind == "occurrences":
            return [{**o, **{k: _d(o.get(k)) for k in ("planned", "actual", "window_start", "window_end")}}
                    for o in (facts.get("occurrences") or {}).get(fid, [])]
        if kind == "anchor":
            return _d((facts.get("anchors") or {}).get(fid))
        if kind == "answer":
            return (facts.get("answers") or {}).get(fid)
        raise CalcError(f"unknown fact {kind!r}")
    return source


def evaluate_formula(formula: dict, source: Callable[[str, Any], Any], cal: T.Calendar,
                     this: dict | None = None) -> Any:
    env = {"this": {k: _d(v) for k, v in this.items()}} if this else {}
    return FlowRun(source, cal).ev(formula.get("expr"), env)


def formula_failures(formula: dict, cal: T.Calendar) -> list[str]:
    failures = validate_formula(formula.get("expr"))
    if formula.get("returns") not in RETURNS:
        failures.append(f"returns must be one of {sorted(RETURNS)}")
    tests = formula.get("tests") or []
    if len(tests) < 2:
        failures.append("a formula needs at least 2 tests")
    if failures:
        return failures
    for i, test in enumerate(tests, 1):
        try:
            value = _calc._plain(evaluate_formula(formula, test_source(test.get("facts", {})), cal, test.get("this")))
        except CalcError as exc:
            failures.append(f"test {i}: {exc}")
            continue
        if value != test.get("expect"):
            failures.append(f"test {i}: expected {test.get('expect')!r}, got {value!r}")
    return failures


def typed(value: Any, returns: str, pid: str) -> Any:
    """The value in the shape the place that uses it needs, or Unknown."""
    if returns == "date":
        if isinstance(value, str):
            try:
                return date.fromisoformat(value)
            except ValueError:
                return unknown(f"{pid} gave {value!r}, not a date")
        if isinstance(value, date):
            return value
        return unknown(f"{pid} gave no date")
    if returns == "number":
        if isinstance(value, (int, float)) and not isinstance(value, bool):
            return value
        return unknown(f"{pid} gave no number")
    if isinstance(value, bool):
        return value
    return unknown(f"{pid} gave no yes/no answer")


class Pieces:
    """The formulas and code tools of one map, evaluated for one participant."""

    def __init__(self, follower):
        self.f = follower
        self.formulas = {x["id"]: x for x in follower.m.get("formulas", [])}
        self.tools = {x["id"]: x for x in follower.m.get("codeTools", [])}
        self._failures: dict[str, list[str]] = {}

    def failures(self, pid: str) -> list[str]:
        if pid not in self._failures:
            if pid in self.formulas:
                self._failures[pid] = formula_failures(self.formulas[pid], self.f.cal)
            elif pid in self.tools:
                self._failures[pid] = sandbox.run_tests(self.tools[pid])
            else:
                self._failures[pid] = [f"no formula or code tool has the id {pid!r}"]
        return self._failures[pid]

    def value(self, pid: str, returns: str, this: dict | None = None) -> Any:
        piece = self.formulas.get(pid) or self.tools.get(pid) or {}
        failures = self.failures(pid)
        if failures:
            return self._unusable(pid, piece, f"{pid} could not be used: {failures[0]}")
        if pid in self.formulas:
            try:
                raw = evaluate_formula(piece, self._source, self.f.cal, this)
            except CalcError as exc:
                return self._unusable(pid, piece, f"{pid} failed: {exc}")
        else:
            result = sandbox.run(piece["code"], self._facts(piece), {k: T.iso(v) if isinstance(v, date) else v
                                                                      for k, v in (this or {}).items()})
            if not result.get("ok"):
                return self._unusable(pid, piece, f"{pid} failed: {result.get('error')}")
            raw = result.get("value")
        value = typed(raw, returns, pid)
        return self._unusable(pid, piece, ", ".join(value.needs)) if is_unknown(value) else value

    def _unusable(self, pid: str, piece: dict, reason: str) -> Unknown:
        """The value stays unknown. A clarification about the doubt goes to the study team; never a request for the
        schedule value itself."""
        source = piece.get("source") or {}
        meaning = piece.get("meaning") or "this protocol rule"
        self.f.clarify(pid, f"The calculation for {meaning} could not be completed for this participant ({reason}). "
                            "What does the protocol intend in this situation?", reason, source)
        return unknown(reason)

    # facts, as the follower knows them

    def _source(self, kind: str, fid: Any) -> Any:
        f = self.f
        if kind == "today":
            return f.as_of
        if kind == "entries":
            return [self._entry(t, e) for t, e in f.entries_of(fid)]
        if kind == "occurrences":
            return [self._occ(o) for o in f.step_occurrences(fid)]
        if kind == "anchor":
            point, _ = f.resolve({"kind": "ANCHOR", "id": fid}, f.empty_ctx())
            return None if is_unknown(point) else T.as_date(point, f.cal)
        if kind == "answer":
            answers = f.entries_of(fid)
            return answers[-1][1].fields.get("value") if answers else None
        raise CalcError(f"unknown fact {kind!r}")

    def _entry(self, t, e) -> dict:
        cal = self.f.cal
        return {"id": e.id, "date": T.as_date(t, cal), "dates": {k: T.as_date(v, cal) for k, v in e.dates.items()},
                "fields": dict(e.fields), "state": e.state}

    def _occ(self, o) -> dict:
        cal = self.f.cal

        def d(p):
            return None if p is None or is_unknown(p) else T.as_date(p, cal)
        return {"key": o.key, "n": o.n, "planned": d(o.target), "actual": d(o.actual), "status": o.status,
                "window_start": d(o.earliest), "window_end": d(o.latest)}

    def _facts(self, tool: dict) -> dict:
        """Only what the tool declares in `reads`, as JSON."""
        facts: dict[str, Any] = {"today": self.f.as_of.isoformat()}
        for read in tool.get("reads", []):
            kind, fid = read.get("fact"), read.get("id")
            value = _calc._plain(self._source(kind, fid))
            if kind == "today":
                continue
            bucket = {"entries": "entries", "occurrences": "occurrences", "anchor": "anchors",
                      "answer": "answers"}.get(kind)
            if bucket:
                facts.setdefault(bucket, {})[fid] = value
        return facts
