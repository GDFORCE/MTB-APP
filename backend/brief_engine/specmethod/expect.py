"""Expected results written from the protocol BEFORE any code (locked), a second independent reading, and the
comparison of a schedule.py against both."""
from __future__ import annotations

import json
import subprocess
import sys
from datetime import date, timedelta
from pathlib import Path

from fileio import write_atomic
from specmethod.reader import ask, instructions, pages, quote_problem, spec_pages, summary

HERE = Path(__file__).resolve().parent
TIMEOUT_S = 120


def ids_text(P: dict) -> str:
    day = f"Day {0 if P.get('day_zero') else 1}"
    if P.get("anchor_input"):
        first = f"Anchor date input: `{P['anchor_input']}` (visit {P['anchor']}, {day})."
    else:   # the brief does not settle it: the protocol decides, never a default (2026-12-10)
        first = (f"Anchor date input: NOT SETTLED by the brief ({P.get('anchor_unresolved') or 'no candidate'}). Read in the "
                 f"protocol which entered date is {day} (visit {P['anchor']}) and count each expected date `from` that input.")
    L = [first + (f" Screening date input: `{P['screen_input']}`." if P.get("screen_input") else "")]
    L += [f"visit {v['id']}: {v['name']}" for v in P["visits"]]
    L += [f"input {i['id']} ({i['type']}{', choices ' + str(i['choices']) if i.get('choices') else ''})" for i in P["inputs"]
          if i["id"] not in ("actual_visit_dates", "missed_visits")]
    L += [f"decision {d['id']} at {d['at']}: {d['what']}" for d in P["decisions"]]
    L += [f"event {e['id']}: {e['name']} (inputs {e.get('inputs')})" for e in P["events"]]
    return "\n".join(L)


def _add_months(d: date, n: int) -> date:
    y, m = divmod(d.month - 1 + n, 12)
    y, m = d.year + y, m + 1
    last = [31, 29 if (y % 4 == 0 and (y % 100 or y % 400 == 0)) else 28, 31, 30, 31, 30, 31, 31, 30, 31, 30, 31][m - 1]
    return date(y, m, min(d.day, last))


def resolve_date(exp, record: dict):
    """{from, days|months} -> ISO date; a plain date passes; returns (date|None, problem|None)."""
    if exp in (None, ""):
        return None, None
    if isinstance(exp, str):
        try:
            return date.fromisoformat(exp[:10]).isoformat(), None
        except ValueError:
            return None, f"bad date {exp!r}"
    src = exp.get("from")
    base = record.get(src) or (record.get("actual_visit_dates") or {}).get(src)
    if not base:
        return None, f"date counted from {src!r}, which the record does not give"
    try:
        b = date.fromisoformat(str(base)[:10])
    except ValueError:
        return None, f"bad date in the record for {src!r}"
    if exp.get("months") is not None:
        return _add_months(b, int(exp["months"])).isoformat(), None
    return (b + timedelta(days=int(exp.get("days") or 0))).isoformat(), None


def validate(tests: list[dict], P: dict, pg: dict) -> tuple[list[dict], list[dict]]:
    """Usable tests and set-aside ones (unknown visit, bad date arithmetic, quote not on its page)."""
    vis = {v["id"] for v in P["visits"]}
    ok, bad = [], []
    for t in tests:
        why = []
        if not isinstance(t.get("record"), dict) or not t.get("expect"):
            why.append("no record or no expectations")
        for e in t.get("expect") or []:
            if e.get("visit") not in vis:
                why.append(f"unknown visit {e.get('visit')}")
            _, prob = resolve_date(e.get("date"), t.get("record") or {})
            if prob:
                why.append(prob)
        if t.get("quote") and t.get("page"):
            prob = quote_problem(pg, int(t["page"]), t["quote"])
            if prob:
                why.append(prob)
        else:
            why.append("no quote/page")
        (bad if why else ok).append({**t, "set_aside": why} if why else t)
    return ok, bad


async def write(run: Path, llm, P: dict, second: bool = False, read_text: str | None = None) -> dict:
    """The locked expectations (template/expectations.json) or the second reading (template/second_reading.json)."""
    out = run / "template" / ("second_reading.json" if second else "expectations.json")
    if out.exists():
        return json.loads(out.read_text(encoding="utf-8"))
    pg = pages(run)
    text, sent = spec_pages(pg)
    prefix = instructions("expect") + f"\n\n# THE PROTOCOL ({sent})\n\n" + text
    if second:
        payload = (f"# IDS\n{ids_text(P)}\n\nWrite up to 6 tests, on the paths easiest to get wrong: endings (death, withdrawal,"
                   " end of study), events at different stages, decisions that cancel or add visits. Use ids T101, T102, ...")
    else:
        payload = f"# IDS\n{ids_text(P)}\n\n# HOW THE SCHEDULE WAS READ (for ids and paths; the protocol decides)\n{read_text if read_text is not None else summary(P)}"
    got = await ask(llm, "spec_second" if second else "spec_expect", prefix, payload)
    tests = got.get("tests") or []
    ok, bad = validate(tests, P, pg)
    doc = {"tests": ok, "set_aside": bad, "locked": True}
    out.parent.mkdir(parents=True, exist_ok=True)
    write_atomic(out, json.dumps(doc, ensure_ascii=False, indent=1))
    return doc


def run_all(code_path: Path, tests: list[dict]) -> dict:
    tf = code_path.with_suffix(".tests.json")
    tf.write_text(json.dumps(tests, ensure_ascii=False), encoding="utf-8")
    try:
        done = subprocess.run([sys.executable, "-I", str(HERE / "run_tests.py"), str(code_path), str(tf)],
                              capture_output=True, text=True, encoding="utf-8", timeout=TIMEOUT_S)
        return json.loads(done.stdout.strip().splitlines()[-1])
    except (subprocess.TimeoutExpired, ValueError, IndexError):
        return {"_error": "the tests did not run (timeout or crash)"}


def compare(tests: list[dict], results: dict) -> list[dict]:
    """Every expectation that does not hold: {test, visit, expected, got, quote, page}."""
    fails = []
    if "_refused" in results or "_error" in results:
        return [{"test": "*", "visit": "*", "expected": "the program runs", "got": str(results.get("_refused") or results.get("_error")), "quote": "", "page": None}]
    for t in tests:
        r = results.get(t["id"]) or {}
        if "error" in r:
            fails.append({"test": t["id"], "visit": "*", "expected": "no crash", "got": r["error"], "quote": t.get("quote"), "page": t.get("page"), "story": t.get("story")})
            continue
        rows = {}
        for v in r.get("visits") or []:
            rows.setdefault(v.get("visit") or v.get("id"), v)
        for e in t["expect"]:
            row = rows.get(e["visit"])
            want_date, _ = resolve_date(e.get("date"), t["record"])
            if row is None:
                fails.append({"test": t["id"], "visit": e["visit"], "expected": f"{e.get('status')} {want_date or ''}".strip(), "got": "no row",
                              "quote": t.get("quote"), "page": t.get("page"), "story": t.get("story")})
                continue
            got_date = row.get("actual") if row.get("status") == "done" else row.get("target")
            bad_status = e.get("status") and row.get("status") != e["status"]
            bad_date = want_date and got_date != want_date
            if bad_status or bad_date:
                fails.append({"test": t["id"], "visit": e["visit"], "expected": f"{e.get('status')} {want_date or ''}".strip(),
                              "got": f"{row.get('status')} {got_date or ''}".strip(), "quote": t.get("quote"), "page": t.get("page"), "story": t.get("story")})
    return fails
