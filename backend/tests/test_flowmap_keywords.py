"""Every flow-map keyword beyond stage A's first set, each on a small synthetic protocol.

Each map must also pass the checker with no blocking problem. Every expected date was worked out by hand first; the
working is in the comments.
"""

from datetime import date

import pytest

from app.flowmap import check_map, follow, required_inputs
from app.flowmap import sandbox
from app.flowmap import timing as T
from app.flowmap.library import expand

SRC = {"page": 1, "quote": "synthetic test protocol"}


def days(n: int) -> dict:
    return {"kind": "OFFSET-DAYS", "days": n}


def at_event(input_id: str, **kw) -> dict:
    return {"kind": "ANCHOR-EVENT", "input": input_id, **kw}


def lane_start(lane: str) -> dict:
    return {"kind": "ANCHOR-LANE-START", "lane": lane}


def event(iid: str, **kw) -> dict:
    return {"id": iid, "kind": "INPUT-EVENT", "name": iid, "dates": ["effective"], "recordedBy": ["crc"], **kw}


def value(iid: str, **kw) -> dict:
    return {"id": iid, "kind": "INPUT-VALUE", "name": iid, "valueType": "number",
            "fields": {"value": {"valueType": "number"}}, "dates": ["effective"], "recordedBy": ["crc"], **kw}


def entry(input_id: str, d: str, eid: str | None = None, state: str | None = None, **fields) -> dict:
    out = {"id": eid or f"{input_id}-{d}", "input": input_id, "dates": {"effective": d}, "fields": fields}
    if state:
        out["state"] = state
    return out


def mk(**collections) -> dict:
    m = {"flowmap": "0.1", "protocol": {"id": "T", "version": "1"}}
    for name, items in collections.items():
        if name in ("inputs", "lanes", "steps", "arrows", "asks"):
            m[name] = [{**i, "source": i.get("source", SRC)} for i in items]
        else:
            m[name] = items
    return m


def ok(m: dict) -> dict:
    blocking = [p.as_dict() for p in check_map(m) if p.blocking]
    assert blocking == []
    return m


def occ(result: dict) -> dict:
    assert "error" not in result, result.get("error")
    return {o["key"]: o for o in result["occurrences"]}


def targets(result: dict, step: str) -> list:
    return [o["target"] for o in result["occurrences"] if o["step"] == step]


# ----- anchors -----

def test_study_wide_closure_applies_only_to_participants_not_yet_randomized_and_anchor_study():
    m = ok(mk(
        inputs=[event("consent"), event("randomized"), event("enrolment_closed", scope="study")],
        lanes=[{"id": "screening", "kind": "PERIOD", "start": at_event("consent")}],
        steps=[{"id": "screen_v2", "kind": "VISIT", "lane": "screening",
                "timing": {"anchor": lane_start("screening"), "offset": days(14)}},
               {"id": "tell_site", "kind": "NOTIFY", "name": "Tell the site",
                "timing": {"anchor": {"kind": "ANCHOR-STUDY", "input": "enrolment_closed", "occurrence": "each"},
                           "offset": days(3)}}],
        arrows=[{"id": "a_close", "kind": "STUDY-WIDE", "from": {"input": "enrolment_closed"},
                 "appliesTo": {"kind": "VALUE-STATE", "input": "randomized", "is": "missing"},
                 "then": {"kind": "STOP", "to": {"lane": "screening"}}}]))
    study = {"entries": [entry("enrolment_closed", "2026-03-01", "close1")]}
    # A: consent 20 Feb, not randomized on 1 Mar. Visit 2 = 20 Feb + 14 = 6 Mar, after the closure: cancelled.
    a = occ(follow(m, {"entries": [entry("consent", "2026-02-20")]}, "2026-03-02", study=study))
    assert a["screen_v2#1"]["target"] == "2026-03-06" and a["screen_v2#1"]["status"] == "cancelled"
    # B: randomized on 25 Feb, before the closure: unaffected.
    b = occ(follow(m, {"entries": [entry("consent", "2026-02-20"), entry("randomized", "2026-02-25")]},
                   "2026-03-02", study=study))
    assert b["screen_v2#1"]["status"] == "upcoming"
    # Everyone: notify 1 Mar + 3 = 4 Mar.
    assert b["tell_site#e:close1"]["latest"] == "2026-03-04"


def test_clock_time_in_the_site_time_zone():
    m = ok(mk(inputs=[event("randomized")],
              lanes=[{"id": "t", "kind": "PERIOD", "start": at_event("randomized")}],
              steps=[{"id": "v", "kind": "VISIT", "lane": "t",
                      "timing": {"anchor": {"kind": "CLOCK-TIME", "of": at_event("randomized"), "time": "08:00"},
                                 "offset": days(1)}}]))
    result = follow(m, {"entries": [entry("randomized", "2026-03-10")]}, "2026-03-01",
                    site={"timezone": "Europe/London"})
    assert occ(result)["v#1"]["target"] == "2026-03-11T08:00+00:00"  # the day after, at 08:00 (GMT in March)


def test_set_anchor_replaces_the_baseline():
    m = ok(mk(inputs=[event("enrolled"), event("rebaseline")],
              anchors=[{"id": "baseline", "ref": at_event("enrolled")}],
              lanes=[{"id": "t", "kind": "PERIOD", "start": {"kind": "ANCHOR", "id": "baseline"}}],
              steps=[{"id": "assess", "kind": "VISIT", "lane": "t",
                      "timing": {"anchor": {"kind": "ANCHOR", "id": "baseline"}, "offset": days(30)}}],
              arrows=[{"id": "a_rebase", "kind": "SET-ANCHOR", "from": {"input": "rebaseline"},
                       "anchor": "baseline", "mode": "replace"}]))
    record = {"entries": [entry("enrolled", "2026-01-01")]}
    assert occ(follow(m, record, "2026-01-02"))["assess#1"]["target"] == "2026-01-31"  # 1 Jan + 30
    record["entries"].append(entry("rebaseline", "2026-02-10"))
    assert occ(follow(m, record, "2026-02-11"))["assess#1"]["target"] == "2026-03-12"  # 10 Feb + 30 (18 + 12)


# ----- offsets -----

def test_counted_days_count_only_days_a_dose_was_recorded():
    m = ok(mk(inputs=[event("c1d1"), event("dose_taken", repeatable=True)],
              lanes=[{"id": "t", "kind": "PERIOD", "start": at_event("c1d1")}],
              steps=[{"id": "end_course", "kind": "VISIT", "lane": "t",
                      "timing": {"anchor": at_event("c1d1"),
                                 "offset": {"kind": "COUNTED-DAYS", "days": 28, "count": {"input": "dose_taken"}}}}]))
    taken = [entry("dose_taken", f"2026-01-{d:02d}") for d in range(1, 11) if d != 5]  # 9 days; 5 Jan missed
    result = occ(follow(m, {"entries": [entry("c1d1", "2026-01-01"), *taken]}, "2026-01-11"))
    # 9 of 28 counted; projected: 10 Jan + 19 = 29 Jan (not 28 Jan, because 5 Jan does not count).
    assert result["end_course#1"]["target"] == "2026-01-29" and result["end_course#1"]["projected"]
    all_days = [entry("dose_taken", f"2026-01-{d:02d}") for d in range(1, 32) if d not in (5, 6)]  # 29 days
    result = occ(follow(m, {"entries": [entry("c1d1", "2026-01-01"), *all_days]}, "2026-02-01"))
    # The 28th counted day: 1-4 Jan (4) and 7-30 Jan (24) = 28, so 30 Jan, and no longer projected.
    assert result["end_course#1"]["target"] == "2026-01-30" and not result["end_course#1"]["projected"]


INTERVAL_FORMULA = {
    "id": "f_interval", "returns": "number", "source": SRC,
    "expr": {"let": {"w": {"op": "last", "args": [{"map": {"fact": "entries", "id": "weight"}, "as": "e",
                                                     "do": {"var": "e.fields.value"}}]}},
             "in": {"op": "if", "args": [{"op": ">=", "args": [{"var": "w"}, 50]}, 14, 21]}},
    "tests": [{"facts": {"entries": {"weight": [{"date": "2026-01-01", "fields": {"value": 62}}]}}, "expect": 14},
              {"facts": {"entries": {"weight": [{"date": "2026-01-01", "fields": {"value": 45}}]}}, "expect": 21}],
}


def interval_map(formula: dict, asks: list | None = None) -> dict:
    return mk(inputs=[event("baseline"), value("weight")], asks=asks or [], formulas=[formula],
              lanes=[{"id": "t", "kind": "PERIOD", "start": at_event("baseline")}],
              steps=[{"id": "next_visit", "kind": "VISIT", "lane": "t",
                      "timing": {"anchor": at_event("baseline"),
                                 "offset": {"kind": "OFFSET-COMPUTED", "formula": "f_interval", "unit": "days"}}}])


def test_offset_computed_by_a_formula_from_a_recorded_value():
    m = ok(interval_map(INTERVAL_FORMULA))
    record = {"entries": [entry("baseline", "2026-03-01"), entry("weight", "2026-03-01", value=62)]}
    assert occ(follow(m, record, "2026-03-02"))["next_visit#1"]["target"] == "2026-03-15"  # 62 kg: 14 days


def test_a_formula_that_fails_its_tests_blocks_the_map_and_nobody_is_asked_for_the_date():
    broken = {**INTERVAL_FORMULA, "meaning": "the visit interval by weight",
              "tests": [{**INTERVAL_FORMULA["tests"][0], "expect": 99}, INTERVAL_FORMULA["tests"][1]]}
    m = interval_map(broken)
    assert [(p.code, p.blocking) for p in check_map(m) if p.code == "formula_failed"] == [("formula_failed", True)]
    record = {"entries": [entry("baseline", "2026-03-01"), entry("weight", "2026-03-01", value=62)]}
    result = follow(m, record, "2026-03-02")
    waiting = occ(result)["next_visit#1"]
    assert waiting["status"] == "waiting" and "f_interval could not be used" in waiting["needs"][0]
    # A doubt for the study team, phrased as a question; it does not ask for the date or the interval.
    question = result["clarifications"][0]["question"]
    assert result["clarifications"][0]["about"] == "f_interval" and question.endswith("intend in this situation?")
    assert "the visit interval by weight" in question


def test_an_ask_never_asks_for_a_schedule_value():
    m = interval_map(INTERVAL_FORMULA, [{"id": "ask_when", "kind": "ASK-JUDGMENT", "text": "When is the next visit?",
                                         "answer": {"valueType": "date"}, "roles": ["pi"]}])
    assert "ask_for_schedule_value" in {p.code for p in check_map(m) if p.blocking}


# ----- code tools (step 5) -----

LATER_PLUS_7 = """
import datetime

def compute(facts, this):
    a = datetime.date.fromisoformat(facts["entries"]["surgery"][-1]["date"])
    b = datetime.date.fromisoformat(facts["entries"]["discharge"][-1]["date"])
    return (max(a, b) + datetime.timedelta(days=7)).isoformat()
"""


def code_map(code: str, **extra) -> dict:
    tool = {"id": "t_later", "returns": "date", "code": code, "origin": "ai", "developerReviewed": False,
            "reads": [{"fact": "entries", "id": "surgery"}, {"fact": "entries", "id": "discharge"}],
            "testsWrittenBy": "independent", "source": SRC,
            "tests": [{"facts": {"entries": {"surgery": [{"date": "2026-04-01"}], "discharge": [{"date": "2026-04-05"}]}},
                       "expect": "2026-04-12"},
                      {"facts": {"entries": {"surgery": [{"date": "2026-04-10"}], "discharge": [{"date": "2026-04-03"}]}},
                       "expect": "2026-04-17"}], **extra}
    return mk(inputs=[event("surgery"), event("discharge")], codeTools=[tool],
              lanes=[{"id": "postop", "kind": "PERIOD", "start": at_event("surgery")}],
              steps=[{"id": "postop_visit", "kind": "VISIT", "lane": "postop",
                      "timing": {"anchor": {"kind": "CODE", "id": "t_later"}}}])


def test_an_ai_written_code_tool_runs_in_the_sandbox():
    m = code_map(LATER_PLUS_7)
    problems = check_map(m)
    assert not [p for p in problems if p.blocking]
    assert "ai_code_not_reviewed" in {p.code for p in problems}  # used for this protocol only
    record = {"entries": [entry("surgery", "2026-05-04"), entry("discharge", "2026-05-09")]}
    assert occ(follow(m, record, "2026-05-05"))["postop_visit#1"]["target"] == "2026-05-16"  # 9 May + 7


@pytest.mark.parametrize("bad", [
    "import os\ndef compute(facts, this):\n    return os.getcwd()",
    "def compute(facts, this):\n    return ().__class__",
    "def compute(facts, this):\n    return '{0.__class__}'.format(this)",
    "def compute(facts, this):\n    return open('x').read()",
    "def compute(facts):\n    return 1",
])
def test_the_sandbox_refuses_unsafe_code(bad):
    assert sandbox.validate(bad)


def test_the_sandbox_stops_runaway_code(monkeypatch):
    monkeypatch.setattr(sandbox, "TIMEOUT_S", 1)
    result = sandbox.run("def compute(facts, this):\n    while True:\n        pass\n", {"n": 1})
    assert not result["ok"] and "longer than" in result["error"]


def test_a_code_tool_that_fails_its_tests_blocks_the_map():
    m = code_map(LATER_PLUS_7.replace("days=7", "days=6"))
    assert [(p.code, p.blocking) for p in check_map(m) if p.code == "code_tool_failed"] == [("code_tool_failed", True)]


def test_a_code_tool_that_fails_at_runtime_waits_and_raises_a_clarification():
    m = code_map(LATER_PLUS_7, meaning="the post-operative visit date")
    # Discharge not recorded yet: the tool cannot run (KeyError). The date waits; nobody is asked for it.
    result = follow(m, {"entries": [entry("surgery", "2026-05-04")]}, "2026-05-05")
    visit = occ(result)["postop_visit#1"]
    assert visit["status"] == "waiting" and "t_later failed" in visit["needs"][0]
    assert result["clarifications"][0]["about"] == "t_later"


# ----- windows -----

def between_map() -> dict:
    return mk(inputs=[event("surgery"), event("discharge")],
              lanes=[{"id": "postop", "kind": "PERIOD", "start": at_event("surgery")}],
              steps=[{"id": "wound_check", "kind": "VISIT", "lane": "postop",
                      "timing": {"anchor": at_event("surgery"), "offset": days(3),
                                 "window": {"kind": "WINDOW-BETWEEN", "after": at_event("surgery"),
                                            "afterInclusive": False, "before": at_event("discharge")}}}])


def test_window_between_two_events_and_an_empty_window_is_a_conflict():
    m = ok(between_map())
    o = occ(follow(m, {"entries": [entry("surgery", "2026-04-01"), entry("discharge", "2026-04-03")]}, "2026-04-01"))
    # After 1 Apr (exclusive) = 2 Apr, up to discharge 3 Apr. The target 1 Apr + 3 = 4 Apr is outside it.
    assert (o["wound_check#1"]["earliest"], o["wound_check#1"]["latest"]) == ("2026-04-02", "2026-04-03")
    assert "outside the allowed range" in o["wound_check#1"]["warnings"][0]
    o = occ(follow(m, {"entries": [entry("surgery", "2026-04-01"), entry("discharge", "2026-04-01")]}, "2026-04-01"))
    assert o["wound_check#1"]["status"] == "conflict"


def test_allowed_times_skip_weekends_and_a_site_closure():
    m = ok(mk(inputs=[event("d1"), event("closed_from"), event("closed_to")],
              lanes=[{"id": "t", "kind": "PERIOD", "start": at_event("d1")}],
              steps=[{"id": "v", "kind": "VISIT", "lane": "t",
                      "timing": {"anchor": at_event("d1"), "offset": days(0),
                                 "window": {"kind": "ALLOWED-TIMES", "ranges": [{"before": {"days": 6},
                                                                                  "after": {"days": 6}}],
                                            "excludeWeekdays": ["sat", "sun"], "clock": {"from": "08:00", "to": "10:00"},
                                            "exclude": [{"from": at_event("closed_from"),
                                                         "to": at_event("closed_to")}]}}}]))
    assert date(2026, 6, 10).weekday() == 2  # Wednesday
    rec = {"entries": [entry("d1", "2026-06-10")]}
    # Thu 4 Jun to Tue 16 Jun, without Sat-Sun 6-7 and 13-14 Jun.
    assert occ(follow(m, rec, "2026-06-06"))["v#1"]["allowed"] == [
        ["2026-06-04", "2026-06-05"], ["2026-06-08", "2026-06-12"], ["2026-06-15", "2026-06-16"]]
    assert occ(follow(m, rec, "2026-06-06"))["v#1"]["status"] == "upcoming"  # a Saturday, between ranges
    assert occ(follow(m, rec, "2026-06-09"))["v#1"]["status"] == "due"
    assert occ(follow(m, rec, "2026-06-17"))["v#1"]["status"] == "overdue"
    rec["entries"] += [entry("closed_from", "2026-06-09"), entry("closed_to", "2026-06-10")]
    assert occ(follow(m, rec, "2026-06-01"))["v#1"]["allowed"] == [
        ["2026-06-04", "2026-06-05"], ["2026-06-08", "2026-06-08"], ["2026-06-11", "2026-06-12"],
        ["2026-06-15", "2026-06-16"]]


def test_washout_from_the_library_moves_the_period_2_dose():
    m = mk(inputs=[event("d1")],
           lanes=[{"id": "p1", "kind": "PERIOD", "start": at_event("d1")},
                  {"id": "p2", "kind": "PERIOD", "start": at_event("d1")}],
           steps=[{"id": "p1_dose", "kind": "DOSE", "lane": "p1", "timing": {"anchor": lane_start("p1")}},
                  {"id": "p2_dose", "kind": "DOSE", "lane": "p2",
                   "timing": {"anchor": {"kind": "ANCHOR-ACTUAL", "step": "p1_dose", "occurrence": "last"},
                              "offset": days(7),
                              "constraints": [{"kind": "USE", "piece": "WASHOUT-AFTER-LAST-DOSE@1",
                                               "args": {"doseStep": "p1_dose", "washout": days(14)}}]}},
                  {"kind": "USE", "piece": "REPORT-WITHIN@1",
                   "args": {"id": "sae_report", "name": "Report the SAE", "input": "d1", "date": "effective",
                            "hours": 24, "source": SRC}}])
    ok(m)
    rec = {"entries": [entry("d1", "2026-03-02", "d1a")], "steps": [{"key": "p1_dose#1", "status": "done",
                                                                     "date": "2026-03-02"}]}
    o = occ(follow(m, rec, "2026-03-03", site={"timezone": "UTC"}))
    # 2 Mar + 7 = 9 Mar is inside the 14-day washout, so it moves to 2 Mar + 14 = 16 Mar.
    assert o["p2_dose#1"]["target"] == "2026-03-16" and o["p2_dose#1"]["notBefore"] == "2026-03-16"
    assert o["p2_dose#1"]["because"][0]["fromPiece"] == "WASHOUT-AFTER-LAST-DOSE@1"
    assert o["sae_report#e:d1a"]["fromPiece"] == "REPORT-WITHIN@1"


def test_library_problems_are_reported():
    m = mk(steps=[{"kind": "USE", "piece": "NOPE@1"}, {"kind": "USE", "piece": "REPORT-WITHIN@1", "args": {"id": "x"}}])
    codes = {p["code"] for p in expand(m)[1]}
    assert {"unknown_piece", "missing_piece_argument"} <= codes


# ----- conditions and checks -----

def check_map_with(condition: dict, extra_inputs: list) -> dict:
    return mk(inputs=[event("d1"), *extra_inputs],
              lanes=[{"id": "t", "kind": "PERIOD", "start": at_event("d1")}],
              steps=[{"id": "dose", "kind": "DOSE", "lane": "t", "timing": {"anchor": lane_start("t"),
                                                                           "offset": days(14)}},
                     {"id": "chk", "kind": "CHECK", "guards": "dose", "condition": condition, "onFail": "block",
                      "text": "No inducer in the 14 days before dosing"}])


NO_INDUCER = {"kind": "NOT", "of": {"kind": "LOOKBACK", "input": "conmed", "within": days(14),
                                    "where": {"kind": "COMPARE", "field": "class", "op": "==", "value": "inducer"}}}


def test_prohibited_medication_check_blocks_the_dose():
    m = ok(check_map_with(NO_INDUCER, [event("conmed", repeatable=True)]))
    base = [entry("d1", "2026-03-03")]  # dose on 3 Mar + 14 = 17 Mar; the 14 days before it are 3-17 Mar
    o = occ(follow(m, {"entries": base + [entry("conmed", "2026-03-10", **{"class": "inducer"})]}, "2026-03-11"))
    assert o["chk#for:dose#1"]["status"] == "failed" and o["dose#1"]["status"] == "blocked"
    o = occ(follow(m, {"entries": base + [entry("conmed", "2026-02-20", **{"class": "inducer"})]}, "2026-03-11"))
    assert o["chk#for:dose#1"]["status"] == "waiting"  # a medicine can still be recorded until 17 Mar
    assert o["dose#1"]["status"] == "upcoming"
    o = occ(follow(m, {"entries": base + [entry("conmed", "2026-02-20", **{"class": "inducer"})]}, "2026-03-17"))
    assert o["chk#for:dose#1"]["status"] == "passed"


def test_count_in_period_two_results_over_six_months():
    cond = {"kind": "COUNT-IN-PERIOD", "input": "vl", "within": {"kind": "OFFSET-MONTHS", "months": 6},
            "where": {"kind": "COMPARE", "field": "value", "op": "<", "value": 50}, "op": ">=", "value": 2}
    m = ok(check_map_with(cond, [value("vl", repeatable=True)]))
    # The check is at the dose (17 Apr + 14 = 1 May); 6 months back is 1 Nov 2025. Two values below 50 in that time.
    rec = {"entries": [entry("d1", "2026-04-17"), entry("vl", "2026-01-10", value=30), entry("vl", "2026-03-05", value=40),
                       entry("vl", "2026-04-01", value=80)]}
    assert occ(follow(m, rec, "2026-05-01"))["chk#for:dose#1"]["status"] == "passed"
    rec["entries"][2]["fields"]["value"] = 60
    assert occ(follow(m, rec, "2026-05-01"))["chk#for:dose#1"]["status"] == "failed"


def added_map(arrow: dict, inputs: list, step_offset: int) -> dict:
    return mk(inputs=inputs, arrows=[arrow],
              steps=[{"id": "extra", "kind": "VISIT", "activation": "arrow",
                      "timing": {"anchor": {"kind": "ANCHOR-TRIGGER"}, "offset": days(step_offset)}}])


def test_two_missed_visits_in_a_row_start_a_retention_call():
    m = mk(inputs=[event("d1")],
           lanes=[{"id": "t", "kind": "PERIOD", "start": at_event("d1")}],
           steps=[{"id": "visit", "kind": "VISIT", "lane": "t",
                   "timing": {"anchor": lane_start("t"), "repeat": {"kind": "REPEAT-EVERY", "every": days(28),
                                                                     "count": 6}}},
                  {"id": "call", "kind": "CONTACT", "activation": "arrow",
                   "timing": {"anchor": {"kind": "ANCHOR-TRIGGER"}, "offset": days(2)}}],
           arrows=[{"id": "a_retain", "kind": "ADD", "from": {"step": "visit", "status": "missed"},
                    "condition": {"kind": "IN-A-ROW", "step": "visit", "is": "missed", "n": 2},
                    "to": {"step": "call"}}])
    ok(m)
    statuses = [{"key": "visit#1", "status": "missed", "date": "2026-02-01"},
                {"key": "visit#2", "status": "done", "date": "2026-03-01"},
                {"key": "visit#3", "status": "missed", "date": "2026-04-01"},
                {"key": "visit#4", "status": "missed", "date": "2026-05-01"}]
    result = follow(m, {"entries": [entry("d1", "2026-01-04")], "steps": statuses}, "2026-05-02")
    # Only #3 and #4 are two missed in a row: the call is 1 May + 2 = 3 May.
    assert targets(result, "call") == ["2026-05-03"]


def test_sustained_response_for_four_weeks_adds_a_confirmation():
    arrow = {"id": "a_confirm", "kind": "ADD", "from": {"input": "response"}, "once": True, "to": {"step": "extra"},
             "condition": {"kind": "SUSTAINED", "input": "response", "for": days(28),
                           "where": {"kind": "COMPARE", "field": "value", "op": "in", "value": ["PR", "CR"]}}}
    m = ok(added_map(arrow, [event("response", repeatable=True)], 28))
    rec = {"entries": [entry("response", "2026-01-01", value="SD"), entry("response", "2026-02-01", value="PR"),
                       entry("response", "2026-02-20", value="PR"), entry("response", "2026-03-05", value="CR")]}
    # PR/CR since 1 Feb; by 5 Mar that is at least 28 days (5 Mar - 28 = 5 Feb). Confirmation 5 Mar + 28 = 2 Apr.
    assert targets(follow(m, rec, "2026-03-06"), "extra") == ["2026-04-02"]


def test_change_from_baseline_of_50_percent():
    arrow = {"id": "a_repeat_lab", "kind": "ADD", "from": {"input": "crea"}, "to": {"step": "extra"},
             "condition": {"kind": "CHANGE-FROM-BASELINE", "input": "crea", "as": "percent", "op": ">=", "value": 50}}
    m = ok(added_map(arrow, [value("crea", repeatable=True)], 7))
    rec = {"entries": [entry("crea", "2026-01-01", value=1.0), entry("crea", "2026-02-01", value=1.2),
                       entry("crea", "2026-03-01", value=1.6)]}
    assert targets(follow(m, rec, "2026-03-02"), "extra") == ["2026-03-08"]  # +60% on 1 Mar; 1 Mar + 7


def test_an_indeterminate_result_adds_a_resample():
    arrow = {"id": "a_resample", "kind": "ADD", "from": {"input": "lab"}, "to": {"step": "extra"},
             "condition": {"kind": "VALUE-STATE", "input": "lab", "is": "indeterminate"}}
    m = ok(added_map(arrow, [value("lab", repeatable=True)], 3))
    rec = {"entries": [entry("lab", "2026-02-01", value=1), entry("lab", "2026-02-10", state="indeterminate")]}
    assert targets(follow(m, rec, "2026-02-11"), "extra") == ["2026-02-13"]


# ----- repeats -----

def repeat_map(timing: dict, conventions: dict | None = None, **step) -> dict:
    m = mk(inputs=[event("d1")], lanes=[{"id": "t", "kind": "PERIOD", "start": at_event("d1")}],
           steps=[{"id": "v", "kind": "VISIT", "lane": "t", "timing": {"anchor": lane_start("t"), **timing}, **step}],
           questions=[{"id": "Q1", "text": "When do the visits stop?"}])
    if conventions:
        m["conventions"] = conventions
    return m


def test_repeat_stages_weekly_then_every_four_weeks():
    m = ok(repeat_map({"repeat": {"kind": "REPEAT-STAGES", "stages": [{"every": days(7), "count": 4},
                                                                     {"every": days(28), "count": 3}]}}))
    # 5, 12, 19, 26 Jan; then 26 Jan + 28 = 23 Feb, + 28 = 23 Mar, + 28 = 20 Apr.
    assert targets(follow(m, {"entries": [entry("d1", "2026-01-05")]}, "2026-01-05"), "v") == [
        "2026-01-05", "2026-01-12", "2026-01-19", "2026-01-26", "2026-02-23", "2026-03-23", "2026-04-20"]


def test_only_every_second_cycle_and_per_occurrence_overrides():
    m = ok(mk(inputs=[event("d1")],
              lanes=[{"id": "cyc", "kind": "CYCLE", "start": at_event("d1"),
                      "repeat": {"every": days(21), "count": 6, "basis": "grid"}},
                     {"id": "pk", "kind": "PERIOD", "start": at_event("d1")}],
              steps=[{"id": "ct", "kind": "PROCEDURE", "lane": "cyc", "onlyIn": {"every": 2, "from": 2},
                      "timing": {"anchor": lane_start("cyc")}},
                     {"id": "pk_draw", "kind": "SAMPLE", "lane": "pk",
                      "timing": {"anchor": lane_start("pk"), "series": [days(0), days(7), days(14)],
                                 "overrides": [{"occurrences": {"indices": [2]},
                                                "window": {"kind": "WINDOW", "before": {"days": 1},
                                                           "after": {"days": 1}}},
                                               {"occurrences": {"indices": [3]}, "skip": True}]}}]))
    result = follow(m, {"entries": [entry("d1", "2026-01-05")]}, "2026-01-05")
    # Cycles 2, 4, 6 of 21 days from 5 Jan: 26 Jan, 9 Mar, 20 Apr.
    assert targets(result, "ct") == ["2026-01-26", "2026-03-09", "2026-04-20"]
    o = occ(result)
    assert (o["pk_draw#2"]["earliest"], o["pk_draw#2"]["latest"]) == ("2026-01-11", "2026-01-13")
    assert "pk_draw#3" not in o and o["pk_draw#1"]["earliest"] == "2026-01-05"


def test_align_to_the_first_tuesday_of_each_month():
    m = ok(repeat_map({"repeat": {"kind": "REPEAT-EVERY", "every": {"kind": "OFFSET-MONTHS", "months": 1},
                                  "count": 3}, "align": {"kind": "ALIGN", "nthWeekday": {"n": 1, "weekday": "tue"}}}))
    # 1 Jan 2026 is a Thursday, so 6 Jan; 1 Feb and 1 Mar are Sundays, so 3 Feb and 3 Mar.
    assert targets(follow(m, {"entries": [entry("d1", "2026-01-15")]}, "2026-01-01"), "v") == [
        "2026-01-06", "2026-02-03", "2026-03-03"]
    cal = T.Calendar.build()
    assert T.align(date(2026, 6, 13), {"weekday": "mon", "direction": "next"}, cal) == date(2026, 6, 15)
    assert T.is_unknown(T.align(date(2026, 6, 13), {"workingDay": "next"}, cal))  # working days not stated


def test_treat_and_extend_lengthens_the_interval_after_each_dry_assessment():
    m = ok(mk(inputs=[event("d1"), event("assessment", repeatable=True)],
              lanes=[{"id": "t", "kind": "PERIOD", "start": at_event("d1")}],
              steps=[{"id": "inj", "kind": "DOSE", "lane": "t",
                      "timing": {"anchor": lane_start("t"),
                                 "repeat": {"kind": "REPEAT-EVERY", "every": days(28), "basis": "previous_actual",
                                            "until": {"pending": "Q1"}, "showAhead": 2}}}],
              arrows=[{"id": "a_extend", "kind": "CHANGE-INTERVAL", "from": {"input": "assessment"},
                       "condition": {"kind": "COMPARE", "field": "value", "op": "==", "value": "dry"},
                       "to": {"step": "inj"}, "extendBy": days(14), "max": days(112)}],
              questions=[{"id": "Q1", "text": "When do injections stop?"}]))
    rec = {"entries": [entry("d1", "2026-01-05"), entry("assessment", "2026-01-05", value="dry"),
                       entry("assessment", "2026-02-16", value="dry")],
           "steps": [{"key": "inj#1", "status": "done", "date": "2026-01-05"},
                     {"key": "inj#2", "status": "done", "date": "2026-02-16"}]}
    # 5 Jan + (28 + 14) = 16 Feb; 16 Feb + (42 + 14) = 13 Apr; 13 Apr + 56 = 8 Jun.
    assert targets(follow(m, rec, "2026-02-17"), "inj") == ["2026-01-05", "2026-02-16", "2026-04-13", "2026-06-08"]


# ----- lanes -----

def test_screening_episodes_with_a_maximum():
    m = ok(mk(inputs=[event("screen_start", repeatable=True)],
              lanes=[{"id": "scr", "kind": "EPISODE", "startEach": {"input": "screen_start"}, "max": 2}],
              steps=[{"id": "labs", "kind": "PROCEDURE", "lane": "scr", "timing": {"anchor": lane_start("scr"),
                                                                                 "offset": days(7)}},
                     {"id": "scr_v2", "kind": "VISIT", "lane": "scr", "timing": {"anchor": lane_start("scr"),
                                                                               "offset": days(35)}}]))
    rec = {"entries": [entry("screen_start", d) for d in ("2026-01-05", "2026-02-02", "2026-03-02")]}
    result = follow(m, rec, "2026-01-06")
    o = occ(result)
    assert targets(result, "labs") == ["2026-01-12", "2026-02-09"]  # the third start is over the maximum
    # Episode 1's Day 35 visit (9 Feb) is after episode 2 started (2 Feb): it no longer happens.
    assert o["scr_v2#ep1"]["status"] == "cancelled" and o["scr_v2#ep2"]["target"] == "2026-03-09"
    assert any("allows 2" in n for n in result["notes"])


def test_re_enter_starts_a_new_episode():
    m = ok(mk(inputs=[event("consent"), event("rescreen")],
              lanes=[{"id": "scr", "kind": "EPISODE", "start": at_event("consent")}],
              steps=[{"id": "labs", "kind": "PROCEDURE", "lane": "scr", "timing": {"anchor": lane_start("scr"),
                                                                                 "offset": days(7)}}],
              arrows=[{"id": "a_again", "kind": "RE-ENTER", "from": {"input": "rescreen"}, "to": {"lane": "scr"}}]))
    rec = {"entries": [entry("consent", "2026-01-05"), entry("rescreen", "2026-02-10")]}
    assert targets(follow(m, rec, "2026-02-11"), "labs") == ["2026-01-12", "2026-02-17"]


def crossover_map() -> dict:
    return mk(inputs=[event("randomized"), {"id": "sequence", "kind": "INPUT-EXTERNAL", "name": "Sequence",
                                            "valueType": "choice", "choices": ["AB", "BA"],
                                            "fields": {"value": {"valueType": "choice", "choices": ["AB", "BA"]}},
                                            "dates": ["effective"],
                                            # the IWRS assigns it; the coordinator enters it in the app
                                            "recordedBy": ["crc"]}],
              lanes=[{"id": "xover", "kind": "SEQUENCE", "start": at_event("randomized"),
                      "assignment": {"input": "sequence"}, "gap": days(14),
                      "orders": {"AB": ["period_a", "period_b"], "BA": ["period_b", "period_a"]}},
                     {"id": "period_a", "kind": "PERIOD", "duration": days(28),
                      "start": {"kind": "ANCHOR-SEQUENCE", "sequence": "xover", "lane": "period_a"}},
                     {"id": "period_b", "kind": "PERIOD", "duration": days(28),
                      "start": {"kind": "ANCHOR-SEQUENCE", "sequence": "xover", "lane": "period_b"}}],
              steps=[{"id": "a_dose", "kind": "DOSE", "lane": "period_a", "timing": {"anchor": lane_start("period_a")}},
                     {"id": "b_dose", "kind": "DOSE", "lane": "period_b", "timing": {"anchor": lane_start("period_b")}}])


def test_crossover_order_with_washout():
    m = ok(crossover_map())
    rec = {"entries": [entry("randomized", "2026-03-02"), entry("sequence", "2026-03-02", value="BA")]}
    o = occ(follow(m, rec, "2026-03-02"))
    # BA: B first on 2 Mar, ends 2 Mar + 28 = 30 Mar; A starts after 14 days' washout: 13 Apr.
    assert o["b_dose#1"]["target"] == "2026-03-02" and o["a_dose#1"]["target"] == "2026-04-13"
    o = occ(follow(m, {"entries": [entry("randomized", "2026-03-02")]}, "2026-03-02"))
    assert o["a_dose#1"]["needs"] == ["sequence not recorded yet"]


def test_join_starts_follow_up_when_both_treatments_end():
    m = ok(mk(inputs=[event("d1")],
              lanes=[{"id": "ta", "kind": "PARALLEL", "start": at_event("d1"), "duration": days(30)},
                     {"id": "tb", "kind": "PARALLEL", "start": at_event("d1"), "duration": days(45)},
                     {"id": "fu", "kind": "PERIOD", "start": {"kind": "JOIN", "lanes": ["ta", "tb"]}}],
              steps=[{"id": "fu_visit", "kind": "VISIT", "lane": "fu", "timing": {"anchor": lane_start("fu"),
                                                                                "offset": days(7)}}]))
    # Ends 31 Jan and 15 Feb; both done on 15 Feb; + 7 = 22 Feb.
    assert targets(follow(m, {"entries": [entry("d1", "2026-01-01")]}, "2026-01-01"), "fu_visit") == ["2026-02-22"]


# ----- arrows -----

def visits_map(arrows: list, extra_steps: list | None = None, inputs: list | None = None, **extra) -> dict:
    return mk(inputs=[event("d1"), *(inputs or [])], arrows=arrows,
              lanes=[{"id": "t", "kind": "PERIOD", "start": at_event("d1")}],
              steps=[{"id": "visit", "kind": "VISIT", "lane": "t",
                      "timing": {"anchor": lane_start("t"), "repeat": {"kind": "REPEAT-EVERY", "every": days(28),
                                                                         "count": 4}}}, *(extra_steps or [])], **extra)


PHONE = {"id": "phone_visit", "kind": "CONTACT", "activation": "arrow", "timing": {"anchor": {"kind": "ANCHOR-TRIGGER"}}}


def test_substitute_the_next_clinic_visit_with_a_phone_visit():
    m = ok(visits_map([{"id": "a_phone", "kind": "SUBSTITUTE", "from": {"input": "cannot_travel"},
                        "to": {"step": "visit"}, "with": {"step": "phone_visit"}, "targets": "next"}],
                      [PHONE], [event("cannot_travel")]))
    result = follow(m, {"entries": [entry("d1", "2026-01-05"), entry("cannot_travel", "2026-02-20")]}, "2026-02-21")
    o = occ(result)
    # Visits 5 Jan, 2 Feb, 2 Mar, 30 Mar. The next after 20 Feb is 2 Mar: done by phone instead.
    assert o["visit#3"]["status"] == "substituted" and o["visit#4"]["status"] == "upcoming"
    assert targets(result, "phone_visit") == ["2026-03-02"]


def test_move_all_future_visits_by_a_week():
    m = ok(visits_map([{"id": "a_move", "kind": "MOVE", "from": {"input": "site_closed"}, "to": {"step": "visit"},
                        "by": days(7)}], inputs=[event("site_closed")]))
    result = follow(m, {"entries": [entry("d1", "2026-01-05"), entry("site_closed", "2026-03-01")]}, "2026-03-01")
    assert targets(result, "visit") == ["2026-01-05", "2026-02-02", "2026-03-09", "2026-04-06"]


def test_precedence_decides_between_a_stop_and_a_move():
    arrows = [{"id": "a_move", "kind": "MOVE", "from": {"input": "ev"}, "to": {"step": "visit"}, "by": days(7)},
              {"id": "a_stop", "kind": "STOP", "from": {"input": "ev"}, "to": {"step": "visit"}}]
    rec = {"entries": [entry("d1", "2026-01-05"), entry("ev", "2026-02-20")]}
    plain = visits_map(arrows, inputs=[event("ev")])
    o = occ(follow(ok(plain), rec, "2026-02-21"))
    assert o["visit#3"]["status"] == "cancelled" and "no precedence" in o["visit#3"]["warnings"][0]
    winner = visits_map(arrows, inputs=[event("ev")], precedence=[{"winner": "a_move", "over": ["a_stop"]}])
    o = occ(follow(ok(winner), rec, "2026-02-21"))
    assert o["visit#3"]["target"] == "2026-03-09" and o["visit#3"]["status"] == "upcoming"
    pending = visits_map(arrows, inputs=[event("ev")], precedence=[{"pending": "Q7", "between": ["a_move", "a_stop"]}],
                         questions=[{"id": "Q7", "text": "Which applies: the move or the stop?"}])
    o = occ(follow(ok(pending), rec, "2026-02-21"))
    assert "reviewer question Q7" in o["visit#3"]["needs"]


def test_switch_to_rescue_on_progression():
    m = ok(mk(inputs=[event("d1"), event("progression")],
              lanes=[{"id": "control", "kind": "ARM", "start": at_event("d1")},
                     {"id": "rescue", "kind": "ARM", "start": {"kind": "ANCHOR-ARROW", "arrow": "a_switch"}}],
              steps=[{"id": "ctrl", "kind": "VISIT", "lane": "control",
                      "timing": {"anchor": lane_start("control"),
                                 "repeat": {"kind": "REPEAT-EVERY", "every": days(14), "count": 6}}},
                     {"id": "resc", "kind": "VISIT", "lane": "rescue",
                      "timing": {"anchor": lane_start("rescue"),
                                 "repeat": {"kind": "REPEAT-EVERY", "every": days(7), "count": 3}}}],
              arrows=[{"id": "a_switch", "kind": "SWITCH", "from": {"input": "progression"},
                       "leave": {"lane": "control"}, "to": {"lane": "rescue"}}]))
    before = follow(m, {"entries": [entry("d1", "2026-01-05")]}, "2026-01-06")
    assert targets(before, "resc") == [] and next(l for l in before["lanes"] if l["lane"] == "rescue")["status"] == \
        "inactive"
    after = follow(m, {"entries": [entry("d1", "2026-01-05"), entry("progression", "2026-02-01")]}, "2026-02-02")
    o = occ(after)
    # Control: 5 Jan, 19 Jan, then 2 Feb is after the switch on 1 Feb. Rescue: 1, 8 and 15 Feb.
    assert o["ctrl#3"]["status"] == "cancelled" and targets(after, "resc") == ["2026-02-01", "2026-02-08",
                                                                              "2026-02-15"]


def test_end_of_participation_keeps_safety_follow_up():
    m = ok(mk(inputs=[event("d1"), event("withdrawal")],
              lanes=[{"id": "treatment", "kind": "PERIOD", "start": at_event("d1")},
                     {"id": "safety", "kind": "PERIOD", "start": at_event("d1")}],
              steps=[{"id": "tv", "kind": "VISIT", "lane": "treatment",
                      "timing": {"anchor": lane_start("treatment"),
                                 "repeat": {"kind": "REPEAT-EVERY", "every": days(14), "count": 6}}},
                     {"id": "sv", "kind": "VISIT", "lane": "safety",
                      "timing": {"anchor": lane_start("safety"), "offset": days(30),
                                 "repeat": {"kind": "REPEAT-EVERY", "every": days(30), "count": 3}}},
                     {"id": "end", "kind": "END", "activation": "arrow", "ends": "all", "keeps": ["safety"],
                      "timing": {"anchor": {"kind": "ANCHOR-TRIGGER"}}}],
              arrows=[{"id": "a_withdraw", "kind": "ADD", "from": {"input": "withdrawal"}, "to": {"step": "end"}}]))
    result = follow(m, {"entries": [entry("d1", "2026-01-05"), entry("withdrawal", "2026-02-10")]}, "2026-02-11")
    o = occ(result)
    # Treatment 5 Jan, 19 Jan, 2 Feb; 16 Feb is after the withdrawal on 10 Feb.
    assert o["tv#4"]["status"] == "cancelled" and "tv#5" not in o
    # Safety continues: 4 Feb, 6 Mar, 5 Apr.
    assert targets(result, "sv") == ["2026-02-04", "2026-03-06", "2026-04-05"]


def test_an_action_needing_approval_waits_for_it():
    asks = [{"id": "committee", "kind": "ASK-COMMITTEE", "text": "Does the committee approve escalation? (the "
             "investigator enters the committee's decision)", "answer": {"valueType": "choice", "choices": ["yes", "no"]},
             "roles": ["pi"]}]
    arrow = {"id": "a_escalate", "kind": "ADD", "from": {"input": "proposed"}, "to": {"step": "extra"},
             "needsApproval": {"ask": "committee", "approve": ["yes"]}}
    m = added_map(arrow, [event("proposed")], 7)
    m["asks"] = [{**a, "source": SRC} for a in asks]
    ok(m)
    rec = {"entries": [entry("proposed", "2026-03-01")]}
    result = follow(m, rec, "2026-03-02")
    assert targets(result, "extra") == [] and result["pendingApprovals"][0]["ask"] == "committee"
    rec["answers"] = [{"ask": "committee", "value": "yes", "date": "2026-03-05", "by": "sponsor"}]
    assert targets(follow(m, rec, "2026-03-06"), "extra") == ["2026-03-12"]  # effective on approval: 5 Mar + 7
    rec["answers"][0]["value"] = "no"
    assert targets(follow(m, rec, "2026-03-06"), "extra") == []


# ----- records and runtime rules -----

def test_a_participant_on_another_protocol_version_is_refused():
    m = visits_map([])
    result = follow(m, {"protocolVersion": "2", "entries": [entry("d1", "2026-01-05")]}, "2026-01-06")
    assert "version 2" in result["error"]


def test_a_booking_outside_the_window_is_flagged():
    m = mk(inputs=[event("d1")], lanes=[{"id": "t", "kind": "PERIOD", "start": at_event("d1")}],
           steps=[{"id": "v", "kind": "VISIT", "lane": "t",
                   "timing": {"anchor": lane_start("t"), "offset": days(14),
                              "window": {"kind": "WINDOW", "before": {"days": 2}, "after": {"days": 2}}}}])
    rec = {"entries": [entry("d1", "2026-03-01")], "bookings": [{"key": "v#1", "date": "2026-03-20"}]}
    o = occ(follow(ok(m), rec, "2026-03-02"))
    assert o["v#1"]["booked"] == "2026-03-20" and o["v#1"]["target"] == "2026-03-15"  # booking never moves the plan
    assert "outside the window" in o["v#1"]["warnings"][0]


def test_a_rule_created_at_runtime_is_used_at_once_and_marked_for_confirmation():
    arrow = {"id": "a_new", "kind": "ADD", "from": {"input": "unexpected"}, "to": {"step": "extra"},
             "origin": "runtime"}
    m = added_map(arrow, [event("unexpected")], 1)
    assert "runtime_rule_unconfirmed" in {p.code for p in check_map(m) if not p.blocking}
    o = occ(follow(m, {"entries": [entry("unexpected", "2026-04-01")]}, "2026-04-01"))
    added = next(v for v in o.values() if v["step"] == "extra")
    assert added["target"] == "2026-04-02"  # no waiting
    m["arrows"][0]["confirmed"] = True
    assert "toConfirm" not in next(v for v in occ(follow(m, {"entries": [entry("unexpected", "2026-04-01")]},
                                                         "2026-04-01")).values() if v["step"] == "extra")


def test_a_runtime_step_is_marked_too():
    m = added_map({"id": "a_new", "kind": "ADD", "from": {"input": "unexpected"}, "to": {"step": "extra"}},
                  [event("unexpected")], 1)
    m["steps"][0]["origin"] = "runtime"
    added = next(v for v in occ(follow(m, {"entries": [entry("unexpected", "2026-04-01")]}, "2026-04-01")).values()
                 if v["step"] == "extra")
    assert added["toConfirm"] == ["extra"]


def test_required_inputs_list_study_inputs():
    m = mk(inputs=[event("d1"), event("closed", scope="study")], lanes=[], steps=[])
    req = required_inputs(m)
    assert [i["id"] for i in req["inputs"]] == ["d1", "participation_ended"]  # built in (2026-11-30)
    assert [i["id"] for i in req["studyInputs"]] == ["closed"]
