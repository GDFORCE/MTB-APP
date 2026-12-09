"""The schedule rule book (vi-2): the condition list and the visit map in one step, on the test protocol PDF of
test_protocol_v3_visits, with a scripted model.

No network and no cost. These tests prove the plumbing and the program's own checks:
- no condition list is read or needed;
- inputs, rules, conventions, questions and excluded requirements are kept and merged;
- every reference in an input or a rule resolves;
- branches and the events the schedule uses must be entered through inputs;
- every number in "amounts" or a rule's test must be quoted (in digits or in words);
- rules join the paths;
- the program asks a person only where the protocol is silent;
- a rebuild from saved replies is identical.
They do not prove the model's judgement: only a live run scored against the answer keys can.
"""

import copy
import hashlib
import json

import pytest

from app.protocol_v3.visits import model as mdl
from app.protocol_v3.visits import requests as vrq
from app.protocol_v3.visits.paths import Checker, number_in
from app.protocol_v3.visits.run import VisitRun, VisitSettings

from test_protocol_v3_visits import (ANNUAL, FAIL, FOLLOW, IMPLANT, NEURO, RECORDS, SCREEN, WITHDRAW, Scripted,
                                     build_step1, ev, headings_of, protocol_pdf)


@pytest.fixture
def step1(tmp_path):
    """A step-1 folder and nothing else: no condition list."""
    return build_step1(tmp_path / "step1", protocol_pdf())


FRAME = {
    "visits": [
        {"id": "V01", "name": "Screening", "label": "clinic visit", "seq": 1, "forEveryone": True, "entry": True,
         "table": [{"page": 2, "column": "Screening"}], "ev": {"primary": "f1"}},
        {"id": "V02", "name": "Implant procedure", "aliases": ["Procedure"], "label": "procedure day", "seq": 2,
         "forEveryone": True, "table": [{"page": 2, "column": "Procedure"}], "ev": {"primary": "f2"}},
        {"id": "V03", "name": "Month 1", "label": "follow-up visit", "seq": 3, "forEveryone": True,
         "table": [{"page": 2, "column": "Month 1"}], "ev": {"primary": "f3"}},
        {"id": "V04", "name": "Month 6", "label": "follow-up visit", "seq": 4, "forEveryone": True,
         "table": [{"page": 2, "column": "Month 6"}], "ev": {"primary": "f3"}},
        {"id": "V05", "name": "Annual follow-up", "label": "follow-up visit", "seq": 5, "forEveryone": True,
         "table": [{"page": 2, "column": "Annual"}], "ev": {"primary": "f4"}},
        {"id": "V06", "name": "Early termination", "label": "early-termination visit", "seq": 6, "forEveryone": False,
         "ev": {"primary": "f5"}},
    ],
    "events": [
        {"id": "E01", "name": "Neurological change", "label": "clinical finding", "canHappen": {"from": "V02", "to": "V05"},
         "ev": {"primary": "f6"}},
        {"id": "E02", "name": "Withdrawal", "label": "participant decision", "canHappen": {"from": "V01", "to": "V05"},
         "ev": {"primary": "f5"}},
    ],
    "branches": [
        {"id": "B01", "name": "Eligibility", "label": "screening outcome", "decided": {"at": "V01"}, "exclusive": True,
         "options": [{"id": "o1", "label": "eligible", "on": ["I01"], "then": {}},
                     {"id": "o2", "label": "screen failure", "if": "fails screening", "on": ["I01"],
                      "then": {"ends": True}}],
         "ev": {"primary": "f7"}},
    ],
    "inputs": [
        {"id": "I01", "name": "Eligible", "type": "yes_no", "decides": "B01", "when": {"at": "V01"},
         "ev": {"primary": "f7"}},
        {"id": "I02", "name": "Date of the neurological change", "type": "date", "records": "E01",
         "when": {"from": "V02", "to": "V05"}, "repeats": True, "ev": {"primary": "f6"}},
        {"id": "I03", "name": "Date of withdrawal", "type": "date", "records": "E02", "when": {"from": "V01", "to": "V05"},
         "ev": {"primary": "f5"}},
    ],
    "evidence": {"f1": ev(1, SCREEN), "f2": ev(1, IMPLANT), "f3": ev(1, FOLLOW), "f4": ev(1, ANNUAL),
                 "f5": ev(3, WITHDRAW), "f6": ev(2, NEURO), "f7": ev(1, FAIL)},
}


def act(name, cond=False):
    out = {"name": name, "table": {"page": 2, "row": name}, "ev": ["s1"]}
    if cond:
        out.update({"if": "after a neurological change", "on": ["E01"],
                    "table": {"page": 2, "row": name, "group": "IF A NEUROLOGICAL CHANGE OCCURS"}})
    return out


def detail_parts():
    design = {
        "visits": [
            {"id": "V01", "timing": {"from": "V02", "offset": "up to 28 days before",
                                     "amounts": [{"value": 28, "unit": "day", "means": "earliest", "direction": "before"}]},
             "ev": {"primary": "d1"}},
            {"id": "V03", "timing": {"from": "V02", "offset": "1 month", "window": "±7 days",
                                     "amounts": [{"value": 1, "unit": "month", "means": "offset"},
                                                 {"value": 7, "unit": "day", "means": "window_before"},
                                                 {"value": 7, "unit": "day", "means": "window_after"}]},
             "ev": {"primary": "d2"}},
            {"id": "V04", "timing": {"from": "V02", "offset": "6 months", "window": "±14 days",
                                     "amounts": [{"value": 6, "unit": "month", "means": "offset"},
                                                 {"value": 14, "unit": "day", "means": "window_before"},
                                                 {"value": 14, "unit": "day", "means": "window_after"}]},
             "ev": {"primary": "d2"}},
            {"id": "V05", "timing": {"from": "V02", "repeat": "annual", "until": "3 years after the implant",
                                     "amounts": [{"value": 1, "unit": "year", "means": "every"},  # "annual"
                                                 {"value": 3, "unit": "year", "means": "until"}]},
             "ev": {"primary": "d3"}},
        ],
        "rules": [{"id": "new:R1", "name": "Screen failure leaves the study", "text": FAIL,
                   "when": {"text": "fails screening", "on": ["B01.o2"]},
                   "then": {"ends": True, "effects": [{"do": "end_participation", "modality": "unstated",
                                                       "text": "leaves the study"}]},
                   "ev": {"primary": "d4"}}],
        "links": [{"id": "new:L1", "name": "COUNTED_FROM", "from": "V02", "to": "V03", "changes": ["when"],
                   "plain": "Month 1 is counted from the implant.",
                   "numbers": [{"value": "1", "unit": "month", "means": "offset"}], "ev": {"primary": "d2"}}],
        "evidence": {"d1": ev(1, SCREEN), "d2": ev(1, FOLLOW), "d3": ev(1, ANNUAL), "d4": ev(1, FAIL)},
    }
    schedule = {
        "visits": [
            {"id": "V01", "activities": [act("Informed consent"), act("Physical exam"), act("CT scan")]},
            {"id": "V02", "activities": [act("Physical exam")]},
            {"id": "V03", "activities": [act("Physical exam"), act("CT scan"), act("Neurological exam", cond=True)]},
            {"id": "V04", "activities": [act("Physical exam"), act("Neurological exam", cond=True)]},  # CT missed
            {"id": "V05", "activities": [act("Physical exam"), act("CT scan"), act("Neurological exam", cond=True)]},
        ],
        "rules": [{"id": "new:R1", "name": "Neurological exam after a neurological change", "text": NEURO,
                   "when": {"text": "A neurological change at any time after the implant", "on": ["E01"],
                            "test": [{"event": "E01"}]},
                   "then": {"effects": [{"do": "add_activity", "target": "V03/Neurological exam",
                                         "text": "adds a neurological exam at each later visit"}]},
                   "ev": {"primary": "s2"}}],
        "evidence": {"s1": ev(2, "2 SCHEDULE OF ASSESSMENTS"), "s2": ev(2, NEURO)},
    }
    withdrawal = {
        "visits": [{"id": "V06", "timing": {"from": "E02", "offset": "within 30 days",
                                            "amounts": [{"value": 30, "unit": "day", "means": "latest"}]},
                    "ev": {"primary": "w1"}}],
        "rules": [{"id": "new:R1", "name": "Early termination visit after withdrawal", "text": WITHDRAW,
                   "when": {"text": "A participant who withdraws", "on": ["E02"]},
                   "then": {"ends": True, "adds": ["V06"], "effects": [
                       {"do": "add_visit", "target": "V06", "modality": "unstated",
                        "timing": {"from": "E02", "offset": "within 30 days",
                                   "amounts": [{"value": 30, "unit": "day", "means": "latest"}]},
                        "text": "has an early termination visit within 30 days of withdrawal"}]},
                   "ev": {"primary": "w1"}}],
        "questions": [{"question": "Does a participant who withdraws before the implant also have the early "
                                   "termination visit?", "about": ["V06"], "why": "The protocol does not say.",
                       "ev": ["w1"]}],
        "evidence": {"w1": ev(3, WITHDRAW)},
    }
    records = {"excluded": [{"text": "Keep all study records for 15 years",
                             "why": "record keeping decides no visit, date or action at a visit", "ev": ["x1"]}],
               "evidence": {"x1": ev(3, RECORDS)}}
    return {"STUDY DESIGN": design, "SCHEDULE": schedule, "WITHDRAWAL": withdrawal, "RECORDS": records}


def combine(parts, task):
    out = {"visits": [], "events": [], "branches": [], "inputs": [], "rules": [], "links": [], "questions": [],
           "excluded": [], "evidence": {}}
    for word, part in parts.items():
        if word in headings_of(task):
            for key in ("visits", "events", "branches", "inputs", "rules", "links", "questions", "excluded"):
                out[key] += part.get(key, [])
            out["evidence"].update(part.get("evidence", {}))
    return out


def responder(review_fix=True):
    parts = detail_parts()

    def respond(task):
        if task.startswith("TASK: FRAME"):
            return copy.deepcopy(FRAME)
        if task.startswith("TASK: DETAIL"):
            return combine(copy.deepcopy(parts), task)
        if task.startswith("TASK: REVIEW"):
            if review_fix and "SCHEDULE" in headings_of(task) and "CT scan" in task and "Month 6" in task:
                return {"visits": [{"id": "V04", "activities": [act("CT scan")]}],
                        "answers": [{"problem": "table mark", "answer": "added the CT scan at Month 6"}],
                        "evidence": {"s1": ev(2, "2 SCHEDULE OF ASSESSMENTS")}}
            return {"visits": [], "evidence": {}}
        if task.startswith("TASK: REPAIR"):
            return {"evidence": {}}
        raise AssertionError(task[:80])
    return respond


def make_run(step1, tmp_path, respond=None, name="visits"):
    client = Scripted(respond or responder())
    run = VisitRun(step1, tmp_path / name, client, VisitSettings(parallel=2, per_minute=6000), log=lambda m: None)
    return run, client


def load(tmp_path, name="visits"):
    return json.loads((tmp_path / name / "visits.json").read_text(encoding="utf-8"))


# ------------------------------------------------------------------------------------------------
# A whole run

def test_the_rule_book_needs_no_condition_list_and_keeps_inputs_rules_questions_and_exclusions(step1, tmp_path):
    assert not (step1 / "conditions").exists()
    run, client = make_run(step1, tmp_path)
    result = run.execute()
    inv = load(tmp_path)
    assert inv["visitInventoryVersion"] == "2.0" and inv["conditionList"] is None and inv["run"]["instructions"] == "vi-2"
    counts = inv["counts"]
    assert (counts["visits"], counts["inputs"], counts["rules"], counts["excluded"]) == (6, 3, 3, 1)
    assert counts["blockingBeforeReview"] >= 1 and counts["blocking"] == 0, [p for p in inv["problems"]
                                                                             if p["level"] == "blocking"]
    assert result["complete"] and inv["run"]["complete"]
    # The numbers of a timing are kept as numbers beside the protocol's words.
    v03 = inv["visits"]["V03"]["timing"]
    assert v03["offset"]["v"] == "1 month" and v03["amounts"][0] == {"value": 1, "unit": "month", "means": "offset"}
    # Rules are kept in full: trigger, visit changes and every effect with its own timing.
    rules = {r["name"]: r for r in inv["rules"].values()}
    withdraw = rules["Early termination visit after withdrawal"]
    assert withdraw["when"]["on"] == ["E02"] and withdraw["then"]["adds"] == ["V06"] and withdraw["then"]["ends"]
    assert withdraw["then"]["effects"][0]["timing"]["amounts"] == [{"value": 30, "unit": "day", "means": "latest"}]
    neuro = rules["Neurological exam after a neurological change"]
    assert neuro["then"]["effects"][0]["target"] == "V03/Neurological exam"
    assert "new:" not in json.dumps({k: inv[k] for k in ("visits", "branches", "inputs", "rules", "links", "paths")})
    # Paths: everyone eligible runs to the annual repeat's stated end; a screen failure ends at V01. The withdrawal
    # rule can happen at any time, so it is an overlay that adds V06 and ends participation.
    paths = {tuple(c["option"] for c in p["choices"]): p for p in inv["paths"]}
    assert paths[("B01.o1",)]["visits"] == ["V01", "V02", "V03", "V04", "V05"]
    assert paths[("B01.o2",)]["visits"] == ["V01"] and paths[("B01.o2",)]["end"]["how"] == "ended_by_option"
    [overlay] = [o for o in inv["overlays"] if o.get("rule")]
    assert overlay["name"] == withdraw["name"] and overlay["then"] == {"adds": ["V06"], "ends": True}
    assert overlay["option"] in paths[("B01.o1",)]["overlays"]
    # The neurological-exam rule changes what is done, not which visits: it is on no path and no overlay.
    assert all(o.get("name") != neuro["name"] for o in inv["overlays"])
    # Questions for a person: the rule book's own one (the program found nothing it needs that is unstated).
    assert [(q["id"], q["from"]) for q in inv["questions"]] == [("ASK01", "rule book")]
    assert json.loads((tmp_path / "visits" / "reports" / "questions.json").read_text(encoding="utf-8")) == inv["questions"]
    assert inv["excluded"][0]["text"] == "Keep all study records for 15 years"
    # No request carries a condition list; the shared block is the rule book and the table reading.
    shared = {m[2]["content"] for m in client.requests if len(m) == 4}
    assert shared and all(s.startswith("CURRENT RULE BOOK") and "CONDITION LIST" not in s for s in shared)
    assert all("CONDITION" not in m[-1]["content"] for m in client.requests)
    md = (tmp_path / "visits" / "visits.md").read_text(encoding="utf-8")
    assert md.startswith("# Schedule rule book") and "## Rules" in md and "ASK01" in md and "1 month (offset)" in md


def test_a_rule_book_rebuilds_from_saved_replies_without_any_call(step1, tmp_path):
    run, _ = make_run(step1, tmp_path)
    run.execute()
    first = load(tmp_path)

    def refuse(task):
        raise AssertionError("no call may be made")

    again, quiet = make_run(step1, tmp_path, respond=refuse)
    again.no_calls = True
    again.execute()
    second = load(tmp_path)
    assert quiet.requests == []
    for key in ("visits", "inputs", "rules", "links", "paths", "overlays", "questions", "excluded", "problems", "counts"):
        assert second[key] == first[key], key


def test_without_the_review_fix_the_table_mark_stays_blocking_in_the_rule_book_too(step1, tmp_path):
    run, _ = make_run(step1, tmp_path, respond=responder(review_fix=False))
    result = run.execute()
    blocking = [p["code"] for p in load(tmp_path)["problems"] if p["level"] == "blocking"]
    assert blocking == ["table_mark_not_carried"] and not result["complete"]


def test_a_rule_book_estimate_reads_no_condition_list(step1, tmp_path):
    run = VisitRun(step1, tmp_path / "v", None, VisitSettings(per_minute=6000), log=lambda m: None, plan_only=True)
    run.read_inputs()
    plan = run.plan()
    assert plan["beforeConditionList"] is None and plan["sections"] == len(run.sections) >= 1
    assert plan["assumptions"]["outputPerCall"] == VisitSettings().est_output_rule_book


# ------------------------------------------------------------------------------------------------
# The instructions

def test_vi1_is_kept_word_for_word_and_vi2_is_the_default():
    # No paid reply exists for either yet; vi-1 is pinned so a later edit cannot quietly change it.
    assert hashlib.sha256(vrq.instructions("vi-1").encode()).hexdigest() == \
        "e37eaeef19edc553d0f5009da0c6e90761ff32b54f8c57374e13fcaf7bf7cd22"
    vi2 = vrq.instructions()
    assert vrq.INSTRUCTIONS_VERSION == "vi-2" and vrq.is_rule_book("vi-2") and not vrq.is_rule_book("vi-1")
    for phrase in ("INPUT:", "RULE:", "CONVENTIONS:", "\"amounts\"", "\"basis\"", "goes in \"excluded\"",
                   "Never leave a rule out because it is unusual", "dose changes, holds", "must = must, shall, will"):
        assert phrase in vi2, phrase
    assert "condition list" not in vi2.lower() and "C###" not in vi2
    assert "CONDITION LIST" not in vrq.task_frame_v2("tables") and "CONDITION" not in vrq.shared_block_v2("t", "", "x")["content"]


# ------------------------------------------------------------------------------------------------
# Checks, one by one, on a hand-made rule book

def store_with(frame, extra=None):
    store = mdl.new_store()
    evidence = {k: {**v, "check": {"state": "exact"}} for k, v in frame.get("evidence", {}).items()}
    mdl.merge_reply(store, copy.deepcopy(frame), evidence, "S1", "frame", frame=True)
    if extra:
        evidence = {k: {**v, "check": {"state": "exact"}} for k, v in extra.get("evidence", {}).items()}
        mdl.merge_reply(store, copy.deepcopy(extra), evidence, "S2", "detail")
    return store


def codes(store):
    result = Checker(store, {}, {"tables": [], "note": "none"}, {}, rule_book=True).run()
    return {p["code"]: p for p in result["problems"]}, result


def test_branches_and_events_the_schedule_uses_must_be_entered():
    frame = copy.deepcopy(FRAME)
    frame["inputs"] = [i for i in frame["inputs"] if i["id"] != "I01"]           # nothing decides B01
    frame["branches"][0]["options"][0].pop("on")
    frame["branches"][0]["options"][1].pop("on")
    frame["inputs"] = [i for i in frame["inputs"] if i["id"] != "I03"]           # nothing records the withdrawal
    frame["visits"][5]["timing"] = {"from": "E02", "offset": "within 30 days"}  # ...which V06 counts from
    frame["inputs"].append({"id": "I04", "name": "Arm", "type": "choice", "ev": {"primary": "f7"}})  # no choices
    found, _ = codes(store_with(frame))
    assert found["decision_not_entered"]["where"] == "B01"
    assert found["event_not_entered"]["where"] == "E02" and "V06's timing" in found["event_not_entered"]["message"]
    assert found["choice_without_choices"]["where"] == "I04"
    assert found["input_not_used"]["level"] == "review" and found["input_not_used"]["where"] == "I04"
    # A vi-1 map is not asked for inputs.
    vi1 = Checker(store_with(frame), {}, {"tables": [], "note": ""}, {}).run()
    assert not {p["code"] for p in vi1["problems"]} & {"decision_not_entered", "event_not_entered"}


def test_rules_must_name_real_items_have_an_effect_and_quote_their_numbers():
    extra = {"rules": [
        {"id": "new:R1", "name": "Bad references", "when": {"text": "x", "on": ["E99"], "test": [{"input": "V01"}]},
         "then": {"adds": ["V77"], "effects": [{"do": "add_visit", "target": "V88"}]}, "ev": {"primary": "x1"}},
        {"id": "new:R2", "name": "No effect", "when": {"text": "withdraws", "on": ["E02"]}, "ev": {"primary": "x1"}},
        {"id": "new:R3", "name": "Invented number", "when": {"text": "withdraws", "on": ["E02"]},
         "then": {"effects": [{"do": "add_visit", "target": "V06", "timing": {
             "from": "E02", "amounts": [{"value": 45, "unit": "day", "means": "latest"}]}}]}, "ev": {"primary": "x1"}},
        {"id": "new:R4", "name": "Trigger in words only", "when": {"text": "at the investigator's discretion"},
         "then": {"effects": [{"text": "an extra visit"}]}, "ev": {"primary": "x1"}}],
        "evidence": {"x1": ev(3, WITHDRAW)}}
    found, result = codes(store_with(copy.deepcopy(FRAME), extra))
    unknown = [p["message"] for p in result["problems"] if p["code"] == "reference_unknown"]
    assert any("'E99'" in m for m in unknown) and any("'V77'" in m for m in unknown)
    assert any("'V88'" in m for m in unknown) and any("when.test.input names 'V01'" in m for m in unknown)
    assert found["rule_without_effect"]["where"] == "R002"
    assert "45" in found["number_not_in_quote"]["message"] and found["number_not_in_quote"]["where"] == "R003"
    assert found["rule_trigger_not_linked"]["level"] == "review" and found["rule_trigger_not_linked"]["where"] == "R004"


def test_a_number_may_be_written_in_digits_or_in_words_but_never_invented():
    assert number_in("within two weeks of the dose", 2) and number_in("a fortnight later", 14)
    assert number_in("twenty-four hours after dosing", 24) and number_in("at 24 hours", "24")
    assert number_in("follow-up visits are annual", 1) and number_in("month 29.5", 29.5)
    assert not number_in("within 30 days", 45) and not number_in("month 29", 29.5)
    assert number_in("no number here", "not a number")  # nothing to check


def test_rules_triggered_by_an_option_join_its_paths_and_others_reach_only_the_paths_they_need():
    frame = copy.deepcopy(FRAME)
    frame["visits"] += [
        {"id": "V07", "name": "Sub-study visit", "seq": 7, "forEveryone": False, "ev": {"primary": "f3"}},
        {"id": "V08", "name": "Safety call after withdrawal", "seq": 8, "forEveryone": False, "ev": {"primary": "f5"}}]
    frame["visits"][4]["timing"] = {"from": "V02", "repeat": "annual", "until": "3 years after the implant"}
    extra = {"rules": [
        {"id": "new:R1", "name": "Eligible participants have the sub-study visit", "when": {"on": ["B01.o1"]},
         "then": {"adds": ["V07"]}, "ev": {"primary": "x1"}},
        {"id": "new:R2", "name": "Eligible participants who withdraw get a call", "when": {"on": ["B01.o1", "E02"]},
         "then": {"adds": ["V08"]}, "ev": {"primary": "x2"}}],
        "evidence": {"x1": ev(1, FOLLOW), "x2": ev(3, WITHDRAW)}}
    found, result = codes(store_with(frame, extra))
    paths = {tuple(c["option"] for c in p["choices"]): p for p in result["paths"]["paths"]}
    assert "V07" in paths[("B01.o1",)]["visits"] and "V07" not in paths[("B01.o2",)]["visits"]
    unplaced = {p["where"] for p in result["problems"] if p["code"] in ("restricted_visit_not_placed", "visit_on_no_path")}
    assert unplaced == {"V06"}  # V07 joins a path and V08 an overlay; nothing in this hand-made book adds V06
    [overlay] = [o for o in result["paths"]["overlays"] if o.get("rule")]
    assert overlay["then"] == {"adds": ["V08"]} and overlay["needs"] == ["B01.o1"]
    assert overlay["option"] in paths[("B01.o1",)]["overlays"] and overlay["option"] not in paths[("B01.o2",)]["overlays"]


# ------------------------------------------------------------------------------------------------
# Questions for a person: only where the protocol is silent

def questions_for(frame):
    return Checker(store_with(frame), {}, {"tables": [], "note": ""}, {}, rule_book=True).questions()


def test_the_program_asks_only_what_the_protocol_does_not_state():
    frame = copy.deepcopy(FRAME)
    v = {x["id"]: x for x in frame["visits"]}
    v["V03"]["timing"] = {"from": "V02", "offset": "Day 14", "amounts": [{"value": 14, "unit": "day", "means": "day_number"}]}
    v["V04"]["timing"] = {"from": "V02", "offset": "Week 2"}
    v["V05"]["timing"] = {"from": "V02", "offset": "Month 29.5", "amounts": [{"value": 29.5, "unit": "month",
                                                                              "means": "month_number"}]}
    v["V06"]["timing"] = {"from": "V03", "offset": "4 weeks after", "window": {"s": "unresolved", "v": "two windows given"}}
    asked = {q["code"]: q for q in questions_for(frame)}
    assert asked["day_numbering"]["about"] == ["V03"]
    assert asked["week_numbering"]["about"] == ["V04"]
    assert asked["month_fraction"]["about"] == ["V05"]
    assert asked["timing_unclear"]["about"] == ["V06"] and "two windows given" in asked["timing_unclear"]["why"]
    # V06 counts from V03, which is itself scheduled (it can be late): planned or actual date?
    assert asked["planned_or_actual"]["about"] == ["V03", "V06"]
    assert [q["id"] for q in questions_for(frame)] == [f"ASK{n:02d}" for n in range(1, 6)]

    # Stated by the protocol: nothing to ask.
    frame["conventions"] = {"day_numbering": {"s": "stated", "v": "Day 1 is the day of the implant", "ev": ["f2"]},
                            "week": {"s": "stated", "v": "Week N starts on Day 7N-6", "ev": ["f2"]}}
    v["V06"]["timing"]["basis"] = {"s": "stated", "v": "actual", "ev": ["f5"]}
    left = {q["code"] for q in questions_for(frame)}
    assert left == {"month_fraction", "timing_unclear"}
    # A visit named "Day 1" states the day numbering by its name.
    frame.pop("conventions")
    v["V02"]["aliases"] = ["Day 1"]
    assert "day_numbering" not in {q["code"] for q in questions_for(frame)}


def test_merging_joins_rule_effects_and_keeps_both_values_of_a_convention():
    frame = copy.deepcopy(FRAME)
    frame["conventions"] = {"month": {"s": "stated", "v": "30 days", "ev": ["f3"]}}
    extra = {"rules": [{"id": "new:R1", "name": "Withdrawal", "when": {"text": "withdraws", "on": ["E02"]},
                        "then": {"adds": ["V06"]}, "ev": {"primary": "x1"}}],
             "conventions": {"month": {"s": "stated", "v": "a calendar month", "ev": ["x1"]}},
             "evidence": {"x1": ev(3, WITHDRAW)}}
    store = store_with(frame, extra)
    more = {"rules": [{"id": "R001", "when": {"on": ["I03"]},
                       "then": {"ends": True, "effects": [{"do": "add_visit", "target": "V06"}]}}],
            "evidence": {}}
    mdl.merge_reply(store, more, {}, "S3", "review")
    rule = store["rules"]["R001"]
    assert rule["when"]["on"] == ["E02", "I03"] and rule["then"]["adds"] == ["V06"] and rule["then"]["ends"] is True
    assert rule["then"]["effects"] == [{"do": "add_visit", "target": "V06"}]
    month = store["conventions"]["month"]
    assert month["v"] == "30 days" and month["also"][0]["v"] == "a calendar month"
    assert any(c["where"] == "conventions.month" for c in store["conflicts"])
