"""BRIEF_MERGE=parallel (2026-12-15): focused calls side by side (timing, inputs & decisions, paths & events,
activities & treatment) on one cached prefix, joined by code without rewriting, one global review call that returns
only edits, then the single-call path's checks, repair, reviewer patches, code-rendered brief.md and coder_brief.json."""
import asyncio
import json
import sys
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import parallel_merge as pm  # noqa: E402
import resolve  # noqa: E402
from run_extract import run_pipeline  # noqa: E402
from schema import (QuestionCheckOut, Ack, Accounted, Edit, LogicItem, OptionPatch, Part, PathItem, ReviewOut, SConflict,  # noqa: E402
                    SweepOut, VerifyOut)
from test_single_merge import SK, SWEEP, _doc_json, answer  # noqa: E402


def _empty(**kw) -> Part:
    base = {f: [] for f in Part.model_fields}
    return Part(**{**base, **kw})


def parts() -> dict[str, Part]:
    a = answer()
    lt1 = LogicItem(id="LT1", applies_to=["V3"], case="", rule="V3 repeats every 14 days ±3 days from V2", inputs=[],
                    if_missing="", changes_dates=True, sources=["r_p1_2"])
    ld1 = a.logic[0].model_copy(update={"id": "LD1", "inputs": ["d1_answer"]})
    ld2 = a.logic[1].model_copy(update={"id": "LD2", "inputs": ["d1_answer"]})
    le1 = a.logic[2].model_copy(update={"id": "LE1", "inputs": ["e1_date"]})
    le2 = a.logic[3].model_copy(update={"id": "LE2"})                  # normal completion (2026-12-16)
    event = a.events[0].model_copy(update={"inputs": ["e1_date"]})
    conflict = SConflict(**{**a.conflicts[0].model_dump(), "id": "CE1",
                            "patches": [OptionPatch(option=0, edits=[]),
                                        OptionPatch(option=1, edits=[Edit(path="logic[id=LE1].rule", decision="CE1",
                                                                          reason="reviewer",
                                                                          value_json='"WHEN withdrawal -> EOS 28 days after e1_date"')])]})
    return {
        "timing": _empty(time_convention=[a.time_convention], periods=a.periods, visits=a.visits, relations=a.relations,
                         logic=[lt1]),
        "decisions": _empty(schedules=a.schedules, inputs=a.inputs[:2], decisions=a.decisions, logic=[ld1, ld2],
                            structures=[a.structures[0].model_copy(update={"id": "XD1",
                                                                          "content": '{"confirmed": "LD1"}'})]),
        "paths": _empty(events=[event], logic=[le1, le2], dropped=a.dropped, conflicts=[conflict],
                        paths=[PathItem(id="P1", text="all: V1>V2>V3, D1 confirmed", logic=[]),
                               PathItem(id="P2", text="D1 not confirmed: V1>V2>V3>EOS", logic=[]),
                               PathItem(id="P3", text="withdrawal: >EOS", logic=["LE1"])],
                        accounted=[Accounted(rule_id="r_p2_3", how="not_scheduling", where="storage condition")]),
        "activities": _empty(dosing=[a.dosing]),
    }


class FakeLLM:
    provider = "openai"

    def __init__(self, fail_once: str | None = None):
        self.calls: dict[str, int] = {}
        self.payloads: dict[str, list[str]] = {}
        self.prefixes: dict[str, str] = {}
        self.fail_once = fail_once
        self.parts = parts()

    async def call(self, *, stage, model, system, prefix, payload, out):
        self.calls[stage] = self.calls.get(stage, 0) + 1
        self.payloads.setdefault(stage, []).append(payload)
        self.prefixes[stage] = prefix
        if stage == "skeleton":
            return SK
        if stage == "sweep":
            return SweepOut(rules=SWEEP)
        if stage == "parallel_warm":
            return Ack(ok=True)
        if stage.startswith("part_"):
            if self.fail_once == stage:
                self.fail_once = None
                raise RuntimeError("the answer was cut off")
            out = _empty()
            for role in stage[5:].split("+"):
                p = self.parts[role]
                out = Part(**{f: getattr(out, f) + getattr(p, f) for f in Part.model_fields})
            return out
        if stage == "parallel_review":
            assert "CODE ISSUES" in payload and "decision_not_in_path" in payload
            return ReviewOut(edits=[Edit(path="paths[id=P1].logic", value_json='["LD1"]', decision="D1", reason="link"),
                                    Edit(path="paths[id=P2].logic", value_json='["LD2"]', decision="D1", reason="link")],
                             conflicts=[], accounted=[])
        if stage == "single_verify":
            return VerifyOut(problems=[])
        if stage == "single_verify_questions":
            return QuestionCheckOut(checks=[])
        raise AssertionError(f"unexpected stage {stage}")


@pytest.fixture()
def run(tmp_path, monkeypatch):
    monkeypatch.setenv("BRIEF_MERGE", "parallel")
    monkeypatch.delenv("BRIEF_PARALLEL_GROUPS", raising=False)
    (tmp_path / "01_parse.json").write_text(json.dumps(_doc_json()), encoding="utf-8")
    return tmp_path


def test_parallel_parts_share_one_cached_prefix_and_are_joined_reviewed_and_handed_over(run):
    llm = FakeLLM()
    assert asyncio.run(run_pipeline(run, llm)) is None              # waits for the reviewer (CE1)
    assert llm.calls["parallel_warm"] == 1 and llm.calls["parallel_review"] == 1
    for role in ("timing", "decisions", "paths", "activities"):
        assert llm.calls[f"part_{role}"] == 1
    assert "merge_single" not in llm.calls and "merge_a" not in llm.calls
    prefixes = {llm.prefixes[s] for s in llm.prefixes if s.startswith("part_") or s in ("parallel_warm", "parallel_review")}
    assert len(prefixes) == 1                                       # the same prefix: one cache write, then reads
    assert "YOUR ROLE: TIMING" in llm.payloads["part_timing"][0] and "r_p1_1" in llm.payloads["part_timing"][0]
    assert "r_p2_2" in llm.payloads["part_paths"][0] and "r_p2_2" not in llm.payloads["part_timing"][0].split("ASSIGNED")[1]

    resolve.apply(run, {"CE1": {"option": 1}})
    asyncio.run(run_pipeline(run, llm))
    assert "single_apply" not in llm.calls and not any(k.startswith("narrative") for k in llm.calls)
    final = json.loads((run / "handoff" / "brief.json").read_text(encoding="utf-8"))
    paths = {p["id"]: p["logic"] for p in final["paths"]}
    assert paths["P1"] == ["LD1"] and paths["P2"] == ["LD2"]       # linked by the review, nothing rewritten
    inputs = {i["id"]: i for i in final["inputs"]}
    assert inputs["d1_answer"]["type"] == "choice" and inputs["d1_answer"]["choices"] == ["confirmed", "not confirmed"]
    assert inputs["e1_date"]["type"] == "date" and inputs["e1_date"]["triggers"] == ["E1"]
    assert next(x for x in final["logic"] if x["id"] == "LE1")["rule"].endswith("28 days after e1_date")

    coder = json.loads((run / "handoff" / "coder_brief.json").read_text(encoding="utf-8"))
    assert set(coder) >= {"protocol_metadata", "original_extractions", "timing_and_mappings", "inputs_and_decisions",
                          "pathways_and_events", "activities_and_treatment", "cross_section_dependencies",
                          "conflicts", "reviewer_resolutions", "coverage_manifest"}
    assert [x["id"] for x in coder["timing_and_mappings"]["logic"]] == ["LT1"]
    assert [x["id"] for x in coder["inputs_and_decisions"]["logic"]] == ["LD1", "LD2"]
    assert [x["id"] for x in coder["pathways_and_events"]["logic"]] == ["LE1", "LE2"]
    assert coder["reviewer_resolutions"][0]["id"] == "CE1" and len(coder["original_extractions"]["rules"]) == 5
    assert coder["coverage_manifest"]["counts"].get("missing", 0) == 0

    from template_writer import request_prefix
    prefix, info = request_prefix(run)
    assert "BRIEF INDEX (coder_brief.json" in prefix and "# EXTRACTION" not in prefix
    from template_runner import parse_rules
    assert len(parse_rules((run / "handoff" / "brief.md").read_text(encoding="utf-8"))) == 5


def test_a_failed_part_is_the_only_one_paid_again(run):
    llm = FakeLLM(fail_once="part_paths")
    with pytest.raises(RuntimeError, match="cut off"):
        asyncio.run(run_pipeline(run, llm))
    assert all((run / f"41_part_{r}.json").exists() for r in ("timing", "decisions", "activities"))
    asyncio.run(run_pipeline(run, llm))
    assert llm.calls["part_paths"] == 2 and llm.calls["part_timing"] == 1
    assert llm.calls["parallel_warm"] == 1                          # one part left: no warm-up needed


def test_groups_are_configurable(run, monkeypatch):
    monkeypatch.setenv("BRIEF_PARALLEL_GROUPS", "timing+decisions,paths+activities")
    llm = FakeLLM()
    asyncio.run(run_pipeline(run, llm))
    assert llm.calls["part_timing+decisions"] == 1 and llm.calls["part_paths+activities"] == 1
    assert "TIMING & MAPPINGS" in llm.payloads["part_timing+decisions"][0]
    assert "INPUTS & DECISIONS" in llm.payloads["part_timing+decisions"][0]
    monkeypatch.setenv("BRIEF_PARALLEL_GROUPS", "timing,paths")
    with pytest.raises(ValueError, match="each of"):
        pm.groups()


def test_joining_keeps_owners_items_and_renames_clashing_ids():
    p = parts()
    clash = LogicItem(id="LD1", applies_to=["V3"], case="", rule="pregnancy test at every visit", inputs=[],
                      if_missing="", changes_dates=False, sources=[])
    p["activities"] = _empty(dosing=p["activities"].dosing, logic=[clash],
                             decisions=[p["decisions"].decisions[0].model_copy(update={"what": "other reading"})])
    ans, problems = pm.consolidate(p, SK)
    ids = [x.id for x in ans.logic]
    assert ids.count("LD1") == 1 and "LD1_A" in ids
    assert ans.decisions[0].what == "response confirmed"              # the owner's record is kept
    kinds = {(x["type"], x["ref"]) for x in problems}
    assert ("duplicate_across_parts", "D1") in kinds and ("duplicate_across_parts", "LD1_A") in kinds


def test_convention_inputs_take_the_skeleton_ids():
    """NCT01086358 (2026-12-16): the parts wrote d1_answer / e1_date, the skeleton read eligibility / withdrawal_date;
    the brief must keep the skeleton's ids (else skeleton_input_lost and a paid repair call)."""
    from schema import InputStub
    sk = SK.model_copy(update={"inputs": [
        InputStub(id="eligibility", what="eligible?", type="choice", choices=["confirmed", "not confirmed"],
                  asked="V2", decides=["D1"], blocks=[]),
        InputStub(id="withdrawal_date", what="date of withdrawal", type="date", choices=[], asked="with E1",
                  decides=[], blocks=[])]})
    assert pm.skeleton_aliases(sk) == {"d1_answer": "eligibility", "e1_date": "withdrawal_date"}
    ans, _ = pm.consolidate(parts(), sk)
    ids = {i.id for i in ans.inputs}
    assert {"eligibility", "withdrawal_date"} <= ids and not {"d1_answer", "e1_date"} & ids
    assert next(x for x in ans.logic if x.id == "LD1").inputs == ["eligibility"]
    assert ans.events[0].inputs == ["withdrawal_date"]
    patch = ans.conflicts[0].patches[1].edits[0].value_json
    assert "withdrawal_date" in patch and "e1_date" not in patch


def test_no_alias_when_the_skeleton_names_two_inputs_for_one_decision():
    from schema import InputStub
    two = [InputStub(id=n, what=n, type="choice", choices=[], asked="V2", decides=["D1"], blocks=[]) for n in ("a", "b")]
    assert pm.skeleton_aliases(SK.model_copy(update={"inputs": two})) == {}
