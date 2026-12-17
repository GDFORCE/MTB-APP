"""Synthetic two-arm protocol with an omitted fourth branch and one wrong outcome."""
import asyncio
import json
import subprocess
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import branch_coverage as coverage
import engine_cli
import protocol_suite
import template_runner as runner
import template_writer as writer

BRIEF = {
    "visits": [{"id": "V1", "day": 1, "anchor": "V1"}, {"id": "V2", "day": None}],
    "time_convention": {"anchor_visit": "V1", "day_zero_exists": False},
    "arms": [{"id": "A1", "arms": ["A", "B"]}],
    "inputs": [{"id": "start", "type": "date", "stage": "initial"},
               {"id": "arm", "type": "choice", "choices": ["A", "B"], "triggers": ["D1"], "stage": "V1"},
               {"id": "response", "type": "bool", "triggers": ["D2"], "stage": "V1"}],
    "decisions": [{"id": "D1", "what": "arm", "at": "V1", "values": ["A", "B"]},
                  {"id": "D2", "what": "response", "at": "V1", "values": ["yes", "no"]}],
}
MD = """### Scheduling rules for the programmer
S1 [V1] WHEN always -> first visit | inputs: start | source: p1
S2 [V2] WHEN B and no response -> cancel V2 | inputs: arm, response | source: p1
### All patient paths
P1 A yes
P2 A no
P3 B yes
P4 B no
"""
QUOTE = "Only arm B without response cancels the second visit."
RECORDS = [dict(start="2030-01-01", arm=a, response=r) for a in ("A", "B") for r in (True, False)]
CODE = '''def nominal_dates(anchor):
    return {"V1": anchor.isoformat()}
def generate_schedule(record, today):
    b = record.get("arm") == "B"
    no = record.get("response") is False
    path = ("P4" if no else "P3") if b else ("P2" if no else "P1")
    cancel = b and no
    status = "on_hold" if cancel else "planned"
    done = (record.get("actual_visit_dates") or {}).get("V1")
    cases = ["arm:A1:2" if b else "arm:A1:1", "decision:D1:2" if b else "decision:D1:1",
             "decision:D2:2" if no else "decision:D2:1"]
    return {"path": path, "branch_cases": cases, "visits": [
        {"visit":"V1", "target":record["start"], "actual":done, "status":"done" if done else "planned",
         "conditions":[{"rule":"S1", "state":"always"}]},
        {"visit":"V2", "status":status, "conditions":[{"rule":"S2", "state":"met" if cancel else "not_met"}]}]}
BRIEF_DISAGREEMENTS = []
PATH_EXAMPLES = ''' + repr({f"P{i}": dict(r, today=r["start"]) for i, r in enumerate(RECORDS, 1)})


def patient(n):
    r = RECORDS[n-1]
    return {"id": f"T{n}", "story": f"patient {n}", "record": r, "today": r["start"], "page": 1, "quote": QUOTE,
            "covers": [f"path:P{n}", "input:start", "input:arm", "input:response",
                       f"arm:A1:{1 if n < 3 else 2}", f"decision:D1:{1 if n < 3 else 2}",
                       f"decision:D2:{1 if r['response'] else 2}"],
            "expect": [{"visit": "V1", "status": "planned", "conditions": {"S1": "always"}},
                       {"visit": "V2", "status": "cancelled" if n == 4 else "planned",
                        "conditions": {"S2": "met" if n == 4 else "not_met"}}]}


class Scripted:
    def __init__(self, supply=True):
        self.supply = supply
        self.requests, self.drafts = [], []
        self.active = set()
        self.ready = asyncio.Event()

    async def call(self, *, stage, payload, out, **kwargs):
        self.active.add(stage)
        if self.active == {"template", "spec_expect", "spec_second"}:
            self.ready.set()
        await asyncio.wait_for(self.ready.wait(), timeout=3)
        if stage == "template":
            self.drafts.append(payload)
            if len(self.drafts) == 1:
                return out(code=CODE, notes="draft")
            return out(code="", notes="fixed", edits=[{"old": '"on_hold" if cancel',
                                                       "new": '"cancelled" if cancel', "why": "P4"}])
        if stage == "spec_second":
            return out(reply_json=json.dumps({"tests": [dict(patient(2), id="hidden")]}))
        assert stage == "spec_expect" and "generate_schedule" not in payload
        cases = json.loads(payload.split("rather than guess.\n")[1])
        self.requests.append(set(cases))
        if len(self.requests) == 1:
            rows = [patient(n) for n in (1, 2, 3)]
            rows[0]["covers"].append("path:P4")  # invalid claim, observed path is P1
        elif self.supply:
            row = patient(4)
            rows = [dict(row, covers=list(cases))]
        else:
            rows = []
        return out(reply_json=json.dumps({"tests": rows}))


@pytest.fixture
def run(tmp_path, monkeypatch):
    monkeypatch.setenv("BRIEF_CODE_TESTS", "1")
    monkeypatch.setenv("BRIEF_TEMPLATE_FIX_ROUNDS", "2")
    folder = tmp_path / "handoff"
    folder.mkdir()
    (folder / "brief.md").write_text(MD, encoding="utf-8")
    (folder / "brief.json").write_text(json.dumps(BRIEF), encoding="utf-8")
    (folder / "protocol_pages.json").write_text(json.dumps({"1": {"md": QUOTE}}), encoding="utf-8")
    return tmp_path


def test_only_missing_branch_is_requested_then_fixed_and_replayed(run):
    llm = Scripted()
    meta = asyncio.run(writer.write_template(run, llm))
    assert meta["check"]["passed"], meta["check"]["report"]
    timing = meta["timing_seconds"]
    assert timing["template_total"] >= timing["parallel_elapsed"] >= timing["first_draft"]
    assert len(llm.requests) == 2
    assert llm.requests[1] == {"path:P4", "rule:S2:active", 'combination:{"arm":"B","response":false}'}
    assert len(llm.drafts) == 2 and "patient 4" in llm.drafts[1] and "patient 1" not in llm.drafts[1]
    assert meta["history"][0]["failed_tests"] == 1
    assert meta["tests"]["coverage"]["verified"]["path:P4"] == ["T4"]
    assert meta["tests"]["coverage_missing"] == []
    locked = run / "template/protocol_tests.json"
    original = locked.read_bytes()
    assert engine_cli.recheck(run)["passed"]
    assert locked.read_bytes() == original
    script = run / "template/test_schedule.py"
    proc = subprocess.run([sys.executable, "-m", "pytest", "-p", "no:cacheprovider", "-q", str(script)],
                          cwd=ROOT, capture_output=True, text=True, timeout=40)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    (run / "handoff/brief.md").write_text(MD + "\nP5 New path", encoding="utf-8")
    assert not engine_cli.recheck(run)["passed"]


def test_three_passing_patients_do_not_prove_four_paths(run, monkeypatch):
    monkeypatch.setenv("BRIEF_TEMPLATE_FIX_ROUNDS", "0")
    llm = Scripted(supply=False)
    meta = asyncio.run(writer.write_template(run, llm))
    assert meta["tests"]["fails"] == []
    assert "path:P4" in meta["tests"]["coverage_missing"]
    assert "path:P1" not in meta["tests"]["coverage_missing"]
    assert not meta["check"]["passed"]
    assert len(llm.requests) == 3 and llm.requests[2] == llm.requests[1]
    assert not engine_cli.recheck(run)["passed"]


def test_no_credit_for_unasserted_conditions_or_unreached_event_case():
    test = patient(1)
    test["record"] = {**test["record"], "events": [{"id": "E1", "date": "2030-01-01"}]}
    test["covers"] = ["event:E1:1", "event:E1:2", "path:P1", "rule:S2:active"]
    wanted = protocol_suite.requirements({**BRIEF, "events": [{"id": "E1", "effects": [
        {"case": "before"}, {"case": "after"}]}]}, MD)
    result = {"T1": {"path": "P10", "branch_cases": ["event:E1:2"], "visits": test["expect"]}}
    doc = {"requirements": wanted, "tests": [test]}
    counted = coverage.audit(doc, result, [], {"limits": ["path cap"]})
    assert {"event:E1:1", "path:P1", "rule:S2:active"} <= set(counted["missing"])
    assert counted["verified"]["event:E1:2"] == ["T1"]
    assert counted["limits"] == ["path cap"]
    failed = coverage.audit(doc, result, [{"test": "T1"}], {})
    assert failed["failed"]["event:E1:2"] == ["T1"] and not failed["verified"]


def test_group_rule_states_and_keep_every_required_case():
    many = {f"rule:S{i}:active": {"rule": f"S{i}", "visits": ["V1"], "state": "active"}
            for i in range(1, 101)}
    grouped = protocol_suite.batches(many)
    assert len(grouped) == 2
    assert dict(entry for batch in grouped for entry in batch) == many
    assert len(protocol_suite.batches({"path:P4": {}, "rule:S2:active": many["rule:S2:active"]})) == 1


def test_mixed_event_answers_must_occur_together_and_every_combination_is_tried():
    fields = [{"id": name, "type": "bool"} for name in ("first", "second")]
    brief = dict(BRIEF, inputs=BRIEF["inputs"] + fields,
                 events=[{"id": "E1", "inputs": ["first", "second"]}])
    wanted = protocol_suite.requirements(brief, MD)
    groups = {k: v for k, v in wanted.items() if "event_answers" in v}
    assert len(groups) == 4
    key = next(k for k, v in groups.items() if v["event_answers"] == {"first": True, "second": False})
    test = patient(1)
    events = [{"id": "E1", "first": True}, {"id": "E1", "second": False}]
    test["record"]["events"] = events
    doc = {"requirements": wanted, "tests": [test]}
    result = {"T1": {"path": "P1", "branch_cases": ["event:E1:1"], "visits": []}}
    counted = coverage.audit(doc, result, [], {})
    assert key in counted["missing"] and "decision:D1:1" in counted["missing"]
    events[0]["second"] = False
    assert key in coverage.audit(doc, result, [], {})["verified"]
    # no cap (2026-12-16, owner): all 4 answer combinations are tried and nothing is reported as cut off
    variants, total = runner.event_variants(fields)
    assert total == 4 and len(variants) == 4
    _, _, simulation = runner.simulate(runner.load(CODE), brief)
    assert not simulation["limits"]


def test_decision_uses_brief_order_and_keeps_outcomes_missing_from_driver():
    d = {**BRIEF["decisions"][0], "values": ["B", "A", "derived"]}
    wanted = protocol_suite.requirements(dict(BRIEF, decisions=[d]), MD)
    assert wanted["decision:D1:1"]["record_input"] == {"arm": "B"}
    assert wanted["decision:D1:3"]["value"] == "derived"
    assert "record_input" not in wanted["decision:D1:3"]


def test_waiting_rule_needs_its_own_observation_and_a_checked_expectation():
    md = MD.replace("inputs: arm, response", "inputs: arm, response | if input missing: pending")
    wanted = protocol_suite.requirements(BRIEF, md)
    case = patient(1)
    result = {"T1": {"path": "P1", "visits": case["expect"]}}
    doc = {"requirements": wanted, "tests": [case]}
    assert "rule:S2:waiting" in coverage.audit(doc, result, [], {})["missing"]
    case["expect"][1]["conditions"]["S2"] = "waiting"
    assert "rule:S2:waiting" in coverage.audit(doc, result, [], {})["verified"]


def test_context_field_cannot_stand_in_for_an_unrelated_decision():
    d = {"id": "D3", "values": ["x", "y"]}
    assert runner._driver({"inputs": [{"id": "regimen", "type": "choice",
                                        "triggers": ["D3"], "choices": ["A", "B"]}]}, d) is None


def test_walk_does_not_overwrite_previous_answers_and_walks_every_path():
    more = dict(BRIEF, decisions=BRIEF["decisions"] + [dict(BRIEF["decisions"][0], id="D3")],
                inputs=[BRIEF["inputs"][0], dict(BRIEF["inputs"][1], triggers=["D1", "D3"]), BRIEF["inputs"][2]])
    _, _, sim = runner.simulate(runner.load(CODE), more)          # no path cap: every whole path is walked
    assert not sim["limits"] and len(sim["paths"]) == 4
    assert all(len(p["answers"]) == 2 for p in sim["paths"])
