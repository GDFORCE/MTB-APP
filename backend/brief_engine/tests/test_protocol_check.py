"""2026-12-16 (docs/brief-protocol-checker-prompt-2026-12-16.md): the protocol checker (reads only the protocol and the
tests), the anchor visit's own `anchor` field, brief gaps from event inputs, one quote check, the persisted
reached-round flag and test ids after set-aside tests."""
import asyncio
import json

import anchor
import code_tests
import protocol_check
import protocol_suite
import template_runner
from specmethod import reader

PAGE = ("Visit 2 is Day 0. Patients return every 4 weeks after Day 0 for a clinic visit. "
        "If the patch causes a reaction, the patch is re-applied 48 hours after patch removal. "
        "Treatment stops at disease progression and a follow-up call happens 30 days later.")
PG = {"3": {"md": PAGE, "text": ""}}
BRIEF = {
    "time_convention": {"anchor_visit": "V2", "day_zero_exists": True},
    "visits": [{"id": "V1", "name": "Screening", "day": -14, "anchor": "screening_date"},
               {"id": "V2", "name": "Day 0", "day": 0, "anchor": "day0_date"},
               {"id": "V3", "name": "Week 4", "day": 28}],
    "inputs": [{"id": "screening_date", "type": "date", "stage": "initial",
                "note": "the screening visit, up to 14 days before Day 0"},
               {"id": "day0_date", "type": "date", "stage": "initial", "note": "first patch"},
               {"id": "reaction", "type": "yesno", "stage": "visit"}],
    "decisions": [{"id": "D1"}], "events": [{"id": "E1", "inputs": ["reaction"]}],
    "conflicts": [{"id": "C1", "issue": "is the Week 4 visit counted from V2?", "answer": "yes, from V2"}],
}


def test_anchor_comes_from_the_anchor_visit_even_when_screening_mentions_day_0():
    # text scores alone tie: the screening note names "Day 0" too
    assert anchor.anchor_input_of(BRIEF) == "day0_date"
    no_field = {**BRIEF, "visits": [{**v, "anchor": None} for v in BRIEF["visits"]]}
    assert anchor.anchor_visit_input(no_field) is None        # then only the text scores decide


def test_a_test_needing_an_event_input_the_brief_lacks_is_always_a_brief_gap():
    t = {"id": "B1.1", "story": "re-challenge", "page": 3, "quote": "re-applied 48 hours after patch removal",
         "covers": ["rule:S9:met"],          # not an extraction case: still listed
         "set_aside": ["rechallenge_patch_date is not an input in the brief", "no matching required case"]}
    legacy = {**t, "set_aside": ["rechallenge_patch_date is not an input in the brief",
                                 "E3 has an invalid date or input value", "no matching required case"]}
    other = {**t, "set_aside": ["E1 does not carry the input reaction in the brief"]}
    gaps = protocol_suite.brief_gaps([t, legacy, other], PG)
    assert len(gaps) == 3 and gaps[0]["cases"] == ["rule:S9:met"]
    record = {"events": [{"id": "E1", "date": "2026-01-02", "rechallenge_patch_date": "2026-01-04"}]}
    why = protocol_suite._record_problems(record, code_tests.ids_from_brief(BRIEF))
    assert why == ["rechallenge_patch_date is not an input in the brief"]


def test_one_quote_check_everywhere_ellipsis_included():
    q = "patch is re-applied ... after patch removal"
    assert reader.quote_problem(PG, 3, q) is None
    assert template_runner.quote_on_page(q, PG["3"])
    bad = "patch is re-applied ... after the second dose"
    assert reader.quote_problem(PG, 3, bad) and not template_runner.quote_on_page(bad, PG["3"])


def _run(tmp_path, tests, requirements=None):
    (tmp_path / "handoff").mkdir(exist_ok=True)
    (tmp_path / "handoff" / "protocol_pages.json").write_text(json.dumps(PG), encoding="utf-8")
    (tmp_path / "handoff" / "brief.md").write_text("# brief", encoding="utf-8")
    doc = {"format": protocol_suite.FORMAT, "source": "x", "locked": True, "requirements": requirements or {},
           "tests": tests, "set_aside": [], "brief_gaps": []}
    protocol_suite.save(tmp_path, doc)
    return {"brief": BRIEF, "primary": doc, "second": {"tests": [], "set_aside": []}}


def test_the_reached_round_flag_survives_a_restart(tmp_path, monkeypatch):
    docs = _run(tmp_path, [])
    monkeypatch.setattr(code_tests, "evaluate", lambda *a, **k: {})
    tests = {"fails": [], "coverage": {"missing": [], "unchecked": {"rule:S2:not_met": "F.1"}}}
    asyncio.run(code_tests.fill_reached(tmp_path, None, tmp_path / "x.py", docs, {}, tests, {}))
    assert code_tests.reached_done(code_tests.load_docs(tmp_path))


def _t(tid, days, quote="Patients return every 4 weeks after Day 0", covers=("path:P1",)):
    return {"id": tid, "story": f"story {tid}", "covers": list(covers), "page": 3, "quote": quote,
            "record": {"day0_date": "2026-01-01"}, "today": "2026-06-01",
            "expect": [{"visit": "V3", "state": "planned", "date": {"from": "day0_date", "days": days}}]}


def test_every_number_in_an_expected_date_must_be_in_the_quote():
    assert protocol_check.number_problems(_t("T1", 28)) == []          # 4 weeks
    assert protocol_check.number_problems(_t("T1", 56)) == []          # 2 x 4 weeks
    assert protocol_check.number_problems(_t("T1", 30))                # 30 is not stated in this quote


class FakeLLM:
    def __init__(self, replies):
        self.replies, self.calls = list(replies), []

    async def call(self, *, stage, model, system, prefix, payload, out):
        self.calls.append({"stage": stage, "model": model, "prefix": prefix, "payload": payload})
        return out.model_validate(self.replies.pop(0))


def test_verdicts_missed_cases_and_one_extra_round(tmp_path, monkeypatch):
    tests = [_t("T1", 28), _t("T2", 28, covers=["rule:S4:met"]), _t("T3", 28), _t("T4", 28), _t("T5", 30)]
    docs = _run(tmp_path, tests)
    q = "Patients return every 4 weeks after Day 0"
    reply = {"verdicts": [
        {"test": "T1", "verdict": "matches", "page": 3, "quote": q},
        {"test": "T2", "verdict": "contradicts", "page": 3, "quote": "a follow-up call happens 30 days later",
         "reason": "the call is 30 days after progression"},
        {"test": "T3", "verdict": "not_stated", "reason": "whether Week 4 counts from V2", "about": ["V2"]},
        {"test": "T4", "verdict": "not_stated", "reason": "the visit window", "about": ["V9"]}],
        "missed": [
            {"slug": "progression call", "story": "progresses at Week 4; call 30 days later", "page": 3,
             "quote": "a follow-up call happens 30 days later", "needs": ["V3", "day0_date"]},
            {"slug": "re-challenge", "story": "reaction, patch re-applied", "page": 3,
             "quote": "re-applied 48 hours after patch removal", "needs": ["NEW: the date the patch was removed"]},
            {"slug": "no quote", "story": "made up", "page": 3, "quote": "nothing like this on the page"}]}
    after = {"verdicts": [{"test": "T6", "verdict": "matches", "page": 3, "quote": q}]}
    llm = FakeLLM([reply, after])
    asked = []

    async def write(run, llm_, brief, md, P, *, supplement=None, previous=None):
        asked.append(sorted(supplement))
        new = {**previous, "requirements": {**previous["requirements"], **supplement},
               "tests": previous["tests"] + [{**_t("T6", 28), "covers": sorted(supplement)}]}
        protocol_suite.save(run, new)
        return new

    monkeypatch.setattr(protocol_check.protocol_suite, "write", write)
    monkeypatch.delenv("BRIEF_PROTOCOL_CHECK_MODEL", raising=False)
    got = asyncio.run(protocol_check.run(tmp_path, llm, docs))["primary"]

    # the checker never sees the brief or the case keys
    first = llm.calls[0]
    assert "first patch" not in first["prefix"] and "C1" not in first["prefix"] and "covers" not in first["payload"]
    assert "COVERAGE QUESTIONS (section 2)" in first["payload"] and first["model"] == protocol_check.model()
    assert "COVERAGE QUESTIONS (section 2)" not in llm.calls[1]["payload"]      # new tests: verdicts only
    kept = {t["id"] for t in got["tests"]}
    aside = {t["id"]: t["set_aside"] for t in got["set_aside"]}
    assert kept == {"T1", "T3", "T6"}                 # T3 settled by the reviewer answer C1 (names V2)
    assert set(aside) == {"T2", "T4", "T5"}           # contradicted, not stated, number not in its quote
    gaps = got["brief_gaps"]
    assert any(g["kind"] == "likely_brief_error" and g["cases"] == ["rule:S4:met"] for g in gaps)
    assert any(g["kind"] == "missed_case" and g["cases"] == ["missed:re-challenge"] for g in gaps)
    assert asked == [["missed:progression-call"]] and "missed:progression-call" in got["requirements"]
    state = got["protocol_check"]
    assert state["counts"]["matches"] == 2 and state["counts"]["contradicts"] == 1
    assert state["counts"]["not_stated"] == 2 and state["counts"]["numbers"] == 1
    assert any("missed case dropped" in r for r in state["review"])

    # saved in the locked file: a resumed run asks nothing
    again = asyncio.run(protocol_check.run(tmp_path, FakeLLM([]), code_tests.load_docs(tmp_path)))
    assert again["primary"]["protocol_check"] == state and len(asked) == 1


def test_the_checker_can_be_turned_off(tmp_path, monkeypatch):
    docs = _run(tmp_path, [_t("T1", 28)])
    monkeypatch.setenv("BRIEF_PROTOCOL_CHECK", "0")
    llm = FakeLLM([])
    assert asyncio.run(protocol_check.run(tmp_path, llm, docs)) is docs and not llm.calls


def test_new_test_ids_never_reuse_a_set_aside_id(tmp_path, monkeypatch):
    docs = _run(tmp_path, [_t("T1", 28)])
    fingerprint = protocol_suite.snapshot(BRIEF, "# brief", PG)
    doc = {**docs["primary"], "source": fingerprint, "set_aside": [{**_t("T2", 30), "set_aside": ["x"]}],
           "protocol_check": {"verdicts": []}, "reached_round_done": True}
    protocol_suite.save(tmp_path, doc)

    async def ask(llm, stage, prefix, payload, model=None):
        return {}

    monkeypatch.setattr(protocol_suite, "ask", ask)
    monkeypatch.setattr(protocol_suite, "_valid_tests", lambda reply, todo, P, pg, pre: ([_t("B1.1", 56)], []))
    new = asyncio.run(protocol_suite.write(tmp_path, None, BRIEF, "# brief", code_tests.ids_from_brief(BRIEF),
                                           supplement={"missed:x": {"missed": True}}, previous=doc))
    assert [t["id"] for t in new["tests"]] == ["T1", "T3"]
    assert new["reached_round_done"] and "protocol_check" in new          # run state kept


def test_a_missed_round_stopped_midway_is_asked_again_on_resume(tmp_path, monkeypatch):
    docs = _run(tmp_path, [_t("T1", 28)])
    q = "Patients return every 4 weeks after Day 0"
    reply = {"verdicts": [{"test": "T1", "verdict": "matches", "page": 3, "quote": q}],
             "missed": [{"slug": "late", "story": "progresses; call 30 days later", "page": 3,
                         "quote": "a follow-up call happens 30 days later", "needs": ["V3"]}]}
    calls = []

    async def stopped(*a, **k):
        calls.append(1)
        raise RuntimeError("stopped while writing")

    monkeypatch.setattr(protocol_check.protocol_suite, "write", stopped)
    try:
        asyncio.run(protocol_check.run(tmp_path, FakeLLM([reply]), docs))
    except RuntimeError:
        pass

    async def write(run, llm_, brief, md, P, *, supplement=None, previous=None):
        calls.append(sorted(supplement))
        new = {**previous, "requirements": {**previous["requirements"], **supplement}}
        protocol_suite.save(run, new)
        return new

    monkeypatch.setattr(protocol_check.protocol_suite, "write", write)
    asyncio.run(protocol_check.run(tmp_path, FakeLLM([]), code_tests.load_docs(tmp_path)))   # no new checker call
    asyncio.run(protocol_check.run(tmp_path, FakeLLM([]), code_tests.load_docs(tmp_path)))
    assert calls == [1, ["missed:late"]]
