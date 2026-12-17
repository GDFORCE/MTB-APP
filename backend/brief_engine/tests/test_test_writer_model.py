"""Cheap test writer, full coverage (2026-12-16, owner): the template is written by the strong model; the protocol tests
by the cheap model, and every required case the cheap tests leave uncovered goes once to the strong model."""
import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import protocol_suite  # noqa: E402
from llm import CHEAP, STRONG  # noqa: E402

BRIEF = {"protocol": {"id": "T-1"}, "visits": [{"id": "V1", "name": "Day 1", "day": 1}, {"id": "V2", "name": "Day 8", "day": 8}],
         "inputs": [{"id": "day1_date", "type": "date", "stage": "initial"},
                    {"id": "answer", "type": "choice", "choices": ["yes", "no"], "stage": "V1"}],
         "decisions": [{"id": "D1", "at": "V1", "values": ["yes", "no"]}], "events": [], "arms": [], "logic": []}
PAGES = {"1": {"text": "Day 1 visit. Day 8 visit is 7 days after Day 1 for every patient in the study.",
               "md": "Day 1 visit. Day 8 visit is 7 days after Day 1 for every patient in the study."}}


def _test(tid, covers):
    return {"id": tid, "covers": covers, "story": "s", "today": "2027-01-05", "record": {"day1_date": "2027-01-04"},
            "expect": [{"visit": "V2", "status": "planned", "date": {"from": "day1_date", "days": 7}}],
            "page": 1, "quote": "Day 8 visit is 7 days after Day 1"}


def test_the_cheap_writer_is_the_default_and_the_strong_model_fills_what_it_left(tmp_path, monkeypatch):
    monkeypatch.setenv("BRIEF_TEST_MODEL", "cheap")
    monkeypatch.setattr(protocol_suite, "pages", lambda run: PAGES)
    monkeypatch.setattr(protocol_suite, "extraction_requirements", lambda run: {})
    monkeypatch.setattr(protocol_suite, "requirements", lambda b, md: {"decision:D1:1": {"decision": "D1", "value": "yes"},
                                                                       "decision:D1:2": {"decision": "D1", "value": "no"}})
    monkeypatch.setattr(protocol_suite, "_valid_tests", lambda reply, wanted, P, pg, prefix: (reply["tests"], []))
    calls = []

    async def ask(llm, stage, prefix, payload, model=None):
        calls.append((stage, model))
        if stage == "spec_expect":
            return {"tests": [_test("a", ["decision:D1:1"])]}                 # the cheap writer forgets D1 = no
        assert "decision:D1:2" in payload and "decision:D1:1" not in payload.split("REQUIRED CASES")[1]
        return {"tests": [_test("b", ["decision:D1:2"])]}
    monkeypatch.setattr(protocol_suite, "ask", ask)
    import code_tests
    doc = asyncio.run(protocol_suite.write(tmp_path, None, BRIEF, "# brief", code_tests.ids_from_brief(BRIEF)))
    assert calls[0] == ("spec_expect", CHEAP) and calls[-1] == ("spec_expect_strong", STRONG)
    assert {k for t in doc["tests"] for k in t["covers"]} == {"decision:D1:1", "decision:D1:2"}


def test_strong_writer_on_request_asks_no_top_up(monkeypatch):
    monkeypatch.setenv("BRIEF_TEST_MODEL", "strong")
    assert protocol_suite.test_model() == STRONG
    monkeypatch.delenv("BRIEF_TEST_MODEL")
    assert protocol_suite.test_model() == CHEAP
