"""The skeleton also reads decision answers, event cases and what the site enters (2026-12-15).

PICN parallel hand run: the extraction had "screening Day -7 to -1" and "next visit <= 7 days after screening", but no
step listed what the site enters, the merge never declared the screening / Day 1 dates and nothing noticed."""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import checks  # noqa: E402
import protocol_suite as ps  # noqa: E402
from schema import Skeleton  # noqa: E402


def sk(**over):
    data = {
        "protocol": {"id": "X", "title": "t", "version": None, "sponsor": None, "design": None, "max_duration_weeks": None},
        "time_convention_hint": "Day 1 = first dose",
        "schedules": [{"id": "main", "name": "SoA", "table_ids": [], "who": "all"}],
        "periods": [],
        "visits": [{"id": "V1", "name": "Screening", "schedule": "main", "timing_text": "Day -7 to -1"},
                   {"id": "V2", "name": "Cycle 1", "schedule": "main", "timing_text": "Day 1"},
                   {"id": "UNS", "name": "Unscheduled", "schedule": "main", "timing_text": ""}],
        "decisions": [{"id": "D1", "what": "eligible", "at_visit": "V2",
                       "answers": [{"value": "eligible", "meaning": "criteria met", "blocks": []},
                                   {"value": "not_eligible", "meaning": "excluded", "blocks": []}]}],
        "events": [{"id": "E1", "name": "Withdrawal", "trigger": "withdraws",
                    "cases": [{"case": "default", "effect": "final visit", "blocks": []}]}],
        "inputs": [{"id": "screening_date", "what": "screening date", "type": "date", "choices": [], "asked": "initial",
                    "decides": [], "blocks": ["p22_b16"]},
                   {"id": "d1_answer", "what": "eligibility", "type": "choice", "choices": ["eligible", "not_eligible"],
                    "asked": "V2", "decides": ["D1"], "blocks": ["p23_b5"]},
                   {"id": "e1_date", "what": "withdrawal date", "type": "date", "choices": [], "asked": "with E1",
                    "decides": ["E1"], "blocks": ["p25_b3"]}],
        "schedule_table_ids": []}
    data.update(over)
    return Skeleton.model_validate(data)


def test_a_complete_skeleton_has_no_issue_and_an_old_one_still_loads():
    assert checks.skeleton_issues(sk()) == []
    old = sk().model_dump()
    del old["inputs"]
    for d in old["decisions"]:
        del d["answers"]
    for e in old["events"]:
        del e["cases"]
    loaded = Skeleton.model_validate(old)
    assert loaded.inputs == [] and loaded.decisions[0].answers == [] and loaded.events[0].cases == []


def test_missing_answers_cases_inputs_and_enrolment_date_are_found():
    s = sk()
    s.decisions[0].answers = s.decisions[0].answers[:1]
    s.events[0].cases = []
    s.inputs = [i for i in s.inputs if i.id == "d1_answer"]
    s.inputs[0].choices = []
    s.inputs[0].decides = ["D1", "D9"]
    found = {(i["type"], i["ref"]) for i in checks.skeleton_issues(s)}
    assert {("decision_without_answers", "D1"), ("event_without_cases", "E1"), ("event_not_entered", "E1"),
            ("no_enrolment_date", "inputs"), ("choice_without_choices", "d1_answer"),
            ("dangling_ref", "d1_answer")} <= found
    assert ("decision_not_entered", "D1") not in found


def test_the_brief_must_keep_every_skeleton_input_and_answer():
    from types import SimpleNamespace as NS
    brief = NS(inputs=[NS(id="d1_answer"), NS(id="e1_date")],
               decisions=[NS(id="D1", values=["Eligible"])])
    found = {(i["type"], i["ref"]) for i in checks.skeleton_kept(brief, sk())}
    assert found == {("skeleton_input_lost", "screening_date"), ("skeleton_answer_lost", "D1")}
    assert checks.skeleton_kept(brief, None) == []
    # an input that only records an event the brief dropped on purpose is not lost
    brief.dropped = [NS(id="E1")]
    brief.inputs = [NS(id="d1_answer")]
    found = {(i["type"], i["ref"]) for i in checks.skeleton_kept(brief, sk())}
    assert ("skeleton_input_lost", "e1_date") not in found and ("skeleton_input_lost", "screening_date") in found


def test_inputs_answers_and_cases_become_required_test_cases(tmp_path):
    (tmp_path / "10_skeleton.json").write_text(sk().model_dump_json(), encoding="utf-8")
    (tmp_path / "30_rules.json").write_text(json.dumps([]), encoding="utf-8")
    keys = set(ps.extraction_requirements(tmp_path))
    assert {"extracted:input:screening_date", "extracted:input:d1_answer", "extracted:answer:D1:eligible",
            "extracted:answer:D1:not_eligible", "extracted:case:E1:default", "extracted:new_patient"} <= keys
