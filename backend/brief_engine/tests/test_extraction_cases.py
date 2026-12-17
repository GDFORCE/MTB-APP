"""Required test cases come from the extraction, not only from the brief (2026-12-15).

PICN parallel hand run: the brief lost the screening and start dates, every brief-based test case went with it, and
nothing failed. Cases now also come from the skeleton and the sweep rules, and a protocol-backed test that needs an id
the brief does not have is reported as a brief gap that fails the check."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import branch_coverage  # noqa: E402
import code_tests  # noqa: E402
import protocol_suite as ps  # noqa: E402

PAGES = {"22": {"md": "Screening Visit (Day -7 to -1). Next visit to occur within 7 days after screening visit.",
                "text": ""}}
QUOTE = "Next visit to occur within 7 days after screening visit"


def _run(tmp_path):
    (tmp_path / "10_skeleton.json").write_text(json.dumps({"visits": [
        {"id": "V1", "name": "Screening", "timing_text": "Day -7 to -1"},
        {"id": "V2", "name": "Cycle 1", "timing_text": "<= 7 days after screening"},
        {"id": "UNS", "name": "Unscheduled"}]}), encoding="utf-8")
    (tmp_path / "30_rules.json").write_text(json.dumps([
        {"rule_id": "r_p22_1", "kind": "screening", "when": "always", "then": "Screening Day -7 to -1",
         "changes_dates": "yes", "applies_to": ["V1"], "pages": [22]},
        {"rule_id": "r_p18_1", "kind": "activity", "when": "at screening", "then": "screening number",
         "changes_dates": "no", "applies_to": ["V1"], "pages": [18]},
        {"rule_id": "r_p23_4", "kind": "timing", "when": "?", "then": "?", "changes_dates": "unknown"}]),
        encoding="utf-8")
    return tmp_path


def test_cases_come_from_the_skeleton_and_every_date_changing_rule(tmp_path):
    wanted = ps.extraction_requirements(_run(tmp_path))
    assert set(wanted) == {"extracted:new_patient", "extracted:visit:V1", "extracted:visit:V2",
                           "extracted:rule:r_p22_1", "extracted:rule:r_p23_4", "extracted:completion:main"}
    assert wanted["extracted:new_patient"]["new_patient"] is True
    assert wanted["extracted:completion:main"]["visits"] == ["V1", "V2", "UNS"]
    assert ps.extraction_requirements(tmp_path / "missing") == {}


def test_a_new_patient_case_only_matches_a_record_with_nothing_attended():
    case = {"new_patient": True}
    assert branch_coverage.matches_record({"record": {"screening_date": "2030-01-01"}}, case)
    assert not branch_coverage.matches_record({"record": {"actual_visit_dates": {"V1": "2030-01-01"}}}, case)
    assert not branch_coverage.matches_record({"record": {"events": [{"id": "E1"}]}}, case)


def test_an_unknown_input_is_told_apart_from_a_bad_value():
    P = {"inputs": [{"id": "arm", "type": "choice", "choices": ["a", "b"]}], "visits": [], "events": []}
    assert ps._record_problems({"screening_date": "2030-01-01"}, P) == ["screening_date is not an input in the brief"]
    assert ps._record_problems({"arm": "c"}, P) == ["arm is not a usable input value from the brief"]


def test_a_protocol_backed_test_needing_a_missing_input_is_a_brief_gap():
    gap = {"covers": ["extracted:new_patient"], "story": "just added", "page": 22, "quote": QUOTE,
           "set_aside": ["screening_date is not an input in the brief", "no matching required case"]}
    got = ps.brief_gaps([gap], PAGES)
    assert got == [{"needs": ["screening_date is not an input in the brief"], "cases": ["extracted:new_patient"],
                    "story": "just added", "page": 22, "quote": QUOTE}]
    # not a gap: the quote is not on its page, another problem too, 
    assert ps.brief_gaps([{**gap, "quote": "words that are not on the page"}], PAGES) == []
    assert ps.brief_gaps([{**gap, "set_aside": gap["set_aside"] + ["no valid as-of date"]}], PAGES) == []
    # 2026-12-16: listed whatever case the test was written for, not only extraction cases
    assert ps.brief_gaps([{**gap, "covers": ["path:P1"]}], PAGES)[0]["cases"] == ["path:P1"]


def test_a_brief_gap_fails_the_report():
    t = {"tests": 0, "fails": [], "second_tests": 0, "second_fails": [], "disputes": [], "coverage_missing": []}
    docs = {"primary": {"brief_gaps": [{"needs": ["screening_date is not an input in the brief"],
                                         "cases": ["extracted:new_patient"], "page": 22, "quote": QUOTE}]}}
    lines = code_tests.report_lines(t, docs)
    assert lines[0].startswith("  FAIL BRIEF GAP") and "screening_date" in lines[0]
