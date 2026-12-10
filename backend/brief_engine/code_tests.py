"""Coding test for the template writer (2026-12-10, owner): expected results from the protocol before any code.

Before schedule.py is written, two requests that see the protocol (and only the ids and paths of the brief) write test
patients with what the protocol says must happen to each visit, each with a word-for-word quote checked on its page:
- the LOCKED tests (template/expectations.json) are given to the writer;
- the SECOND READING (template/second_reading.json) is written separately and kept from the writer's first attempt.
Expected dates are arithmetic ({from, days|months}) worked out by code, never by the model. Every attempt is run on
both sets; failures go back to the writer with the app's check. The writer may dispute a test only in schedule.py's
`TEST_DISPUTES = [{"test", "visit", "quote", "page", "reason"}]`; a dispute whose quote is on its page does not count
as a failure but is listed to review. BRIEF_CODE_TESTS=0 turns this off.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

from specmethod import expect
from specmethod.reader import pages, quote_problem


def enabled() -> bool:
    return (os.getenv("BRIEF_CODE_TESTS") or "1").strip() not in ("0", "false", "off", "no")


def anchor_input_of(brief: dict) -> str:
    """The date input that dates the anchor visit (Day 1 / Day 0). Not simply the first initial date input: a
    protocol with a screening date entered first (NCT03421431: screening_date, then day1_date) would count every
    visit from screening. Scored from the brief: relations counted from the anchor visit that name the input, and
    the input's own note naming the anchor visit or Day 1/0."""
    tc = brief.get("time_convention") or {}
    anchor = tc.get("anchor_visit") or ""
    dates = [i for i in brief.get("inputs") or [] if i.get("type") == "date"]
    if not dates:
        return "start_date"
    rules = [str(r.get("rule") or "") for r in brief.get("relations") or [] if r.get("frm") == anchor]
    day = "day 0" if tc.get("day_zero_exists") else "day 1"

    def score(i):
        iid, note = i["id"], str(i.get("note") or "").lower()
        s = 2 * sum(bool(re.search(rf"\b{re.escape(iid)}\b", r)) for r in rules)
        s += 1 if (anchor and re.search(rf"\b{re.escape(anchor.lower())}\b", note)) or day in note or "anchor" in note else 0
        return s + (0.5 if i.get("stage") == "initial" else 0)

    best = max(dates, key=score)   # max keeps the first of equal scores: the old choice when nothing tells them apart
    return best["id"]


def ids_from_brief(brief: dict) -> dict:
    """The brief's ids in the shape expect.py reads."""
    tc = brief.get("time_convention") or {}
    inputs = brief.get("inputs") or []
    return {"anchor": tc.get("anchor_visit"), "anchor_input": anchor_input_of(brief), "screen_input": None,
            "day_zero": bool(tc.get("day_zero_exists")),
            "visits": [{"id": v["id"], "name": v.get("name") or v["id"]} for v in brief.get("visits") or []],
            "inputs": [{"id": i["id"], "type": i.get("type"), "choices": i.get("choices")} for i in inputs],
            "decisions": [{"id": d["id"], "at": d.get("at"), "what": d.get("what")} for d in brief.get("decisions") or []],
            "events": [{"id": e["id"], "name": e.get("name"), "inputs": e.get("inputs")} for e in brief.get("events") or []]}


def paths_text(brief_md: str) -> str:
    """The brief's P-paths (one line each) so the tests cover every path."""
    lines = [ln.strip() for ln in brief_md.splitlines() if re.match(r"^\s*[-*]?\s*\**P\d+\b", ln)]
    return "\n".join(lines) or "(the brief lists no paths)"


async def prepare(run: Path, llm) -> dict:
    handoff = run / "handoff"
    brief = json.loads((handoff / "brief.json").read_text(encoding="utf-8"))
    P = ids_from_brief(brief)
    read = paths_text((handoff / "brief.md").read_text(encoding="utf-8"))
    primary = await expect.write(run, llm, P, read_text=read)
    second = await expect.write(run, llm, P, second=True)
    return {"primary": primary, "second": second}


def tests_text(tests: list[dict]) -> str:
    return json.dumps([{k: t[k] for k in ("id", "story", "record", "today", "expect", "quote", "page") if k in t}
                       for t in tests], ensure_ascii=False)


def first_payload(docs: dict) -> str:
    return ("\n\n# LOCKED TESTS (written from the protocol before any code; your schedule.py must pass them)\n"
            "Each test is a patient record, the date `today`, and what the protocol says must happen to each visit "
            "(`date` is arithmetic from a record date: {from, days} or {from, months} in calendar months). A separate set "
            "of tests you do not see also runs. If a test contradicts the protocol, do not bend the code: add it to "
            "`TEST_DISPUTES = [{\"test\", \"visit\", \"quote\", \"page\", \"reason\"}]` (quote word for word, 4+ words) "
            "and a person decides. Define `TEST_DISPUTES = []` when you have none.\n"
            + tests_text(docs["primary"]["tests"]))


def evaluate(run: Path, code_path: Path, docs: dict) -> dict:
    primary, second = docs["primary"]["tests"], docs["second"]["tests"]
    res1 = expect.run_all(code_path, primary) if primary else {}
    res2 = expect.run_all(code_path, second) if second else {}
    pg = pages(run) or {}
    disputes = []
    for d in (res1.get("_disputes") or []) if isinstance(res1.get("_disputes"), list) else []:
        if not isinstance(d, dict):
            continue
        try:
            prob = quote_problem(pg, int(d.get("page") or 0), str(d.get("quote") or ""))
        except (TypeError, ValueError):
            prob = "no page"
        disputes.append({**d, **({"refused": prob} if prob else {})})
    accepted = {(d.get("test"), d.get("visit")) for d in disputes if "refused" not in d}
    accepted_tests = {t for t, v in accepted if not v}

    def open_(fails):
        return [f for f in fails if (f["test"], f["visit"]) not in accepted and f["test"] not in accepted_tests]

    f1, f2 = expect.compare(primary, res1), expect.compare(second, res2)
    return {"fails": open_(f1), "second_fails": open_(f2), "disputed": [f for f in f1 + f2 if f not in open_(f1 + f2)],
            "disputes": disputes, "tests": len(primary), "second_tests": len(second)}


def score(t: dict) -> int:
    return 3 * len(t["fails"]) + 2 * len(t["second_fails"])


def failure_text(t: dict) -> str:
    L = []
    if t["fails"]:
        L.append("# LOCKED TESTS THAT FAIL (test, visit: expected -> got; the protocol quote behind the test)")
        L += [f"- {f['test']} ({f.get('story') or ''}) {f['visit']}: expected {f['expected']} -> got {f['got']} | p{f.get('page')}: \"{f.get('quote')}\"" for f in t["fails"]]
    if t["second_fails"]:
        L.append("# SEPARATE TESTS THAT FAIL (written by another reading of the protocol)")
        L += [f"- {f['test']} ({f.get('story') or ''}) {f['visit']}: expected {f['expected']} -> got {f['got']} | p{f.get('page')}: \"{f.get('quote')}\"" for f in t["second_fails"]]
    refused = [d for d in t["disputes"] if "refused" in d]
    if refused:
        L.append("# YOUR TEST_DISPUTES THAT WERE REFUSED")
        L += [f"- {d.get('test')} {d.get('visit') or ''}: {d['refused']}" for d in refused]
    return "\n".join(L)


def report_lines(t: dict, docs: dict) -> list[str]:
    n1 = t["tests"] - len({f["test"] for f in t["fails"]})
    n2 = t["second_tests"] - len({f["test"] for f in t["second_fails"]})
    L = [f"Tests  {n1}/{t['tests']} locked tests pass"
         + (f"; {len(docs['primary'].get('set_aside') or [])} set aside (unusable)" if docs["primary"].get("set_aside") else ""),
         *[f"  FAIL {f['test']} {f['visit']}: expected {f['expected']}, got {f['got']} (p{f.get('page')})" for f in t["fails"]],
         f"Tests  {n2}/{t['second_tests']} separate tests (second reading) pass",
         *[f"  FAIL {f['test']} {f['visit']}: expected {f['expected']}, got {f['got']} (p{f.get('page')})" for f in t["second_fails"]]]
    L += [f"  REVIEW dispute {d.get('test')} {d.get('visit') or ''}: {d.get('reason')} (p{d.get('page')})" for d in t["disputes"] if "refused" not in d]
    return L


def load_docs(run: Path) -> dict | None:
    a, b = run / "template" / "expectations.json", run / "template" / "second_reading.json"
    if not a.exists():
        return None
    return {"primary": json.loads(a.read_text(encoding="utf-8")),
            "second": json.loads(b.read_text(encoding="utf-8")) if b.exists() else {"tests": [], "set_aside": []}}
