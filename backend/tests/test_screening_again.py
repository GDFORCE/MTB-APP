"""A patient who did not pass is screened again, as the protocol allows (2026-12-27, owner): the first screening is kept
aside, the visits come back, and the eligible question is asked again. Before, "Rescreening" after "not eligible" left
every visit cancelled."""
import datetime

import pytest

import brief_notices
import brief_routes as routes
import brief_service as bs
import screening_again as sa
from test_brief_routes import make, scripted_engine

BRIEF = {
    "protocol": {"id": "SA-1", "title": "Again"},
    "visits": [{"id": "SCR", "name": "Screening", "schedule": "main", "period": "SP"},
               {"id": "BL", "name": "Baseline", "schedule": "main", "period": "TP"},
               {"id": "W2", "name": "Week 2", "schedule": "main", "period": "TP"}],
    "periods": [], "activities": [],
    "decisions": [{"id": "D1", "what": "Is the patient eligible?", "at": "SCR", "values": ["eligible", "not eligible", "retest lab"],
                   "changes_dates": True, "effect": "retest lab -> one laboratory value may be tested again; not eligible -> ends",
                   "src": {"pages": [11]}}],
    "events": [
        {"id": "E1", "name": "Withdrawal", "trigger": "leaves the study", "inputs": [], "changes_dates": True,
         "effects": [{"case": "default", "effect": "ends"}]},
        {"id": "E6", "name": "Rescreening", "trigger": "patient failed screening", "inputs": ["rescreening_date"], "changes_dates": True,
         "effects": [{"case": "default", "effect": "One rescreening, 10 days after the failed screening"}],
         "screen_again": {"after_days": 10, "times": 1}, "src": {"pages": [12]}},
        {"id": "E7", "name": "Replacement participant", "trigger": "screen failure", "inputs": [], "changes_dates": False,
         "effects": [{"case": "default", "effect": "A new participant is screened"}]}],
    "inputs": [{"id": "screening_date", "type": "date", "stage": "initial"},
               {"id": "eligible", "type": "choice", "stage": "SCR", "choices": ["eligible", "not eligible", "retest lab"], "triggers": ["D1"]},
               {"id": "day1_date", "type": "date", "stage": "SCR", "triggers": []},
               {"id": "rescreening_date", "type": "date", "stage": "any", "triggers": ["E6"]}]}
CODE = '''
from datetime import date, timedelta

def generate_schedule(inputs, today):
    done = inputs.get("actual_visit_dates") or {}
    again = inputs.get("rescreening_date")
    gone = next((e["date"] for e in inputs.get("events") or [] if e["id"] == "E1"), None)
    failed = inputs.get("eligible") == "not eligible"
    d1 = date.fromisoformat(inputs["day1_date"]) if inputs.get("day1_date") else None
    rows = []
    def row(v, name, day):
        status = "done" if v in done else "cancelled" if failed or gone else "planned" if day else "waiting"
        rows.append({"id": v, "visit": v, "n": 1, "name": name, "status": status, "actual": done.get(v),
                     "target": day if status == "planned" else None, "window_start": None, "window_end": None})
    row("SCR", "Screening", again or inputs.get("screening_date"))
    ok = inputs.get("eligible") == "eligible"
    row("BL", "Baseline", d1.isoformat() if d1 and ok else None)
    row("W2", "Week 2", (d1 + timedelta(days=14)).isoformat() if d1 and ok else None)
    end = {"date": done.get("SCR") or today, "why": "not eligible"} if failed else {"date": gone, "why": "withdrawal"} if gone else None
    return {"visits": rows, "ended": end, "pending_inputs": [], "flags": []}
'''
DOC = {"brief": BRIEF, "template": {"code": CODE}, "version": 1}
FAILED = {"inputs": {"screening_date": [{"value": "2026-12-01", "date": "2026-12-01"}],
                     "eligible": [{"value": "not eligible", "date": "2026-12-01"}],
                     "day1_date": [{"value": "2026-12-08", "date": "2026-12-01"}]},
          "visits": {"SCR": [{"n": 1, "date": "2026-12-01", "status": "done"}]}}


def on(day="2026-12-11", record=FAILED):
    put = lambda k: [*(record["inputs"].get(k) or []), {"value": day, "date": day}]
    return {**record, "inputs": {**record["inputs"], "E6": put("E6"), "rescreening_date": put("rescreening_date")}}


def without(record):
    return {**record, "inputs": {k: v for k, v in record["inputs"].items() if k not in ("E6", "rescreening_date")}}


def settled(record, root, old=None):
    return bs.settle(DOC, bs.clean_record(BRIEF, record, old), "2026-12-05", root)


def dates(record, root, day="2026-12-05"):
    out = bs.dates(DOC, record, day, root)
    assert not out.get("error"), out
    return {v["visit"]: (v["status"], v["date"]) for v in out["visits"]}, out


def test_the_protocols_own_rules_are_read_and_nothing_is_made_up():
    (again,) = sa.events(BRIEF)
    assert {k: again[k] for k in ("event", "dateInput", "times", "afterDays", "pages")} == {
        "event": "E6", "dateInput": "rescreening_date", "times": 1, "afterDays": 10, "pages": [12]}
    assert [(a["input"], a["value"]) for a in sa.answers(BRIEF)] == [("eligible", "retest lab")]
    def read(effect, **more):
        event = {**BRIEF["events"][1], "effects": [{"case": "default", "effect": effect}], **more}
        return sa.events({**BRIEF, "events": [event]})
    # an older reading has no field: how often comes from its words, a number of days never does
    old = read("One rescreening is allowed", screen_again=None)[0]
    assert (old["times"], old["afterDays"]) == (1, None)
    # a number the event's text does not say, or "not stated", is not filled in
    assert read("One rescreening", screen_again={"after_days": 10, "times": -1})[0]["afterDays"] is None
    assert read("Rescreened two weeks later", screen_again={"after_days": 14, "times": 2})[0]["afterDays"] == 14
    assert read("Rescreening", screen_again={"after_days": -1, "times": -1})[0]["times"] is None
    assert sa.events({**BRIEF, "events": [{**BRIEF["events"][0], "effects": [{"effect": "No rescreening is allowed"}]}]}) == []


def test_not_eligible_then_screened_again(tmp_path):
    got, out = dates(FAILED, tmp_path)
    assert got["BL"][0] == "cancelled" and out["ended"] and out["endedAtScreening"] and "again" not in out
    rec = settled(on(), tmp_path)
    got, out = dates(rec, tmp_path)
    assert got == {"SCR": ("planned", "2026-12-11"), "BL": ("waiting", None), "W2": ("waiting", None)}
    assert not out["ended"] and not out["endedAtScreening"] and bs.study_status(out) == "active"
    # the first screening is kept, and the question is open again
    assert "eligible" not in rec["inputs"] and "day1_date" not in rec["inputs"] and rec["visits"] == {}
    (first,) = out["again"]
    assert (first["name"], first["date"], first["failed"]) == ("Rescreening", "2026-12-11", "2026-12-01")
    assert first["visits"] == [{"name": "Screening", "date": "2026-12-01", "status": "done"}]
    assert "not eligible" in [a["value"] for a in first["answers"]]
    assert settled(rec, tmp_path) == rec                                   # the same record gives the same one
    # none of it reaches the patient's phone or the sponsor
    assert "again" not in bs.for_patient(out) and "again" not in bs.for_sponsor(out)


@pytest.mark.parametrize("answer", ["eligible", "not eligible"])
def test_the_second_answer_decides(answer, tmp_path):
    rec = settled(on(), tmp_path)
    rec = {**rec, "visits": {"SCR": [{"n": 1, "date": "2026-12-11", "status": "done"}]},
           "inputs": {**rec["inputs"], "eligible": [{"value": answer, "date": "2026-12-11"}],
                      "day1_date": [{"value": "2026-12-18", "date": "2026-12-11"}]}}
    got, out = dates(settled(rec, tmp_path, rec), tmp_path, "2026-12-12")
    if answer == "eligible":
        assert got["BL"] == ("planned", "2026-12-18") and got["W2"] == ("planned", "2027-01-01") and not out["ended"]
    else:
        assert got["BL"][0] == got["W2"][0] == "cancelled" and out["endedAtScreening"]
        assert sa.offered(BRIEF, rec)[0]["left"] is False                  # allowed once, and used


def test_undo_and_another_day(tmp_path):
    rec = settled(on(), tmp_path)
    assert settled(without(rec), tmp_path, rec) == bs.clean_record(BRIEF, FAILED)
    moved = settled(on("2026-12-14", without(rec)), tmp_path, rec)
    assert dates(moved, tmp_path)[0]["SCR"] == ("planned", "2026-12-14")
    assert [i["date"] for i in moved["again"]] == ["2026-12-14"] and moved["again"][0]["visits"] == rec["again"][0]["visits"]
    # the new screening took place: taking the event away would lose it
    taken = {**rec, "visits": {"SCR": [{"n": 1, "date": "2026-12-11", "status": "done"}]}}
    assert sa.undo_problem(BRIEF, taken) is None
    assert "Screening is already recorded again" in sa.undo_problem(BRIEF, without(taken))


def test_a_screen_failure_mark_goes_but_a_patient_who_left_stays_out(tmp_path):
    marked = lambda how: {**FAILED, "left": {"how": how, "date": "2026-12-01"}}
    rec = settled(on(record=marked("screen_fail")), tmp_path)
    assert "left" not in rec and rec["again"][0]["left"]["how"] == "screen_fail" and not dates(rec, tmp_path)[1]["ended"]
    assert settled(without(rec), tmp_path, rec)["left"]["how"] == "screen_fail"
    for how in ("withdrawn", "dropout"):
        rec = settled(on(record=marked(how)), tmp_path)
        assert rec["left"]["how"] == how and dates(rec, tmp_path)[1]["ended"]


def test_only_a_test_is_repeated(tmp_path):
    """No new screening visit in the template: the visit stays done and only the answer is asked again."""
    doc = {**DOC, "template": {"code": CODE.replace("again or inputs", "inputs")}}
    rec = bs.settle(doc, bs.clean_record(BRIEF, on()), "2026-12-05", tmp_path)
    assert "eligible" not in rec["inputs"] and rec["visits"] == FAILED["visits"]
    assert not bs.dates(doc, rec, "2026-12-05", tmp_path)["ended"]


def test_saved_through_the_app(monkeypatch, tmp_path):
    client, db, _ = make(monkeypatch, tmp_path, scripted_engine())
    monkeypatch.setattr(routes.local_day, "today", lambda: datetime.date(2026, 12, 12))
    db.trial_briefs.docs.append({**DOC, "trial_id": "T1", "status": "ready"})
    db.patients.docs.append({"id": "P1", "trial_id": "T1", "user_id": "pu", "full_name": "Ann", "subject_id": "S-1", "pi_id": "u1",
                             "brief": {"record": bs.clean_record(BRIEF, FAILED)}, "brief_version": 1, "brief_revision": 0})
    who = {"headers": {"x-role": "crc"}}
    page = client.get("/api/patients/P1/brief", **who).json()
    assert page["brief"]["screeningAgain"]["events"][0]["name"] == "Rescreening" and page["schedule"]["endedAtScreening"]
    save = lambda record, revision: client.put("/api/patients/P1/brief", json={"record": record, "revision": revision, "reason": "entered by mistake"}, **who)
    shown = client.post("/api/trials/T1/brief/preview", json={"record": on(record=page["record"])}, **who).json()["schedule"]
    assert not shown["ended"] and db.patients.docs[0]["brief_revision"] == 0            # a preview saves nothing
    back = save(on(record=page["record"]), 0).json()
    assert not back["schedule"]["ended"] and back["schedule"]["again"][0]["failed"] == "2026-12-01"
    told = client.events[-1][1]
    titles = [n["title"] for n in brief_notices.record_saved_notices(
        BRIEF, told["patient"], told["old"], told["new"], told["before"], told["after"], today=datetime.date(2026, 12, 12), actor={"full_name": "Ravi"})]
    assert "Patient is back in the study" in titles
    # what the phone sends as "again" is never believed
    forged = save({**back["record"], "again": []}, 1).json()
    assert forged["record"]["again"] == back["record"]["again"]
    refused = save(without({**forged["record"], "visits": {"SCR": [{"n": 1, "date": "2026-12-11", "status": "done"}]}}), 2)
    assert refused.status_code == 422 and "already recorded again" in refused.json()["detail"]
    undone = save(without(forged["record"]), 2).json()
    assert undone["schedule"]["ended"] and undone["record"]["inputs"]["eligible"][0]["value"] == "not eligible"


def test_rescreen_given_as_the_answer(tmp_path):
    """Some protocols read as having "rescreen" among the answers: it belongs to the event, and to the first screening."""
    choices = [*BRIEF["inputs"][1]["choices"], "rescreen"]
    brief = {**BRIEF, "inputs": [{**i, "choices": choices} if i["id"] == "eligible" else i for i in BRIEF["inputs"]]}
    assert [(a["value"], a["event"]) for a in sa.answers(brief)] == [("retest lab", None), ("rescreen", "E6")]
    doc = {**DOC, "brief": brief}
    said = {**FAILED, "inputs": {**FAILED["inputs"], "eligible": [{"value": "rescreen", "date": "2026-12-01"}]}}
    rec = bs.settle(doc, bs.clean_record(brief, on("2026-12-01", said), None), "2026-12-05", tmp_path)   # also on the same day
    assert "eligible" not in rec["inputs"]
    assert rec["again"][0]["failed"] == "2026-12-01"
    rec = bs.settle(doc, bs.clean_record(brief, on(record=said), None), "2026-12-05", tmp_path)
    assert "eligible" not in rec["inputs"] and "day1_date" not in rec["inputs"] and rec["visits"] == {}
    back = bs.settle(doc, without(rec), "2026-12-05", tmp_path)
    assert back["inputs"]["eligible"] == [{"value": "rescreen", "date": "2026-12-01"}] and back["visits"] == FAILED["visits"]
