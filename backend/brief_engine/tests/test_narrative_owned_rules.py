"""Each rule written once (2026-12-11): a decision's branches / an event's effects belong to that record; others
mentioning it get covered_by and may answer `covered: <ids>` only when the owners' rules hold all they state."""
import asyncio
import json
import sys
from pathlib import Path
from types import SimpleNamespace

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))
import narrative  # noqa: E402
from narrative import BatchItem, BatchReply  # noqa: E402


def test_rule_problems_accept_covered_line_only_for_listed_ids():
    fact = {"must_name": ["T3"], "covered_by": ["D3"]}
    assert narrative._rule_problems(fact, ["covered: D3"]) == []
    assert narrative._rule_problems(fact, ["covered: E9"])
    assert narrative._rule_problems(fact, ["[T3] WHEN x -> y", "covered: D3"])


def _run(sources, answers, owner_refs, tmp_path, monkeypatch):
    """Drive the rules part of write_narrative's logic through _write_batches + the covered check."""
    asked = []

    class FakeLLM:
        async def call(self, *, payload, **kw):
            refs = json.loads(payload.split("ASSIGNED RECORDS:\n", 1)[1].split("\n\nYOUR LAST")[0])
            if "patient paths" in payload:
                return BatchReply(items=[BatchItem(ref=r, lines=["path line"]) for r in refs])
            redo = "Some of these records answered" in payload
            asked.append((redo, sorted(refs)))
            return BatchReply(items=[BatchItem(ref=r, lines=answers.get((r, redo), ["path line"])) for r in refs])

    monkeypatch.setattr(narrative, "owner_refs", lambda brief: owner_refs)
    monkeypatch.setattr(narrative, "rule_sources", lambda brief: sources)
    monkeypatch.setattr(narrative, "where_sources", lambda brief: ({}, []))
    monkeypatch.setattr(narrative, "_overview", lambda brief: [])
    monkeypatch.setattr(narrative, "_facts", lambda brief: "")
    brief = SimpleNamespace(schedules=[], inputs=[])
    md = asyncio.run(narrative.write_narrative(tmp_path, FakeLLM(), brief))
    return md, asked


def test_covered_record_writes_no_duplicate(tmp_path, monkeypatch):
    sources = {"decisions/1": {"id": "D3", "must_name": ["D3", "failed"]},
               "visits/2": {"id": "T2", "must_name": ["T2"], "covered_by": ["D3"]}}
    answers = {("decisions/1", False): ["[T2 D3] WHEN D3 is failed -> no T3"],
               ("visits/2", False): ["covered: D3"]}
    md, asked = _run(sources, answers, {"D3": "decisions/1"}, tmp_path, monkeypatch)
    assert "S1 [T2 D3] WHEN D3 is failed" in md and "S2" not in md.split("### All patient paths")[0]
    assert "covered:" not in md and not any(redo for redo, _ in asked)


def test_covered_record_losing_a_number_is_asked_again(tmp_path, monkeypatch):
    sources = {"decisions/1": {"id": "D3", "must_name": ["D3", "failed"]},
               "visits/2": {"id": "T2", "window": "within 28 days", "must_name": ["T2"], "covered_by": ["D3"]}}
    answers = {("decisions/1", False): ["[T2 D3] WHEN D3 is failed -> no T3"],
               ("visits/2", False): ["covered: D3"],
               ("visits/2", True): ["[T2] T2 within 28 days of consent"]}
    md, asked = _run(sources, answers, {"D3": "decisions/1"}, tmp_path, monkeypatch)
    assert (True, ["visits/2"]) in asked and "S2 [T2] T2 within 28 days" in md


def test_a_plain_word_detail_is_not_lost(tmp_path, monkeypatch):
    """"by telephone" and "not at T5" have no number: the owner's rule lacks them, so the visit writes its own."""
    sources = {"decisions/1": {"id": "D4", "must_name": ["D4", "ready"]},
               "visits/3": {"id": "T3", "note": "by telephone or onsite; not at T5", "must_name": ["T3"],
                            "covered_by": ["D4"]}}
    answers = {("decisions/1", False): ["[T3 D4] WHEN D4 is ready -> enroll at T3 onsite"],
               ("visits/3", False): ["covered: D4"],
               ("visits/3", True): ["[T3] T3 may be onsite or by telephone; never at T5"]}
    md, asked = _run(sources, answers, {"D4": "decisions/1"}, tmp_path, monkeypatch)
    assert (True, ["visits/3"]) in asked


def test_not_in_reports_ids_numbers_and_words():
    record = {"id": "T3", "note": "by telephone, not at T5, within 28 days", "must_name": ["T3"]}
    assert narrative._not_in(record, "[T3] T3 by telephone, not at T5, within 28 days") == {}
    gaps = narrative._not_in(record, "[T3] onsite")
    assert gaps == {"ids": ["T5"], "numbers": ["28"], "words": ["days", "not", "telephone", "within"]}
