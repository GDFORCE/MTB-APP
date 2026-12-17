"""Deterministic check of a generated schedule module — works for any protocol.

usage: python check_coverage.py brief.md brief.json schedule.py
1. every S-rule in brief.md is tagged '# S<n>' in the code or listed in SKIPPED
2. every P-path in brief.md has a PATH_EXAMPLES entry, and every example runs
3. nominal_dates(anchor) matches the dates computed from brief.json (fixed-day visits on the main anchor)
Exit code 0 = all good.
"""
import importlib.util
import json
import re
import sys
from datetime import date, timedelta
from pathlib import Path

ANCHOR = date(2027, 1, 4)


def _int(x):
    try:
        return int(float(x))
    except (TypeError, ValueError):
        return None


def _day(v: dict):
    day = _int(v.get("day"))
    if day is None and _int(v.get("day_from")) is not None and v.get("day_from") == v.get("day_to"):
        day = _int(v.get("day_from"))
    return day


def expected_dates(brief: dict, anchor: date) -> dict:
    """Dates of the fixed-day visits counted from the anchor visit, which is on `anchor`.

    2026-12-16 (CRD-09 hand run: a correct template failed 0/4 and wasted 3 fix rounds):
    - counted from the anchor visit's own day, not from Day 0/1: CRD-09's anchor V3 is Day 1 of a protocol with a
      Day 0, so V2 (Day 0) is the day before V3, not the same day;
    - when day numbers restart in each period (the same day number in two periods, e.g. Day 0-3 of period I and of
      period II, on one schedule), only visits of the anchor visit's period are compared: a later period's "Day 1" is dated by its own
      rule (CRD-09: period II at least 21 days after period I), which the protocol tests check."""
    tc = brief.get("time_convention") or {}
    av, day_zero = tc.get("anchor_visit"), bool(tc.get("day_zero_exists"))
    visits = brief.get("visits", []) or []

    def f(d):                                         # days after Day 0 (or Day 1 when there is no Day 0)
        return d if day_zero else (d - 1 if d > 0 else d)

    anchor_v = next((v for v in visits if v.get("id") == av), None)
    anchor_day = _day(anchor_v) if anchor_v else None
    base = f(anchor_day) if anchor_day is not None and (anchor_day != 0 or day_zero) else 0
    periods: dict = {}                               # (schedule, day) -> periods using that day number
    for v in visits:
        d = _day(v)
        if d is not None and v.get("period"):
            periods.setdefault((v.get("schedule"), d), set()).add(v["period"])
    own_schedule = (anchor_v or {}).get("schedule")
    restarts = any(len(p) > 1 for (sch, _), p in periods.items() if sch == own_schedule)
    own_period = (anchor_v or {}).get("period")
    out = {}
    for v in visits:
        day = _day(v)
        if day is None or (v.get("anchor") and v["anchor"] != av) or (day == 0 and not day_zero):
            continue
        if restarts and own_period and v.get("period") and v["period"] != own_period:
            continue
        out[v["id"]] = (anchor + timedelta(days=f(day) - base)).isoformat()
    return out


def main(brief_md, brief_json, module_py) -> int:
    md = Path(brief_md).read_text(encoding="utf-8")
    brief = json.loads(Path(brief_json).read_text(encoding="utf-8"))
    code = Path(module_py).read_text(encoding="utf-8")
    spec = importlib.util.spec_from_file_location("gen", module_py)
    m = importlib.util.module_from_spec(spec)
    sys.modules["gen"] = m
    spec.loader.exec_module(m)
    fail = False

    # 1. rules
    S = set(re.findall(r"^\s*S(\d+)\s*\[", md, re.M))
    done = {n for c in re.findall(r"#[^\n]*", code) for n in re.findall(r"\bS(\d+)\b", c)} | {k.lstrip("S") for k in getattr(m, "SKIPPED", {})}
    miss = sorted(S - done, key=int)
    print(f"S-rules {len(S) - len(miss)}/{len(S)} (skipped {len(getattr(m, 'SKIPPED', {}))})  missing: {miss}")
    fail |= bool(miss) or not S

    # 2. paths
    sec = re.search(r"#+\s*(?:\d+\.\s*)?All patient paths(.*?)(?:\n#+\s|\Z)", md, re.S | re.I)
    P = set(re.findall(r"\bP(\d+)\b", sec.group(1) if sec else ""))
    ex = getattr(m, "PATH_EXAMPLES", {})
    miss = sorted(P - {k.lstrip("P") for k in ex}, key=int)
    print(f"Paths   {len(P) - len(miss)}/{len(P)}  missing: {miss}")
    fail |= bool(miss) or not P
    for pid, inp in ex.items():
        try:
            m.generate_schedule(inp, inp.get("today"))
        except NotImplementedError as e:
            print(f"  {pid} SILENT: {e}")
        except Exception as e:  # noqa: BLE001
            print(f"  {pid} CRASH: {e!r}")
            fail = True

    # 3. dates
    want = expected_dates(brief, ANCHOR)
    if not hasattr(m, "nominal_dates"):
        print("Dates   nominal_dates() missing"); fail = True
    else:
        got = {k: str(v) for k, v in m.nominal_dates(ANCHOR).items()}
        bad = {k: (got.get(k), w) for k, w in want.items() if got.get(k) != w}
        print(f"Dates   {len(want) - len(bad)}/{len(want)} OK" + (f"  wrong (got, want): {bad}" if bad else ""))
        fail |= bool(bad)
    return 1 if fail else 0


if __name__ == "__main__":
    if len(sys.argv) != 4:
        sys.exit(__doc__)
    sys.exit(main(*sys.argv[1:]))
