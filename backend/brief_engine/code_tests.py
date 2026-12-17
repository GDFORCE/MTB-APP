"""Run the locked protocol-specific tests and independent second reading on each template."""
from __future__ import annotations

import asyncio
import json
import os
from pathlib import Path

import branch_coverage
import protocol_suite
from anchor import anchor_input_of, unresolved_text  # noqa: F401  (anchor_input_of kept importable here)
from fileio import write_atomic
from specmethod import expect
from specmethod.reader import pages, quote_problem


def enabled() -> bool:
    return (os.getenv("BRIEF_CODE_TESTS") or "1").strip() not in ("0", "false", "off", "no")


def single() -> bool:
    """One test per protocol (2026-12-16, owner; the default since the same day): after the template is written, only
    the one test runs and only what fails is changed - one test.py, one failure table, no second reading, no extra
    requests for more tests mid-loop. BRIEF_TEST=staged brings back the earlier staged checks."""
    return (os.getenv("BRIEF_TEST") or "single").strip().lower() not in ("staged", "old")


def second_enabled() -> bool:
    return not single()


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
    fingerprint = protocol_suite.snapshot(brief, brief_md, pages(run))
    if second_enabled():
        primary, second = await asyncio.gather(
            protocol_suite.write(run, llm, brief, brief_md, P),
            expect.write(run, llm, P, second=True, source=fingerprint))
    else:
        primary, second = await protocol_suite.write(run, llm, brief, brief_md, P), {"tests": [], "set_aside": [], "source": fingerprint}
    if primary["source"] != fingerprint:
        raise ValueError("The reviewed brief changed while generating the test suite")
    return {"primary": primary, "second": second, "brief": brief}


def tests_text(tests: list[dict]) -> str:
    return json.dumps([{k: t[k] for k in ("id", "story", "covers", "record", "today", "expect", "quote", "page") if k in t}
                       for t in tests], ensure_ascii=False, separators=(",", ":"))


def export_pytest(run: Path, docs: dict) -> None:
    """Export the validated AI cases as runnable Python tests. No model text becomes Python source."""
    path = run / "template" / "test_schedule.py"
    ids = [t["id"] for t in docs["primary"]["tests"]]
    write_atomic(path, '''"""Run from backend/brief_engine with python -m pytest <path-to-this-file>."""
from pathlib import Path
import pytest
import code_tests
from template_writer import run_check

RUN = Path(__file__).resolve().parents[1]


@pytest.fixture(scope="module")
def evaluated():
    docs = code_tests.load_docs(RUN)
    assert docs and not docs["revision_errors"]
    code = RUN / "template" / "schedule.py"
    check = run_check(code, RUN / "handoff")
    return check, code_tests.evaluate(RUN, code, docs, check.get("simulation"))


@pytest.mark.parametrize("case_id", ''' + repr(ids) + ''')
def test_patient(case_id, evaluated):
    failures = evaluated[1]["fails"]
    assert not [f for f in failures if f["test"] in ("*", case_id)]


def test_full_coverage(evaluated):
    check, tests = evaluated
    assert not tests["coverage_missing"], tests["coverage_missing"]
    assert not tests["fails"], tests["fails"]
    assert not tests["second_fails"], tests["second_fails"]
    assert check["passed"], check["report"]
''')


def evaluate(run: Path, code_path: Path, docs: dict, simulation: dict | None = None,
             *, previous_results: dict | None = None) -> dict:
    primary, second = docs["primary"]["tests"], docs["second"]["tests"]
    # A gap round only appends patients. The cache is local to ONE unchanged candidate.
    results = previous_results if previous_results is not None else {}
    res1 = results.setdefault("primary", {})
    new = [t for t in primary if t["id"] not in res1]
    if new:
        res1.update(expect.run_all(code_path, new))
    if "second" not in results:
        results["second"] = expect.run_all(code_path, second) if second else {}
    res2 = results["second"]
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
    coverage = {}
    if docs["primary"].get("format") == protocol_suite.FORMAT:
        coverage = branch_coverage.audit(docs["primary"], res1, f1, simulation or {})
        missing = coverage["missing"] + coverage["limits"] + docs.get("revision_errors", [])
    else:
        missing = list(docs["primary"].get("missing") or [])
    # the brief lacks what a protocol-backed test from the extraction needs: no code can fix that, the brief must change
    missing += [f"brief gap: {', '.join(g['needs'])} (for {', '.join(g['cases'])}; p{g.get('page')}: \"{g.get('quote')}\")"
                for g in docs["primary"].get("brief_gaps") or []]
    if locked and not second and second_enabled() and "the independent reading of this protocol revision" not in missing:
        missing.append("the independent reading has no usable tests")
    # situations plan: a dispute whose quote is on its page takes the test out of the failures even in a locked suite
    # (listed to review); before, a wrong locked test failed every fix round until the loop gave up (CG03 2026-12-16)
    strict = locked and protocol_suite.plan() != "situations"
    return {"fails": f1 if strict else open_(f1), "second_fails": f2 if strict else open_(f2),
            "disputed": [f for f in f1 + f2 if f not in open_(f1 + f2)],
            "disputes": disputes, "tests": len(primary), "second_tests": len(second),
            "coverage_missing": missing, "coverage": coverage}


async def fill_gaps(run: Path, llm, candidate: Path, docs: dict, simulation: dict,
                    tests: dict, previous_results: dict) -> dict:
    """Never let the test author see code or actual results. Ask only for unexercised cases."""
    from template_writer import writer_brief_md

    attempts = docs.setdefault("gap_attempts", {})
    while tests.get("coverage") and not any(f["test"] == "*" for f in tests["fails"]):
        needed = [key for key in tests["coverage"]["missing"] if attempts.get(key, 0) < 2]
        if not needed:
            break
        wanted = {**docs["primary"]["requirements"], **branch_coverage.combinations(simulation)}
        gaps = {key: wanted[key] for key in needed}
        brief_md = writer_brief_md((run / "handoff" / "brief.md").read_text(encoding="utf-8"))
        docs["primary"] = await protocol_suite.write(
            run, llm, docs["brief"], brief_md, ids_from_brief(docs["brief"]),
            supplement=gaps, previous=docs["primary"])
        for key in needed:
            attempts[key] = attempts.get(key, 0) + 1
        tests = evaluate(run, candidate, docs, simulation, previous_results=previous_results)
    return tests


def reached_done(docs: dict | None) -> bool:
    """The once-per-run extra test round already ran (this process or a saved run: protocol_tests.json)."""
    return bool(docs and (docs.get("reached_round_done") or (docs.get("primary") or {}).get("reached_round_done")))


async def fill_reached(run: Path, llm, candidate: Path, docs: dict, simulation: dict,
                       tests: dict, previous_results: dict) -> dict:
    """BRIEF_TEST=single (2026-12-16, owner): ONE extra test round per run, asking only for the protocol's own cases
    (rule states, event answers, extraction cases) that no test checks but a made-up patient reached. The made-up
    patient shows the case happens; only a test written from the protocol can say its dates are right. The test
    author still never sees the code or its results: it gets the case keys only."""
    from template_writer import writer_brief_md

    if reached_done(docs) or not tests.get("coverage") or any(f["test"] == "*" for f in tests["fails"]):
        return tests
    unchecked = tests["coverage"].get("unchecked") or {}
    gaps = {k: docs["primary"]["requirements"][k] for k in unchecked if k in docs["primary"]["requirements"]}
    if protocol_suite.plan() == "situations":     # rule states: part 1 already checks each rule acts and is shown
        gaps = {k: v for k, v in gaps.items() if not k.startswith("rule:")}
    # the flag lives in the locked protocol_tests.json (2026-12-16): kept in memory only, a resumed run and every
    # hand-run restart asked this round again. Set once the round is written: a run stopped while it was being
    # written asks it again on resume.
    if gaps:
        brief_md = writer_brief_md((run / "handoff" / "brief.md").read_text(encoding="utf-8"))
        docs["primary"] = await protocol_suite.write(run, llm, docs["brief"], brief_md, ids_from_brief(docs["brief"]),
                                                     supplement=gaps, previous=docs["primary"])
    docs["reached_round_done"] = docs["primary"]["reached_round_done"] = True
    protocol_suite.save(run, docs["primary"])
    if not gaps:
        return tests
    docs["reached_round"] = sorted(gaps)
    return evaluate(run, candidate, docs, simulation, previous_results=previous_results)


def summary(tests: dict) -> dict:
    return {k: tests[k] for k in ("fails", "second_fails", "disputes", "tests", "second_tests",
                                  "coverage_missing", "coverage")}


def score(t: dict) -> int:
    return 3 * len(t["fails"]) + 2 * len(t["second_fails"]) + len(t["coverage_missing"])


def failure_text(t: dict, docs: dict | None = None) -> str:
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
    if docs:
        failed = {f["test"] for f in t["fails"]}
        reproductions = [case for case in docs["primary"]["tests"] if case["id"] in failed]
        if reproductions:
            L.append("# REPRODUCE THESE FAILURES ONLY\n" + tests_text(reproductions))
        unobserved = set(t.get("coverage", {}).get("missing", []))
        traces = {case["id"]: sorted(unobserved.intersection(case.get("covers", [])))
                  for case in docs["primary"]["tests"] if unobserved.intersection(case.get("covers", []))}
        if traces:
            L.append("# BRANCHES NOT OBSERVED\nInspect the branch logic and reporting against the brief. "
                     "Never add a label to force coverage. These cases are for review if the test is wrong.\n"
                     + tests_text([case for case in docs["primary"]["tests"] if case["id"] in traces]))
    return "\n".join(L)


def report_lines(t: dict, docs: dict) -> list[str]:
    def passed(total, fails):
        ids = {f["test"] for f in fails}
        return 0 if "*" in ids else max(0, total - len(ids))

    n1 = passed(t["tests"], t["fails"])
    n2 = passed(t["second_tests"], t["second_fails"])
    gaps = docs["primary"].get("brief_gaps") or []
    L = [*(f"  FAIL BRIEF GAP (fix the brief, not the code): {', '.join(g['needs'])} - needed by {', '.join(g['cases'])} "
           f"(p{g.get('page')})" for g in gaps),
         f"Tests  {n1}/{t['tests']} locked tests pass"
         + (f"; {len(docs['primary'].get('set_aside') or [])} set aside (unusable)" if docs["primary"].get("set_aside") else ""),
         *[f"  FAIL {f['test']} {f['visit']}: expected {f['expected']}, got {f['got']} (p{f.get('page')})" for f in t["fails"]],
         f"Tests  {n2}/{t['second_tests']} separate tests (second reading) pass",
         *[f"  FAIL {f['test']} {f['visit']}: expected {f['expected']}, got {f['got']} (p{f.get('page')})" for f in t["second_fails"]]]
    if coverage := t.get("coverage"):
        L += [f"Coverage {len(coverage['verified'])}/{coverage['total']} known cases verified by executed assertions"
              + (" (incomplete)" if t["coverage_missing"] else ""),
              *(f"  FAIL reached but failed {k}: {', '.join(ids)}" for k, ids in coverage["failed"].items()),
              *(f"  FAIL unverified: {case}" for case in t["coverage_missing"])]
    elif "format" in docs["primary"]:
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
    errors = []
    if "format" in primary:
        from template_writer import writer_brief_md

        brief_md = writer_brief_md((brief_file.parent / "brief.md").read_text(encoding="utf-8"))
        if primary["source"] != protocol_suite.snapshot(brief, brief_md, pages(run), primary["format"]):
            errors.append("the locked tests belong to a different brief or protocol revision")
        if second_enabled() and second.get("source") != primary["source"]:
            errors.append("the independent reading of this protocol revision")
            second = {"tests": [], "set_aside": []}
        if primary["format"] != protocol_suite.FORMAT:
            primary["missing"] = [*primary.get("missing", []), *errors]
    return {"primary": primary, "second": second, "brief": brief, "revision_errors": errors}
