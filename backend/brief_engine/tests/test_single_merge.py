"""BRIEF_MERGE=single (2026-12-15): one call writes the coder brief, code builds what the extraction already holds,
checks coverage and meaning, repairs only what is wrong, applies picked reviewer options by code and renders brief.md
without an AI narrative. The staged merge stays the default."""
import asyncio
import json
import sys
import types
from pathlib import Path

import pytest

ROOT = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(ROOT))

import render  # noqa: E402
import resolve  # noqa: E402
import single_merge as sm  # noqa: E402
from run_extract import run_pipeline  # noqa: E402
from schema import (ProtocolQuote, QuestionCheck, QuestionCheckOut, Accounted, ActivityRow, DecisionStub, Dropped, Edit, Edits, EventStub, LogicItem,  # noqa: E402
                    MeaningProblem, OptionPatch, PathItem, PeriodStub, ProtocolInfo, RuleOut, RuleRecord, SArm,
                    SConflict, SConvention, SDecision, SDosing, SEvent, SInput, SingleBrief, SPeriod, SRelation,
                    SScheduleChoice, ScheduleStub, Skeleton, Structure, SVisit, SweepOut, TableResult, TableVisit,
                    VerifyOut, VisitStub)


def _doc_json() -> dict:
    texts = {1: ["Screening up to 28 days before Day 1", "Day 1 is randomisation", "Visits every 14 days ±3 days"],
             2: ["If the response is confirmed, continue to Week 8", "Withdrawal: end of study visit within 30 days",
                 "Store samples frozen"],
             3: ["Follow-up visit 30 days after the last dose", "Pregnancy test at every visit", "Background"]}
    items = {"pages": [{"page_number": p, "success": True, "items": [{"type": "text", "value": t} for t in ts]}
                       for p, ts in texts.items()]}
    text = {"pages": [{"page_number": p, "text": " ".join(ts)} for p, ts in texts.items()]}
    return {"items": items, "text": text, "_request": {"version": "test"}}


SK = Skeleton(
    protocol=ProtocolInfo(id="T-1", title="Test protocol", version="1", sponsor="S", design="open", max_duration_weeks=12),
    time_convention_hint="Day 1 = V2",
    schedules=[ScheduleStub(id="main", name="Table 1", table_ids=[], who="all")],
    periods=[PeriodStub(id="SCR", name="Screening", description=""), PeriodStub(id="TRT", name="Treatment", description="")],
    visits=[VisitStub(id="V1", name="Screening", schedule="main", timing_text="Day -28 to -1"),
            VisitStub(id="V2", name="Day 1", schedule="main", timing_text="Day 1"),
            VisitStub(id="V3", name="Week 2", schedule="main", timing_text="Day 15 ±3"),
            VisitStub(id="EOS", name="End of study", schedule="main", timing_text="30 days after withdrawal")],
    decisions=[DecisionStub(id="D1", what="response confirmed", at_visit="V3")],
    events=[EventStub(id="E1", name="Withdrawal", trigger="patient withdraws"),
            EventStub(id="E9", name="SAE reporting", trigger="SAE")],
    schedule_table_ids=[])

SWEEP = [RuleOut(blocks=["p1_b1"], kind="window", applies_to=["V1"], when="always", then="screening within 28 days before Day 1",
                 changes_dates="yes", new_entity=None),
         RuleOut(blocks=["p1_b3"], kind="window", applies_to=["V3"], when="always", then="visits every 14 days ±3 days",
                 changes_dates="yes", new_entity=None),
         RuleOut(blocks=["p2_b1"], kind="condition", applies_to=["D1"], when="response confirmed", then="continue to Week 8",
                 changes_dates="yes", new_entity=None),
         RuleOut(blocks=["p2_b2"], kind="event_effect", applies_to=["E1"], when="withdrawal",
                 then="end of study visit within 30 days", changes_dates="yes", new_entity=None),
         RuleOut(blocks=["p2_b3"], kind="activity", applies_to=[], when="always", then="store samples frozen",
                 changes_dates="no", new_entity=None)]


def logic(**kw):
    base = dict(case="", inputs=[], if_missing="", changes_dates=True, sources=[])
    return LogicItem(**{**base, **kw})


def answer(**over) -> SingleBrief:
    """What a good model answer looks like for the stand-in protocol (rule ids r_p1_1 .. r_p2_3 from the sweep)."""
    data: dict = dict(
        time_convention=SConvention(anchor_visit="V2", day_zero_exists=False, week_to_day="day = 7*week + 1",
                                    target_date="anchor_date + (day - 1)", targets_from="actual_anchor", sources=["r_p1_1"]),
        schedules=[SScheduleChoice(schedule="main", selected_by="")],
        periods=[SPeriod(id="SCR", from_visit="V1", to_visit="V1", max_weeks=-1, extendable_by="", sources=[])],
        arms=[], dosing=SDosing(route="", every="", total_doses=-1, at_visits=[], rules=[], sources=[]),
        visits=[SVisit(id="V1", anchor="V2", dose=-1, last_dose=False, set_json='{"day_from": -28, "day_to": -1, "period": "SCR"}',
                       sources=["r_p1_1"]),
                SVisit(id="V2", anchor="V2", dose=1, last_dose=False, set_json='{"day": 1, "period": "TRT"}', sources=[]),
                SVisit(id="V3", anchor="V2", dose=-1, last_dose=False,
                       set_json='{"day": 15, "week": "2", "window_before": 3, "window_after": 3, "period": "TRT"}',
                       sources=["r_p1_2"]),
                SVisit(id="EOS", anchor="E1", dose=-1, last_dose=False, set_json='{"period": "any"}', sources=[])],
        inputs=[SInput(id="actual_visit_dates", type="map", stage="ongoing", choices=[], triggers=[], asked_at="", note=""),
                SInput(id="day1_date", type="date", stage="initial", choices=[], triggers=[],
                       asked_at="when the patient is added", note="planned Day 1 (V2)"),
                SInput(id="response", type="choice", stage="V3", choices=["confirmed", "not confirmed"], triggers=["D1"],
                       asked_at="at V3", note=""),
                SInput(id="withdrawal_date", type="date", stage="any", choices=[], triggers=["E1"], asked_at="with E1",
                       note="")],
        decisions=[SDecision(id="D1", what="response confirmed", at="V3", values=["confirmed", "not confirmed"],
                             changes_dates=True, sources=[])],
        events=[SEvent(id="E1", name="Withdrawal", trigger="patient withdraws", inputs=["withdrawal_date"],
                       cases=["default"], changes_dates=True, note="", sources=[])],
        relations=[SRelation(frm="V2", to="V1", rule="V1 in [V2-28, V2-1]", sources=["r_p1_1"])],
        logic=[logic(id="L1", applies_to=["D1", "V3"], case="confirmed", rule="WHEN response confirmed -> continue to Week 8",
                     inputs=["response"], if_missing="V3 onward on hold", sources=["r_p2_1"]),
               logic(id="L2", applies_to=["D1"], case="not confirmed", rule='{"then": "stop treatment", "next": "EOS"}',
                     inputs=["response"], sources=["r_p2_1"]),
               logic(id="L3", applies_to=["E1", "EOS"], rule="WHEN withdrawal -> EOS within 30 days of withdrawal_date",
                     inputs=["withdrawal_date"], if_missing="EOS undated", sources=["r_p2_2"]),
               logic(id="L5", applies_to=["V3", "EOS"], case="completion",
                     rule="WHEN V3 is completed -> EOS follows V3; no other visit", sources=["r_p2_1"])],
        structures=[Structure(id="X1", about=["D1"], form="decision_table",
                              content='{"confirmed": "L1", "not confirmed": "L2"}', sources=[])],
        paths=[PathItem(id="P1", text="all: V1>V2>V3, D1 confirmed", logic=["L1"]),
               PathItem(id="P2", text="D1 not confirmed: V1>V2>V3>EOS", logic=["L2"]),
               PathItem(id="P3", text="withdrawal: >EOS", logic=["L3"])],
        conflicts=[SConflict(id="C1", issue="window of EOS", side_a="within 30 days", side_a_sources=["r_p2_2"],
                             side_b="", side_b_sources=[], assumption="EOS 30 days after withdrawal", needs_human=True,
                             question="When is the EOS visit after withdrawal?",
                             options=["EOS 30 days after withdrawal", "EOS 28 days after withdrawal"],
                             patches=[OptionPatch(option=0, edits=[]),
                                      OptionPatch(option=1, edits=[Edit(path="logic[id=L3].rule",
                                                                        value_json='"WHEN withdrawal -> EOS 28 days after withdrawal_date"',
                                                                        decision="C1", reason="reviewer")])])],
        accounted=[Accounted(rule_id="r_p2_3", how="not_scheduling", where="storage condition")],
        dropped=[Dropped(id="E9", reason="reporting only")])
    data.update(over)
    return SingleBrief(**data)


class FakeLLM:
    provider = "openai"

    def __init__(self, ans: SingleBrief | None = None, meaning_once: bool = True, questions=None):
        self.calls: dict[str, int] = {}
        self.questions = questions          # the question check's verdicts; None = every question still asked
        self.ans = ans or answer()
        self.meaning_once = meaning_once
        self.payloads: dict[str, list[str]] = {}

    async def call(self, *, stage, model, system, prefix, payload, out):
        self.calls[stage] = self.calls.get(stage, 0) + 1
        self.payloads.setdefault(stage, []).append(payload)
        if stage == "skeleton":
            return SK
        if stage == "sweep":
            return SweepOut(rules=SWEEP)
        if stage == "merge_single":
            assert "RULES:" in prefix and "r_p2_3" in prefix and "TABLE RESULTS" in prefix
            return self.ans
        if stage == "single_verify":
            if self.meaning_once and self.calls[stage] == 1:
                return VerifyOut(problems=[MeaningProblem(rule_id="r_p1_2", item="V3", severity="error",
                                                          problem="the 14-day repeat is not stated")])
            return VerifyOut(problems=[])
        if stage == "single_verify_questions":
            return self.questions or QuestionCheckOut(checks=[QuestionCheck(
                conflict_id="C1", verdict="needs_human", option=-1, answer="", why="not stated",
                quotes=[ProtocolQuote(page=2, quote="end of study visit within 30 days")])])
        if stage == "single_repair":
            assert "r_p1_2" in payload and "ID INDEX" in payload
            return Edits(edits=[Edit(path="logic[+]", decision="r_p1_2", reason="repeat",
                                     value_json=json.dumps({"id": "L4", "applies_to": ["V3"], "case": "",
                                                            "rule": "V3 repeats every 14 days ±3 days from V2",
                                                            "inputs": [], "if_missing": "", "changes_dates": True,
                                                            "sources": ["r_p1_2"]}))])
        if stage == "single_apply":
            return Edits(edits=[Edit(path="logic[id=L3].rule", decision="C1", reason="typed answer",
                                     value_json='"WHEN withdrawal -> EOS 21 days after withdrawal_date"')])
        raise AssertionError(f"unexpected stage {stage}")


@pytest.fixture()
def run(tmp_path, monkeypatch):
    monkeypatch.setenv("BRIEF_MERGE", "single")
    (tmp_path / "01_parse.json").write_text(json.dumps(_doc_json()), encoding="utf-8")
    return tmp_path


def _doc():
    return render.load(_doc_json())


def _rules():
    return [RuleRecord(**r.model_dump(), rule_id=f"r_p{r.blocks[0][1]}_{n}", pages=[int(r.blocks[0][1])])
            for n, r in zip([1, 2, 1, 2, 3], SWEEP)]


# ------------------------------------------------------------------ assembly
def test_assembly_builds_from_tables_and_cites_pages_by_rule_id():
    tab = TableResult(table_id="p1_b2", schedule="main",
                      visits=[TableVisit(id="V3", name="Week 2", period="TRT", week="2", day=15, day_from=None, day_to=None,
                                         window_before=2, window_after=2, mode="onsite")],
                      activities=[ActivityRow(schedule="main", activity="pregnancy_test", variant=None, visits=["V3"],
                                              condition="women", note=None)],
                      footnotes_used=[], notes=[])
    ans = answer(accounted=[Accounted(rule_id="r_p2_3", how="table", where="pregnancy_test")])
    ans.logic[0].sources.append("r_p9_9")                       # an invented id
    b, patches, problems = sm.assemble(ans, SK, [tab], _rules(), _doc())
    v3 = next(v for v in b.visits if v.id == "V3")
    assert (v3.window_before, v3.day, v3.mode) == (3, 15, "onsite")   # set_json corrects the table's ±2, keeps its mode
    assert v3.src.blocks[0] == "p1_b2" and "r_p1_2" in v3.src.rules and v3.src.pages == [1]
    assert [v.id for v in b.visits] == ["V1", "V2", "V3", "EOS"]
    assert b.activities[0].activity == "pregnancy_test" and "r_p2_3" in b.activities[0].src.rules
    assert "r_p9_9" not in b.logic[0].sources and any(p["type"] == "unknown_source" for p in problems)
    d1 = b.decisions[0]
    assert "L1" in d1.effect and "L2" in d1.effect and "r_p2_1" in d1.src.rules
    assert b.events[0].effects[0].effect.startswith("L3:")
    assert patches["C1"]["patches"]["1"][0]["path"] == "logic[id=L3].rule"
    assert next(i for i in b.inputs if i.id == "response").more[0].text == "at V3"


def test_a_schedule_table_printed_twice_gives_each_activity_once():
    """PICN prints its schedule in the synopsis (p4) and Appendix I (p42): the brief listed all 21 activities twice."""
    row = ActivityRow(schedule="main", activity="pregnancy_test", variant=None, visits=["V3"], condition="women", note=None)
    other = ActivityRow(schedule="main", activity="ecg", variant=None, visits=["V2"], condition=None, note=None)
    tabs = [TableResult(table_id=tid, schedule="main", visits=[], activities=acts, footnotes_used=[], notes=[])
            for tid, acts in (("p1_b2", [row, other]), ("p2_b3", [row]))]
    b, _, _ = sm.assemble(answer(), SK, tabs, _rules(), _doc())
    assert [a.activity for a in b.activities] == ["pregnancy_test", "ecg"]
    assert b.activities[0].src.blocks == ["p1_b2", "p2_b3"] and b.activities[1].src.blocks == ["p1_b2"]


REPEAT = logic(id="L4", applies_to=["V3"], rule="V3 repeats every 14 days ±3 days from V2", sources=["r_p1_2"])


def test_clean_answer_has_no_single_issues_and_full_coverage():
    ans = answer()
    ans.logic.append(REPEAT)
    b, _, _ = sm.assemble(ans, SK, [], _rules(), _doc())
    issues = [i for i in sm.single_issues(b, _rules()) if i["severity"] == "error"]
    assert issues == []
    cov = sm.coverage(b, _rules(), SK, [])
    assert cov["counts"].get("missing", 0) == 0 and cov["rules"]["r_p2_3"]["status"] == "not_applicable"
    assert cov["rules"]["r_p2_2"]["status"] == "represented_text"
    assert cov["entities"]["decisions"]["D1"]["values"] == {"confirmed": ["L1"], "not confirmed": ["L2"]}


def test_checks_find_missing_branch_case_input_json_and_lost_number():
    ans = answer()
    ans.logic[1].case = "other"                                  # D1 = not confirmed no longer has a rule
    ans.logic[0].inputs.append("ghost")                          # undeclared input
    ans.structures[0].content = '{"broken": '                    # malformed JSON
    ans.events[0].cases = ["before", "after"]                    # L3 has no case: neither case has a rule
    ans.logic[2].rule = "WHEN withdrawal -> EOS visit"           # loses "30 days" (the conflict side kept it: dropped)
    ans.conflicts = []
    b, _, _ = sm.assemble(ans, SK, [], _rules(), _doc())
    types_ = {(i["type"], i["ref"]) for i in sm.single_issues(b, _rules())}
    assert ("value_without_rule", "D1") in types_
    assert ("missing_input", "ghost") in types_
    assert ("bad_json", "X1") in types_
    assert ("case_without_rule", "E1") in types_
    assert ("number_lost", "r_p2_2") in types_


def test_a_brief_with_no_enrolment_date_is_an_issue_the_repair_fixes():
    """PICN parallel hand run (2026-12-15): no date was asked when a patient is added, so nothing was dated until V2's
    actual date was entered, and every later check let it through."""
    ans = answer()
    ans.logic.append(REPEAT)
    ans.inputs = [i for i in ans.inputs if i.id != "day1_date"]
    b, _, _ = sm.assemble(ans, SK, [], _rules(), _doc())
    found = [i for i in sm.single_issues(b, _rules()) if i["type"] == "no_enrolment_date"]
    assert len(found) == 1 and found[0]["severity"] == "error" and "V2" in found[0]["detail"]
    assert "no_enrolment_date" in sm.FIXABLE


def test_request_over_the_limit_is_refused_before_any_call(monkeypatch):
    monkeypatch.setattr(sm, "MAX_INPUT_TOKENS", 10)
    prefix, payload = sm.request(SK, [], _rules())
    with pytest.raises(RuntimeError, match="nothing was sent"):
        sm.check_limits(prefix, payload)


# ------------------------------------------------------------------ the whole pipeline
def test_pipeline_single_merge_repairs_reviews_by_patch_and_renders_without_narrative_calls(run):
    llm = FakeLLM()
    assert asyncio.run(run_pipeline(run, llm)) is None           # waits for the reviewer
    assert llm.calls.get("merge_single") == 1 and "merge_a" not in llm.calls and "merge_b1" not in llm.calls
    assert llm.calls["single_verify"] == 2 and llm.calls["single_repair"] == 1
    fixed = json.loads((run / "45_brief_fixed.json").read_text(encoding="utf-8"))
    assert any(x["id"] == "L4" for x in fixed["logic"])
    assert resolve.pending(run) == ["C1"]

    resolve.apply(run, {"C1": {"option": 1}})
    asyncio.run(run_pipeline(run, llm))
    assert "single_apply" not in llm.calls                        # the picked option's patch was applied by code
    assert not any(k.startswith("narrative") for k in llm.calls)
    final = json.loads((run / "handoff" / "brief.json").read_text(encoding="utf-8"))
    assert next(x for x in final["logic"] if x["id"] == "L3")["rule"].endswith("28 days after withdrawal_date")
    md = (run / "handoff" / "brief.md").read_text(encoding="utf-8")
    assert "S1 [D1, V3] (case confirmed) WHEN response confirmed" in md
    assert '(case not confirmed) {"then":"stop treatment","next":"EOS"}' in md
    assert "P2 D1 not confirmed" in md and "(rules S2)" in md
    for section in ("Scheduling rules for the programmer", "All patient paths", "Inputs the user must supply",
                    "Where each question is asked, what dates each visit, what each event changes"):
        assert section in md
    cov = json.loads((run / "handoff" / "coverage.json").read_text(encoding="utf-8"))
    assert cov["rules_total"] == 5 and cov["counts"].get("missing", 0) == 0
    extraction = json.loads((run / "handoff" / "extraction.json").read_text(encoding="utf-8"))
    assert len(extraction["rules"]) == 5 and "blocks" not in extraction["rules"][0]
    from template_runner import parse_rules
    assert set(parse_rules(md)) == {"S1", "S2", "S3", "S4", "S5"}
    report = (run / "handoff" / "report.md").read_text(encoding="utf-8")
    assert "narrative_missing" not in report


def test_typed_answer_goes_to_one_small_call(run):
    llm = FakeLLM(meaning_once=False)
    asyncio.run(run_pipeline(run, llm))
    resolve.apply(run, {"C1": {"text": "EOS three weeks after withdrawal"}})
    asyncio.run(run_pipeline(run, llm))
    assert llm.calls["single_apply"] == 1
    sent = llm.payloads["single_apply"][0]
    assert "EOS three weeks after withdrawal" in sent and '"activities"' not in sent
    final = json.loads((run / "handoff" / "brief.json").read_text(encoding="utf-8"))
    assert next(x for x in final["logic"] if x["id"] == "L3")["rule"].endswith("21 days after withdrawal_date")


def test_switching_method_on_a_merged_run_is_refused(run, monkeypatch):
    asyncio.run(run_pipeline(run, FakeLLM(meaning_once=False)))
    monkeypatch.setenv("BRIEF_MERGE", "staged")
    with pytest.raises(RuntimeError, match="--redo merge"):
        asyncio.run(run_pipeline(run, FakeLLM()))


def test_the_saved_answer_is_reassembled_without_a_call(run):
    llm = FakeLLM(meaning_once=False)
    asyncio.run(run_pipeline(run, llm))
    (run / "40_brief_merged.json").unlink()
    for name in ("45_brief_fixed.json", "45_fix_log.json"):
        (run / name).unlink(missing_ok=True)
    asyncio.run(run_pipeline(run, llm))
    assert llm.calls["merge_single"] == 1


def test_template_writer_gets_the_extraction_and_coverage(run):
    llm = FakeLLM(meaning_once=False)
    asyncio.run(run_pipeline(run, llm))
    resolve.apply(run, {"C1": {"option": 0}})
    asyncio.run(run_pipeline(run, llm))
    from template_writer import request_prefix
    prefix, info = request_prefix(run)
    assert "# EXTRACTION" in prefix and "# COVERAGE" in prefix and info["extraction_tokens"] > 0
    assert "r_p2_3" in prefix


def test_parallel_merge_is_the_default(monkeypatch):
    monkeypatch.delenv("BRIEF_MERGE", raising=False)
    assert sm.mode() == "parallel" and sm.enabled()
    monkeypatch.setenv("BRIEF_MERGE", "staged")
    assert not sm.enabled()


# ------------------------------------------------------------------ OpenAI: the long answer is streamed
def test_openai_streams_the_single_merge(tmp_path, monkeypatch):
    import llm as llm_mod
    used = {}

    class Stream:
        async def __aenter__(self):
            return self

        async def __aexit__(self, *a):
            return False

        async def get_final_response(self):
            usage = types.SimpleNamespace(input_tokens=10, output_tokens=5, input_tokens_details=None)
            return types.SimpleNamespace(usage=usage, output=[], status="completed", output_parsed=answer())

    class Responses:
        def stream(self, **kw):
            used["stream"] = kw
            return Stream()

        async def parse(self, **kw):
            used["parse"] = kw
            raise AssertionError("merge_single must be streamed")

    client = llm_mod.LLM.__new__(llm_mod.LLM)
    client.client = types.SimpleNamespace(responses=Responses())
    client.run_dir = tmp_path
    client.sem = asyncio.Semaphore(1)
    monkeypatch.setattr(llm_mod.LLM, "provider", "openai")
    got = asyncio.run(client.call(stage="merge_single", model="gpt-6.2-sol", system="s", prefix="p", payload="x",
                                  out=SingleBrief))
    assert got.logic[0].id == "L1" and used["stream"]["timeout"] == llm_mod.STREAM_TIMEOUT_S
    assert "parse" not in used
