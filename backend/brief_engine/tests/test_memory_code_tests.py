"""2026-12-10 additions to the current pipeline (owner): run memory (memory.py) and the coding test in the template
writer (code_tests.py). Fixture: the CORONARY hand run (tests/fixtures/coronary_run): its brief, four protocol pages,
the two test sets written from the protocol, a first schedule.py that fails a locked test (a not-eligible patient's
visits show cancelled, the test says not applicable) and the fixed one (a hook + a quoted TEST_DISPUTES entry)."""
import asyncio
import json
import shutil
import sys
from pathlib import Path

from pydantic import BaseModel

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import template_writer as tw  # noqa: E402
from memory import MemoryLLM  # noqa: E402

FIX = Path(__file__).resolve().parent / "fixtures" / "coronary_run"


class Reply(BaseModel):
    ok: bool


def test_memory_carries_finished_stages_and_reviewer_answers_into_later_requests(tmp_path):
    seen = []

    class Fake:
        async def call(self, *, stage, payload, out, **_):
            seen.append(payload)
            return out(ok=True)

    llm = MemoryLLM(Fake(), tmp_path)
    asyncio.run(llm.call(stage="skeleton", model="m", system="s", prefix="p", payload="first", out=Reply))
    (tmp_path / "10_skeleton.json").write_text(json.dumps({"visits": [{"id": "D30", "name": "30 Day follow-up"}]}), encoding="utf-8")
    (tmp_path / "50_answers.json").write_text(json.dumps({"C6": {"question": "q", "answer": "Cancel every later visit"}}), encoding="utf-8")
    asyncio.run(llm.call(stage="tables", model="m", system="s", prefix="p", payload="second", out=Reply))
    asyncio.run(llm.call(stage="sweep", model="m", system="s", prefix="p", payload="second", out=Reply))
    assert seen[0] == "first"
    assert "D30 = 30 Day follow-up" in seen[1] and "Cancel every later visit" in seen[1]
    assert seen[1] == seen[2]                      # requests side by side see the same memory (replays match)


def test_the_writer_is_tested_against_the_protocol_and_fixes_what_fails(tmp_path, monkeypatch):
    # Replay the original pre-coverage fixture. Its expectations have no covers keys, and
    # its quoted disputes use the legacy rules. New suites are tested in test_branch_coverage.
    import code_tests
    from specmethod import expect

    async def legacy_suite(run, llm):
        brief = json.loads((run / "handoff" / "brief.json").read_text(encoding="utf-8"))
        ids = code_tests.ids_from_brief(brief)
        await expect.write(run, llm, ids, read_text="Archived independent expectations")
        await expect.write(run, llm, ids, second=True)
        return code_tests.load_docs(run)

    monkeypatch.setattr(code_tests, "prepare", legacy_suite)
    monkeypatch.setenv("BRIEF_CODE_TESTS", "1")
    run = tmp_path / "run"
    shutil.copytree(FIX / "handoff", run / "handoff")
    codes = [(FIX / "schedule_first.py").read_text(encoding="utf-8"), (FIX / "schedule_fixed.py").read_text(encoding="utf-8")]
    payloads = []

    class Fake:
        async def call(self, *, stage, payload, out, **_):
            if stage == "spec_expect":
                return out(reply_json=(FIX / "expect_reply.json").read_text(encoding="utf-8"))
            if stage == "spec_second":
                return out(reply_json=(FIX / "second_reply.json").read_text(encoding="utf-8"))
            payloads.append(payload)
            return out(code=codes[len(payloads) - 1], notes="ok", **({"edits": []} if "edits" in out.model_fields else {}))

    meta = asyncio.run(tw.write_template(run, Fake()))
    assert "LOCKED TESTS" not in payloads[0] and "T7" not in payloads[0]   # first draft is independent
    assert "T7" in payloads[1] and "not_applicable" in payloads[1]         # the failure goes back with its quote
    assert meta["round"] == 2 and meta["check"]["passed"] is True
    report = "\n".join(meta["check"]["report"])
    assert "8/8 locked tests pass" in report
    assert "REVIEW dispute S3" in report                                   # a quoted dispute is listed, not hidden
    assert json.loads((run / "template" / "expectations.json").read_text(encoding="utf-8"))["locked"] is True


def test_memory_code_tests_anchor_is_the_day1_input_not_the_first_date():
    """NCT03421431 (2026-12-10): screening_date is entered first, but every visit counts from day1_date."""
    import code_tests as ct
    brief = {"time_convention": {"anchor_visit": "V2", "day_zero_exists": False},
             "inputs": [{"id": "screening_date", "type": "date", "stage": "initial", "note": "date of the Screening visit (V1)"},
                        {"id": "day1_date", "type": "date", "stage": "initial", "note": "Day 1 = first dose; anchor for every visit"}],
             "relations": [{"frm": "screening_date", "to": "V2", "rule": "day1_date in [screening_date + 1, screening_date + 28]"},
                           {"frm": "V2", "to": "V3", "rule": "V3 target = day1_date + 2"}]}
    assert ct.anchor_input_of(brief) == "day1_date"
    one = {"time_convention": {"anchor_visit": "V2"}, "inputs": [{"id": "surgery_date", "type": "date", "stage": "initial"}]}
    assert ct.anchor_input_of(one) == "surgery_date"


def test_anchor_day0_protocol_and_no_guess_when_the_brief_is_silent():
    """2026-12-10 (owner): Day 0 vs Day 1 comes from the protocol (brief), and an unsettled anchor is never guessed."""
    from datetime import date
    import anchor as an
    day0 = {"time_convention": {"anchor_visit": "V1", "day_zero_exists": True},
            "inputs": [{"id": "consent_date", "type": "date", "stage": "initial", "note": "informed consent"},
                       {"id": "surgery_date", "type": "date", "stage": "initial", "note": "Day 0 = surgery"}]}
    assert an.anchor_input_of(day0) == "surgery_date"                     # its note says Day 0, the protocol's count
    silent = {"time_convention": {"anchor_visit": "V2", "day_zero_exists": False},
              "inputs": [{"id": "a_date", "type": "date", "stage": "initial"}, {"id": "b_date", "type": "date", "stage": "initial"}]}
    assert an.anchor_input_of(silent) is None                             # two candidates, nothing tells: not the first
    dates, review = an.enrolment_dates(silent, date(2026, 1, 15))
    assert dates == {"a_date": "2026-01-15", "b_date": "2026-01-15"} and "does not say" in review[0]
    import code_tests as ct
    P = ct.ids_from_brief(silent)
    assert P["anchor_input"] is None and "a_date" in P["anchor_unresolved"]
    from specmethod import expect
    assert "NOT SETTLED" in expect.ids_text(P)                            # the test writer reads it in the protocol


def test_enrolment_dates_use_the_protocols_gap():
    """NCT03421431: Day 1 in [screening + 1, screening + 28] -> the test patient's screening is 1 day before Day 1,
    not the same day; NCT02802228's [screening, screening + 14] allows the same day."""
    from datetime import date
    import anchor as an
    b = {"time_convention": {"anchor_visit": "V2", "day_zero_exists": False},
         "inputs": [{"id": "screening_date", "type": "date", "stage": "initial", "note": "Screening visit (V1)"},
                    {"id": "day1_date", "type": "date", "stage": "initial", "note": "Day 1 = first dose"},
                    {"id": "rescue_date", "type": "date", "stage": "any"}],
         "relations": [{"frm": "screening_date", "to": "V2", "rule": "day1_date in [screening_date + 1, screening_date + 28]"},
                       {"frm": "V2", "to": "V3", "rule": "V3 target = day1_date + 2"}]}
    assert an.enrolment_dates(b, date(2026, 1, 15)) == ({"screening_date": "2026-01-14", "day1_date": "2026-01-15"}, [])
    b["relations"][0]["rule"] = "day1_date in [screening_date, screening_date + 14]"
    assert an.enrolment_dates(b, date(2026, 1, 15))[0]["screening_date"] == "2026-01-15"
    b["relations"][0]["rule"] = "screening up to 4 weeks before"
    dates, review = an.enrolment_dates(b, date(2026, 1, 15))
    assert dates["screening_date"] == "2026-01-15" and "no relation" in review[0]
