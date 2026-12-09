"""Stage C: drawing a flow map from a Condition Inventory, with a scripted model (no paid calls)."""

import json

import pytest

from app.flowmap.draw import merge
from app.flowmap.draw import prompts as fp
from app.flowmap.draw.run import Drawer, InventoryIncomplete, Settings
from app.protocol_v3.conditions.client import CallError

PAGES = {
    1: "Drug A is given on Day 1 of each 21-day cycle for 4 cycles (±2 days). "
       "For grade 3 or higher toxicity hold Drug A until grade 1 or less.",
    2: "Report any SAE within 24 hours of awareness. Distribute this document only to investigators.",
}
QUOTES = {"E0001": (1, "For grade 3 or higher toxicity hold Drug A until grade 1 or less."),
          "E0002": (2, "Report any SAE within 24 hours of awareness."),
          "E0003": (2, "Distribute this document only to investigators.")}
P1 = {"page": 1, "quote": "Drug A is given on Day 1 of each 21-day cycle for 4 cycles (±2 days)."}
P1_HOLD = {"page": 1, "quote": QUOTES["E0001"][1]}
P2 = {"page": 2, "quote": QUOTES["E0002"][1]}


def act(text, ev):
    return {"text": text, "role": "required", "modality": "must", "kind": "treatment",
            "timing": {"s": "not_specified"}, "ev": [ev]}


def cond(title, section, ev, actions):
    return {"title": title, "section": section, "trigger": {"s": "stated", "v": title, "ev": [ev]},
            "actions": actions, "alternatives": [], "exceptions": [], "related": [],
            "ev": {"primary": ev, "supporting": []}, "status": "identified", "unresolved": []}


def inventory(complete=True):
    return {
        "run": {"complete": complete},
        "sections": [{"id": "S01", "title": "Treatment"}, {"id": "S02", "title": "Safety"}],
        "conditions": {
            "C001": cond("Grade 3 or higher toxicity", "S01", "E0001", [act("Hold Drug A until grade 1 or less", "E0001")]),
            "C002": cond("Serious adverse event", "S02", "E0002", [act("Report within 24 hours of awareness", "E0002")]),
            "C003": cond("Document distribution", "S02", "E0003", [act("Distribute only to investigators", "E0003")]),
        },
        "evidence": {e: {"page": p, "part": "pdf_text", "quote": q, "check": {"state": "exact"}}
                     for e, (p, q) in QUOTES.items()},
        "links": [],
    }


FRAME = {
    "protocol": {"id": "SYN-DRAW", "title": "Synthetic", "version": "1"},
    "conventions": {"dayNumbering": {"value": "day1", "source": P1}},
    "inputs": [
        {"id": "c1d1", "kind": "INPUT-EVENT", "name": "Cycle 1 Day 1", "dates": ["effective"], "recordedBy": ["crc"],
         "source": P1},
        {"id": "ae", "kind": "INPUT-EVENT", "name": "Adverse event", "dates": ["onset"],
         "fields": {"grade": {"valueType": "number"}}, "recordedBy": ["pi"], "repeatable": True, "source": P1_HOLD},
        {"id": "tox", "kind": "INPUT-VALUE", "name": "Toxicity grade", "valueType": "number",
         "fields": {"grade": {"valueType": "number"}}, "dates": ["effective"], "recordedBy": ["pi"], "source": P1_HOLD},
        {"id": "sae", "kind": "INPUT-EVENT", "name": "SAE", "dates": ["onset", "awareness"], "recordedBy": ["pi"],
         "repeatable": True, "source": P2},
    ],
    "lanes": [{"id": "treatment", "kind": "CYCLE", "name": "Treatment", "start": {"kind": "ANCHOR-EVENT", "input": "c1d1"},
               "repeat": {"every": {"kind": "OFFSET-DAYS", "days": 21}, "count": 4, "basis": "previous_actual"},
               "startStep": "dose", "source": P1}],
    "steps": [{"id": "dose", "kind": "DOSE", "lane": "treatment", "name": "Drug A",
               "timing": {"anchor": {"kind": "ANCHOR-LANE-START", "lane": "treatment"},
                          "offset": {"kind": "STUDY-DAY", "day": 1},
                          "window": {"kind": "WINDOW", "before": {"days": 2}, "after": {"days": 2}}},
               "source": P1}],
}

HOLD = {"id": "a_hold", "kind": "PAUSE", "from": {"input": "ae"},
        "condition": {"kind": "COMPARE", "field": "grade", "op": ">=", "value": 3}, "to": {"lane": "treatment"},
        "resumeWhen": {"input": "tox", "where": {"kind": "COMPARE", "field": "grade", "op": "<=", "value": 1}},
        "source": P1_HOLD}
G01_BAD = {"items": {"arrows": [HOLD]}, "implements": {"C001.A01": ["arrows.a_hold"]}}  # no onResume
G01_FIX = {"items": {"arrows": [{**HOLD, "onResume": "delay"}]}, "implements": {"C001.A01": ["arrows.a_hold"]}}
G02 = {
    "items": {"steps": [{"kind": "USE", "piece": "REPORT-WITHIN@1",
                         "args": {"id": "sae_report", "name": "Report the SAE", "input": "sae", "date": "awareness",
                                  "hours": 24, "source": P2}}],
              "codeTools": [{"id": "t_one", "returns": "number", "meaning": "a constant", "reads": [], "source": P2,
                             "code": "def compute(facts, this):\n    return 1\n", "origin": "ai",
                             "developerReviewed": False, "tests": []}]},
    "implements": {"C002.A01": ["steps.sae_report"]},
    "dispositions": {"C003.A01": {"as": "not_scheduling", "why": "document distribution"}},
}
TESTS = {"tests": [{"facts": {}, "expect": 1}, {"facts": {"today": "2026-01-01"}, "expect": 1},
                   {"facts": {}, "this": {"at": "2026-01-01"}, "expect": 1}]}


class Scripted:
    """Replies by (task kind, key); a list is used in order and its last entry repeated."""

    def __init__(self, replies, fail_on=()):
        self.replies = {k: (list(v) if isinstance(v, list) else [v]) for k, v in replies.items()}
        self.fail_on = set(fail_on)
        self.calls: list[tuple[str, str]] = []
        self.prewarms = 0

    def prewarm(self, prefix, breakpoints=()):
        self.prewarms += 1
        return {"text": "", "status": "complete", "usage": {"input_tokens": 500, "output_tokens": 0}}

    def call(self, messages, breakpoints=()):
        task = messages[-1]["content"]
        kind = task.split("\n", 1)[0].replace("TASK: ", "").lower()
        key = task.splitlines()[1].split()[1].rstrip(":")
        self.calls.append((kind, key))
        if (kind, key) in self.fail_on:
            raise CallError("no_credits", "credit balance exhausted")
        queue = self.replies.get((kind, key)) or [{}]
        reply = queue.pop(0) if len(queue) > 1 else queue[0]
        return {"text": json.dumps(reply), "status": "complete",
                "usage": {"input_tokens": 1000, "output_tokens": 200,
                          "input_tokens_details": {"cached_tokens": 500}}}


def full_client(**extra):
    return Scripted({("frame", "base"): FRAME, ("group", "G01"): G01_BAD, ("group", "G02"): G02,
                     ("tests", "t_one"): TESTS, ("correct", "G01.1"): G01_FIX, **extra})


def make(tmp_path, client, inv=None, participants=None, **settings):
    step1 = tmp_path / "step1"
    (step1 / "conditions").mkdir(parents=True, exist_ok=True)
    (step1 / "protocol.md").write_text("\n\n".join(f"<!-- Page {n} -->\n{t}" for n, t in PAGES.items()),
                                       encoding="utf-8")
    (step1 / "conditions" / "inventory.json").write_text(json.dumps(inv or inventory()), encoding="utf-8")
    s = Settings(per_minute=10_000, exact_tokens=False, **settings)
    return Drawer(step1, step1 / "conditions" / "inventory.json", tmp_path / "out", client, s, log=lambda m: None,
                  participants=participants)


def test_the_prefix_lists_every_keyword_and_the_rules():
    text = fp.prefix("<!-- Page 1 -->\nx")
    assert text[0]["content"] == fp.COMMON and "NEVER ask staff for a schedule value" in " ".join(fp.COMMON.split())
    assert "PAUSE [arrows; arrow]" in text[1]["content"] and "REPORT-WITHIN@1" in text[1]["content"]
    assert text[1]["content"].endswith("<!-- Page 1 -->\nx")


def test_a_full_draw_frames_groups_tests_corrects_and_proves(tmp_path):
    participants = tmp_path / "participants"
    participants.mkdir()
    (participants / "p1.json").write_text(json.dumps({
        "name": "cycle 2 after an on-time cycle 1", "asOf": "2026-01-06",
        "record": {"entries": [{"id": "d1", "input": "c1d1", "dates": {"effective": "2026-01-05"}}],
                   "steps": [{"key": "dose#c1", "status": "done", "date": "2026-01-05"}]},
        "expect": {"dose#c2": {"target": "2026-01-26", "status": "upcoming"}}}), encoding="utf-8")
    client = full_client()
    drawer = make(tmp_path, client, participants=participants)
    assert [g.id for g in drawer.groups] == ["G01", "G02"]
    result = drawer.execute()
    assert client.calls == [("frame", "base"), ("group", "G01"), ("group", "G02"), ("tests", "t_one"),
                            ("correct", "G01.1")]
    assert result["approvable"] and result["remainingBlocking"] == 0 and result["rounds"] == 1
    fmap = json.loads((tmp_path / "out" / "map.json").read_text(encoding="utf-8"))
    assert next(a for a in fmap["arrows"] if a["id"] == "a_hold")["onResume"] == "delay"
    assert fmap["codeTools"][0]["testsWrittenBy"] == "independent" and len(fmap["codeTools"][0]["tests"]) == 3
    trace = {r["requirement"]: r for r in json.loads((tmp_path / "out" / "traceability.json").read_text("utf-8"))}
    assert trace["C001.A01"]["by"] == ["arrows.a_hold"] and trace["C002.A01"]["by"] == ["steps.sae_report"]
    assert trace["C003.A01"]["status"] == "not_scheduling"
    proof = result["proof"]
    assert proof["requirements"] == {"implemented": 2, "not_scheduling": 1}
    assert proof["libraryPiecesUsed"] == 1 and proof["codeTools"] == 1
    assert proof["participantChecks"] == {"matched": 2, "total": 2}
    assert (tmp_path / "out" / "report.md").read_text(encoding="utf-8").startswith("# Flow map drawing report")


def test_a_resumed_run_reuses_every_saved_call(tmp_path):
    make(tmp_path, full_client()).execute()
    again = Scripted({})
    result = make(tmp_path, again).execute()
    assert again.calls == [] and again.prewarms == 0 and result["approvable"]


def test_plan_makes_no_calls(tmp_path):
    client = Scripted({})
    plan = make(tmp_path, client).plan()
    assert client.calls == [] and plan["groups"] == 2 and plan["requirementIds"] == 3
    assert [c["stage"] for c in plan["calls"]][:3] == ["frame", "group", "group"]


def test_an_unfinished_inventory_is_refused_before_any_call(tmp_path):
    client = full_client()
    with pytest.raises(InventoryIncomplete):
        make(tmp_path, client, inv=inventory(complete=False)).execute()
    assert client.calls == []


def test_no_credit_stops_the_run_and_the_report_says_so(tmp_path):
    client = full_client()
    client.fail_on = {("group", "G02")}
    result = make(tmp_path, client).execute()
    assert not result["approvable"] and result["failedCalls"][0]["code"] == "no_credits"
    assert ("correct", "G01.1") not in client.calls  # halted: no further paid calls
    trace = {r["requirement"]: r["status"] for r in json.loads((tmp_path / "out" / "traceability.json").read_text("utf-8"))}
    assert trace["C002.A01"] == "missing"


def test_no_calls_without_saved_replies_is_not_approvable(tmp_path):
    drawer = make(tmp_path, None)
    drawer.no_calls = True
    result = drawer.execute()
    assert not result["approvable"] and {f["code"] for f in result["failedCalls"]} == {"no_calls"}


def test_a_group_may_not_overwrite_what_another_request_made():
    state = merge.new_state()
    merge.apply(state, FRAME, "frame.base", set(), frame=True)
    report = merge.apply(state, {"items": {"steps": [{**FRAME["steps"][0], "name": "changed"}]}}, "group.G01", set())
    assert report["rejected"][0]["ref"] == "steps.dose"
    assert state.map["steps"][0]["name"] == "Drug A"
    report = merge.apply(state, {"items": {"steps": [{**FRAME["steps"][0], "name": "changed"}]}}, "correct.R1.x",
                         set(), replaceable={"steps.dose"})
    assert report["replaced"] == ["steps.dose"] and state.map["steps"][0]["name"] == "changed"


def test_traceability_rejects_ids_outside_the_task_and_unknown_items():
    state = merge.new_state()
    merge.apply(state, FRAME, "frame.base", set(), frame=True)
    report = merge.apply(state, {"implements": {"C009.A01": ["steps.dose"], "C001.A01": ["steps.nope"]},
                                 "dispositions": {"C001.A01": {"as": "unclear", "question": "Q404"}}},
                         "group.G01", {"C001.A01"})
    whys = [r["why"] for r in report["rejected"]]
    assert "not a requirement id of this task" in whys and "no such map item" in whys
    assert any("needs its question" in w for w in whys)
    assert merge.trace_problems(state, {"C001.A01"})[0]["code"] == "missing_disposition"


# ----- every case of the inventory becomes its own path (2026-11-30) -----
# Before this, a branch or exception could be "implemented" by any existing item, so a case pointed at a visit every
# participant gets passed as drawn, and two branches could share one path.

def _branching():
    from app.protocol_v3.rulegen import inventory as inv
    c = cond("Response assessed", "S01", "E0001", [])
    c["alternatives"] = [{"when": "Complete response", "actions": [act("Stop Drug A", "E0001")], "ev": ["E0001"]},
                         {"when": "Progression", "actions": [act("Start follow-up calls", "E0001")], "ev": ["E0001"]}]
    c["exceptions"] = [{"text": "Unless the investigator decides to continue", "ev": ["E0001"]}]
    data = inventory()
    data["conditions"] = {"C010": c}
    return inv.items(data)


RESPONSE = {"id": "response", "kind": "INPUT-VALUE", "name": "Response", "valueType": "choice",
            "choices": ["complete", "progression", "stable"], "dates": ["effective"], "recordedBy": ["pi"],
            "source": P1}
CONTINUE = {"id": "continue_anyway", "kind": "ASK-JUDGMENT", "text": "Continue despite progression?",
            "roles": ["pi"], "answer": {"valueType": "choice", "choices": ["yes", "no"]}, "source": P1}
FOLLOWUP = {"id": "fu_call", "kind": "CONTACT", "name": "Follow-up call", "activation": "arrow",
            "timing": {"anchor": {"kind": "ANCHOR-TRIGGER"}, "offset": {"kind": "OFFSET-DAYS", "days": 30}},
            "source": P1}
FORK = {"id": "on_response", "kind": "BRANCH", "from": {"input": "response"}, "source": P1, "branches": [
    {"id": "cr", "condition": {"kind": "COMPARE", "input": "response", "field": "value", "op": "==",
                               "value": "complete"}, "then": {"kind": "STOP", "to": {"lane": "treatment"}}},
    {"id": "pd", "condition": {"kind": "COMPARE", "input": "response", "field": "value", "op": "==",
                               "value": "progression"}, "then": {"kind": "ADD", "to": {"step": "fu_call"}}}]}


def _codes(state, items, answered=None):
    return sorted((p["code"], p["requirement"]) for p in merge.trace_problems(state, set(items), items, answered))


def test_a_case_pointed_at_a_visit_everyone_gets_is_not_drawn():
    items = _branching()
    state = merge.new_state()
    merge.apply(state, FRAME, "frame.base", set(), frame=True)
    merge.apply(state, {"implements": {rid: ["steps.dose"] for rid in items}}, "group.G01", set(items))
    codes = _codes(state, items)
    assert {rid for code, rid in codes if code == "case_not_drawn"} == set(items)
    assert ("branches_not_separate", "C010.B02") in codes


def test_cases_drawn_as_their_own_paths_pass():
    items = _branching()
    state = merge.new_state()
    merge.apply(state, FRAME, "frame.base", set(), frame=True)
    reply = {"items": {"inputs": [RESPONSE], "asks": [CONTINUE], "steps": [FOLLOWUP], "arrows": [FORK]},
             "implements": {"C010.B01": ["inputs.response", "arrows.on_response__cr"],
                            "C010.B01.A01": ["arrows.on_response__cr"],
                            "C010.B02": ["inputs.response", "arrows.on_response__pd"],
                            "C010.B02.A01": ["arrows.on_response__pd", "steps.fu_call"],
                            "C010.X01": ["asks.continue_anyway", "arrows.on_response__pd"]}}
    report = merge.apply(state, reply, "group.G01", set(items))
    assert not report["rejected"]
    assert _codes(state, items) == []


def test_two_branches_on_one_path_must_be_drawn_apart_or_called_the_same():
    items = _branching()
    state = merge.new_state()
    merge.apply(state, FRAME, "frame.base", set(), frame=True)
    shared = {rid: ["arrows.on_response"] for rid in items}
    merge.apply(state, {"items": {"inputs": [RESPONSE], "steps": [FOLLOWUP], "arrows": [FORK]},
                        "implements": shared}, "group.G01", set(items))
    assert _codes(state, items) == [("branches_not_separate", "C010.B02")]
    # The protocol schedules both the same way: say so, and the check is satisfied.
    merge.apply(state, {"dispositions": {"C010.B02": {"as": "same_as", "id": "C010.B01"},
                                         "C010.B02.A01": {"as": "same_as", "id": "C010.B01.A01"}}},
                "correct.R1.G01.1", {"C010.B02", "C010.B02.A01"})
    assert "C010.B02" not in state.implements and state.dispositions["C010.B02"]["as"] == "same_as"
    assert _codes(state, items) == []


def test_an_implementation_whose_change_was_refused_does_not_count():
    state = merge.new_state()
    merge.apply(state, FRAME, "frame.base", set(), frame=True)
    changed = {**FRAME["steps"][0], "appliesTo": {"kind": "COMPARE", "input": "tox", "field": "grade", "op": "<",
                                                  "value": 3}}
    report = merge.apply(state, {"items": {"steps": [changed]}, "implements": {"C001.A01": ["steps.dose"]}},
                         "group.G01", {"C001.A01"})
    assert "C001.A01" not in state.implements and "appliesTo" not in state.map["steps"][0]
    assert any("refused" in r["why"] for r in report["rejected"] if r.get("requirement") == "C001.A01")
    problem = merge.trace_problems(state, {"C001.A01"})[0]
    assert problem["code"] == "change_not_applied" and problem["refs"] == ["steps.dose"]
    # Sending the frame's item back unchanged is not a refused change.
    report = merge.apply(state, {"items": {"steps": [FRAME["steps"][0]]}, "implements": {"C001.A01": ["steps.dose"]}},
                         "group.G01", {"C001.A01"})
    assert report["unchanged"] == ["steps.dose"] and state.implements["C001.A01"] == ["steps.dose"]


def test_a_refused_change_can_be_made_in_its_correction(tmp_path):
    drawer = make(tmp_path, full_client())
    merge.apply(drawer.state, FRAME, "frame.base", set(), frame=True)
    changed = {**FRAME["steps"][0], "name": "Drug A, held for toxicity"}
    merge.apply(drawer.state, {"items": {"steps": [changed]}, "implements": {"C001.A01": ["steps.dose"]}},
                "group.G01", {"C001.A01"})
    drawer.done_ids = {"C001.A01"}
    problem = next(p for p in drawer.problems() if p["code"] == "change_not_applied")
    _, refs, rids = drawer.correct_task("G01.1", [problem])
    assert refs == {"steps.dose"} and rids == {"C001.A01"}


def test_answering_an_unclear_question_sends_the_requirement_back_to_be_drawn(tmp_path):
    drawer = make(tmp_path, full_client())
    merge.apply(drawer.state, FRAME, "frame.base", set(), frame=True)
    merge.apply(drawer.state, {"items": {"questions": [{"id": "Q1", "text": "Which toxicity scale?"}]},
                               "dispositions": {"C001.A01": {"as": "unclear", "question": "Q1"}}},
                "group.G01", {"C001.A01"})
    drawer.done_ids = {"C001.A01"}
    assert not [p for p in drawer.problems() if p.get("requirement") == "C001.A01"]
    (tmp_path / "out" / "answers.json").write_text(json.dumps({"Q1": {"text": "CTCAE v5", "by": "pi"}}),
                                                   encoding="utf-8")
    drawer.apply_answers()
    found = [p for p in drawer.problems() if p.get("requirement") == "C001.A01"]
    assert [(p["code"], p["blocking"]) for p in found] == [("answered_question", True)]
    assert "CTCAE v5" in found[0]["message"]


def test_a_group_sees_how_the_map_is_wired_and_its_linked_conditions(tmp_path):
    drawer = make(tmp_path, full_client())
    merge.apply(drawer.state, {**FRAME, "arrows": [{**HOLD, "onResume": "delay"}]}, "frame.base", set(), frame=True)
    index = drawer.map_index()
    assert index["arrows"][0]["from"] == {"input": "ae"} and index["arrows"][0]["to"] == {"lane": "treatment"}
    assert index["arrows"][0]["if"] is True and index["lanes"][0]["start"]["input"] == "c1d1"
    # Steps and lanes are shown with the fields the program reads, never with index-only names the model would copy
    # onto its own items ("from" and "onlyIf" on steps, 30 November 2026).
    assert all("from" not in row and "onlyIf" not in row for coll in ("steps", "lanes") for row in index.get(coll, []))
    assert any("timing" in row for row in index["steps"])
    group = drawer.groups[0]
    group.context = ["C002"]
    task = drawer.group_task(group)
    assert "LINKED CONDITIONS IN OTHER GROUPS" in task and "Serious adverse event" in task
    assert "rule 8" in task and fp.VERSION == "fm-5"


def test_a_triggered_rule_on_everyones_visits_must_say_it_is_part_of_the_schedule():
    from app.protocol_v3.rulegen import inventory as inv
    items = inv.items(inventory())
    triggers = {"C001": "Grade 3 or higher toxicity"}

    def codes(implements):
        state = merge.new_state()
        merge.apply(state, {**FRAME, "arrows": [{**HOLD, "onResume": "delay"}]}, "frame.base", set(), frame=True)
        merge.apply(state, {"implements": {"C001.A01": implements}}, "group.G01", {"C001.A01"})
        return [p["code"] for p in merge.trace_problems(state, {"C001.A01"}, items, None, triggers)], state

    # A toxicity rule pointed at the dose every participant gets: the case is lost.
    assert codes(["steps.dose"])[0] == ["case_not_declared"]
    # Declared as a fixed point of the schedule: accepted, and listed for the reviewer.
    found, state = codes({"items": ["steps.dose"], "case": "schedule"})
    assert found == [] and state.cases["C001.A01"] == "schedule"
    # Declared as the case recorded by "sae", but the dose step never reads it: a false claim.
    assert codes({"items": ["steps.dose"], "case": "inputs.sae"})[0] == ["case_not_connected"]
    # Drawn as a path: the hold arrow fires from the adverse event that records the case.
    assert codes({"items": ["arrows.a_hold"], "case": "inputs.ae"})[0] == []
    assert codes(["arrows.a_hold"])[0] == []
