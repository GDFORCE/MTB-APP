"""Item shapes (app/flowmap/shapes.py): what the drawer is told, what the merge renames, and what the checker reports.

Every case below is from the first real drawing (NCT02365467, 30 November 2026): 569 checker problems, most of them
fields the model invented because the instructions named keywords but not their fields."""

import copy
import json
from pathlib import Path

from app.flowmap import check_map, follow
from app.flowmap import shapes
from app.flowmap.draw import merge
from app.flowmap.draw import prompts as fp

EXAMPLES = Path(__file__).resolve().parents[1] / "app" / "flowmap" / "examples"
SRC = {"page": 1, "quote": "x"}


def load(name: str) -> dict:
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


def codes(m: dict, blocking: bool | None = None) -> set[tuple[str, str]]:
    return {(p.code, p.where) for p in check_map(m, run_engine=False) if blocking is None or p.blocking == blocking}


# ----- the merge moves what the model wrote under another name; it never fills in a value -----

def test_an_ask_written_with_role_name_and_answer_type_is_moved_to_the_fields_read():
    ask = {"id": "discharge_cta", "kind": "ASK-CONFIRM", "name": "Was a discharge CTA performed?",
           "role": "investigator", "answerType": "boolean", "source": SRC}
    fixed, notes = shapes.canonical("asks", ask)
    assert fixed["roles"] == ["pi"] and fixed["text"] == "Was a discharge CTA performed?"
    assert fixed["answer"] == {"valueType": "boolean"} and "role" not in fixed and "answerType" not in fixed
    assert len(notes) == 3 and ask["role"] == "investigator"  # the reply itself is not changed
    committee, _ = shapes.canonical("asks", {**ask, "role": "Clinical Events Committee"})
    assert committee["roles"] == ["Clinical Events Committee"]  # not an app role: kept for the checker to report


def test_choice_lists_and_value_types_are_moved_to_choices():
    item = {"id": "study_indication", "kind": "INPUT-VALUE", "valueType": "category",
            "values": ["aneurysm", "penetrating ulcer", "CTBD"], "recordedBy": "CRC",
            "fields": {"signer": {"valueType": "enum", "options": ["subject", "representative"]}}}
    fixed, _ = shapes.canonical("inputs", item)
    assert fixed["valueType"] == "choice" and fixed["choices"] == ["aneurysm", "penetrating ulcer", "CTBD"]
    assert fixed["recordedBy"] == ["crc"] and "values" not in fixed
    assert fixed["fields"]["signer"] == {"valueType": "choice", "choices": ["subject", "representative"]}
    ask, _ = shapes.canonical("asks", {"id": "a", "text": "?", "roles": ["pi"], "answerType": "choice",
                                       "answers": ["yes", "no"]})
    assert ask["answer"] == {"valueType": "choice", "choices": ["yes", "no"]}


def test_an_answer_condition_reads_equals_and_takes_its_ask_only_from_the_arrow_it_fires_on():
    arrow = {"id": "pregnancy_test_if_applicable", "kind": "ADD", "from": {"ask": "childbearing_potential"},
             "condition": {"kind": "ANSWER", "value": True}, "to": {"step": "screening_pregnancy_test"}}
    fixed, _ = shapes.canonical("arrows", arrow)
    assert fixed["condition"] == {"kind": "ANSWER", "ask": "childbearing_potential", "equals": True}
    step = {"id": "s", "kind": "SAMPLE", "appliesTo": {"kind": "ANSWER", "value": True}}
    fixed, _ = shapes.canonical("steps", step)
    assert fixed["appliesTo"] == {"kind": "ANSWER", "equals": True}  # which ask is not guessed: the checker says so


def test_a_pending_marker_inside_value_becomes_the_pending_convention():
    value = {"value": {"pending": "Q15"}, "source": {"page": 24, "quote": "within 5 business days"}}
    assert shapes.canonical_convention("workingDays", value)[0] == {"pending": "Q15"}
    stated = {"value": "day1", "source": SRC}
    assert shapes.canonical_convention("dayNumbering", stated) == (stated, [])


def test_merging_a_reply_stores_the_moved_fields_and_reports_them():
    state = merge.new_state()
    reply = {"items": {"asks": [{"id": "ae_related", "kind": "ASK-JUDGMENT", "name": "Related?", "role": "PI",
                                 "source": SRC}]},
             "conventions": {"workingDays": {"value": {"pending": "Q1"}}}}
    result = merge.apply(state, reply, "group.G01", set())
    assert state.map["asks"][0]["roles"] == ["pi"] and state.map["asks"][0]["text"] == "Related?"
    assert state.map["conventions"]["workingDays"] == {"pending": "Q1"}
    assert len(result["normalized"]) == 3


# ----- the checker reports what the program would not read -----

def test_a_condition_written_as_a_sentence_blocks_instead_of_crashing_the_follower():
    m = load("followup_calls.map.json")
    m["lanes"][0]["appliesTo"] = "Only participants with CTBD, as recorded in study_indication"
    assert ("condition_not_object", "lanes.safety.appliesTo") in codes(m, blocking=True)
    m["lanes"][0]["appliesTo"] = {"reason": "death"}  # an object without a kind is never true
    assert ("condition_not_object", "lanes.safety.appliesTo") in codes(m, blocking=True)
    # The follower used to crash on the sentence ('str' object has no attribute 'get'), losing every date.
    m["lanes"][0]["appliesTo"] = "Only participants with CTBD"
    result = follow(m, {"entries": [{"id": "e1", "input": "last_dose", "dates": {"effective": "2026-01-10"}}]},
                    "2026-01-11")
    assert not result.get("error") and result["occurrences"]
    assert "engine_error" not in {p.code for p in check_map(m)}


def test_an_answer_condition_without_its_ask_or_value_blocks():
    m = load("patterns.map.json")
    m["steps"][2]["appliesTo"] = {"kind": "ANSWER", "equals": True}
    found = [p for p in check_map(m, run_engine=False) if p.code == "answer_condition_incomplete"]
    assert found and found[0].blocking and "ask" in found[0].message


def test_roles_must_be_app_roles_and_choices_need_their_list():
    m = load("patterns.map.json")
    m["asks"][0]["roles"] = ["Clinical Events Committee"]
    m["inputs"][0]["recordedBy"] = ["randomization system"]
    del m["inputs"][4]["choices"]
    found = codes(m, blocking=True)
    assert ("role_not_in_app", "asks.childbearing_potential") in found
    assert ("role_not_in_app", "inputs.enrolment") in found
    assert ("choice_without_choices", "inputs.week12_response") in found
    study = copy.deepcopy(m)
    study["inputs"][0] = {**study["inputs"][0], "scope": "study", "recordedBy": ["sponsor"]}
    assert ("role_not_in_app", "inputs.enrolment") not in codes(study)  # a study-level record: sponsor may enter it


def test_fields_nothing_reads_are_reported_with_where_the_meaning_goes():
    m = load("patterns.map.json")
    step = next(s for s in m["steps"] if s["id"] == "pregnancy_test")
    step["onlyIf"] = True
    step["atVisit"] = "day1_visit"
    step["from"] = {"input": "enrolment"}
    found = [p for p in check_map(m, run_engine=False) if p.code == "field_not_read"]
    assert len(found) == 1 and not found[0].blocking and found[0].where == "steps.pregnancy_test"
    for word in ("'onlyIf'", "'atVisit'", "'from'", "appliesTo", "ANCHOR-PLANNED", "read on arrows only"):
        assert word in found[0].message


def test_the_read_keys_cover_the_fields_the_program_reads_and_not_the_invented_ones():
    keys = shapes.read_keys()
    for name in ("timing", "appliesTo", "choices", "roles", "recordedBy", "equals", "startEach", "guards",
                 "activation", "onFail", "unit"):
        assert name in keys
    for name in shapes.FIELD_HINTS:
        assert name not in keys


def test_a_correction_round_sends_the_map_summary_once_as_a_cached_block(tmp_path):
    import test_flowmap_draw as td

    client = td.full_client()
    seen: list[tuple[int, tuple, str]] = []
    original = client.call

    def call(messages, breakpoints=()):
        seen.append((len(messages), tuple(breakpoints), messages[-2]["content"][:40] if len(messages) > 3 else ""))
        return original(messages, breakpoints)

    client.call = call
    td.make(tmp_path, client).execute()
    corrections = [s for s, (kind, _) in zip(seen, client.calls) if kind == "correct"]
    assert corrections and all(n == 4 and bp == (1, 2) and head.startswith("THE MAP SO FAR at the start")
                               for n, bp, head in corrections)
    others = [s for s, (kind, _) in zip(seen, client.calls) if kind != "correct"]
    assert all(n == 3 and bp == (1,) for n, bp, _ in others)


# ----- the drawer is told the shapes, and shown examples that pass the checker -----

def test_the_instructions_carry_the_shapes_the_roles_and_both_examples():
    assert fp.VERSION == "fm-5" and shapes.SHAPES_TEXT in fp.COMMON
    text = " ".join(fp.COMMON.split())
    for phrase in ('"recordedBy": ["crc"]', '"roles": ["pi"]', '{"kind": "ANSWER", "ask": "<ask id>", "equals"',
                   '"activation": "arrow"', '"startEach"', "never a sentence", "NOT DRAWN"):
        assert phrase in text
    shared = fp.prefix("<!-- Page 1 -->\nx")[1]["content"]
    assert "SYNTHETIC-PATTERNS" in shared and "SYNTHETIC-CYCLES" in shared


def test_the_patterns_example_passes_the_checker_and_follows_each_pattern():
    m = load("patterns.map.json")
    assert [p.as_dict() for p in check_map(m)] == []
    record = {"entries": [
        {"id": "e1", "input": "enrolment", "dates": {"effective": "2026-01-05"}},
        {"id": "e2", "input": "adverse_event", "dates": {"onset": "2026-01-20"}, "fields": {"grade": 2}},
        {"id": "e4", "input": "week12_response", "dates": {"effective": "2026-03-30"}, "fields": {"value": "stable"}}],
        "answers": [{"ask": "childbearing_potential", "value": True, "date": "2026-01-05"},
                    {"ask": "ae_relatedness", "value": "related", "date": "2026-01-25"}]}
    occ = {o["key"].split("#")[0]: o for o in follow(m, record, "2026-04-01")["occurrences"]}
    assert occ["pregnancy_test"]["target"] == "2026-01-05"  # applies: childbearing potential confirmed
    assert occ["infusion"]["status"] == "blocked"  # no ANC within the 3 days before it
    assert occ["extra_safety_visit"]["target"] == "2026-02-08"  # 14 days after the "related" answer
    assert occ["extra_safety_visit"]["windowPending"] == "Q1"
    assert occ["ae_call"]["target"] == "2026-02-19"  # 30 days after the adverse event's onset
    assert occ["confirmatory_scan"]["target"] == "2026-04-27"  # the "stable" branch, 28 days later
    no = {o["key"].split("#")[0] for o in follow(m, {"entries": record["entries"][:1]}, "2026-01-06")["occurrences"]
          if o.get("status") != "not_applicable"}
    assert "extra_safety_visit" not in no and "confirmatory_scan" not in no
