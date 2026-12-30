"""One test per protocol (BRIEF_TEST=single, 2026-12-16, owner).

Every check on a written schedule.py becomes one list of failures in one table, and one ``template/test.py`` that
runs it all again:

- Part 1, "does it work": written by code, the same for every protocol. Every rule takes effect and is shown at its
  visits, every patient path runs, nominal dates, a new patient gets dates, every made-up patient (every answer, every
  event at every stage, missed visits, whole paths) has no crash / missing visit / out-of-order or out-of-window date,
  repeats, BRIEF_DISAGREEMENTS quotes. These are template_runner's checks; nothing here re-implements them.
- Part 2, "is it right": the protocol tests, expected dates written from the protocol before the code by a request
  that never sees it, quotes checked on their page (protocol_suite). No second reading in this mode.

A failure row names the part, where it is, what was expected and what came out, and the protocol quote when there is
one, so a fix round changes only that part.
"""
from __future__ import annotations

import re

import protocol_suite
from pathlib import Path

from fileio import write_atomic

# Report lines of the staged check that are failures (the others are counts, "OK" lines or REVIEW notes).
_FAIL = re.compile(r"\b(?:CRASH|BAD|SILENT|REFUSED|TIMEOUT|PROBLEM)\b|REPEAT:|wrong \(got|undated:|NO START DATE|"
                   r"is not defined|must be a list|not declared in|different interval|does not show it|check crashed|"
                   r"did not finish|nominal_dates\(\) missing|gives no warning|not reported by the examples")
_PATHS = re.compile(r"^Paths\s+\d+/\d+\s+missing: \[(.+)\]")


def rows(result: dict, tests: dict | None = None, docs: dict | None = None) -> list[dict]:  # noqa: ARG001
    """Every failure of one schedule.py: [{part, where, what, expected?, got?, page?, quote?}]."""
    out: list[dict] = []
    rules = result.get("rules") or {}
    for sid in rules.get("notActing") or []:
        out.append({"part": "works", "where": str(sid), "what": "rule never takes effect in any example patient"})
    for sid, visits in sorted((rules.get("unshown") or {}).items()):
        out.append({"part": "works", "where": str(sid),
                    "what": f"rule not shown in `conditions` at {', '.join(sorted(map(str, visits)))}"})
    for problem in (result.get("simulation") or {}).get("problems") or []:
        where, _, what = str(problem).partition(": ")
        out.append({"part": "works", "where": where if what else "simulation", "what": what or str(problem)})
    for line in result.get("report") or []:
        text = line.strip()
        if text.startswith("REVIEW") or text.startswith("Simulation"):
            continue
        m = _PATHS.match(text)
        if m:
            out += [{"part": "works", "where": f"P{n}", "what": "no PATH_EXAMPLES patient for this path"}
                    for n in re.findall(r"\d+", m.group(1))]
        elif _FAIL.search(text) and not any(r["what"] in text for r in out):
            out.append({"part": "works", "where": text.split()[0].rstrip(":"), "what": text})
    if result.get("passed") is False and not out:     # a failing check this table did not name: never a silent pass
        first = next((x.strip() for x in result.get("report") or [] if x.strip() and not x.strip().startswith("REVIEW")), "")
        out.append({"part": "works", "where": "check", "what": f"the check failed: {first or 'no report'}"})
    if tests:
        for f in tests.get("fails") or []:
            out.append({"part": "protocol", "where": f"{f['test']} {f['visit']}", "what": f.get("story") or "",
                        "expected": f.get("expected"), "got": f.get("got"), "page": f.get("page"), "quote": f.get("quote")})
        # a test exists for the case but the result does not report the branch: a code failure, sent to the fix round
        # a test disputed as a whole (situations plan: quote on its page) no longer claims its cases
        disputed = {d.get("test") for d in tests.get("disputes") or [] if "refused" not in d and not d.get("visit")} \
            if protocol_suite.plan() == "situations" else set()
        unrep = {u["case"]: u for u in (tests.get("coverage") or {}).get("unreported") or [] if u.get("test") not in disputed}
        for u in unrep.values():
            out.append({"part": "protocol", "where": f"{u['test']} {u['case']}",
                        "what": f"the test covers {u['case']} but the result does not report it: {u['why']}"})
        unchecked = (tests.get("coverage") or {}).get("unchecked") or {}
        for case in tests.get("coverage_missing") or []:      # a missing test is not a code failure: listed to review
            if case in unrep:
                continue
            if str(case).startswith("brief gap:"):            # the brief lacks what the protocol needs
                what = "brief gap (fix the brief, not the code):" + str(case)[len("brief gap:"):]
            elif case in unchecked:                           # it happens and runs, but nothing says its dates are right
                what = f"reached by made-up patient {unchecked[case]}, dates not checked: {case}"
            else:
                what = f"no protocol test checks this and no made-up patient reached it: {case}"
            out.append({"part": "review", "where": "coverage", "what": what})
        for d in tests.get("disputes") or []:
            if "refused" not in d and protocol_suite.plan() == "situations":
                out.append({"part": "review", "where": f"dispute {d.get('test')} {d.get('visit') or ''}".strip(),
                            "what": f"test set aside by the writer: {d.get('reason')} (p{d.get('page')}: \"{d.get('quote')}\")"})
            if "refused" in d:
                out.append({"part": "protocol", "where": f"{d.get('test')} {d.get('visit') or ''}".strip(),
                            "what": f"TEST_DISPUTES entry refused: {d['refused']}"})
    if docs and docs.get("primary"):
        # the protocol checker (reads only the protocol and the tests): likely brief errors, unsettled tests (review)
        for line in (docs["primary"].get("protocol_check") or {}).get("review") or []:
            out.append({"part": "review", "where": "protocol check", "what": str(line)})
    return out


def counts(result: dict, tests: dict | None) -> dict:
    sim = (result.get("rules") or {}).get("simulation") or result.get("simulation") or {}
    total = (tests or {}).get("tests") or 0
    failed = {f["test"] for f in (tests or {}).get("fails") or []}
    return {"rules": (result.get("rules") or {}).get("total"), "patients": sim.get("patients"),
            "protocol_tests": total, "protocol_passed": 0 if "*" in failed else max(0, total - len(failed))}


def table(found: list[dict], result: dict, tests: dict | None) -> list[str]:
    """The one report: a summary line, then one line per failure (Part 2 first: a wrong date matters most)."""
    c = counts(result, tests)
    works = [r for r in found if r["part"] == "works"]
    right = [r for r in found if r["part"] == "protocol"]
    review = [r for r in found if r["part"] == "review"]
    fails = works + right
    lines = [f"TEST   {'PASSED' if not fails else f'{len(fails)} failure(s)'}: "
             f"part 1 (does it work) {len(works)} failure(s) over {c['rules'] or 0} rules and {c['patients'] or 0} "
             f"made-up patients; part 2 (is it right) {c['protocol_passed']}/{c['protocol_tests']} protocol tests pass"]
    for r in right + works:
        lines.append(_line(r))
    lines += [f"  REVIEW {r['where']}: {r['what']}" for r in review]
    return lines


def failures(found: list[dict]) -> list[dict]:
    """The rows that fail the test (review rows do not)."""
    return [r for r in found if r["part"] != "review"]


def _line(r: dict) -> str:
    s = f"  FAIL [{'is it right' if r['part'] == 'protocol' else 'does it work'}] {r['where']}: {r['what']}"
    if "expected" in r:
        s += f" | expected {r.get('expected')} -> got {r.get('got')}"
    if r.get("quote"):
        s += f" | p{r.get('page')}: \"{r['quote']}\""
    return s


def fix_text(found: list[dict], result: dict, tests: dict | None, docs: dict | None) -> str:
    """What a fix round gets instead of the staged report + test text: the one table with its failures only, then the
    failing protocol tests' patients so the writer can reproduce them. The REVIEW notes are for a person: they stay in
    the report and never go to the AI (2026-12-30, owner; CG03 sent 1,514 notes, 105k tokens, beside 10 failures)."""
    import code_tests

    text = "# THE TEST (fix only the lines marked FAIL; everything else passes: keep it)\n" + "\n".join(table(failures(found), result, tests))
    if tests and docs:
        failed = {f["test"] for f in tests.get("fails") or []}
        cases = [t for t in docs["primary"]["tests"] if t["id"] in failed]
        if cases:
            text += "\n\n# REPRODUCE THESE PROTOCOL TESTS\n" + code_tests.tests_text(cases)
    return text


def export(run: Path, docs: dict | None) -> Path:
    """template/test.py: the whole test for this protocol, rerun by `python -m pytest <run>/template/test.py` from
    backend/brief_engine. No model text becomes Python source: only test ids (checked strings) are written."""
    ids = [t["id"] for t in (docs or {}).get("primary", {}).get("tests") or []]
    path = run / "template" / "test.py"
    write_atomic(path, '''"""The whole test of this protocol's schedule.py (BRIEF_TEST=single). Run from backend/brief_engine:
python -m pytest <run>/template/test.py"""
from pathlib import Path
import pytest
import code_tests
import single_test
from template_writer import run_check

RUN = Path(__file__).resolve().parents[1]
CODE = RUN / "template" / "schedule.py"


@pytest.fixture(scope="module")
def outcome():
    check = run_check(CODE, RUN / "handoff")
    docs = code_tests.load_docs(RUN)
    tests = code_tests.evaluate(RUN, CODE, docs, check.get("simulation")) if docs else None
    return single_test.rows(check, tests, docs)


def test_part1_does_it_work(outcome):
    bad = [r for r in outcome if r["part"] == "works"]
    assert not bad, "\\n".join(single_test._line(r) for r in bad)


@pytest.mark.parametrize("case_id", ''' + repr(ids) + ''')
def test_part2_is_it_right(case_id, outcome):
    bad = [r for r in outcome if r["part"] == "protocol" and r["where"].split()[0] in (case_id, "*")]
    assert not bad, "\\n".join(single_test._line(r) for r in bad)
''')
    return path
