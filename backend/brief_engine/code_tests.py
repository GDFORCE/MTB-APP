"""Run the locked protocol-specific tests and independent second reading on each template."""
from __future__ import annotations

import json
import os
from pathlib import Path

import protocol_suite
from anchor import anchor_input_of, unresolved_text  # noqa: F401  (anchor_input_of kept importable here)
from specmethod import expect
from specmethod.reader import pages, quote_problem


def enabled() -> bool:
    return (os.getenv("BRIEF_CODE_TESTS") or "1").strip() not in ("0", "false", "off", "no")


def ids_from_brief(brief: dict) -> dict:
    """The brief's ids in the shape expect.py reads."""
    tc = brief.get("time_convention") or {}
    inputs = brief.get("inputs") or []
    return {"anchor": tc.get("anchor_visit"), "anchor_input": anchor_input_of(brief), "screen_input": None,
            "anchor_unresolved": None if anchor_input_of(brief) else unresolved_text(brief),
            "day_zero": bool(tc.get("day_zero_exists")),
            "visits": [{"id": v["id"], "name": v.get("name") or v["id"]} for v in brief.get("visits") or []],
            "inputs": [{"id": i["id"], "type": i.get("type"), "choices": i.get("choices")} for i in inputs],
            "decisions": [{"id": d["id"], "at": d.get("at"), "what": d.get("what")} for d in brief.get("decisions") or []],
            "events": [{"id": e["id"], "name": e.get("name"), "inputs": e.get("inputs")} for e in brief.get("events") or []]}


async def prepare(run: Path, llm) -> dict:
    from template_writer import writer_brief_md

    handoff = run / "handoff"
    brief = json.loads((handoff / "brief.json").read_text(encoding="utf-8"))
    P = ids_from_brief(brief)
    brief_md = writer_brief_md((handoff / "brief.md").read_text(encoding="utf-8"))
    primary = await protocol_suite.write(run, llm, brief, brief_md, P)
    second = await expect.write(run, llm, P, second=True, source=primary["source"])
    return {"primary": primary, "second": second, "brief": brief}


def tests_text(tests: list[dict]) -> str:
    return json.dumps([{k: t[k] for k in ("id", "story", "covers", "record", "today", "expect", "quote", "page") if k in t}
                       for t in tests], ensure_ascii=False, separators=(",", ":"))


def first_payload(docs: dict) -> str:
    return ("\n\n# LOCKED TESTS (written from the protocol before any code; your schedule.py must pass them)\n"
            "Each test is a patient record, the date `today`, and what the protocol says must happen to each visit "
            "(`date` is arithmetic from a record date: {from, days} or {from, months} in calendar months). "
            "Each expected dated administration needs a visible calendar row with its activity. "
            "Check occurrence numbers, windows, conditions and questions wherever asserted. A separate set "
            "of tests you do not see also runs. If a test contradicts the protocol, add it to "
            "`TEST_DISPUTES = [{\"test\", \"visit\", \"quote\", \"page\", \"reason\"}]` (quote word for word, 4+ words) "
            "for review. A dispute does not change the locked protocol tests. Define `TEST_DISPUTES = []` when you have none.\n"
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

    brief = docs.get("brief") or {}
    activities: dict[str, list[str]] = {}
    for a in brief.get("activities") or []:
        label = a["activity"].replace("_", " ") + (f" ({a['variant'].replace('_', ' ')})" if a.get("variant") else "")
        for vid in a.get("visits") or []:
            activities.setdefault(vid, []).append(label)
    event_ids = {e["id"] for e in brief.get("events") or []}
    inputs = {}
    for i in brief.get("inputs") or []:
        triggers = set(i.get("triggers") or [])
        inputs[i["id"]] = None if triggers and triggers <= event_ids else i.get("stage")
    f1 = expect.compare(primary, res1, activities=activities, inputs=inputs)
    f2 = expect.compare(second, res2, activities=activities, inputs=inputs)
    locked = "format" in docs["primary"]
    missing = list(docs["primary"].get("missing") or [])
    if locked and not second and "the independent reading of this protocol revision" not in missing:
        missing.append("the independent reading has no usable tests")
    return {"fails": f1 if locked else open_(f1), "second_fails": f2 if locked else open_(f2),
            "disputed": [f for f in f1 + f2 if f not in open_(f1 + f2)],
            "disputes": disputes, "tests": len(primary), "second_tests": len(second),
            "coverage_missing": missing}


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
    def passed(total, fails):
        ids = {f["test"] for f in fails}
        return 0 if "*" in ids else max(0, total - len(ids))

    n1 = passed(t["tests"], t["fails"])
    n2 = passed(t["second_tests"], t["second_fails"])
    L = [f"Tests  {n1}/{t['tests']} locked tests pass"
         + (f"; {len(docs['primary'].get('set_aside') or [])} set aside (unusable)" if docs["primary"].get("set_aside") else ""),
         *[f"  FAIL {f['test']} {f['visit']}: expected {f['expected']}, got {f['got']} (p{f.get('page')})" for f in t["fails"]],
         f"Tests  {n2}/{t['second_tests']} separate tests (second reading) pass",
         *[f"  FAIL {f['test']} {f['visit']}: expected {f['expected']}, got {f['got']} (p{f.get('page')})" for f in t["second_fails"]]]
    if "format" in docs["primary"]:
        total = len(docs["primary"]["requirements"])
        gaps = t["coverage_missing"]
        exact_missing = sum(case in docs["primary"]["requirements"] for case in gaps)
        L += [f"Coverage {total - exact_missing}/{total} brief cases have protocol tests",
              *(f"  FAIL no source-backed test for {case}" for case in gaps)]
    L += [f"  REVIEW dispute {d.get('test')} {d.get('visit') or ''}: {d.get('reason')} (p{d.get('page')})" for d in t["disputes"] if "refused" not in d]
    return L


def load_docs(run: Path) -> dict | None:
    directory = run / "template"
    a, b = directory / protocol_suite.FILENAME, directory / "second_reading.json"
    if not a.exists():
        a = directory / "expectations.json"       # saved templates with the original locked tests
    if not a.exists():
        return None
    primary = json.loads(a.read_text(encoding="utf-8"))
    second = json.loads(b.read_text(encoding="utf-8")) if b.exists() else {"tests": [], "set_aside": []}
    brief_file = run / "handoff" / "brief.json"
    brief = json.loads(brief_file.read_text(encoding="utf-8")) if brief_file.exists() else {}
    if "format" in primary:
        from template_writer import writer_brief_md

        brief_md = writer_brief_md((brief_file.parent / "brief.md").read_text(encoding="utf-8"))
        if primary["source"] != protocol_suite.snapshot(brief, brief_md, pages(run)):
            primary = {**primary, "missing": ["the locked tests belong to a different brief or protocol revision"]}
        if second.get("source") != primary["source"]:
            primary["missing"] = [*primary.get("missing", []), "the independent reading of this protocol revision"]
            second = {"tests": [], "set_aside": []}
    return {"primary": primary, "second": second, "brief": brief}
