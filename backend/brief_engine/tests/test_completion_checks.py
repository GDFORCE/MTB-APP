"""Normal completion and rules a template can ignore (2026-12-16, owner; ARENA hand walk-through).

ARENA's template passed its check and 61/61 tests, yet gave an ET visit to subjects who finished a substudy, showed no
visit for a dose re-start or an unscheduled visit, and accepted a LOR first dose before M-6."""
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import template_runner as tr  # noqa: E402
from single_merge import completion_issues  # noqa: E402
from test_single_merge import answer  # noqa: E402


def _brief(a):
    """A test answer assembled the cheap way: only the fields completion_issues reads."""
    class B:
        pass
    b = B()
    b.schedules, b.visits, b.logic = [], [], list(a.logic)
    b.events = [type("E", (), {"id": e.id, "inputs": e.inputs, "trigger": e.trigger})() for e in a.events]
    b.visits = [type("V", (), {"id": v.id, "schedule": "main"})() for v in a.visits]
    return b


def test_a_schedule_without_a_completion_item_is_an_error():
    a = answer()
    a.logic = [x for x in a.logic if x.case != "completion"]
    assert [(i["type"], i["ref"]) for i in completion_issues(_brief(a))] == [("no_completion", "main")]
    assert completion_issues(_brief(answer())) == []


def test_an_input_read_at_completion_needs_a_trigger_that_tells_the_event_apart():
    a = answer()
    a.logic = [x if x.case != "completion" else x.model_copy(update={"inputs": ["withdrawal_date"]}) for x in a.logic]
    assert [i["type"] for i in completion_issues(_brief(a))] == ["shared_trigger_input"]
    a.events = [e.model_copy(update={"trigger": "patient withdraws before the end of treatment"}) for e in a.events]
    assert completion_issues(_brief(a)) == []


BRIEF = {
    "visits": [{"id": "V1", "name": "Day 1"}, {"id": "M6", "name": "Maintenance M-6"}],
    "inputs": [{"id": "lor_date", "type": "date", "stage": "M6"}, {"id": "start", "type": "date", "stage": "initial"}],
    "events": [{"id": "E8", "inputs": ["e8_date"], "effects": [{"case": "default", "effect": "see L2"}]},
               {"id": "E9", "inputs": ["e9_date"], "effects": []}],
    "logic": [{"id": "L1", "applies_to": ["M6"], "rule": "LOR visits: not before M-6; repeats >= 1 week apart",
               "inputs": ["lor_date"]},
              {"id": "L2", "applies_to": ["E8"], "rule": "E8: an unscheduled visit on e8_date; planned visits unchanged"},
              {"id": "L3", "applies_to": ["E9"], "rule": "E9: no extra visit; planned visits unchanged"}],
}


def test_rules_that_add_a_visit_or_forbid_an_early_date_are_found():
    assert tr.adds_visit(BRIEF, BRIEF["events"][0]) == "L2"
    assert tr.adds_visit(BRIEF, BRIEF["events"][1]) == ""
    assert tr.not_before_rules(BRIEF) == [("L1", "lor_date", "M6")]


class _Template:
    """A template whose answer for lor_date before M6 does (warn=True) or does not warn."""
    def __init__(self, warn):
        self.warn = warn
        self.PATH_EXAMPLES = {"P1": {"start": "2027-01-04", "lor_date": "2027-03-01", "today": "2027-03-02"}}

    def nominal_dates(self, anchor):
        return {"V1": "2027-01-04", "M6": "2027-02-15"}

    def generate_schedule(self, inputs, today):
        rows = [{"id": "V1", "visit": "V1", "status": "done", "target": "2027-01-04"},
                {"id": "M6", "visit": "M6", "status": "planned", "target": "2027-02-15"}]
        lor = inputs.get("lor_date")
        flags = []
        if lor:
            rows.append({"id": "LOR", "visit": "LOR", "status": "planned", "target": lor})
            if self.warn and lor < "2027-02-15":
                flags.append({"rule": "S1", "msg": "LOR before M-6"})
        return {"visits": rows, "flags": flags}


def test_an_early_date_must_warn():
    ok, lines = tr.check_not_before(_Template(warn=True), BRIEF)
    assert ok, lines
    ok, lines = tr.check_not_before(_Template(warn=False), BRIEF)
    assert not ok and "gives no warning" in lines[1]


def test_no_extra_visit_after_a_semicolon_is_not_read_as_adding_one():
    """ACT16903 2026-12-18: LE13 ends "...; ... whichever is later (no extra visit)." and was read as adding a visit."""
    brief = {"events": [{"id": "E4", "effects": []}],
             "logic": [{"id": "LE13", "applies_to": ["E4"], "rule": "E4 without PD: no cycle visit after last_imp_date; "
                        "EOT = last_imp_date + 30; then FU1. Follow-up lasts until AE recovery (no extra visit)."}]}
    assert tr.adds_visit(brief, brief["events"][0]) == ""
    brief["logic"][0]["rule"] += " Pregnancy: an extra visit at 60 days."
    assert tr.adds_visit(brief, brief["events"][0]) == "LE13"
