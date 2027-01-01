"""The template writer keeps going until every rule is implemented: after a write, the real check runs (isolated
process); while rules never take effect or are missing from their visits, the report and the code go back to the
model, up to BRIEF_TEMPLATE_FIX_ROUNDS times, and the copy closest to complete is kept."""
import asyncio
import json
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import template_writer as tw  # noqa: E402

BRIEF = {"time_convention": {"anchor_visit": "V1", "day_zero_exists": False},
         "inputs": [{"id": "start_date", "type": "date", "stage": "initial"}],
         "visits": [{"id": "V1", "day": 1, "anchor": "V1"}, {"id": "V2", "day": 15, "anchor": "V1"}],
         "decisions": [{"id": "D1", "at": "V2"}]}
MD = """### Scheduling rules for the programmer
S1 [V1, V2] WHEN always -> V2 = V1 + 14 days | inputs: - | if input missing: - | source: p1
S2 [D1] WHEN eligible = no -> stop | inputs: eligible | if input missing: V2 waits | source: p2
### All patient paths
P1 both visits.
"""
BASE = '''from datetime import date, timedelta
def nominal_dates(a): return {"V1": a.isoformat(), "V2": (a + timedelta(days=14)).isoformat()}
def generate_schedule(inp, today):
    flags = [{"rule": "S2", "msg": "stopped"}] if inp.get("eligible") is False else []
    a = date.fromisoformat(inp["start_date"]) if inp.get("start_date") else None
    rows = [{"id": v, "visit": v, "n": 1, "target": (a + timedelta(days=d)).isoformat() if a else None, "status": "done" if v in (inp.get("actual_visit_dates") or {}) else "planned", "rules": ["S1"], "conditions": COND.get(v, [])} for v, d in (("V1", 0), ("V2", 14))]
    return {"visits": rows, "flags": flags, "pending_inputs": [], "ended": None}
PATH_EXAMPLES = {"P1": {"today": "2027-01-04"}}
BRIEF_DISAGREEMENTS = []
'''
PARTIAL = BASE + 'COND = {"V1": [{"rule": "S1", "state": "always"}]}  # S2\n'
FULL = BASE + ('COND = {"V1": [{"rule": "S1", "state": "always"}], "V2": [{"rule": "S1", "state": "always"}, '
               '{"rule": "S2", "state": "not_met"}]}\nRULE_EXAMPLES = {"S2": {"eligible": False, "today": "2027-01-04"}}\n')


class FakeLLM:
    def __init__(self, codes):
        self.codes, self.payloads = list(codes), []

    async def call(self, *, payload, out, **_):
        self.payloads.append(payload)
        return out(code=self.codes.pop(0), notes=f"attempt {len(self.payloads)}", **({"edits": []} if "edits" in out.model_fields else {}))


def _run(tmp_path, monkeypatch, codes, rounds="2"):
    monkeypatch.setenv("BRIEF_TEMPLATE_FIX_ROUNDS", rounds)
    monkeypatch.setattr(tw, "prompt", lambda name: "PROMPT")
    h = tmp_path / "handoff"
    h.mkdir()
    (h / "brief.md").write_text(MD, encoding="utf-8")
    (h / "brief.json").write_text(json.dumps(BRIEF), encoding="utf-8")
    llm = FakeLLM(codes)
    return asyncio.run(tw.write_template(tmp_path, llm)), llm


def test_missing_rules_go_back_to_the_writer_until_all_are_implemented(tmp_path, monkeypatch):
    meta, llm = _run(tmp_path, monkeypatch, [PARTIAL, FULL])
    assert len(llm.payloads) == 2
    assert "S2" in llm.payloads[1] and "# YOUR schedule.py" in llm.payloads[1] and PARTIAL.strip() in llm.payloads[1]
    assert meta["check"]["passed"] is True and meta["round"] == 2
    assert {k: v for k, v in meta["check"]["rules"].items() if k != "simulation"} == {
        "total": 2, "acting": 2, "notActing": [], "atVisits": 2, "unshown": {}, "disagreements": [], "more": []}
    assert (tmp_path / "template" / "schedule.py").read_text(encoding="utf-8").strip() == FULL.strip()
    assert [h["passed"] for h in meta["history"]] == [False, True]


def test_the_closest_copy_is_kept_when_rounds_run_out(tmp_path, monkeypatch):
    meta, llm = _run(tmp_path, monkeypatch, [PARTIAL, "def broken(:\n"], rounds="1")
    assert len(llm.payloads) == 2 and meta["round"] == 1 and meta["check"]["passed"] is False
    assert meta["check"]["rules"]["notActing"] == ["S2"] and meta["check"]["rules"]["unshown"] == {"S1": ["V2"], "S2": ["V2"]}
    saved = json.loads((tmp_path / "template" / "status.json").read_text(encoding="utf-8"))
    assert saved["check"] == meta["check"]


def test_zero_fix_rounds_writes_once(tmp_path, monkeypatch):
    meta, llm = _run(tmp_path, monkeypatch, [PARTIAL], rounds="0")
    assert len(llm.payloads) == 1 and meta["check"]["passed"] is False


def test_a_paid_first_draft_survives_interrupted_test_generation(tmp_path, monkeypatch):
    import code_tests

    monkeypatch.setenv("BRIEF_TEMPLATE_FIX_ROUNDS", "0")
    monkeypatch.setattr(code_tests, "enabled", lambda: True)
    handoff = tmp_path / "handoff"
    handoff.mkdir()
    (handoff / "brief.md").write_text(MD, encoding="utf-8")
    (handoff / "brief.json").write_text(json.dumps(BRIEF), encoding="utf-8")
    checkpoint = tmp_path / "template" / "first_draft.json"

    async def fail_after_draft(*args):
        assert checkpoint.is_file()
        raise RuntimeError("test generation interrupted")

    monkeypatch.setattr(code_tests, "prepare", fail_after_draft)
    llm = FakeLLM([FULL])
    with pytest.raises(RuntimeError, match="test generation interrupted"):
        asyncio.run(tw.write_template(tmp_path, llm))
    assert len(llm.payloads) == 1

    async def prepare(*args):
        return None

    monkeypatch.setattr(code_tests, "prepare", prepare)
    metadata = asyncio.run(tw.write_template(tmp_path, llm))
    assert len(llm.payloads) == 1 and metadata["check"]["passed"] is True
    assert not checkpoint.exists()


def test_rule_ids_separated_by_spaces_or_ranges_still_name_their_visits():
    """The narrative writes `[V8 V9 E11]` as often as `[V8, V9, E11]` (Picankibart: 46 of 259 rules); both must tie the
    rule to its visits, and a spaced range `V2 – V4` stays one range."""
    import template_runner as tr
    brief = {"visits": [{"id": f"V{n}"} for n in range(1, 6)], "decisions": [{"id": "D1", "at": "V5"}]}
    md = ("S1 [V1 V2 E11] WHEN a -> b | inputs: - | source: p1\n"
          "S2 [D1, main] WHEN c -> d | inputs: - | source: p1\n"
          "S3 [V2 – V4] WHEN e -> f | inputs: - | source: p1\n")
    got = tr.rule_visits(tr.parse_rules(md), brief)
    assert got == {"S1": ["V1", "V2"], "S2": ["V5"], "S3": ["V2", "V3", "V4"]}


def test_a_new_patient_with_only_the_enrolment_dates_sees_every_fixed_visit_dated():
    """Picankibart, 2026-12-08: a hold on the first dose left Week 4 onwards without dates for every new patient, and
    the check passed because its example patients were all fully filled in."""
    import template_runner as tr
    brief = {"inputs": [{"id": "start_date", "type": "date", "stage": "initial"}],
             "visits": [{"id": "V1", "day": 1}, {"id": "V2", "day": 29}]}
    held = '''from datetime import date, timedelta
def generate_schedule(inp, today):
    a = date.fromisoformat(inp["start_date"])
    return {"visits": [{"visit": "V1", "target": a.isoformat(), "status": "on_hold"},
                       {"visit": "V2", "target": None, "status": "undated"}]}
'''
    ok, lines = tr.check_enrolment(tr.load(held), brief)
    assert not ok and "undated: ['V2']" in lines[0]
    ok, lines = tr.check_enrolment(tr.load(held.replace('"target": None', '"target": (a + timedelta(days=28)).isoformat()')), brief)
    assert ok and "2/2" in lines[0]


def test_fixed_visits_with_no_enrolment_date_fail_instead_of_skipping():
    """PICN parallel hand run, 2026-12-15: the brief asked no date at enrolment, the check said "skipped" and passed,
    and the simulation passed too because every undated visit had a pending input (V2's actual date) naming it."""
    import template_runner as tr
    brief = {"inputs": [{"id": "actual_visit_dates", "type": "map", "stage": "ongoing"}],
             "visits": [{"id": "V1", "day": 1}, {"id": "V2", "day": 29}]}
    code = 'def generate_schedule(inp, today):\n    return {"visits": []}\n'
    ok, lines = tr.check_enrolment(tr.load(code), brief)
    assert not ok and "NO START DATE" in lines[0]
    ok, lines = tr.check_enrolment(tr.load(code), {"inputs": [], "visits": [{"id": "UNS", "day": None}]})
    assert ok and "no fixed-day visits" in lines[0]


SIM_BRIEF ={"time_convention": {"anchor_visit": "V1"},
             "inputs": [{"id": "start_date", "type": "date", "stage": "initial"},
                        {"id": "stop_date", "type": "date", "stage": "any"},
                        {"id": "ok", "type": "choice", "choices": ["yes", "no"], "triggers": ["D1"]}],
             "visits": [{"id": "V1", "day": 0}, {"id": "V2", "day": 28}, {"id": "V3", "day": 56}],
             "decisions": [{"id": "D1", "at": "V2", "values": ["yes", "no"], "changes_dates": True}],
             "events": [{"id": "E1", "name": "Stop", "inputs": ["stop_date"], "changes_dates": True}]}
SIM_CODE = '''from datetime import date, timedelta
def nominal_dates(a): return {"V1": a.isoformat(), "V2": (a + timedelta(days=28)).isoformat(), "V3": (a + timedelta(days=56)).isoformat()}
def generate_schedule(inp, today):
    a = date.fromisoformat(inp["start_date"]); done = inp.get("actual_visit_dates") or {}
    stop = inp.get("stop_date")
    rows = []
    for v, d in (("V1", 0), ("V2", 28), ("V3", 56)):
        t = (a + timedelta(days=d)).isoformat()
        status = "done" if v in done else "planned"
        if stop and (BUG or (v not in done and t > stop)):     # BUG: also cancels visits that already happened
            status = "cancelled"
        rows.append({"visit": v, "target": t, "status": status})
    return {"visits": rows}
'''


def test_the_simulation_tries_every_event_at_every_stage_and_catches_a_changed_past():
    import template_runner as tr
    ok, lines, sim = tr.simulate(tr.load("BUG = False\n" + SIM_CODE), SIM_BRIEF)
    # routine stages, D1 answers, E1 at 4 stages, missed visits (V2, V2+V3, V3), whole paths (start + D1 both ways)
    assert ok and sim["patients"] == 4 + 2 + 4 + 3 + 3
    assert [p["answers"] for p in sim["paths"]] == [[["ok", "yes"]], [["ok", "no"]]] or         [p["answers"] for p in sim["paths"]] == [[("ok", "yes")], [("ok", "no")]]
    assert any("D1: the brief says it changes dates" in r for r in sim["review"])   # answers give the same visits
    ok, lines, sim = tr.simulate(tr.load("BUG = True\n" + SIM_CODE), SIM_BRIEF)
    assert not ok and any("was attended" in p and "shows 'cancelled'" in p for p in sim["problems"])
    assert any("before the event" in p for p in sim["problems"])


PATH_BRIEF = {"time_convention": {"anchor_visit": "V1"},
              "inputs": [{"id": "start_date", "type": "date", "stage": "initial"},
                         {"id": "arm", "type": "choice", "choices": ["drug", "placebo"], "triggers": ["D1"]},
                         {"id": "stage2", "type": "bool", "triggers": ["D2"]},
                         {"id": "test_ok", "type": "bool", "triggers": ["D3"]}],
              "visits": [{"id": "V1", "day": 0, "period": "A"}, {"id": "V2", "day": 28, "period": "A"},
                         {"id": "V3", "day": 35, "period": "A"},
                         {"id": "S2a", "day": None, "period": "S2"}, {"id": "S2b", "day": None, "period": "S2"},
                         {"id": "LT1", "day": None, "period": "LT"}, {"id": "LT2", "day": None, "period": "LT"}],
              "relations": [{"frm": "V2", "to": "V3"}],
              "decisions": [{"id": "D3", "at": "V2", "values": ["yes", "no"], "changes_dates": True},
                            {"id": "D1", "at": "V3", "values": ["drug", "placebo"], "changes_dates": True},
                            {"id": "D2", "at": "V3", "values": ["yes", "no"], "changes_dates": True}]}
PATH_CODE = '''from datetime import date, timedelta
def nominal_dates(a): return {"V1": a.isoformat(), "V2": (a + timedelta(days=28)).isoformat(), "V3": (a + timedelta(days=35)).isoformat()}
def generate_schedule(inp, today):
    a = date.fromisoformat(inp["start_date"]); arm = inp.get("arm"); s2 = inp.get("stage2")
    rows = []
    for v, d in (("V1", 0), ("V2", 28), ("V3", 35)):
        st = "done" if v in (inp.get("actual_visit_dates") or {}) else "planned"
        if inp.get("test_ok") is False and v == "V2":
            st = "on_hold"
        if inp.get("test_ok") is False and v == "V3" and HOLD_DEPENDENTS:
            st = "on_hold"
        rows.append({"visit": v, "target": (a + timedelta(days=d)).isoformat(), "status": st})
    for v in ("S2a", "S2b"):          # the placebo arm's continuation, only with stage2 = yes
        rows.append({"visit": v, "target": None, "status": "not_applicable" if arm == "drug" or s2 is False else "undated"})
    for v in ("LT1", "LT2"):          # BUG: a drug-arm answer removes LT2 only
        rows.append({"visit": v, "target": None, "status": "not_applicable" if (arm == "drug" and (v == "LT2" or ALL_LT)) else "undated"})
    return {"visits": rows, "inputs_not_needed": ["stage2"] if (arm == "drug" and NOT_NEEDED) else []}
'''


def test_whole_paths_catch_a_hold_that_skips_later_visits_and_questions_left_for_the_other_arm():
    """NCT00090064, 2026-12-09: the check passed while a positive test held only the session, an MDMA patient was still
    asked the placebo arm's Stage 2 question, and "1-23 replaces LT1-LT4" removed LT4 only."""
    import template_runner as tr
    bad = "HOLD_DEPENDENTS = False\nNOT_NEEDED = False\nALL_LT = False\n" + PATH_CODE
    ok, lines, sim = tr.simulate(tr.load(bad), PATH_BRIEF)
    assert not ok and any("V3 counts from V2, which is on hold, but still shows planned" in p for p in sim["problems"])
    assert any("D2 (stage2) is still asked" in r and "arm=drug" in r for r in sim["review"])
    assert any("LT2 not needed, but LT1 of the same phase" in r for r in sim["review"])
    md = tr.walkthrough_md(sim, PATH_BRIEF)
    assert "## W1: test_ok = yes, arm = drug, stage2 = yes" in md and "Not needed on this path" in md
    good = "HOLD_DEPENDENTS = True\nNOT_NEEDED = True\nALL_LT = True\n" + PATH_CODE
    ok, lines, sim = tr.simulate(tr.load(good), PATH_BRIEF)
    assert ok, sim["problems"]
    assert not [r for r in sim["review"] if r.startswith("path ")], sim["review"]


# ---- fix rounds return edits (2026-12-11): only the failing part changes, everything else stays as it was

class EditLLM:
    """Round 1 returns a whole file; later rounds return the given TemplateFix-shaped answers."""

    def __init__(self, first, fixes):
        self.first, self.fixes, self.payloads = first, list(fixes), []

    async def call(self, *, payload, out, **_):
        self.payloads.append(payload)
        if out is tw.TemplateOut:
            return out(code=self.first, notes="first")
        edits, code = self.fixes.pop(0)
        return out(edits=[tw.CodeEdit(old=o, new=n, why="fix") for o, n in edits], code=code, notes="fix")


PARTIAL_LINE = 'COND = {"V1": [{"rule": "S1", "state": "always"}]}  # S2\n'
FULL_TAIL = FULL[len(BASE):]


def _run_edits(tmp_path, monkeypatch, llm, rounds="3"):
    monkeypatch.setenv("BRIEF_TEMPLATE_FIX_ROUNDS", rounds)
    monkeypatch.setattr(tw, "prompt", lambda name: "PROMPT")
    h = tmp_path / "handoff"
    h.mkdir()
    (h / "brief.md").write_text(MD, encoding="utf-8")
    (h / "brief.json").write_text(json.dumps(BRIEF), encoding="utf-8")
    return asyncio.run(tw.write_template(tmp_path, llm))


def test_a_fix_round_returns_only_edits_and_the_rest_is_kept(tmp_path, monkeypatch):
    llm = EditLLM(PARTIAL, [([(PARTIAL_LINE, FULL_TAIL)], "")])
    meta = _run_edits(tmp_path, monkeypatch, llm)
    assert meta["check"]["passed"] is True and meta["round"] == 2
    assert (tmp_path / "template" / "schedule.py").read_text(encoding="utf-8").strip() == FULL.strip()
    fix = llm.payloads[1]
    assert "`edits`" in fix and "EARLIER ROUNDS" in fix and "round 1 (the whole file)" in fix and PARTIAL.strip() in fix


def test_edits_that_do_not_match_are_not_applied_and_asked_again(tmp_path, monkeypatch):
    llm = EditLLM(PARTIAL, [([("NOT IN THE CODE", "x")], ""), ([(PARTIAL_LINE, FULL_TAIL)], "")])
    meta = _run_edits(tmp_path, monkeypatch, llm)
    assert meta["check"]["passed"] is True and meta["round"] == 3
    assert meta["rounds"][1]["applied"] is False
    assert "were NOT applied" in llm.payloads[2] and PARTIAL.strip() in llm.payloads[2]


def test_a_round_that_makes_it_worse_is_not_built_on(tmp_path, monkeypatch):
    worse = BASE.replace('"rules": ["S1"]', '"rules": []') + "COND = {}\n"   # S1 neither acts nor shows: worse
    llm = EditLLM(PARTIAL, [([], worse), ([(PARTIAL_LINE, FULL_TAIL)], "")])
    meta = _run_edits(tmp_path, monkeypatch, llm)
    assert "made things worse" in llm.payloads[2] and PARTIAL.strip() in llm.payloads[2]
    assert worse.strip() not in llm.payloads[2]
    assert meta["check"]["passed"] is True


class TooLargeLLM(EditLLM):
    """Refuses the first `refusals` correction requests as larger than the model accepts."""

    def __init__(self, first, fixes, refusals):
        super().__init__(first, fixes)
        self.refusals, self.prefixes = refusals, []

    async def call(self, *, payload, out, prefix="", **kw):
        if out is tw.TemplateFix:
            self.prefixes.append(prefix)
            if self.refusals:
                self.refusals -= 1
                raise RuntimeError("Error code: 400 - context_length_exceeded: your input exceeds the context window")
        return await super().call(payload=payload, out=out, **kw)


def _single(tmp_path, monkeypatch, llm):
    monkeypatch.setenv("BRIEF_TEST", "single")      # the one test, as the app runs it
    monkeypatch.setenv("BRIEF_TEMPLATE_STALL", "0")
    return _run_edits(tmp_path, monkeypatch, llm)


def test_a_correction_says_what_is_wrong_and_where_and_has_the_context(tmp_path, monkeypatch):
    llm = TooLargeLLM(PARTIAL, [([(PARTIAL_LINE, FULL_TAIL)], "")], refusals=0)
    meta = _single(tmp_path, monkeypatch, llm)
    assert meta["check"]["passed"] is True and [r.get("request") for r in meta["rounds"]] == [None, "context"]
    assert "All patient paths" in llm.prefixes[0]
    fix = llm.payloads[1]
    assert "# THE MISTAKES" in fix and "look at code line(s)" in fix
    assert "# BRIEF RULES CONCERNED" not in fix and PARTIAL.strip() in fix      # the brief is in the context


def test_a_round_after_one_that_improved_nothing_gets_the_complete_list(tmp_path, monkeypatch):
    llm = TooLargeLLM(PARTIAL, [([], ""), ([(PARTIAL_LINE, FULL_TAIL)], "")], refusals=0)
    meta = _single(tmp_path, monkeypatch, llm)
    assert [r.get("request") for r in meta["rounds"]] == [None, "context", "whole"]
    assert "# THE TEST" in llm.payloads[2] and "# THE MISTAKES" not in llm.payloads[2]


def test_context_that_does_not_fit_is_left_out_and_not_tried_again(tmp_path, monkeypatch):
    still = PARTIAL_LINE.replace("# S2", "# S2 again")
    llm = TooLargeLLM(PARTIAL, [([(PARTIAL_LINE, still)], ""), ([(still, FULL_TAIL)], "")], refusals=1)
    meta = _single(tmp_path, monkeypatch, llm)
    assert meta["check"]["passed"] is True and meta["rounds"][1]["request"] == "short"
    assert ["THIS IS A CORRECTION" in p for p in llm.prefixes][:2] == [False, True]
    assert "S2 [D1] WHEN eligible = no -> stop" in llm.payloads[1]


def test_a_complete_list_that_costs_double_is_not_sent(tmp_path, monkeypatch):
    monkeypatch.setattr(tw, "WHOLE_TOKENS", 10)
    llm = TooLargeLLM(PARTIAL, [([], ""), ([(PARTIAL_LINE, FULL_TAIL)], "")], refusals=0)
    meta = _single(tmp_path, monkeypatch, llm)
    assert [r.get("request") for r in meta["rounds"]] == [None, "context", "context"]


def test_the_written_schedule_is_kept_when_no_correction_fits(tmp_path, monkeypatch):
    llm = TooLargeLLM(PARTIAL, [], refusals=9)
    meta = _run_edits(tmp_path, monkeypatch, llm)
    assert meta["check"]["passed"] is False and "too large" in meta["stop"]
    assert (tmp_path / "template" / "schedule.py").read_text(encoding="utf-8").strip() == PARTIAL.strip()


def test_one_mistake_at_many_places_is_listed_once(tmp_path):
    import fix_short

    (tmp_path / "brief.md").write_text(MD, encoding="utf-8")
    (tmp_path / "brief.json").write_text(json.dumps(BRIEF), encoding="utf-8")
    rows = [{"part": "protocol", "where": f"T{n} V2", "what": "on time", "expected": "a", "got": "b", "page": 1,
             "quote": "14 days after Visit 1"} for n in range(1, 13)]
    text = fix_short.payload("x = 1  # S1 V2\n", rows, None, tmp_path)
    assert "1 different, 12 places" in text and "the same kind of mistake 12 times" in text
    assert text.count("14 days after Visit 1") == 1 and "code line(s) 1 " in text
    gone = [{"part": "works", "where": "D1=yes", "what": f"{v} missing from the answer"} for v in ("V1", "PB_C2D1")] * 50
    text = fix_short.payload("x = 1\n", gone, None, tmp_path)
    assert "1 different, 100 places" in text and text.count("PB_C2D1 missing") == 1 and "also at" not in text


def test_apply_edits_all_or_nothing():
    e = lambda o, n: tw.CodeEdit(old=o, new=n, why="")  # noqa: E731
    assert tw.apply_edits("a b c", [e("b", "B"), e("c", "C")]) == ("a B C", [])
    code, problems = tw.apply_edits("a b b", [e("a", "A"), e("b", "B")])
    assert code == "a b b" and "found 2 times" in problems[0]


def test_rank_puts_real_failures_before_untested_cases(monkeypatch):
    """ACT16903 2026-12-18: round 3 cut the failures 6 -> 2 but reached 39 more untested cases and was dropped."""
    import single_test
    import template_writer as tw
    rows = {"r2": [{"part": "works"}] * 6, "r3": [{"part": "works"}] * 2 + [{"part": "review"}] * 50}
    monkeypatch.setattr(single_test, "rows", lambda result, tests=None, docs=None: rows[result["id"]])
    t = lambda n: {"fails": [], "second_fails": [], "coverage_missing": ["c"] * n}  # noqa: E731
    r2 = tw.rank({"id": "r2", "rules": {"total": 1}}, t(409), {}, True)
    r3 = tw.rank({"id": "r3", "rules": {"total": 1}}, t(448), {}, True)
    assert r3 < r2 == [6, 409]
    assert tw.rank({"id": "r2", "rules": {"total": 1}}, t(10), {}, True) < r2    # same failures: fewer untested wins
    assert tw.rank({"id": "r2"}, t(0), {}, True)[0] >= 10 ** 6                    # a crash is worst
    staged = tw.rank({"rules": {"total": 1}, "passed": False}, {"fails": [1], "second_fails": [], "coverage_missing": []}, {}, False)
    assert staged == [4, 0]
