"""Split skeleton (2026-12-19, BRIEF_SKELETON=split default): T5 (150 pages) ran the one skeleton call past the 600 s
request limit twice per upload once it also wrote answers/cases/inputs. Now the ids come first, the details beside
the tables and sweep, and code joins them into the same 10_skeleton.json."""
import asyncio
import json
import shutil

from test_pipeline import DOC, FakeLLM  # noqa: E402

from run_extract import run_pipeline
from schema import (AnswerStub, CaseStub, DecisionAnswers, EventCases, InputStub, Skeleton, SkeletonCore,
                    SkeletonDetails, core_skeleton, join_skeleton)


class SplitLLM(FakeLLM):
    """The pipeline fake, answering the core and the details instead of one skeleton."""

    def __init__(self):
        super().__init__()
        self.order, self.seen = [], {}

    async def call(self, *, stage, model, system, prefix, payload, out):
        self.order.append(stage)
        self.seen.setdefault(stage, []).append((prefix, payload, out))
        if stage == "skeleton":
            full = await super().call(stage=stage, model=model, system=system, prefix=prefix, payload=payload, out=out)
            return SkeletonCore(**full.model_dump(exclude={"inputs"}))      # answers/cases dropped by the model
        if stage == "skeleton_details":
            self.calls[stage] = self.calls.get(stage, 0) + 1
            core = SkeletonCore.model_validate_json(payload.split("SKELETON:\n", 1)[1])
            return SkeletonDetails(
                decisions=[DecisionAnswers(id=d.id, answers=[AnswerStub(value="yes", meaning="m", blocks=[]),
                                                             AnswerStub(value="no", meaning="m", blocks=[])])
                           for d in core.decisions] + [DecisionAnswers(id="D99", answers=[])],
                events=[EventCases(id=e.id, cases=[CaseStub(case="default", effect="x", blocks=[])])
                        for e in core.events[1:]],                          # the first event is skipped
                inputs=[InputStub(id="day1_date", what="Day 1", type="date", choices=[], asked="initial",
                                  decides=[], blocks=[])])
        return await super().call(stage=stage, model=model, system=system, prefix=prefix, payload=payload, out=out)


def _run(tmp_path):
    run = tmp_path / "bp11_301"
    run.mkdir()
    shutil.copy(DOC, run / "01_parse.json")
    return run


def test_skeleton_split_two_calls_joined_into_the_same_skeleton(tmp_path, monkeypatch):
    monkeypatch.setenv("BRIEF_SKELETON", "split")
    run, llm = _run(tmp_path), SplitLLM()
    asyncio.run(run_pipeline(run, llm))                                    # stops at the reviewer questions

    assert llm.order[0] == "skeleton" and llm.calls["skeleton_details"] == 1
    (core_prefix, core_task, core_out), = llm.seen["skeleton"]
    (det_prefix, det_task, det_out), = llm.seen["skeleton_details"]
    assert core_out is SkeletonCore and det_out is SkeletonDetails
    assert core_prefix == det_prefix and core_prefix.startswith("DOCUMENT:")   # one cached document for both
    assert "TASK: Build the SKELETON" in core_task and "answers" not in SkeletonCore.model_fields
    assert "TASK: Complete the SKELETON" in det_task

    # tables and sweep read only the ids (no answers/cases/inputs), as before 2026-12-15
    sweep_prefix = llm.seen["sweep"][0][0]
    assert '"inputs":[]' in sweep_prefix and '"answers":[]' in sweep_prefix

    sk = Skeleton.model_validate_json((run / "10_skeleton.json").read_text(encoding="utf-8"))
    assert all(len(d.answers) == 2 for d in sk.decisions)
    assert sk.events[0].cases == [] and all(e.cases for e in sk.events[1:])
    assert [i.id for i in sk.inputs] == ["day1_date"]
    assert (run / "10_skeleton_core.json").exists() and (run / "11_skeleton_details.json").exists()
    problems = json.loads((run / "10_skeleton_problems.json").read_text(encoding="utf-8"))
    kinds = {(p["type"], p["ref"]) for p in problems}
    assert ("details_unknown_id", "D99") in kinds                           # reported, not added
    assert ("event_without_cases", sk.events[0].id) in kinds                # the skipped event is caught by code
    prog = json.loads((run / "progress.json").read_text(encoding="utf-8"))["stages"]
    assert prog["skeleton"] == prog["skeleton_details"] == "done"

    again = SplitLLM()                                                     # saved: nothing in step 2 is paid twice
    asyncio.run(run_pipeline(run, again))
    assert not {"skeleton", "skeleton_details", "table", "sweep"} & set(again.calls)


def test_skeleton_split_failed_details_keep_the_core(tmp_path, monkeypatch):
    """A details call that fails leaves the core saved: the next upload pays only for the details."""
    monkeypatch.setenv("BRIEF_SKELETON", "split")
    run = _run(tmp_path)

    class Boom(SplitLLM):
        async def call(self, *, stage, **kw):
            if stage == "skeleton_details":
                raise TimeoutError("details took too long")
            return await super().call(stage=stage, **kw)

    try:
        asyncio.run(run_pipeline(run, Boom()))
        raise AssertionError("should have failed")
    except TimeoutError:
        pass
    assert (run / "10_skeleton_core.json").exists() and not (run / "10_skeleton.json").exists()
    llm = SplitLLM()
    asyncio.run(run_pipeline(run, llm))
    assert "skeleton" not in llm.calls and llm.calls["skeleton_details"] == 1


def test_skeleton_split_a_run_saved_whole_keeps_its_skeleton(tmp_path, monkeypatch):
    """Runs saved before the split have one 10_skeleton.json: it is used as it is, no new call."""
    run = _run(tmp_path)
    monkeypatch.setenv("BRIEF_SKELETON", "one")
    asyncio.run(run_pipeline(run, FakeLLM()))                              # one skeleton call, saved whole
    monkeypatch.setenv("BRIEF_SKELETON", "split")
    llm = SplitLLM()
    asyncio.run(run_pipeline(run, llm))
    assert "skeleton" not in llm.calls and "skeleton_details" not in llm.calls


def test_skeleton_split_join_keeps_core_ids():
    core = SkeletonCore.model_validate({
        "protocol": {"id": "P", "title": "t", "version": None, "sponsor": None, "design": None,
                     "max_duration_weeks": None},
        "time_convention_hint": "", "schedules": [], "periods": [], "visits": [],
        "decisions": [{"id": "D1", "what": "w", "at_visit": None}],
        "events": [{"id": "E1", "name": "n", "trigger": "t"}], "schedule_table_ids": []})
    assert core_skeleton(core).decisions[0].answers == [] and core_skeleton(core).inputs == []
    det = SkeletonDetails(decisions=[DecisionAnswers(id="D2", answers=[])],
                          events=[EventCases(id="E1", cases=[CaseStub(case="default", effect="x", blocks=[])])],
                          inputs=[])
    sk, unknown = join_skeleton(core, det)
    assert [d.id for d in sk.decisions] == ["D1"] and sk.decisions[0].answers == []
    assert sk.events[0].cases[0].case == "default" and unknown == ["D2"]


def test_skeleton_split_block_ids_lose_their_brackets():
    """NCT05856331 paid run: the details call cited "[p65_b4]"; all 471 failed the id check."""
    core = SkeletonCore.model_validate({
        "protocol": {"id": "P", "title": "t", "version": None, "sponsor": None, "design": None,
                     "max_duration_weeks": None},
        "time_convention_hint": "", "schedules": [], "periods": [], "visits": [],
        "decisions": [{"id": "D1", "what": "w", "at_visit": None}], "events": [], "schedule_table_ids": []})
    det = SkeletonDetails(decisions=[DecisionAnswers(id="D1", answers=[AnswerStub(value="y", meaning="m",
                                                                                    blocks=["[p65_b4]", " p2_b1 "])])],
                          events=[], inputs=[InputStub(id="d1", what="w", type="bool", choices=[], asked="any",
                                                       decides=["D1"], blocks=["[p66_b1]"])])
    sk, _ = join_skeleton(core, det)
    assert sk.decisions[0].answers[0].blocks == ["p65_b4", "p2_b1"] and sk.inputs[0].blocks == ["p66_b1"]
    assert det.inputs[0].blocks == ["[p66_b1]"]                     # the saved answer is not changed
