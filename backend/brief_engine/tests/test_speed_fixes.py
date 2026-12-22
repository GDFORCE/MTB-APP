"""Speed fixes (2026-12-22, T5 timing): long answers streamed with a limit on the whole answer, failed attempts logged,
rate limits waited out, the skeleton details split in two, fix rounds stopped when they improve nothing, and test
requests sized to the account's tokens per minute."""
import asyncio
import json
from types import SimpleNamespace

import pytest

import llm
import protocol_suite
import template_writer as tw
from run_extract import run_pipeline
from schema import (AnswerStub, CaseStub, DecisionAnswers, EventCases, InputStub, Narrative, Skeleton, SkeletonCore,
                    SkeletonDetails, join_skeleton)
from test_llm import APITimeoutError, RateLimitError, _llm, _reply
from test_skeleton_split import SplitLLM, _run
from test_template_writer import BASE, FULL_TAIL, PARTIAL, PARTIAL_LINE, EditLLM, _run_edits


@pytest.fixture(autouse=True)
def _openai(monkeypatch):
    monkeypatch.setattr(llm.LLM, "provider", "openai")


def _ask(x, stage="t"):
    return asyncio.run(x.call(stage=stage, model="m", system="s", prefix="p", payload="q", out=Narrative))


def _failures(run):
    return [json.loads(line) for line in (run / "failed_calls.jsonl").read_text(encoding="utf-8").splitlines()]


# ---- 1. streaming
class Stream:
    def __init__(self, secs):
        self.secs = secs

    async def __aenter__(self):
        return self

    async def __aexit__(self, *_):
        return False

    async def get_final_response(self):
        await asyncio.sleep(self.secs)
        return _reply()


@pytest.mark.parametrize("stage", ["template", "skeleton", "skeleton_logic", "skeleton_inputs"])
def test_long_answers_are_streamed(tmp_path, stage):
    x, parsed = _llm(tmp_path, [])
    seen = []
    x.client.responses.stream = lambda **kw: seen.append(kw) or Stream(0)
    assert _ask(x, stage).markdown == "ok"
    assert len(seen) == 1 and not parsed and seen[0]["timeout"] == llm.STREAM_TIMEOUT_S


def test_a_stream_that_never_ends_is_cut_off_and_retried_once(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "STREAM_TIMEOUT_S", 0.05)
    monkeypatch.setattr(llm, "_wait", lambda e, a: 0)
    x, _ = _llm(tmp_path, [])
    seen = []
    x.client.responses.stream = lambda **kw: seen.append(kw) or Stream(30)
    with pytest.raises(TimeoutError):
        _ask(x, "template")
    assert len(seen) == 2 and [f["gave_up"] for f in _failures(tmp_path)] == [False, True]


# ---- 5. failed attempts, rate limits
def test_failed_attempts_are_logged_apart_from_paid_answers(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "_wait", lambda e, a: 0)
    x, _ = _llm(tmp_path, [APITimeoutError("slow")])
    _ask(x)
    (f,) = _failures(tmp_path)
    assert (f["stage"], f["error"], f["message"], f["gave_up"]) == ("t", "APITimeoutError", "slow", False)
    assert len((tmp_path / "costs.jsonl").read_text().splitlines()) == 1


def test_rate_limits_are_waited_out_but_not_forever(tmp_path, monkeypatch):
    monkeypatch.setattr(llm, "_wait", lambda e, a: 0)
    x, seen = _llm(tmp_path, [RateLimitError() for _ in range(8)])         # more than the 4 ordinary retries
    assert _ask(x).markdown == "ok" and len(seen) == 9
    y, seen = _llm(tmp_path, [RateLimitError() for _ in range(50)])
    with pytest.raises(RateLimitError):
        _ask(y)
    assert len(seen) == llm.RATE_LIMIT_RETRIES + 1


def test_no_credit_fails_at_once(tmp_path):
    x, seen = _llm(tmp_path, [RateLimitError("credit_balance_exhausted insufficient_quota")])
    with pytest.raises(RateLimitError):
        _ask(x)
    assert len(seen) == 1 and _failures(tmp_path)[0]["gave_up"] is True


# ---- 3. details in two calls
class HalvesLLM(SplitLLM):
    fail = None

    async def call(self, *, stage, model, system, prefix, payload, out):
        if stage not in ("skeleton_logic", "skeleton_inputs"):
            return await super().call(stage=stage, model=model, system=system, prefix=prefix, payload=payload, out=out)
        self.order.append(stage)
        self.calls[stage] = self.calls.get(stage, 0) + 1
        self.seen.setdefault(stage, []).append((prefix, payload, out))
        await asyncio.sleep(0)
        if stage == self.fail:
            raise ValueError(stage)
        core = SkeletonCore.model_validate_json(payload.split("SKELETON:\n", 1)[1])
        if stage == "skeleton_logic":
            return SkeletonDetails(
                decisions=[DecisionAnswers(id=d.id, answers=[AnswerStub(value=v, meaning="m", blocks=[])
                                                             for v in ("Go", "Stop")]) for d in core.decisions],
                events=[EventCases(id=e.id, cases=[CaseStub(case="default", effect="x", blocks=[])])
                        for e in core.events], inputs=[])
        return SkeletonDetails(decisions=[], events=[], inputs=[
            InputStub(id=f"{d.id.lower()}_answer", what="w", type="choice", choices=[], asked="any", decides=[d.id],
                      blocks=[]) for d in core.decisions])


def test_details_split_in_two_and_joined(tmp_path, monkeypatch):
    monkeypatch.setenv("BRIEF_SKELETON", "split")
    monkeypatch.delenv("BRIEF_DETAILS", raising=False)                      # the default
    run, x = _run(tmp_path), HalvesLLM()
    asyncio.run(run_pipeline(run, x))
    assert "skeleton_details" not in x.calls and x.calls["skeleton_logic"] == x.calls["skeleton_inputs"] == 1
    (a, _, fa), (b, _, fb) = x.seen["skeleton_logic"][0], x.seen["skeleton_inputs"][0]
    assert a == b and fa is fb is SkeletonDetails                          # one shared document, one reply format
    sk = Skeleton.model_validate_json((run / "10_skeleton.json").read_text(encoding="utf-8"))
    assert sk.decisions and all([v.value for v in d.answers] == ["Go", "Stop"] for d in sk.decisions)
    assert all(e.cases for e in sk.events) and len(sk.inputs) == len(sk.decisions)
    assert all(i.choices == ["Go", "Stop"] for i in sk.inputs)              # copied from the decision by code


def test_one_failed_half_never_repays_the_other(tmp_path, monkeypatch):
    monkeypatch.setenv("BRIEF_SKELETON", "split")
    monkeypatch.setenv("BRIEF_DETAILS", "split")
    run, x = _run(tmp_path), HalvesLLM()
    x.fail = "skeleton_inputs"
    with pytest.raises(ValueError):
        asyncio.run(run_pipeline(run, x))
    again = HalvesLLM()
    asyncio.run(run_pipeline(run, again))
    assert "skeleton_logic" not in again.calls and again.calls["skeleton_inputs"] == 1


def test_choices_are_copied_only_for_a_plain_answer():
    core = SkeletonCore.model_validate({
        "protocol": {"id": "P", "title": "t", "version": None, "sponsor": None, "design": None,
                     "max_duration_weeks": None},
        "time_convention_hint": "", "schedules": [], "periods": [], "visits": [],
        "decisions": [{"id": "D1", "what": "w", "at_visit": None}, {"id": "D2", "what": "w", "at_visit": None}],
        "events": [{"id": "E1", "name": "n", "trigger": "t"}], "schedule_table_ids": []})
    inp = lambda i, decides, choices=(), type="choice": InputStub(  # noqa: E731
        id=i, what="w", type=type, choices=list(choices), asked="any", decides=decides, blocks=[])
    det = SkeletonDetails(
        decisions=[DecisionAnswers(id="D1", answers=[AnswerStub(value=v, meaning="", blocks=[]) for v in ("a", "b")])],
        events=[EventCases(id="E1", cases=[CaseStub(case=c, effect="", blocks=[]) for c in ("x", "y")])],
        inputs=[inp("answer", ["D1"]), inp("response", ["D1"], ["CR", "PD"]), inp("two", ["D1", "D2"]),
                inp("case", ["E1"]), inp("day", ["D1"], type="date")])
    got = {i.id: i.choices for i in join_skeleton(core, det)[0].inputs}
    assert got == {"answer": ["a", "b"], "response": ["CR", "PD"], "two": [], "case": ["x", "y"], "day": []}


# ---- 2. fix rounds that improve nothing
def test_a_round_that_changes_nothing_stops_the_loop(tmp_path, monkeypatch):
    x = EditLLM(PARTIAL, [([], "")] * 5)
    meta = _run_edits(tmp_path, monkeypatch, x, rounds="5")
    assert len(x.payloads) == 2 and "changed nothing" in meta["stop"] and meta["check"]["passed"] is False


def test_two_rounds_without_improvement_stop_the_loop(tmp_path, monkeypatch):
    worse = BASE.replace('"rules": ["S1"]', '"rules": []') + "COND = {}\n"
    x = EditLLM(PARTIAL, [([], worse), ([], "def broken(:\n"), ([], worse), ([], worse)])     # each fails differently
    meta = _run_edits(tmp_path, monkeypatch, x, rounds="5")
    assert len(x.payloads) == 3 and "improved nothing" in meta["stop"]


def test_one_bad_round_still_gets_a_second_chance(tmp_path, monkeypatch):
    worse = BASE.replace('"rules": ["S1"]', '"rules": []') + "COND = {}\n"
    x = EditLLM(PARTIAL, [([], worse), ([(PARTIAL_LINE, FULL_TAIL)], "")])
    assert _run_edits(tmp_path, monkeypatch, x, rounds="5")["check"]["passed"] is True


def test_stall_rule_can_be_turned_off(tmp_path, monkeypatch):
    monkeypatch.setenv("BRIEF_TEMPLATE_STALL", "0")
    x = EditLLM(PARTIAL, [([], "")] * 5)
    assert "came back 3 times" in _run_edits(tmp_path, monkeypatch, x, rounds="5")["stop"]


# ---- 4. test requests at once
def test_test_requests_fit_the_tokens_per_minute(monkeypatch):
    monkeypatch.setattr(tw, "tokens", len)
    monkeypatch.delenv("BRIEF_TPM", raising=False)
    assert [protocol_suite.parallel_batches("x" * n) for n in (50_000, 130_000, 310_000)] == [8, 6, 4]
    monkeypatch.setenv("BRIEF_TPM", "4000000")                              # Launch tier
    assert protocol_suite.parallel_batches("x" * 310_000) == 8
