"""Screen failure, Withdrawn and Dropout beside Visit completed and Missed (2026-12-25): how a patient left is kept as the PI or CRC chose it."""
import pytest

import brief_notices
import brief_records
import brief_service as bs
from tests.test_brief_after_end import BRIEF, CODE, record

DAY = "2026-12-10"


def dates(rec, root, as_of=DAY):
    out = bs.dates({"brief": BRIEF, "template": {"code": CODE}}, bs.clean_record(BRIEF, rec), as_of, root)
    assert not out.get("error"), out
    return {v["visit"]: v["status"] for v in out["visits"]}, out


@pytest.mark.parametrize("how", ["screen_fail", "withdrawn", "dropout"])
def test_without_a_protocol_event_nothing_after_that_day_takes_place(tmp_path, how):
    rec = {**record(), "left": {"how": how, "date": DAY}}
    got, out = dates(rec, tmp_path)
    assert got == {"V1": "done", "V2": "cancelled", "V3": "cancelled", "ET": "not_applicable", "FU": "cancelled"}
    assert out["ended"]["date"] == DAY and bs.study_status(out) == how
    assert bs.summary(out) == {"status": "ended", "next_visit": None}
    assert bs.attention(BRIEF, out) == {"overdue": [], "today": [], "decisions": []}
    assert "left" not in bs.for_patient(out)                    # the patient's phone gets the day only
    # a visit whose day had passed before the patient left was missed, not cancelled
    assert dates({**rec, "left": {"how": how, "date": "2026-12-20"}}, tmp_path, "2026-12-21")[0]["V2"] == "missed"


def test_with_a_protocol_event_the_protocol_decides_which_visits_stay(tmp_path):
    rec = {**record(DAY), "left": {"how": "withdrawn", "date": DAY, "event": "E1"}}
    got, out = dates(rec, tmp_path)
    assert got == {"V1": "done", "V2": "cancelled", "V3": "cancelled", "ET": "planned", "FU": "planned"}
    assert bs.study_status(out) == "withdrawn" and bs.summary(out)["next_visit"]["name"] == "ET"
    # the event alone, without the choice, says only that the patient has left
    assert bs.study_status(dates(record(DAY), tmp_path)[1]) == "ended"


def test_the_choice_goes_when_its_event_is_removed_and_a_wrong_one_is_refused():
    left = {"how": "withdrawn", "date": DAY, "event": "E1"}
    assert bs.clean_record(BRIEF, {**record(DAY), "left": left})["left"] == left
    assert "left" not in bs.clean_record(BRIEF, {**record(), "left": left})
    for wrong in ({"how": "moved", "date": DAY}, {"how": "dropout"}, {"how": "dropout", "date": DAY, "event": "E9"}):
        with pytest.raises(brief_records.RecordError):
            bs.clean_record(BRIEF, {**record(), "left": wrong})


def test_the_history_and_the_pi_are_told():
    new = {**record(), "left": {"how": "dropout", "date": DAY}}
    row = bs.record_changes(BRIEF, record(), new)
    assert row["title"] == "Patient record updated" and row["private_title"] == "Patient marked as dropout"
    assert row["diff"] == [{"what": "Taking part in the study", "from": "In the study", "to": f"Dropout on {DAY}", "private": True}]
    assert bs.record_changes(BRIEF, new, record())["private_title"] == "Patient is back in the study"
    from datetime import date
    told = brief_notices.record_saved_notices(BRIEF, {"id": "p1", "subject_id": "S-1"}, record(), new, {}, {},
                                              today=date(2026, 12, 10), actor={"full_name": "Ravi"})
    assert [n["kind"] for n in told if n["title"] == "Event to review"] == ["S10"]


def test_the_pi_hears_of_every_mark_and_every_undo():
    from datetime import date
    def save(revision, old, new, before=("V2", "planned"), after=("V2", "cancelled")):
        plan = lambda v: {"visits": [{"visit": v[0], "n": 1, "name": v[0], "status": v[1], "date": "2026-12-15"}]}
        return brief_notices.record_saved_notices(BRIEF, {"id": "p1", "subject_id": "S-1", "brief_revision": revision}, old, new,
                                                  plan(before), plan(after), today=date(2026, 12, 10), actor={"full_name": "Ravi"})
    gone = lambda how, **more: {**record(), "left": {"how": how, "date": DAY, **more}}
    stopped, back = ("V2", "cancelled"), ("V2", "planned")
    saves = [save(1, record(), gone("screen_fail")), save(2, gone("screen_fail"), record(), stopped, back),
             save(3, record(), gone("dropout")), save(4, gone("dropout"), record(), stopped, back),
             save(5, record(), gone("dropout"))]
    first = [next(n for n in s if n["kind"] == "S10") for s in saves]
    assert ["Screen failure on" in first[0]["body"], first[1]["title"], "Dropout on" in first[2]["body"], first[3]["title"]] == [
        True, "Patient is back in the study", True, "Patient is back in the study"]
    assert "Screen failure on" in first[1]["body"] and "was undone for" in first[1]["body"] and "by Ravi" in first[1]["body"]
    assert "Screen failure" not in first[1]["push_body"]                             # nothing clinical on a locked phone
    keys = [n["key"] + n["to"] for s in saves for n in s]
    assert len(keys) == len(set(keys)) == 15                                         # S10 for the PI, S11 for both, each time
    # changed in one save, also when the protocol's event stays the same; the undo's own notes say nothing
    e = {**record(DAY), "left": {"how": "withdrawn", "date": DAY, "event": "E1"}}
    kinds = lambda old, new: [n["title"] for n in save(6, old, new, back, back)]
    assert kinds(e, {**e, "left": {**e["left"], "how": "dropout"}}) == ["Event to review"]
    assert kinds(e, {**e, "left": {**e["left"], "before": {"E1": []}}}) == []
    assert kinds(record(), e) == ["Event to review"]


def test_an_event_that_does_not_end_the_study_still_ends_it_for_a_patient_who_left(tmp_path):
    """"Withdrawn" saved with a stop of the treatment: the patient left, so the visits do not go on (2026-12-27)."""
    stays = CODE.replace('"ended": {"date": gone, "why": "withdrawal"} if gone else None', '"ended": None')
    assert stays != CODE
    def of(code, rec):
        out = bs.dates({"brief": BRIEF, "template": {"code": code}}, bs.clean_record(BRIEF, rec), DAY, tmp_path)
        return {v["visit"]: v["status"] for v in out["visits"]}, out
    assert of(stays, record(DAY))[0]["FU"] == "planned"                              # the event alone: still in the study
    for how in ("withdrawn", "dropout"):
        got, out = of(stays, {**record(DAY), "left": {"how": how, "date": DAY, "event": "E1"}})
        # only the visit the event itself brings stays; the ones it does not touch stop
        assert got == {"V1": "done", "V2": "cancelled", "V3": "cancelled", "ET": "planned", "FU": "cancelled"}
        assert out["ended"]["date"] == DAY and bs.study_status(out) == how
    nothing = CODE.replace("gone = next((e[\"date\"] for e in inputs.get(\"events\") or [] if e[\"id\"] == \"E1\"), None)", "gone = None")
    assert nothing != CODE
    got, out = of(nothing, {**record(DAY), "left": {"how": "withdrawn", "date": DAY, "event": "E1"}})
    assert got == {"V1": "done", "V2": "cancelled", "V3": "cancelled", "ET": "not_applicable", "FU": "cancelled"}


def test_what_an_undo_needs_is_kept_and_checked():
    left = {"how": "withdrawn", "date": DAY, "event": "E1", "before": {"E1": [], "day1_date": record()["inputs"]["day1_date"]}}
    assert bs.clean_record(BRIEF, {**record(DAY), "left": left})["left"] == left
    for wrong in ({"E9": []}, {"E1": "x"}, {"day1_date": [{"value": "soon", "date": DAY}]}):
        with pytest.raises(brief_records.RecordError):
            bs.clean_record(BRIEF, {**record(DAY), "left": {**left, "before": wrong}})


def test_study_completed_is_set_by_itself_after_the_last_visit(tmp_path):
    three = {v: [{"n": 1, "date": f"2026-12-0{i + 1}", "status": "done"}] for i, v in enumerate(("V1", "V2", "V3"))}
    out = dates({**record(), "visits": three}, tmp_path)[1]
    assert bs.study_status(out) == "active" and "completedOn" not in out            # the safety call is still ahead
    # the same patient in a protocol without that call: Visit 3 was the last one
    code = CODE.replace('row("FU", d1 + timedelta(days=60))', "pass")
    out = bs.dates({"brief": BRIEF, "template": {"code": code}}, {**record(), "visits": three}, DAY, tmp_path)
    assert bs.study_status(out) == "completed" and out["completedOn"] == "2026-12-03"
