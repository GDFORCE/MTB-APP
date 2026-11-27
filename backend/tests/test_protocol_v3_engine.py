"""Step 3 engine: v3 definition + participant record -> dates. Expected dates are worked out by hand."""

import copy
import json
from pathlib import Path

import pytest

from app.protocol_v3.engine import DefinitionNotReady, compute_schedule

ROOT = Path(__file__).resolve().parents[2]
SRC = ["e1"]


def CD(n): return {"kind": "calendar", "amount": n, "unit": "day", "calendar": "site"}
def CW(n): return {"kind": "calendar", "amount": n, "unit": "week", "calendar": "site"}
def H(n): return {"kind": "elapsed", "amount": n, "unit": "hour"}
def anchor(a): return {"kind": "anchor", "anchor": a}
def fact_time(f, sel="first", field="occurred"): return {"kind": "fact_time", "fact": f, "select": sel, "field": field}
def shift(t, s): return {"kind": "shift", "from": t, "by": s}
def lit(v): return {"kind": "literal", "value": v}
def once(target, early=None, late=None):
    timing = {"target": target, "windowStatus": "stated" if early is not None else "unstated"}
    if early is not None:
        timing["window"] = {"early": CD(early), "late": CD(late), "inclusive": True}
    return {"kind": "once", "timing": timing}
def repeat(first_target, step, count=None, basis="fixed_grid", **extra):
    r = {"basis": basis, "step": step, "count": count, "openEnded": count is None, "indexOrigin": 1}
    r.update(extra)
    return {"kind": "repeat", "first": {"target": first_target, "windowStatus": "unstated"}, "repeat": r}
def visit(label, schedule, **extra):
    a = {"label": label, "kind": "visit", "schedule": schedule, "source": SRC}
    a.update(extra)
    return a
def fact(label, value_type="event", **extra):
    f = {"label": label, "scope": "participant", "valueType": value_type, "capture": "staff", "captureRoles": ["crc"],
         "visibility": "site_team", "source": SRC}
    f.update(extra)
    return f


def definition(**parts):
    doc = {
        "schemaVersion": "3.0",
        "protocol": {"title": "Test", "identifier": "T-1", "versionLabel": "1", "primaryDocument": "pdf"},
        "revision": {"number": 1, "state": "approved", "approval": {"by": "rev", "at": "2028-01-01T00:00:00Z", "contentSha256": "0" * 64}},
        "documents": {"pdf": {"sha256": "0" * 64, "name": "t.pdf", "mediaType": "application/pdf"}},
        "evidence": {"e1": {"document": "pdf", "page": 1, "quote": "q", "verification": "exact_text"}},
        "coverage": [],
        "calendars": {"site": {"timezone": "site_local", "nonWorkingWeekdays": ["sat", "sun"], "holidaySource": "none",
                               "nonexistentTime": "review", "ambiguousTime": "review", "source": SRC}},
        "conventions": {"dayNumbering": [{"anchor": "day1", "anchorDay": 1, "beforeAnchor": "skip_zero", "source": SRC}],
                        "defaultCalendar": "site"},
        "facts": {"first_dose": fact("First dose")},
        "anchors": {"day1": {"label": "Day 1", "scope": "participant", "time": fact_time("first_dose"), "source": SRC}},
        "tracks": {}, "activities": {}, "rules": {}, "openItems": {},
    }
    for key, value in parts.items():
        if isinstance(value, dict) and isinstance(doc.get(key), dict):
            doc[key] = {**doc[key], **value}
        else:
            doc[key] = value
    return doc


_n = [0]


def fact_rec(f, when, value=None, fields=None, index=None, state="known", **times):
    _n[0] += 1
    rec = {"recordId": f"f{_n[0]}", "fact": f, "state": state, "recordedAt": f"{when[:10]}T12:00:00Z", "recordedBy": "crc", "origin": "manual",
           "occurred": {("instant" if "T" in when else "date"): when, "precision": "minute" if "T" in when else "date", "estimated": False}}
    if value is not None:
        rec["value"] = value
    if fields:
        rec["fields"] = fields
    if index is not None:
        rec["index"] = index
    rec.update(times)
    return rec


def occ_rec(activity, index, status="completed", start=None, end=None):
    _n[0] += 1
    rec = {"recordId": f"o{_n[0]}", "activity": activity, "index": index, "status": status,
           "recordedAt": "2028-01-01T00:00:00Z", "recordedBy": "crc", "origin": "manual"}
    for key, value in (("actualStart", start), ("actualEnd", end)):
        if value:
            rec[key] = {("instant" if "T" in value else "date"): value, "precision": "minute" if "T" in value else "date", "estimated": False}
    return rec


def record(facts=(), occurrences=(), tz="UTC"):
    return {"schemaVersion": "3.0", "definition": {"protocolIdentifier": "T-1", "revision": 1, "contentSha256": "0" * 64},
            "participant": {"id": "P1", "site": "s1", "timezone": tz},
            "facts": list(facts), "occurrences": list(occurrences), "tracks": [], "anchors": []}


def run(doc, rec, as_of="2028-03-01"):
    return compute_schedule(doc, rec, as_of)


def dates(out, activity):
    return [o.get("target") for o in out["occurrences"] if o["activity"] == activity]


def by(out, activity):
    return sorted((o for o in out["occurrences"] if o["activity"] == activity), key=lambda o: o["index"])


DAY1 = [fact_rec("first_dose", "2028-01-03")]  # a Monday


def test_day_14_window_and_study_day_numbering():
    doc = definition(activities={
        "d14": visit("Day 14", once({"kind": "study_day", "from": anchor("day1"), "day": 14}, 2, 5)),
        "days": visit("Days -7, 1, 7", {"kind": "series", "from": anchor("day1"), "offsets": [{"studyDay": -7}, {"studyDay": 1}, {"studyDay": 7}],
                                       "windowStatus": "unstated"})})
    out = run(doc, record(DAY1))
    d14 = by(out, "d14")[0]
    assert (d14["target"], d14["earliest"], d14["latest"]) == ("2028-01-16", "2028-01-14", "2028-01-21")
    assert dates(out, "days") == ["2027-12-27", "2028-01-03", "2028-01-09"]


def test_unstated_day_numbering_waits_instead_of_guessing():
    doc = definition(conventions={"dayNumbering": [], "defaultCalendar": "site"},
                     activities={"d14": visit("Day 14", once({"kind": "study_day", "from": anchor("day1"), "day": 14}))})
    occ = by(run(doc, record(DAY1)), "d14")[0]
    assert occ["status"] == "waiting" and "Day 0 or Day 1" in occ["waitingFor"][0]


def test_calendar_months_from_the_31st():
    start = {"kind": "date", "value": "2028-01-31"}
    month = lambda missing: {"kind": "calendar", "amount": 1, "unit": "month", "calendar": "site", "missingDay": missing}  # noqa: E731
    doc = definition(activities={
        "clamp": visit("Monthly", repeat(start, month("clamp"), 3)),
        "review": visit("Monthly, unstated", repeat(start, month("review"), 3))})
    out = run(doc, record(DAY1), "2028-01-01")
    assert dates(out, "clamp") == ["2028-01-31", "2028-02-29", "2028-03-31"]  # counted from the first date, leap year
    review = by(out, "review")
    assert review[0]["target"] == "2028-01-31" and review[1]["status"] == "waiting"
    assert "31th" in review[1]["waitingFor"][0]


def test_first_monday_of_every_month():
    first = {"kind": "weekday_in_month", "month": {"kind": "date", "value": "2028-01-10"}, "weekday": "mon", "ordinal": 1, "calendar": "site"}
    align = {**first, "month": {"kind": "candidate_time", "basis": "target"}}
    doc = definition(activities={"mon": visit("First Monday", repeat(first, {"kind": "calendar", "amount": 1, "unit": "month", "calendar": "site", "missingDay": "clamp"}, 3, align=align))})
    assert dates(run(doc, record(DAY1), "2028-01-01"), "mon") == ["2028-01-03", "2028-02-07", "2028-03-06"]


def cycle_doc(basis="previous_actual", count=4):
    return definition(
        tracks={"treatment": {"label": "Treatment", "kind": "phase", "start": {"target": anchor("day1"), "windowStatus": "exact"}, "source": SRC},
                "cycle": {"label": "Cycle", "kind": "cycle", "parent": "treatment",
                          "repeat": {"basis": basis, "step": CD(21), "count": count, "openEnded": False, "indexOrigin": 1}, "source": SRC}},
        activities={"dose": {"label": "Dose", "kind": "administration", "track": "cycle", "source": SRC,
                             "schedule": once({"kind": "track_time", "track": "cycle", "select": "current", "edge": "start", "basis": "target"}, 1, 3)}})


def test_cycles_count_from_the_actual_start_of_the_previous_cycle():
    rec = record(DAY1, [occ_rec("dose", 1, start="2028-01-03"), occ_rec("dose", 2, start="2028-01-27")])  # C2 three days late
    out = run(cycle_doc(), rec, "2028-02-01")
    assert dates(out, "dose") == ["2028-01-03", "2028-01-24", "2028-02-17", "2028-03-09"]
    later = by(out, "dose")[3]
    assert later["provisional"] and any("actual date of Cycle 3" in w for w in later["why"])


def test_fixed_grid_keeps_dates_after_a_missed_visit():
    doc = definition(activities={"v": visit("Visit", repeat(anchor("day1"), CW(4), 3), )})
    out = run(doc, record(DAY1, [occ_rec("v", 2, status="missed")]), "2028-02-10")
    assert dates(out, "v") == ["2028-01-03", "2028-01-31", "2028-02-28"]
    assert by(out, "v")[1]["status"] == "missed"
    chained = definition(activities={"v": visit("Visit", repeat(anchor("day1"), CW(4), 3, basis="previous_actual"))})
    out = run(chained, record(DAY1, [occ_rec("v", 2, start="2028-02-03")]), "2028-02-10")
    assert dates(out, "v")[2] == "2028-03-02"


def test_frequency_changes_after_six_visits():
    stage = [{"fromIndex": 7, "step": {"kind": "calendar", "amount": 1, "unit": "month", "calendar": "site", "missingDay": "clamp"}}]
    doc = definition(activities={"v": visit("Visit", repeat(anchor("day1"), CD(7), 8, stages=stage))})
    assert dates(run(doc, record(DAY1), "2028-01-05"), "v") == [
        "2028-01-03", "2028-01-10", "2028-01-17", "2028-01-24", "2028-01-31", "2028-02-07", "2028-03-07", "2028-04-07"]


def test_earliest_and_latest_of_two_dates():
    a7 = shift(fact_time("event_a"), CD(7))
    b14 = shift(fact_time("event_b"), CD(14))
    choose = lambda pick, avail: {"kind": "choose", "pick": pick, "availability": avail, "candidates": [{"time": a7}, {"time": b14}]}  # noqa: E731
    doc = definition(facts={"event_a": fact("A"), "event_b": fact("B")}, activities={
        "early": visit("Earlier of", once(choose("earliest", "use_known_provisional"))),
        "late": visit("Later of", once(choose("latest", "require_all")))})
    out = run(doc, record([fact_rec("event_a", "2028-01-10")]), "2028-01-12")
    early, late = by(out, "early")[0], by(out, "late")[0]
    assert early["target"] == "2028-01-17" and early["provisional"]
    assert late["status"] == "waiting" and "B" in late["waitingFor"][0]
    out = run(doc, record([fact_rec("event_a", "2028-01-10"), fact_rec("event_b", "2028-01-01")]), "2028-01-12")
    assert by(out, "early")[0]["target"] == "2028-01-15" and not by(out, "early")[0].get("provisional")
    assert by(out, "late")[0]["target"] == "2028-01-17"


def follow_up_doc():
    last_dose = {"kind": "occurrence_time", "activity": "dose", "select": "last", "basis": "actual_start", "episode": "current",
                 "where": {"kind": "candidate_status", "status": "completed"}}
    return definition(
        facts={"treatment_stop": fact("Treatment stopped")},
        activities={"dose": visit("Dose", repeat(anchor("day1"), CD(21), 6)),
                    "fu": visit("30-day follow-up", {"kind": "triggered", "timing": {"target": shift(last_dose, CD(30)), "windowStatus": "unstated"}})},
        rules={"r_stop": {"label": "Stop", "trigger": {"kind": "fact_recorded", "fact": "treatment_stop", "basis": "occurred"}, "scope": "participant",
                          "actions": [{"kind": "activate", "target": {"activity": "fu", "occurrences": "all"}},
                                      {"kind": "cancel", "target": {"activity": "dose", "occurrences": "all_future"}, "reason": "treatment stopped"}],
                          "once": "per_participant", "source": SRC}})


def test_follow_up_counts_from_the_last_actual_dose():
    rec = record(DAY1 + [fact_rec("treatment_stop", "2028-02-10")],
                 [occ_rec("dose", 1, start="2028-01-03"), occ_rec("dose", 2, start="2028-01-25")])
    out = run(follow_up_doc(), rec, "2028-02-12")
    assert dates(out, "fu") == ["2028-02-24"]
    assert [o["status"] for o in by(out, "dose")][2:] == ["cancelled"] * 4
    assert out["rulesApplied"][0]["rule"] == "r_stop"


def test_follow_up_waits_for_an_actual_dose_instead_of_the_planned_one():
    rec = record(DAY1 + [fact_rec("treatment_stop", "2028-01-05")])
    fu = by(run(follow_up_doc(), rec, "2028-01-06"), "fu")[0]
    assert fu["status"] == "waiting" and fu.get("target") is None


def tox_doc():
    grade = lambda op, n: {"kind": "compare", "left": {"kind": "fact_value", "fact": "ae", "select": "triggering", "field": "grade"}, "op": op, "right": lit(n)}  # noqa: E731
    return definition(
        facts={"ae": fact("Adverse event", fields={"grade": {"valueType": "number"}})},
        activities={"dose": visit("Weekly dose", repeat(anchor("day1"), CD(7), 8))},
        rules={"r_hold": {"label": "Hold", "trigger": {"kind": "fact_recorded", "fact": "ae", "basis": "occurred", "qualifier": grade("gte", 3)},
                          "scope": "participant", "once": "every_time", "source": SRC,
                          "actions": [{"kind": "pause", "target": {"activity": "dose", "occurrences": "all_future"}, "resumeAt": None,
                                       "resumeWhen": grade("lte", 1), "onResume": "shift"}]}})


def test_toxicity_hold_waits_then_shifts_by_the_held_days():
    grade3 = fact_rec("ae", "2028-02-01", fields={"grade": 3}, index=1)
    on_hold = run(tox_doc(), record(DAY1 + [grade3]), "2028-02-05")
    doses = by(on_hold, "dose")
    assert [d["status"] for d in doses[:5]] == ["overdue"] * 5
    assert all(d["status"] == "on_hold" for d in doses[5:])
    recovered = fact_rec("ae", "2028-02-10", fields={"grade": 1}, index=1)
    out = run(tox_doc(), record(DAY1 + [grade3, recovered]), "2028-02-12")
    assert dates(out, "dose")[5:] == ["2028-02-16", "2028-02-23", "2028-03-01"]  # Feb 7, 14, 21 + 9 held days
    assert "moved 9 days" in by(out, "dose")[5]["changedBy"][0]


def test_two_consecutive_missed_visits_ask_the_investigator():
    missed_run = {"kind": "compare", "op": "gte", "right": lit(2), "left": {"kind": "metric", "op": "consecutive", "orderBy": "occurrence_index",
                  "series": {"kind": "occurrences", "activity": "v", "episode": "current", "where": {"kind": "candidate_status", "status": "missed"}}}}
    doc = definition(facts={"continue_decision": fact("Continue?", "decision", choices=["yes", "no"])},
                     activities={"v": visit("Weekly visit", repeat(anchor("day1"), CD(7), 6))},
                     rules={"r_missed": {"label": "Two missed", "trigger": {"kind": "activity_status", "activity": "v", "status": "missed"},
                                         "condition": missed_run, "scope": "participant", "once": "every_time", "source": SRC,
                                         "actions": [{"kind": "request_input", "fact": "continue_decision", "roles": ["pi"]}]}})
    rec = record(DAY1, [occ_rec("v", 1, start="2028-01-03"), occ_rec("v", 2, status="missed"), occ_rec("v", 3, status="missed")])
    out = run(doc, rec, "2028-01-20")
    assert [d["fact"] for d in out["decisionsNeeded"]] == ["continue_decision"]
    one_missed = record(DAY1, [occ_rec("v", 1, start="2028-01-03"), occ_rec("v", 2, status="missed"), occ_rec("v", 3, start="2028-01-17")])
    assert run(doc, one_missed, "2028-01-20")["decisionsNeeded"] == []


def test_withdrawal_ends_everything_except_what_is_kept():
    doc = definition(facts={"withdrawal": fact("Withdrawal")},
                     activities={"v": visit("Visit", repeat(anchor("day1"), CD(14), 6)),
                                 "call": visit("Survival call", repeat(anchor("day1"), CW(12), 3), modality="phone")},
                     rules={"r_w": {"label": "Withdraw", "trigger": {"kind": "fact_recorded", "fact": "withdrawal", "basis": "occurred"},
                                    "scope": "participant", "once": "per_participant", "source": SRC,
                                    "actions": [{"kind": "end_participation", "reason": "withdrawn", "keep": ["call"]}]}})
    out = run(doc, record(DAY1 + [fact_rec("withdrawal", "2028-02-01")]), "2028-02-02")
    assert [o["status"] for o in by(out, "v")] == ["overdue", "overdue", "overdue", "cancelled", "cancelled", "cancelled"]
    assert all(o["status"] != "cancelled" for o in by(out, "call"))


def test_elapsed_hours_and_calendar_days_differ_across_daylight_saving():
    start = {"kind": "instant", "value": "2028-03-25T08:00:00+01:00"}  # Europe moves clocks forward on 26 March 2028
    doc = definition(activities={"plus24h": visit("+24 h", once(shift(start, H(24)))),
                                 "plus1d": visit("+1 day", once(shift(start, CD(1))))})
    out = run(doc, record(DAY1, tz="Europe/Berlin"), "2028-03-20")
    assert dates(out, "plus24h") == ["2028-03-26T09:00+02:00"]
    assert dates(out, "plus1d") == ["2028-03-26T08:00+02:00"]


def test_weekend_target_moves_to_the_next_working_day():
    timing = {"target": {"kind": "date", "value": "2028-01-08"}, "windowStatus": "unstated",
              "days": {"workingDaysOnly": True, "calendar": "site", "adjust": "next"}}
    doc = definition(activities={"v": visit("Visit", {"kind": "once", "timing": timing})})
    assert dates(run(doc, record(DAY1), "2028-01-05"), "v") == ["2028-01-10"]


def test_pk_times_count_from_the_actual_end_of_infusion():
    eoi = {"kind": "occurrence_time", "activity": "infusion", "select": "same_index", "basis": "actual_end", "episode": "current"}
    doc = definition(activities={
        "infusion": {"label": "Infusion", "kind": "administration", "source": SRC, "schedule": once(anchor("day1"))},
        "pk": {"label": "PK", "kind": "sample", "parent": "infusion", "source": SRC,
               "schedule": {"kind": "series", "from": eoi, "offsets": [H(1), H(4)], "labels": ["1h", "4h"], "windowStatus": "stated",
                            "window": {"early": {"kind": "elapsed", "amount": 10, "unit": "minute"}, "late": {"kind": "elapsed", "amount": 10, "unit": "minute"}, "inclusive": True}}}})
    rec = record(DAY1, [occ_rec("infusion", 1, start="2028-01-03T09:00:00+01:00", end="2028-01-03T10:35:00+01:00")], tz="Europe/Berlin")
    pk = by(run(doc, rec, "2028-01-03"), "pk")
    assert [(p["target"], p["earliest"], p["latest"]) for p in pk] == [
        ("2028-01-03T11:35+01:00", "2028-01-03T11:25+01:00", "2028-01-03T11:45+01:00"),
        ("2028-01-03T14:35+01:00", "2028-01-03T14:25+01:00", "2028-01-03T14:45+01:00")]


def test_a_rule_can_change_only_the_next_occurrence():
    doc = definition(facts={"skip_one": fact("Skip one")},
                     activities={"v": visit("Weekly", repeat(anchor("day1"), CD(7), 5))},
                     rules={"r": {"label": "Skip next", "trigger": {"kind": "fact_recorded", "fact": "skip_one", "basis": "occurred"},
                                  "scope": "participant", "once": "every_time", "source": SRC,
                                  "actions": [{"kind": "cancel", "target": {"activity": "v", "occurrences": "next"}, "reason": "skipped"}]}})
    out = run(doc, record(DAY1 + [fact_rec("skip_one", "2028-01-11")]), "2028-01-12")
    assert [o["status"] for o in by(out, "v")] == ["overdue", "overdue", "cancelled", "planned", "planned"]


def test_future_time_checks_are_listed_not_applied():
    doc = definition(facts={"ae": fact("AE")},
                     rules={"r": {"label": "Check at 14 days", "trigger": {"kind": "time_reached", "at": shift(fact_time("ae"), CD(14))},
                                  "scope": "participant", "once": "per_participant", "source": SRC,
                                  "actions": [{"kind": "request_input", "fact": "ae", "roles": ["pi"]}]}})
    out = run(doc, record(DAY1 + [fact_rec("ae", "2028-02-01")]), "2028-02-05")
    assert out["upcomingChecks"] == [{"rule": "r", "on": "2028-02-15"}]
    assert out["decisionsNeeded"] == []


def test_a_loop_between_dates_is_reported():
    doc = definition(anchors={"a": {"label": "A", "scope": "participant", "time": shift(anchor("b"), CD(1)), "source": SRC},
                              "b": {"label": "B", "scope": "participant", "time": shift(anchor("a"), CD(1)), "source": SRC}},
                     activities={"v": visit("Visit", once(anchor("a")))})
    out = run(doc, record(DAY1), "2028-01-05")
    assert any("Circular" in p for p in out["problems"])
    assert by(out, "v")[0]["status"] == "waiting"


def test_definitions_that_are_not_ready_are_refused():
    doc = definition(revision={"number": 1, "state": "draft"},
                     openItems={"oi": {"reason": "missing_protocol_detail", "description": "x", "affects": [{"collection": "activities", "id": "v"}], "blocking": True}})
    with pytest.raises(DefinitionNotReady) as error:
        compute_schedule(doc, record(DAY1), "2028-01-01")
    assert "not been approved" in str(error.value) and "blocking open items" in str(error.value)
    broken = definition(activities={"v": {"label": "V", "kind": "visit", "schedule": {"kind": "sometimes"}, "source": SRC}})
    with pytest.raises(DefinitionNotReady):
        compute_schedule(broken, record(DAY1), "2028-01-01", require_approved=False)


def test_same_inputs_give_the_same_schedule():
    rec = record(DAY1, [occ_rec("dose", 1, start="2028-01-03")])
    assert run(cycle_doc(), rec, "2028-02-01") == run(copy.deepcopy(cycle_doc()), copy.deepcopy(rec), "2028-02-01")


def test_showcase_protocol_and_record():
    doc = json.loads((ROOT / "docs/schemas/examples/v3/showcase-protocol.json").read_text(encoding="utf-8"))
    rec = json.loads((ROOT / "docs/schemas/examples/v3/showcase-participant-record.json").read_text(encoding="utf-8"))
    out = compute_schedule(doc, rec, "2028-03-10", require_approved=False)
    assert out["problems"] == []
    assert out["anchors"]["day1"]["date"] == "2028-02-07T09:05+01:00"
    cycle2 = next(t for t in out["tracks"] if t["track"] == "cycle" and t["index"] == 2)
    assert "Absolute neutrophil count is pending" in cycle2["waitingFor"]
    assert dates(out, "ct_scan") == ["2028-03-30", "2028-05-25", "2028-07-20"]
    assert dates(out, "repeat_cbc")[0] == "2028-03-06"  # neutropenia onset corrected to 28 Feb, + 7 days
    assert out["upcomingChecks"] == [{"rule": "r_tox_limit", "on": "2028-03-13"}]


CATALOGUE = Path(__import__("os").getenv("MTB_CATALOGUE_SOURCE") or "C:/Users/hp/AppData/Local/Temp/mtb-shared-6b065f5f-messages.json")


@pytest.mark.skipif(not CATALOGUE.is_file(), reason="the saved catalogue conversation is not on this machine")
def test_catalogue_examples_with_independently_computed_dates():
    """Every catalogue entry whose example is a complete set of days and windows (58 of them), dated by the
    audit script without the engine, gives the same target, earliest and latest dates here."""
    import sys

    sys.path.insert(0, str(ROOT / "backend/scripts"))
    import kit_catalogue_audit as audit

    entries, _ = audit.inventory(audit.read_messages(CATALOGUE))
    cases = list(audit.example_cases(entries))
    assert len(cases) == 58
    for case in cases:
        windows = [{"early": CD(v["early"]), "late": CD(v["late"]), "inclusive": True} for v in case["visits"]]
        if case["kind"] == "fixed":
            schedule = {"kind": "series", "from": anchor("day1"), "offsets": [{"studyDay": v["offset"] + 1} for v in case["visits"]],
                        "windows": windows, "windowStatus": "stated"}
            facts = [fact_rec("first_dose", case["anchor"])]
        elif case["kind"] == "repeat":
            schedule = repeat(anchor("day1"), CD(case["interval"]), len(case["visits"]))
            facts = [fact_rec("first_dose", case["anchor"])]
        else:
            schedule = {"kind": "series", "from": fact_time("event"), "offsets": [CD(v["offset"]) for v in case["visits"]],
                        "windows": windows, "windowStatus": "stated"}
            facts = [fact_rec("first_dose", "2028-01-01"), fact_rec("event", case["anchor"])]
        doc = definition(facts={"event": fact("Event")}, activities={"v": visit(case["id"], schedule)})
        out = run(doc, record(facts), "2028-01-01" if case["kind"] != "event" else case["anchor"])
        got = [[o.get("target"), o.get("earliest") or o.get("target"), o.get("latest") or o.get("target")] for o in by(out, "v")]
        assert got == [v["expected"] for v in case["visits"]], case["id"]


def test_procedures_at_a_recorded_visit_are_done_with_it():
    doc = definition(activities={
        "visits": visit("Visits", {"kind": "series", "from": anchor("day1"), "offsets": [{"studyDay": 1}, {"studyDay": 15}], "windowStatus": "unstated"}),
        "ecg": {"label": "ECG", "kind": "assessment", "parent": "visits", "source": SRC,
                "schedule": once({"kind": "occurrence_time", "activity": "visits", "select": "same_index", "basis": "target", "episode": "current"})}})
    out = run(doc, record(DAY1, [occ_rec("visits", 1, start="2028-01-03"), occ_rec("visits", 2, status="missed")]), "2028-01-20")
    assert [o["status"] for o in by(out, "ecg")] == ["done_with_visit", "missed"]


def test_a_rule_waits_for_data_recorded_after_its_trigger():
    doc = definition(facts={"escalate": fact("Escalate?", "decision", choices=["yes", "no"])},
                     activities={"review": visit("Review", once({"kind": "study_day", "from": anchor("day1"), "day": 15})),
                                 "call": visit("Call", {"kind": "triggered", "timing": {"target": shift({"kind": "trigger_time", "basis": "effective"}, CD(14)), "windowStatus": "unstated"}})},
                     rules={"r": {"label": "Escalate after review", "trigger": {"kind": "activity_status", "activity": "review", "status": "completed"},
                                  "condition": {"kind": "compare", "left": {"kind": "fact_value", "fact": "escalate", "select": "last"}, "op": "eq", "right": lit("yes")},
                                  "scope": "participant", "once": "per_participant", "source": SRC,
                                  "actions": [{"kind": "activate", "target": {"activity": "call", "occurrences": "all"}}]}})
    reviewed = occ_rec("review", 1, start="2028-01-17")
    waiting = run(doc, record(DAY1, [reviewed]), "2028-01-17")
    assert waiting["rulesWaiting"] and dates(waiting, "call") == []
    decided = run(doc, record(DAY1 + [fact_rec("escalate", "2028-01-18", value="yes")], [reviewed]), "2028-01-20")
    assert dates(decided, "call") == ["2028-02-01"]  # counted from the day the decision was recorded


def test_exclusive_siblings():
    doc = definition(facts={"status": fact("HIV status", "choice", choices=["infected", "uninfected"])},
                     tracks={"study": {"label": "Study", "kind": "study", "source": SRC},
                             "infected": {"label": "Infected", "kind": "cohort", "parent": "study", "concurrency": "exclusive",
                                          "entry": {"kind": "compare", "left": {"kind": "fact_value", "fact": "status", "select": "last"}, "op": "eq", "right": lit("infected")}, "source": SRC},
                             "controls": {"label": "Controls", "kind": "cohort", "parent": "study", "concurrency": "exclusive", "source": SRC}},
                     activities={"control_visit": visit("Control visit", once(anchor("day1")), track="controls")})
    out = run(doc, record(DAY1 + [fact_rec("status", "2028-01-02", value="infected")]), "2028-01-05")
    assert dates(out, "control_visit") == []


def test_same_index_finds_the_sibling_at_the_same_visit():
    """Monitoring after the Month 12 biopsy counts from the Month 12 biopsy, not the first one."""
    at_visit = {"kind": "occurrence_time", "activity": "visits", "select": "same_index", "basis": "target", "episode": "current"}
    after_biopsy = {"kind": "occurrence_time", "activity": "biopsy", "select": "same_index", "basis": "actual_end", "episode": "current"}
    doc = definition(tracks={"treat": {"label": "Treatment", "kind": "phase", "start": {"target": anchor("day1"), "windowStatus": "unstated"}, "source": SRC}},
                     activities={
                         "visits": visit("Visits", {"kind": "series", "from": anchor("day1"), "offsets": [{"studyDay": 1}, {"studyDay": 15}], "windowStatus": "unstated"}, track="treat"),
                         "biopsy": {"label": "Biopsy", "kind": "procedure", "parent": "visits", "source": SRC, "schedule": once(at_visit)},
                         "monitor": {"label": "Monitor", "kind": "observation", "parent": "visits", "source": SRC, "schedule": once(after_biopsy)}})
    rec = record(DAY1, [occ_rec("visits", 1, start="2028-01-03"), occ_rec("biopsy", 1, start="2028-01-03T09:00:00+00:00", end="2028-01-03T10:00:00+00:00"),
                        occ_rec("visits", 2, start="2028-01-17"), occ_rec("biopsy", 2, start="2028-01-17T09:00:00+00:00", end="2028-01-17T11:00:00+00:00")])
    monitors = by(run(doc, rec, "2028-01-18"), "monitor")
    assert [m["target"][:16] for m in monitors] == ["2028-01-03T10:00", "2028-01-17T11:00"]
