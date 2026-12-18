"""Which date input dates the anchor visit (Day 1 or Day 0), and the dates a made-up new patient gets for the other
dates asked at enrolment. Both come from the brief (the protocol's own wording), never from a fixed default: when the
brief does not settle it, the answer is None / "not stated" and the caller lists it to review (2026-12-10, owner:
"some protocols have Day 0 and some Day 1, it has to be based on the protocol").
No imports beyond the standard library: template_runner and code_tests both use it."""
from __future__ import annotations

import re
from datetime import date, timedelta


def _dates(brief: dict) -> list[dict]:
    return [i for i in brief.get("inputs") or [] if i.get("type") == "date" and i.get("id")]


def anchor_candidates(brief: dict) -> list[dict]:
    """Scored date inputs, best first: relations counted from the anchor visit that name the input (2 each), the
    input's own note naming the anchor visit, its Day (0 or 1, from day_zero_exists) or "anchor" (1)."""
    tc = brief.get("time_convention") or {}
    anchor = str(tc.get("anchor_visit") or "")
    rules = [str(r.get("rule") or "") for r in brief.get("relations") or [] if anchor and r.get("frm") == anchor]
    day = "day 0" if tc.get("day_zero_exists") else "day 1"
    out = []
    for i in _dates(brief):
        iid, note = str(i["id"]), str(i.get("note") or "").lower()
        s = 2 * sum(bool(re.search(rf"\b{re.escape(iid)}\b", r)) for r in rules)
        s += 1 if (anchor and re.search(rf"\b{re.escape(anchor.lower())}\b", note)) or day in note or "anchor" in note else 0
        out.append({"id": iid, "score": s, "initial": i.get("stage") == "initial", "note": i.get("note") or ""})
    return sorted(out, key=lambda c: -c["score"])


def anchor_visit_input(brief: dict) -> str | None:
    """The date input named by the Day 0 / Day 1 visit's own `anchor` field: the time convention's anchor visit, else
    the only visit whose `day` is the protocol's first day (0 or 1, from day_zero_exists). None when that visit names
    no date input (e.g. it counts from another visit)."""
    tc = brief.get("time_convention") or {}
    visits = [v for v in brief.get("visits") or [] if isinstance(v, dict) and v.get("id")]
    av = str(tc.get("anchor_visit") or "")
    found = [v for v in visits if str(v["id"]) == av] if av else []
    if not found:
        first = 0 if tc.get("day_zero_exists") else 1
        found = [v for v in visits if v.get("day") == first]
        found = found if len(found) == 1 else []
    if not found:
        return None
    named = str(found[0].get("anchor") or "")
    return named if named in {str(i["id"]) for i in _dates(brief)} else None


def anchor_input_of(brief: dict) -> str | None:
    """The anchor's date input, or None when the brief does not tell. First the input the anchor visit's own `anchor`
    field names (2026-12-16: NCT05686928 tied screening_date and day0_date on text scores although V2 has
    anchor = day0_date); only when no visit names one, the text scores (None when two inputs score the same, or
    nothing names the anchor and more than one date is asked at enrolment). Never the first input by default:
    NCT03421431 asks screening_date before day1_date and would count every visit from screening."""
    named = anchor_visit_input(brief)
    if named:
        return named
    cands = anchor_candidates(brief)
    if not cands:
        return None
    best = cands[0]
    if best["score"] > 0:
        return best["id"] if sum(c["score"] == best["score"] for c in cands) == 1 else None
    initial = [c for c in cands if c["initial"]]
    return initial[0]["id"] if len(initial) == 1 else None      # the only date asked at enrolment dates Day 1/0


def unresolved_text(brief: dict) -> str:
    tc = brief.get("time_convention") or {}
    names = ", ".join(f"{c['id']} ({c['note'][:60]})" for c in anchor_candidates(brief)[:6]) or "none"
    return (f"the brief does not say which date input dates the anchor visit {tc.get('anchor_visit')} "
            f"(Day {0 if tc.get('day_zero_exists') else 1}); candidates: {names}")


_NUM = r"([+-])\s*(\d+)"


_UNIT = {"d": 1, "day": 1, "days": 1, "w": 7, "wk": 7, "week": 7, "weeks": 7}
_TERM = r"([A-Za-z_]\w*)(?:\s*([+-])\s*(\d+)\s*([A-Za-z]+)?)?"
_CMP = re.compile(rf"(?<!\w)(?={_TERM}\s*(>=|<=|≥|≤|==|=|>|<)\s*{_TERM})")
_FLIP = {">=": "<=", "<=": ">=", ">": "<", "<": ">", "=": "=", "==": "=", "≥": "<=", "≤": ">="}


def _offset(sign, num, unit) -> int | None:
    """`+ 45 days` -> 45; no number -> 0; months/years (no fixed day count) -> None."""
    if not num:
        return 0
    mult = _UNIT.get((unit or "d").lower())
    if mult is None:
        return None
    return int(num) * mult * (-1 if sign == "-" else 1)


def _gap(rule: str, a: str, b: str) -> tuple[int | None, int | None] | None:
    """Days from input b to input a (a - b) allowed by a relation, as (lowest, highest); None = that side is open.
    Reads `a in [b + x, b + y]` (or `b - x`) and one-sided limits in either order: `a >= b`, `a <= b + 45 days`,
    `b + 1 < a`, chained `b + 1 <= a <= b + 28`; weeks count 7 days; month/year offsets are not read. None when the
    rule states nothing about a and b (2026-12-18, NCT01302080: `baseline_date >= consent_date` was not read)."""
    m = re.search(rf"\b{re.escape(a)}\b\s*(?:in|within|∈)\s*\[\s*{re.escape(b)}\s*(?:{_NUM})?\s*,\s*{re.escape(b)}\s*(?:{_NUM})?\s*\]", rule)
    if m:
        lo = int(m.group(2) or 0) * (-1 if m.group(1) == "-" else 1)
        hi = int(m.group(4) or 0) * (-1 if m.group(3) == "-" else 1)
        return (min(lo, hi), max(lo, hi))
    lo = hi = None
    for c in _CMP.finditer(rule):
        left, ls, ln, lu, op, right, rs, rn, ru = c.groups()
        if (left, right) == (b, a):                       # `b + x OP a + y` -> `a + y FLIP(OP) b + x`
            left, ls, ln, lu, right, rs, rn, ru, op = right, rs, rn, ru, left, ls, ln, lu, _FLIP[op]
        if (left, right) != (a, b):
            continue
        lo_off, ro_off = _offset(ls, ln, lu), _offset(rs, rn, ru)
        if lo_off is None or ro_off is None:
            continue
        d = ro_off - lo_off                               # a OP b + d
        op = {"≥": ">=", "≤": "<=", "==": "="}.get(op, op)
        if op in (">=", ">", "="):
            v = d + (1 if op == ">" else 0)
            lo = v if lo is None else max(lo, v)
        if op in ("<=", "<", "="):
            v = d - (1 if op == "<" else 0)
            hi = v if hi is None else min(hi, v)
    return None if lo is None and hi is None else (lo, hi)


def enrolment_dates(brief: dict, anchor_day: date) -> tuple[dict[str, str], list[str]]:
    """Dates a made-up new patient gets for every date asked at enrolment: the anchor input on anchor_day, every other
    one at the nearest gap the brief's relations allow (e.g. `day1_date in [screening_date + 1, screening_date + 28]`
    puts screening 1 day before Day 1). An input with no stated gap stays on anchor_day and is listed to review."""
    start = [str(i["id"]) for i in _dates(brief) if i.get("stage") == "initial"]
    out = {k: anchor_day.isoformat() for k in start}
    review: list[str] = []
    a = anchor_input_of(brief)
    if not start:
        return out, review
    if a is None:
        if len(start) > 1:
            review.append(f"test patient: {', '.join(start)} all put on {anchor_day.isoformat()} because {unresolved_text(brief)}")
        return out, review
    rules = [str(r.get("rule") or "") for r in brief.get("relations") or []]
    for k in start:
        if k == a:
            continue
        gaps = [g for r in rules for g in [_gap(r, a, k)] if g]
        if gaps:
            los = [g[0] for g in gaps if g[0] is not None]
            his = [g[1] for g in gaps if g[1] is not None]
            lo, hi = (max(los) if los else None), (min(his) if his else None)   # every stated limit together
            if lo is not None and hi is not None and lo > hi:
                review.append(f"test patient: the brief's relations between {a} and {k} cannot all hold "
                              f"({a} - {k} at least {lo} and at most {hi} days); {k} put on the nearest allowed day")
            # the gap nearest to the anchor day within the range
            g = lo if lo is not None and lo > 0 else hi if hi is not None and hi < 0 else 0
            out[k] = (anchor_day - timedelta(days=g)).isoformat()
        else:
            review.append(f"test patient: {k} put on the anchor day {anchor_day.isoformat()}: no relation in the brief states its gap to {a}")
    return out, review
