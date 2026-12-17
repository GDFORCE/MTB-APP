"""The first draft covers every case (2026-12-16, owner): the writer gets the case checklist with its first request,
and a free check fails a template whose own examples never report one of the cases."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import template_runner as tr  # noqa: E402

BRIEF = {"decisions": [{"id": "D1", "what": "eligible", "values": ["yes", "no"]}],
         "events": [{"id": "E1", "name": "Withdrawal", "effects": [{"case": "default", "effect": "ends"}]}],
         "arms": [{"id": "RAND", "arms": ["A", "B"]}]}
MD = "### All patient paths\n\nP1 routine\nP2 D1=no: ends\n"


def test_the_checklist_lists_every_path_value_case_and_arm():
    assert list(tr.case_checklist(BRIEF, MD)) == ["path:P1", "path:P2", "decision:D1:1", "decision:D1:2", "event:E1:1",
                                                  "arm:RAND:1", "arm:RAND:2"]


class _T:
    def __init__(self, report):
        self.report = report
        self.PATH_EXAMPLES = {"P1": {"today": "2027-01-01", "who": 1}, "P2": {"today": "2027-01-01", "who": 2}}

    def generate_schedule(self, inp, today):
        if inp["who"] == 1:
            return {"path": ["P1"], "branch_cases": ["decision:D1:1", "arm:RAND:1", "arm:RAND:2", "event:E1:1"]}
        return {"path": "P2", "branch_cases": ["decision:D1:2"] if self.report else []}


def test_a_case_no_example_reports_fails_the_check(monkeypatch):
    monkeypatch.setenv("BRIEF_CASE_CHECK", "1")
    ok, lines = tr.check_cases(_T(True), BRIEF, MD)
    assert ok and lines[0].startswith("Cases   7/7")
    ok, lines = tr.check_cases(_T(False), BRIEF, MD)
    assert not ok and "decision:D1:2" in lines[0]


def test_the_first_request_carries_the_checklist(tmp_path, monkeypatch):
    import json
    import template_writer
    monkeypatch.setenv("BRIEF_CASE_CHECK", "1")
    (tmp_path / "brief.json").write_text(json.dumps(BRIEF), encoding="utf-8")
    (tmp_path / "brief.md").write_text(MD, encoding="utf-8")
    text = template_writer.case_list_text(tmp_path)
    assert "# CASE CHECKLIST" in text and "- event:E1:1: E1 (Withdrawal), case default" in text
    monkeypatch.setenv("BRIEF_CASE_CHECK", "0")
    assert template_writer.case_list_text(tmp_path) == ""
