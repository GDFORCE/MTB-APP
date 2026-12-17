"""Reviewer questions checked against the protocol in the meaning-check step (2026-12-16, owner): a person is asked
only what the protocol leaves open or contradicts and what changes the schedule, never what the protocol answers.

PICN: CT2 ("when is the final study visit?") was asked because the sweep rule lost "immediately" (p25_b7); the merge
never sees the protocol text. The check reads the passages concerned and code closes a question only on a quote it
finds on its page."""
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import resolve  # noqa: E402
import single_merge as sm  # noqa: E402
from run_extract import run_pipeline  # noqa: E402
from schema import ProtocolQuote, QuestionCheck, QuestionCheckOut  # noqa: E402
from test_single_merge import FakeLLM, _doc, _rules, answer, run  # noqa: E402,F401


def _check(**kw):
    base = dict(conflict_id="C1", verdict="answered", option=0, answer="", why="", quotes=[])
    return QuestionCheckOut(checks=[QuestionCheck(**{**base, **kw})])


def test_the_check_sees_the_protocol_passages_of_the_question(run):
    llm = FakeLLM()
    asyncio.run(run_pipeline(run, llm))
    assert llm.calls["single_verify_questions"] == 1
    sent = llm.payloads["single_verify_questions"][0]
    assert "QUESTION C1: When is the EOS visit after withdrawal?" in sent
    assert "[p2_b2] (page 2) Withdrawal: end of study visit within 30 days" in sent      # the side's rule block
    assert "Store samples frozen" not in sent                                              # nothing unrelated
    assert resolve.pending(run) == ["C1"]                                                  # needs_human: still asked


def test_a_question_the_protocol_answers_is_closed_with_its_option_patch(run):
    llm = FakeLLM(questions=_check(option=1, answer="EOS 28 days after withdrawal",
                                   quotes=[ProtocolQuote(page=2, quote="end of study visit within 30 days")]))
    assert asyncio.run(run_pipeline(run, llm)) is not None          # nothing left to ask: the run finishes
    assert resolve.pending(run) == []
    final = json.loads((run / "handoff" / "brief.json").read_text(encoding="utf-8"))
    c1 = next(c for c in final["conflicts"] if c["id"] == "C1")
    assert c1["needs_human"] is False and 'p2: "end of study visit within 30 days"' in c1["assumption"]
    assert next(x for x in final["logic"] if x["id"] == "L3")["rule"].endswith("28 days after withdrawal_date")
    log = json.loads((run / "44_verify.json").read_text(encoding="utf-8"))["questions"]
    assert log[0]["status"] == "closed"


def test_a_quote_not_on_its_page_keeps_the_question():
    b, _, _ = sm.assemble(answer(), _skeleton(), [], _rules(), _doc())
    out, log, _ = sm.close_questions(None, b, _check(quotes=[ProtocolQuote(page=2, quote="EOS is on the same day")]).checks,
                                     _doc())
    assert [c.id for c in sm.open_questions(out)] == ["C1"]
    assert log[0]["status"].startswith("asked") and log[0]["quotes_not_found"]


def test_an_answer_with_no_quote_keeps_the_question():
    b, _, _ = sm.assemble(answer(), _skeleton(), [], _rules(), _doc())
    out, log, _ = sm.close_questions(None, b, _check().checks, _doc())
    assert [c.id for c in sm.open_questions(out)] == ["C1"]


def test_an_app_handled_question_is_closed():
    b, _, _ = sm.assemble(answer(), _skeleton(), [], _rules(), _doc())
    out, log, issues = sm.close_questions(None, b, _check(verdict="app_handled", why="the site records the date").checks,
                                          _doc())
    assert sm.open_questions(out) == [] and "handled by the app" in out.conflicts[0].assumption and not issues


def test_a_protocol_answer_that_is_no_option_goes_to_the_repair():
    b, _, _ = sm.assemble(answer(), _skeleton(), [], _rules(), _doc())
    out, _, issues = sm.close_questions(None, b, _check(option=-1, answer="EOS on the withdrawal day",
                                                        quotes=[ProtocolQuote(page=2, quote="Withdrawal")]).checks, _doc())
    assert sm.open_questions(out) == []
    assert issues[0]["type"] == "question_answered_by_protocol" and issues[0]["type"] in sm.FIXABLE
    assert "L3" in issues[0]["ref"].split(",")                     # the repair gets the item to change


def test_needs_human_without_any_passage_is_flagged(run):
    llm = FakeLLM(questions=_check(verdict="needs_human", option=-1, why="option 1 has no passage"))
    asyncio.run(run_pipeline(run, llm))
    assert resolve.pending(run) == ["C1"]
    v = json.loads((run / "44_verify.json").read_text(encoding="utf-8"))
    assert any(i["type"] == "question_unsupported" for i in v["first"])


def test_the_check_can_be_switched_off(run, monkeypatch):
    monkeypatch.setenv("BRIEF_QUESTION_CHECK", "0")
    llm = FakeLLM()
    asyncio.run(run_pipeline(run, llm))
    assert "single_verify_questions" not in llm.calls and resolve.pending(run) == ["C1"]


def _skeleton():
    from test_single_merge import SK
    return SK
