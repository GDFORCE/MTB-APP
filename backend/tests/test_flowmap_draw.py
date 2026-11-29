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
