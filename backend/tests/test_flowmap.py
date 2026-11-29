"""Flow map core (app/flowmap): keywords, Python date arithmetic, the checker, required inputs and the follower.

Every expected date below was worked out by hand first (the working is in the comments).
"""

import copy
import json
from datetime import date
from pathlib import Path

import pytest

from app.flowmap import KEYWORDS, check_map, follow, required_inputs
from app.flowmap import timing as T

EXAMPLES = Path(__file__).resolve().parents[1] / "app" / "flowmap" / "examples"


def load(name: str) -> dict:
    return json.loads((EXAMPLES / name).read_text(encoding="utf-8"))


def by_key(result: dict) -> dict:
    return {o["key"]: o for o in result["occurrences"]}


# ----- timing -----

def test_calendar_months_follow_the_month_end_rule():
    assert T.add_months(date(2026, 1, 15), 3, None) == date(2026, 4, 15)
    assert T.add_months(date(2028, 1, 31), 1, "last_day_of_month") == date(2028, 2, 29)  # 2028 is a leap year
    assert T.add_months(date(2027, 1, 31), 1, "first_day_of_next_month") == date(2027, 3, 1)
    assert T.is_unknown(T.add_months(date(2027, 1, 31), 1, None))  # never guessed


def test_elapsed_hours_count_a_daylight_saving_change_in_the_site_time_zone():
    cal = T.Calendar.build(site={"timezone": "Europe/London"})
    start = T.parse_point("2026-03-28T12:00", cal)  # UK clocks go forward at 01:00 UTC on 29 March 2026
    assert T.iso(T.add_elapsed(start, 24)) == "2026-03-29T13:00+01:00"  # 24 real hours
    assert T.iso(T.add_days(start, 1)) == "2026-03-29T12:00+01:00"  # 1 calendar day keeps the clock reading
    assert T.is_unknown(T.add_elapsed(date(2026, 3, 28), 24))  # a date has no time of day


def test_no_time_zone_is_assumed():
    cal = T.Calendar.build()  # neither the protocol nor the site states one
    assert T.add_elapsed(T.parse_point("2026-03-28T12:00", cal), 24) == T.unknown("site time zone")
    # A recorded time with an explicit offset needs no zone.
    assert T.iso(T.add_elapsed(T.parse_point("2026-03-28T12:00+05:30", cal), 24)) == "2026-03-29T12:00+05:30"


def test_plain_days_never_skip_weekends_or_holidays():
    friday = date(2026, 12, 18)
    assert friday.weekday() == 4
    assert T.shift(friday, {"kind": "OFFSET-DAYS", "days": 1}, T.Calendar.build()) == date(2026, 12, 19)  # Saturday


def test_business_days_use_the_stated_working_days_and_skip_holidays_only_if_stated():
    friday = date(2026, 12, 18)
    span = {"kind": "OFFSET-BUSINESS", "days": 3}
    # Nobody said which days are working days: unknown, not Monday to Friday by default.
    assert T.shift(friday, span, T.Calendar.build()) == T.unknown("working days (protocol or site setting)")
    mon_fri = ["mon", "tue", "wed", "thu", "fri"]
    # Working days from the site, holidays not mentioned by the protocol: Mon 21 counts. Mon 21 (1), Tue 22 (2),
    # Wed 23 (3).
    assert T.shift(friday, span, T.Calendar.build(site={"workingDays": mon_fri, "holidays": ["2026-12-21"]})) \
        == date(2026, 12, 23)
    # The protocol says holidays are skipped and the site lists 21 Dec: Tue 22 (1), Wed 23 (2), Thu 24 (3).
    skip = {"holidays": {"value": "site", "source": {"page": 4, "quote": "excluding public holidays"}}}
    cal = T.Calendar.build(skip, {"workingDays": mon_fri, "holidays": ["2026-12-21"]})
    assert T.shift(friday, span, cal) == date(2026, 12, 24)
    # The protocol skips holidays but the site has no list yet: unknown.
    assert T.is_unknown(T.shift(friday, span, T.Calendar.build(skip, {"workingDays": mon_fri})))
    # A site whose weekend is Friday and Saturday: Sun 20 (1), Mon 21 (2), Tue 22 (3).
    sun_thu = ["sun", "mon", "tue", "wed", "thu"]
    assert T.shift(friday, span, T.Calendar.build(site={"workingDays": sun_thu})) == date(2026, 12, 22)


def test_a_month_is_what_the_protocol_says_it_is():
    span = {"kind": "OFFSET-MONTHS", "months": 3}
    assert T.shift(date(2026, 1, 1), span, T.Calendar.build()) == date(2026, 4, 1)  # calendar months, as written
    # The protocol defines a month as 28 days: 1 Jan + 84 = 26 Mar (30 to 31 Jan, 28 Feb, 26 Mar).
    month28 = {"monthLength": {"value": {"days": 28}, "source": {"page": 9, "quote": "1 month = 28 days"}}}
    assert T.shift(date(2026, 1, 1), span, T.Calendar.build(month28)) == date(2026, 3, 26)
    # The month-end rule comes from the protocol's conventions too.
    rule = {"monthEnd": {"value": "last_day_of_month", "source": {"page": 9, "quote": "the last day of the month"}}}
    assert T.shift(date(2026, 1, 31), {"kind": "OFFSET-MONTHS", "months": 1}, T.Calendar.build(rule)) \
        == date(2026, 2, 28)


def test_study_day_numbering():
    assert T.study_day_offset(1, "day1") == 0
    assert T.study_day_offset(14, "day1") == 13
    assert T.study_day_offset(-1, "day1") == -1  # no Day 0: Day -1 is the day before Day 1
    assert T.study_day_offset(14, "day0") == 14
    assert T.is_unknown(T.study_day_offset(0, "day1"))
    assert T.is_unknown(T.study_day_offset(5, None))  # the numbering must be stated


# ----- keywords and checker -----

def test_registry_has_the_whole_vocabulary_and_runs_all_of_it():
    assert len(KEYWORDS) >= 87
    assert all(k.implemented for k in KEYWORDS.values())


def test_a_keyword_that_is_not_built_blocks_the_map(monkeypatch):
    from app.flowmap import keywords
    monkeypatch.setitem(keywords.KEYWORDS, "SUBSTITUTE",
                        keywords.Keyword("SUBSTITUTE", "arrows", ("arrow",), implemented=False))
    m = load("followup_calls.map.json")
    m["arrows"].append({"id": "a_swap", "kind": "SUBSTITUTE", "from": {"input": "last_dose"},
                        "to": {"step": "fu_call"}, "with": {"step": "fu_call"}, "source": {"page": 1, "quote": "x"}})
    assert "not_built_yet" in {p.code for p in check_map(m, run_engine=False)}


@pytest.mark.parametrize("name", ["followup_calls.map.json", "cycles_toxicity.map.json"])
def test_example_maps_pass_the_checker(name):
    assert [p.as_dict() for p in check_map(load(name))] == []


def test_checker_reports_what_would_break_a_schedule():
    m = load("followup_calls.map.json")
    m["steps"][0]["source"] = {}
    m["steps"][1]["timing"]["offset"] = {"kind": "OFFSET-MOON", "days": 1}
    m["arrows"][0]["from"] = {"input": "nobody_records_this"}
    m["arrows"].append({"id": "a_swap", "kind": "SUBSTITUTE", "from": {"input": "last_dose"},
                        "to": {"step": "fu_call"}, "source": {"page": 1, "quote": "x"}})  # no 'with'
    m["steps"].append({"id": "orphan", "kind": "VISIT", "activation": "arrow", "name": "Never started",
                       "timing": {"anchor": {"kind": "ANCHOR-TRIGGER"}}, "source": {"page": 1, "quote": "x"}})
    m["steps"].append({"id": "endless", "kind": "VISIT", "lane": "ltfu",
                       "timing": {"anchor": {"kind": "ANCHOR-LANE-START", "lane": "ltfu"},
                                  "repeat": {"every": {"kind": "OFFSET-DAYS", "days": 7}},
                                  "window": {"kind": "WINDOW", "pending": "Q9"}},
                       "source": {"page": 1, "quote": "x"}})
    codes = {p.code for p in check_map(m, run_engine=False)}
    assert {"missing_source", "unknown_keyword", "unknown_reference", "substitute_without_replacement",
            "unreachable", "repeat_without_end", "pending_without_question"} <= codes


def test_required_inputs_say_who_records_what_and_why():
    req = required_inputs(load("cycles_toxicity.map.json"))
    inputs = {i["id"]: i for i in req["inputs"]}
    assert list(inputs) == ["c1d1", "ae", "tox_assessment", "sae"]
    assert inputs["ae"]["neededBy"] == ["a_hold"] and inputs["ae"]["fields"] == {"grade": {"valueType": "number"}}
    assert inputs["tox_assessment"]["neededBy"] == ["a_hold"]
    assert inputs["sae"]["dates"] == ["onset", "awareness"] and inputs["sae"]["neededBy"] == ["sae_report"]
    assert inputs["c1d1"]["neededBy"] == ["treatment"]
    assert {s["step"] for s in req["stepRecording"]} == {"dose", "sae_report", "safety_visit", "survival_call"}
    # The SAE deadline counts hours, so the site must set its time zone.
    assert [s["setting"] for s in req["siteSettings"]] == ["timezone"]


def test_checker_wants_every_convention_quoted_and_valid():
    m = load("cycles_toxicity.map.json")
    m["conventions"]["monthLength"] = {"value": {"days": 0}, "source": {"page": 3, "quote": "x"}}
    m["conventions"]["workingDays"] = {"value": ["mon", "fri"]}
    m["conventions"]["weekStart"] = {"value": "mon"}
    codes = [(p.code, p.where) for p in check_map(m, run_engine=False)]
    assert ("bad_convention", "conventions.monthLength") in codes
    assert ("missing_source", "conventions.workingDays") in codes
    assert ("unknown_convention", "conventions.weekStart") in codes
    del m["conventions"]["dayNumbering"]
    assert "convention_missing" in {p.code for p in check_map(m, run_engine=False)}  # Day 1: Day 0 or Day 1?


# ----- follower: the owner's follow-up call example -----

FU_RECORD = {
    "entries": [{"id": "e1", "input": "last_dose", "dates": {"effective": "2026-01-10"}},
                {"id": "e2", "input": "contact_withdrawn", "dates": {"effective": "2026-09-01"}}],
    "steps": [{"key": "safety_visit#1", "status": "done", "date": "2026-02-11"},
              {"key": "fu_call#1", "status": "done", "date": "2026-05-08"}],
}


def test_calls_count_from_the_previous_actual_call_and_stop_when_contact_is_withdrawn():
    occ = by_key(follow(load("followup_calls.map.json"), FU_RECORD, "2026-09-15"))
    # Safety visit: 10 Jan + 30 = 9 Feb, window 2-16 Feb; done 11 Feb.
    assert occ["safety_visit#1"]["target"] == "2026-02-09" and occ["safety_visit#1"]["status"] == "done"
    # Call 1: actual safety visit 11 Feb + 84 = 6 May (17 left in Feb, 31 Mar, 30 Apr, 6 May).
    assert occ["fu_call#1"]["target"] == "2026-05-06" and occ["fu_call#1"]["actual"] == "2026-05-08"
    # Call 2: actual call 1 on 8 May + 84 = 31 Jul; not recorded by 15 Sep, so overdue.
    assert occ["fu_call#2"]["target"] == "2026-07-31" and occ["fu_call#2"]["status"] == "overdue"
    # Call 3: 31 Jul + 84 = 23 Oct, after the withdrawal on 1 Sep, so cancelled, and nothing after it.
    assert occ["fu_call#3"]["target"] == "2026-10-23" and occ["fu_call#3"]["status"] == "cancelled"
    assert occ["fu_call#3"]["because"][0]["arrow"] == "a_stop_calls"
    assert "fu_call#4" not in occ
    assert occ["fu_call#2"]["windowPending"] == "Q1"


def test_open_ended_calls_show_six_ahead_projected_from_the_planned_safety_visit():
    record = {"entries": [FU_RECORD["entries"][0]]}
    result = follow(load("followup_calls.map.json"), record, "2026-05-01")
    calls = [o for o in result["occurrences"] if o["step"] == "fu_call"]
    # Safety visit not done: planned 9 Feb, so call 1 = 9 Feb + 84 = 4 May, then +84 each.
    assert [c["target"] for c in calls] == ["2026-05-04", "2026-07-27", "2026-10-19", "2027-01-11", "2027-04-05",
                                            "2027-06-28"]
    assert all(c["projected"] for c in calls)
    assert by_key(result)["safety_visit#1"]["status"] == "overdue"  # window ended 16 Feb
    q2 = next(q for q in result["reviewerQuestions"] if q["id"] == "Q2")
    assert q2["affectsThisSchedule"]


# ----- follower: 21-day cycles with a toxicity hold -----

def cycles_record(*extra_entries, steps=True):
    entries = [{"id": "d1", "input": "c1d1", "dates": {"effective": "2026-01-05"}},
               {"id": "ae1", "input": "ae", "dates": {"onset": "2026-02-10"}, "fields": {"grade": 3}},
               *extra_entries]
    statuses = [{"key": "dose#c1", "status": "done", "date": "2026-01-05"},
                {"key": "dose#c2", "status": "done", "date": "2026-01-27"}] if steps else []
    return {"entries": entries, "steps": statuses}


RECOVERED = {"id": "t1", "input": "tox_assessment", "dates": {"effective": "2026-02-24"}, "fields": {"grade": 1}}


def test_hold_then_resume_delays_the_cycle_and_lowers_the_dose():
    result = follow(load("cycles_toxicity.map.json"), cycles_record(RECOVERED), "2026-02-25")
    occ = by_key(result)
    # C1 5 Jan (done). C2 5 Jan + 21 = 26 Jan (done 27 Jan). C3 planned 27 Jan + 21 = 17 Feb, inside the hold
    # (10 Feb to 24 Feb), so delayed to 24 Feb. Then 24 Feb + 21 = 17 Mar, 7 Apr, 28 Apr.
    assert [occ[f"dose#c{k}"]["target"] for k in range(1, 7)] == [
        "2026-01-05", "2026-01-26", "2026-02-24", "2026-03-17", "2026-04-07", "2026-04-28"]
    assert [occ[f"dose#c{k}"]["dose"] for k in range(1, 7)] == ["100 mg", "100 mg"] + ["75 mg"] * 4
    assert occ["dose#c3"]["status"] == "due"  # window 22-26 Feb includes 25 Feb
    assert "delayed from 2026-02-17 to 2026-02-24" in occ["dose#c3"]["because"][0]["effect"]
    assert occ["dose#c4"]["projected"] and not occ["dose#c2"]["projected"]
    # Safety visit: last dose (C6, planned 28 Apr) + 30 = 28 May, window 21 May - 4 Jun; projected.
    assert (occ["safety_visit#1"]["target"], occ["safety_visit#1"]["earliest"], occ["safety_visit#1"]["latest"]) \
        == ("2026-05-28", "2026-05-21", "2026-06-04")
    # Survival calls on a fixed grid from 28 May: 20 Aug, 12 Nov, 4 Feb 2027, 29 Apr 2027 (4 shown ahead).
    assert [occ[f"survival_call#{n}"]["target"] for n in range(1, 5)] == [
        "2026-08-20", "2026-11-12", "2027-02-04", "2027-04-29"]
    assert result["holds"][0]["outcome"] == "resumed"


def test_a_delayed_cycle_that_was_given_keeps_its_delayed_plan_and_its_reduced_dose():
    record = cycles_record(RECOVERED)
    record["steps"].append({"key": "dose#c3", "status": "done", "date": "2026-02-25"})
    occ = by_key(follow(load("cycles_toxicity.map.json"), record, "2026-03-05"))
    # Planned 17 Feb, inside the hold (10-24 Feb): the plan moves to 24 Feb; it was given on 25 Feb, after the resume
    # on 24 Feb, so at the lower level. Cycle 4 counts from the actual date: 25 Feb + 21 = 18 Mar.
    assert (occ["dose#c3"]["target"], occ["dose#c3"]["actual"], occ["dose#c3"]["dose"]) == \
        ("2026-02-24", "2026-02-25", "75 mg")
    assert occ["dose#c4"]["target"] == "2026-03-18"


def test_hold_not_resumed_within_21_days_stops_treatment():
    not_recovered = {**RECOVERED, "fields": {"grade": 2}}
    result = follow(load("cycles_toxicity.map.json"), cycles_record(not_recovered), "2026-03-05")
    occ = by_key(result)
    # Held from 10 Feb; limit 10 Feb + 21 = 3 Mar; nothing with grade <= 1 by then, so treatment stops on 3 Mar.
    assert occ["dose#c3"]["status"] == "cancelled" and "dose#c4" not in occ
    assert result["holds"][0]["outcome"] == "exceeded"
    assert result["holds"][0]["basis"] == "no qualifying tox_assessment recorded by 2026-03-03"
    # Safety visit counts from the last dose actually given: C2 on 27 Jan + 30 = 26 Feb, window 19 Feb - 5 Mar.
    assert occ["safety_visit#1"]["target"] == "2026-02-26" and occ["safety_visit#1"]["status"] == "due"
    assert not occ["safety_visit#1"]["projected"]


def test_a_hold_still_waiting_shows_what_it_needs():
    occ = by_key(follow(load("cycles_toxicity.map.json"), cycles_record(), "2026-02-20"))
    assert occ["dose#c3"]["status"] == "on_hold"
    assert occ["dose#c3"]["needs"] == ["tox_assessment meeting the resume condition",
                                       "by 2026-03-03, or treatment stops"]


def test_an_unstated_resume_policy_becomes_a_reviewer_question():
    m = load("cycles_toxicity.map.json")
    m["arrows"][0]["onResume"] = {"pending": "Q5"}
    m["questions"].append({"id": "Q5", "text": "Are doses missed during a hold skipped, or is the cycle delayed?"})
    assert not [p for p in check_map(m) if p.blocking]
    result = follow(m, cycles_record(RECOVERED), "2026-02-25")
    occ = by_key(result)
    assert occ["dose#c3"]["status"] == "on_hold" and occ["dose#c3"]["needs"] == ["reviewer question Q5"]
    assert next(q for q in result["reviewerQuestions"] if q["id"] == "Q5")["affectsThisSchedule"]


def test_sae_report_is_due_24_hours_after_awareness_and_waits_for_a_missing_time():
    sae1 = {"id": "sae1", "input": "sae", "dates": {"onset": "2026-02-10", "awareness": "2026-02-11T09:30"}}
    sae2 = {"id": "sae2", "input": "sae", "dates": {"onset": "2026-02-20", "awareness": "2026-02-21"}}
    record = cycles_record(RECOVERED, sae1, sae2)
    record["steps"].append({"key": "sae_report#e:sae1", "status": "done", "date": "2026-02-11T15:00"})
    site = {"timezone": "Europe/London"}
    occ = by_key(follow(load("cycles_toxicity.map.json"), record, "2026-02-25", site))
    assert occ["sae_report#e:sae1"]["latest"] == "2026-02-12T09:30+00:00"  # 11 Feb 09:30 + 24 h (GMT in February)
    assert occ["sae_report#e:sae1"]["status"] == "done"
    assert occ["sae_report#e:sae2"]["status"] == "waiting" and occ["sae_report#e:sae2"]["needs"] == ["time of day"]
    # Without the site's time zone the deadline is not guessed.
    occ = by_key(follow(load("cycles_toxicity.map.json"), record, "2026-02-25"))
    assert occ["sae_report#e:sae1"]["status"] == "done" and occ["sae_report#e:sae1"]["needs"] == ["site time zone"]


def test_a_correction_replaces_the_entry_it_supersedes():
    corrected = {"id": "ae1b", "input": "ae", "dates": {"onset": "2026-02-10"}, "fields": {"grade": 2},
                 "supersedes": "ae1", "reason": "grade entered wrongly"}
    result = follow(load("cycles_toxicity.map.json"), cycles_record(corrected), "2026-02-25")
    occ = by_key(result)
    assert result["holds"] == [] and occ["dose#c3"]["target"] == "2026-02-17" and occ["dose#c3"]["dose"] == "100 mg"
    assert result["corrections"] == [{"entry": "ae1", "replacedBy": "ae1b", "reason": "grade entered wrongly"}]


def test_nothing_is_dated_before_day_1_is_known():
    record = {"entries": []}
    occ = by_key(follow(load("cycles_toxicity.map.json"), record, "2026-01-01"))
    assert occ["dose#c1"]["status"] == "waiting" and occ["dose#c1"]["needs"] == ["c1d1 not recorded yet"]
    assert "dose#c2" not in occ


def test_the_same_inputs_always_give_the_same_schedule():
    m = load("cycles_toxicity.map.json")
    record = cycles_record(RECOVERED)
    first = follow(m, copy.deepcopy(record), "2026-02-25")
    assert follow(m, copy.deepcopy(record), "2026-02-25") == first


# ----- cycles until an event, and conditions on inputs recorded more than once (2026-11-28 offline-run debug) -----

SRC = {"page": 1, "quote": "Treatment continues in 21-day cycles until disease progression."}


def _input(iid, **more):
    return {"id": iid, "kind": "INPUT-EVENT", "name": iid, "dates": ["effective"], "recordedBy": ["crc"],
            "source": SRC, **more}


def until_map(**repeat):
    return {
        "protocol": {"id": "T-UNTIL", "title": "until progression", "version": "1"},
        "inputs": [_input("c1d1"), _input("progression"),
                   _input("ffr", repeatable=True, fields={"value": {"valueType": "number"}})],
        "lanes": [
            {"id": "treatment", "kind": "CYCLE", "name": "Treatment", "source": SRC, "startStep": "dose",
             "start": {"kind": "ANCHOR-EVENT", "input": "c1d1"}, "showAhead": 3,
             "repeat": {"every": {"kind": "OFFSET-DAYS", "days": 21}, "basis": "previous_actual", **repeat}},
            {"id": "safety", "kind": "PERIOD", "name": "Safety", "source": SRC,
             "start": {"kind": "ANCHOR-LANE-END", "lane": "treatment"}},
        ],
        "steps": [
            {"id": "dose", "kind": "VISIT", "name": "Dose", "lane": "treatment", "source": SRC,
             "timing": {"anchor": {"kind": "ANCHOR-LANE-START", "lane": "treatment"}}},
            {"id": "safety_visit", "kind": "VISIT", "name": "Safety visit", "lane": "safety", "source": SRC,
             "timing": {"anchor": {"kind": "ANCHOR-LANE-START", "lane": "safety"},
                        "offset": {"kind": "OFFSET-DAYS", "days": 30}}},
        ],
        "arrows": [], "questions": [],
    }


def _entry(iid, day, eid=None, **fields):
    return {"id": eid or iid, "input": iid, "dates": {"effective": day}, "fields": fields}


FOUR_GIVEN = [{"key": f"dose#c{k}", "status": "done", "date": d}
              for k, d in enumerate(["2026-01-05", "2026-01-26", "2026-02-16", "2026-03-09"], 1)]


def test_cycles_until_progression_are_a_stated_end_not_a_blocker():
    assert not [p for p in check_map(until_map(until={"input": "progression"})) if p.blocking]
    # No count, no until, no question: still blocked (nothing is assumed).
    assert "repeat_without_end" in {p.code for p in check_map(until_map()) if p.blocking}


def test_open_ended_cycles_keep_going_after_show_ahead_cycles_were_given():
    # C1 5 Jan, then +21 from each given date: 26 Jan, 16 Feb, 9 Mar (all given). showAhead 3 counts cycles still to
    # come: 30 Mar, 20 Apr, 11 May. Before the fix the lane stopped at C3 whatever had been given.
    result = follow(until_map(until={"input": "progression"}),
                    {"entries": [_entry("c1d1", "2026-01-05")], "steps": FOUR_GIVEN}, "2026-03-20")
    occ = by_key(result)
    assert [occ[f"dose#c{k}"]["target"] for k in range(5, 8)] == ["2026-03-30", "2026-04-20", "2026-05-11"]
    assert "dose#c8" not in occ


def test_no_cycle_starts_after_progression_and_follow_up_counts_from_it():
    # Progression 1 Apr: C5 (30 Mar) is before it and stays; C6 (20 Apr) never starts. The treatment lane ends on
    # 1 Apr, so the safety visit is 1 Apr + 30 = 1 May.
    record = {"entries": [_entry("c1d1", "2026-01-05"), _entry("progression", "2026-04-01")], "steps": FOUR_GIVEN}
    occ = by_key(follow(until_map(until={"input": "progression"}), record, "2026-04-02"))
    assert "dose#c5" in occ and "dose#c6" not in occ
    assert occ["safety_visit#1"]["target"] == "2026-05-01"
    # Before progression is recorded, the follow-up waits for it instead of guessing.
    early = by_key(follow(until_map(until={"input": "progression"}),
                          {"entries": [_entry("c1d1", "2026-01-05")], "steps": FOUR_GIVEN}, "2026-03-20"))
    assert early["safety_visit#1"]["target"] is None


def _lesion_map(which=None):
    m = until_map(until={"input": "progression"})
    cond = {"kind": "COMPARE", "input": "ffr", "field": "value", "op": "<=", "value": 0.8}
    if which:
        cond["which"] = which
    m["lanes"].append({"id": "pci", "kind": "PERIOD", "name": "Non-culprit PCI", "source": SRC,
                       "start": {"kind": "ANCHOR-EVENT", "input": "c1d1"}, "appliesTo": cond})
    m["steps"].append({"id": "pci_visit", "kind": "VISIT", "name": "PCI", "lane": "pci", "source": SRC,
                       "timing": {"anchor": {"kind": "ANCHOR-LANE-START", "lane": "pci"}}})
    return m


def test_a_condition_on_a_repeated_input_says_which_entries_it_reads():
    lesions = {"entries": [_entry("c1d1", "2026-01-05"), _entry("ffr", "2026-01-05", "l1", value=0.75),
                           _entry("ffr", "2026-01-05", "l2", value=0.85)]}
    status = lambda which: by_key(follow(_lesion_map(which), lesions, "2026-01-05"))["pci_visit#1"]["status"]
    assert status("any") != "not_applicable"  # one qualifying lesion is enough
    assert status("all") == "not_applicable"
    # Unsaid, it reads the latest lesion only, and the checker says so.
    assert status(None) == "not_applicable"
    assert ("latest_entry_only", "lanes.pci") in {(p.code, p.where) for p in check_map(_lesion_map())}
    assert "latest_entry_only" not in {p.code for p in check_map(_lesion_map("any"))}


# ----- guards that turn a silently wrong schedule into a visible problem (2026-11-28 detailed debug) -----

def _calls_after_visit(stop_calls_too=False):
    """F10 at day 30 of the safety lane; survival calls 6 months after the F10 that took place. Progression stops
    F10 (ChemoID's shape)."""
    m = until_map(until={"input": "progression"})
    m["lanes"].append({"id": "survival", "kind": "PERIOD", "name": "Survival", "source": SRC,
                       "start": {"kind": "ANCHOR-ACTUAL", "step": "safety_visit"}})
    m["steps"].append({"id": "call", "kind": "CONTACT", "name": "Survival call", "lane": "survival", "source": SRC,
                       "timing": {"anchor": {"kind": "ANCHOR-LANE-START", "lane": "survival"},
                                  "offset": {"kind": "OFFSET-MONTHS", "months": 6}}})
    m["arrows"].append({"id": "prog_stops_visit", "kind": "STOP", "from": {"input": "progression"},
                        "to": {"step": "safety_visit"}, "source": SRC})
    if stop_calls_too:
        m["arrows"].append({"id": "prog_stops_calls", "kind": "STOP", "from": {"input": "progression"},
                            "to": {"lane": "survival"}, "source": SRC})
    return m


def test_a_stop_that_removes_what_others_count_from_is_reported_and_asked_about():
    assert ("anchor_can_be_stopped", "lanes.survival") in {(p.code, p.where) for p in check_map(_calls_after_visit())}
    assert "anchor_can_be_stopped" not in {p.code for p in check_map(_calls_after_visit(stop_calls_too=True))}
    record = {"entries": [_entry("c1d1", "2026-01-05"), _entry("progression", "2026-04-01")], "steps": FOUR_GIVEN}
    result = follow(_calls_after_visit(), record, "2026-04-02")
    call = by_key(result)["call#1"]
    assert call["status"] == "waiting" and call["target"] is None
    # Not a silent wait: the study team is asked, in words.
    assert [c["reason"] for c in result["clarifications"]] == ["anchor_did_not_happen"]
    assert "safety_visit, which did not take place" in result["clarifications"][0]["question"]


def test_a_visit_dated_before_the_event_it_counts_from_is_reported():
    m = until_map(until={"input": "progression"})
    m["steps"].append({"id": "pre_labs", "kind": "PROCEDURE", "name": "Labs", "lane": "treatment", "source": SRC,
                       "timing": {"anchor": {"kind": "ANCHOR-EVENT", "input": "c1d1"},
                                  "offset": {"kind": "OFFSET-DAYS", "days": -1},
                                  "window": {"kind": "WINDOW", "before": {"days": 27}, "after": {"days": 0}}}})
    assert ("before_its_anchor", "steps.pre_labs") in {(p.code, p.where) for p in check_map(m)}


def test_a_number_its_quote_does_not_show_is_reported():
    def problems(quote, timing):
        m = until_map(until={"input": "progression"})
        m["steps"].append({"id": "v", "kind": "VISIT", "name": "V", "lane": "treatment",
                           "source": {"page": 1, "quote": quote}, "timing": {"anchor": {"kind": "ANCHOR-EVENT",
                                                                                        "input": "c1d1"}, **timing}})
        return [p.message for p in check_map(m) if p.code == "value_not_in_quote" and p.where == "steps.v"]

    week8 = {"offset": {"kind": "OFFSET-DAYS", "days": 56}, "window": {"before": {"days": 7}, "after": {"days": 7}}}
    assert problems("imaging every 8 weeks (+/- 7 days)", week8) == []
    assert problems("Days 1 to 5 of each cycle", {"offset": {"kind": "OFFSET-DAYS", "days": 2}}) == []
    assert problems("at 12-16 weeks after completion", {"offset": {"kind": "OFFSET-DAYS", "days": 84},
                                                        "window": {"before": {"days": 0}, "after": {"days": 28}}}) == []
    assert problems("followed annually", {"offset": {"kind": "OFFSET-MONTHS", "months": 12}}) == []
    # A table title or a sentence that stops before the number does not support it.
    assert problems("Table 9-2: Required Post Operative Follow-Up Schedule", {"offset": {"kind": "OFFSET-DAYS",
                                                                                         "days": 730}})
    fractions = {"repeat": {"kind": "REPEAT-EVERY", "every": {"kind": "OFFSET-DAYS", "days": 1}, "count": 30}}
    assert problems("treatment 5 days per week, in once daily fractions", fractions)
    assert problems("The total dose will be 60 Gy in 30 fractions.", fractions) == []
