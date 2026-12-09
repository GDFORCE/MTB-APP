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


def expected_dates(brief: dict, anchor: date) -> dict:
    tc = brief.get("time_convention") or {}
    av, day_zero = tc.get("anchor_visit"), bool(tc.get("day_zero_exists"))
    out = {}
    for v in brief.get("visits", []):
        day = _int(v.get("day"))
        if day is None and _int(v.get("day_from")) is not None and v.get("day_from") == v.get("day_to"):
            day = _int(v.get("day_from"))
        if day is None or (v.get("anchor") and v["anchor"] != av) or (day == 0 and not day_zero):
            continue
        off = day if day_zero else (day - 1 if day > 0 else day)
        out[v["id"]] = (anchor + timedelta(days=off)).isoformat()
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
