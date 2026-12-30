"""BRIEF_TEST=single: every check of a schedule.py as one failure table and one test.py per protocol, no second
reading (2026-12-16, owner)."""
import asyncio
import json

import code_tests
import single_test
import template_writer

RESULT = {
    "passed": False,
    "rules": {"total": 10, "notActing": ["S3"], "unshown": {"S5": ["V2", "V4"]}, "simulation": {"patients": 40}},
    "simulation": {"patients": 40, "problems": ["path P2: V6 has a fixed day but no date"]},
    "report": [
        "Rules acting 9/10  never take effect in any example: ['S3']",
        "Paths   2/3  missing: ['3']",
        "Dates   7/8 OK  wrong (got, want): {'V4': ('2027-02-01', '2027-02-02')}",
        "  V7 REPEAT: gaps [14] days, declared 21",
        "  REVIEW D1: not simulated - its answer is free text",
        "Simulation 40 made-up patients: 1 problem(s), 0 to review",
        "  PROBLEM path P2: V6 has a fixed day but no date",
        "Enrolment 8/8 fixed-day visits dated for a new patient with only ['day1_date']",
    ],
}
TESTS = {"tests": 4, "fails": [{"test": "T2", "visit": "C2D1", "story": "dose held then resumed", "expected": "2027-03-17",
                                "got": "2027-03-03", "page": 21, "quote": "Dosing will not be resumed until ANC is"}],
         "second_fails": [], "coverage_missing": ["event:E8"], "disputes": []}


def test_every_failure_is_one_row_and_review_lines_are_not():
    rows = single_test.rows(RESULT, TESTS)
    where = [(r["part"], r["where"]) for r in rows]
    assert ("works", "S3") in where and ("works", "S5") in where and ("works", "P3") in where
    assert ("works", "path P2") in where
    assert sum(1 for r in rows if "V6 has a fixed day" in r["what"]) == 1        # not repeated from the report line
    assert any("wrong (got" in r["what"] for r in rows) and any("REPEAT" in r["what"] for r in rows)
    assert not any("REVIEW" in r["what"] or "Enrolment 8/8" in r["what"] for r in rows)
    assert ("protocol", "T2 C2D1") in where and ("review", "coverage") in where
    assert ("review", "coverage") not in [(r["part"], r["where"]) for r in single_test.failures(rows)]


def test_the_table_puts_wrong_dates_first_with_expected_got_and_quote():
    lines = single_test.table(single_test.rows(RESULT, TESTS), RESULT, TESTS)
    assert lines[0].startswith("TEST   ") and "3/4 protocol tests pass" in lines[0] and "40 made-up patients" in lines[0]
    assert lines[1].startswith("  FAIL [is it right] T2 C2D1") and "expected 2027-03-17 -> got 2027-03-03" in lines[1]
    assert 'p21: "Dosing will not be resumed until ANC is"' in lines[1]
    assert lines[-1] == "  REVIEW coverage: no protocol test checks this and no made-up patient reached it: event:E8"


def test_a_clean_run_passes():
    ok = {"passed": True, "rules": {"total": 5, "notActing": [], "unshown": {}}, "report": ["Rules acting 5/5  never take effect in any example: []", "Paths   2/2  missing: []"]}
    assert single_test.rows(ok, {"tests": 2, "fails": [], "coverage_missing": [], "disputes": []}) == []
    assert single_test.table([], ok, None)[0].startswith("TEST   PASSED")


def test_the_fix_round_gets_the_table_not_the_staged_report():
    text = template_writer.fix_payload("x = 1", RESULT, [], "# THE TEST\n  FAIL ...", single=True)
    assert "# CHECK REPORT" not in text and "# THE TEST" in text
    assert "# CHECK REPORT" in template_writer.fix_payload("x = 1", RESULT, [])


def test_a_fix_round_gets_every_failure_and_no_review_note():
    """The review notes are for a person (2026-12-30, owner): in the report, never in the request to the AI."""
    docs = {"primary": {"tests": [], "protocol_check": {"review": ["a likely brief error"]}}}
    found = single_test.rows(RESULT, TESTS, docs)
    assert sum(1 for r in found if r["part"] == "review") == 2
    text, report = single_test.fix_text(found, RESULT, TESTS, docs), single_test.table(found, RESULT, TESTS)
    assert "REVIEW" not in text and "event:E8" not in text and "a likely brief error" not in text
    fails = [line for line in report if line.startswith("  FAIL")]
    assert len(fails) == len(single_test.failures(found)) and all(line in text for line in fails)
    assert report[0] in text                                            # the same summary line
    assert sum(1 for line in report if line.startswith("  REVIEW")) == 2  # the report a person reads keeps them


def test_single_mode_writes_no_second_reading(monkeypatch, tmp_path):
    monkeypatch.setenv("BRIEF_TEST", "single")
    calls = []

    async def primary(*a, **k):
        calls.append("primary")
        return {"tests": [], "source": "fp"}

    async def second(*a, **k):
        calls.append("second")
        return {"tests": []}

    (tmp_path / "handoff").mkdir()
    (tmp_path / "handoff" / "brief.json").write_text(json.dumps({"visits": [], "inputs": []}), encoding="utf-8")
    (tmp_path / "handoff" / "brief.md").write_text("# Brief\n", encoding="utf-8")
    monkeypatch.setattr(code_tests.protocol_suite, "write", primary)
    monkeypatch.setattr(code_tests.protocol_suite, "snapshot", lambda *a, **k: "fp")
    monkeypatch.setattr(code_tests.expect, "write", second)
    monkeypatch.setattr(code_tests, "pages", lambda run: {})
    docs = asyncio.run(code_tests.prepare(tmp_path, None))
    assert calls == ["primary"] and docs["second"]["tests"] == []
    monkeypatch.delenv("BRIEF_TEST")
    assert code_tests.single() and not code_tests.second_enabled()      # the default
    monkeypatch.setenv("BRIEF_TEST", "staged")
    assert code_tests.second_enabled()


def test_a_failing_check_the_table_does_not_name_still_fails():
    rows = single_test.rows({"passed": False, "rules": {}, "report": ["Something new went wrong"]})
    assert single_test.failures(rows) and "Something new went wrong" in rows[0]["what"]


def test_test_py_is_written_and_compiles(tmp_path):
    (tmp_path / "template").mkdir()
    path = single_test.export(tmp_path, {"primary": {"tests": [{"id": "T1"}, {"id": "T2"}]}})
    source = path.read_text(encoding="utf-8")
    compile(source, str(path), "exec")
    assert "['T1', 'T2']" in source and "def test_part1_does_it_work" in source


def _coverage(result):
    import branch_coverage
    doc = {"requirements": {"path:P1": {"path": "P1", "scenario": "eligible"},
                            "decision:D1:1": {"decision": "D1", "value": "eligible", "needs_trace": True,
                                              "record_input": {"eligibility": "eligible"}},
                            "path:P9": {"path": "P9", "scenario": "no test for this one"}},
           "tests": [{"id": "T1", "covers": ["path:P1", "decision:D1:1"], "record": {"eligibility": "eligible"},
                      "expect": [{"visit": "V1", "status": "done"}]}]}
    return branch_coverage.audit(doc, {"T1": result}, [], {})


def test_a_tested_branch_the_result_does_not_report_is_a_failure_not_a_review_line():
    """NCT01086358 (2026-12-16): `path` written inside `schedule` made P1-P3 look untested and the template passed."""
    cov = _coverage({"visits": [], "schedule": {"path": "P1"}, "branch_cases": []})
    assert {u["case"] for u in cov["unreported"]} == {"path:P1", "decision:D1:1"}
    assert "return `path` at the top level" in next(u for u in cov["unreported"] if u["case"] == "path:P1")["why"]
    tests = {"tests": 1, "fails": [], "disputes": [], "coverage": cov,
             "coverage_missing": cov["missing"]}
    rows = single_test.rows({"passed": True, "report": []}, tests)
    bad = single_test.failures(rows)
    assert {r["where"] for r in bad} == {"T1 path:P1", "T1 decision:D1:1"}
    assert ("review", "coverage") in {(r["part"], r["where"]) for r in rows}      # P9: no test written, review only
    assert any("P9" in r["what"] for r in rows if r["part"] == "review")


def test_a_reported_branch_is_not_flagged():
    cov = _coverage({"visits": [], "path": "P1", "branch_cases": ["decision:D1:1"]})
    assert cov["unreported"] == [] and cov["missing"] == ["path:P9"]
