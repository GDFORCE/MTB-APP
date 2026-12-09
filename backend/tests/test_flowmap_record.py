"""What may be stored for a real flow-map participant (app/flowmap/record.py)."""

import copy
import json
from pathlib import Path

import pytest

from app.flowmap.record import RecordError, clean_record, clean_site, clean_study_record

EXAMPLES = Path(__file__).resolve().parents[1] / "app" / "flowmap" / "examples"
CYCLES = json.loads((EXAMPLES / "cycles_toxicity.map.json").read_text(encoding="utf-8"))
STAMP = {"at": "2026-01-05T09:00:00Z", "by": "u1", "role": "crc"}


def entry(eid="e1", input_id="c1d1", dates=None, fields=None, **extra):
    return {"id": eid, "input": input_id, "dates": dates or {"effective": "2026-01-05"}, "fields": fields or {}, **extra}


def test_a_valid_record_is_kept_and_new_entries_are_stamped():
    out = clean_record(CYCLES, {"entries": [entry()], "steps": [{"key": "dose#c1", "status": "done",
                                                                  "date": "2026-01-05T09:30"}]}, role="crc", stamp=STAMP)
    assert out["entries"] == [{"id": "e1", "input": "c1d1", "dates": {"effective": "2026-01-05"}, "fields": {},
                               "recorded": STAMP}]
    assert out["steps"] == [{"key": "dose#c1", "status": "done", "date": "2026-01-05T09:30"}]
    assert out["answers"] == [] and out["bookings"] == []


@pytest.mark.parametrize("bad, message", [
    ({"entries": [entry(input_id="nope")]}, "not an input"),
    ({"entries": [{"id": "e1", "input": "c1d1", "dates": {}, "fields": {}}]}, "effective date is required"),
    ({"entries": [entry(dates={"effective": "2026-02-30"})]}, "not a real date"),
    ({"entries": [entry(dates={"effective": "05/01/2026"})]}, "YYYY-MM-DD"),
    ({"entries": [entry(dates={"onset": "2026-01-05"})]}, "its dates are effective"),
    ({"entries": [entry("e1", "ae", {"onset": "2026-01-05"}, {"grade": "three"})]}, "a number"),
    ({"entries": [entry("e1", "ae", {"onset": "2026-01-05"}, {"colour": 3})]}, "not one of its values"),
    ({"entries": [entry(), entry()]}, "appears twice"),
    ({"entries": [entry("e1"), entry("e2", dates={"effective": "2026-01-06"})]}, "happens once"),
    ({"steps": [{"key": "nothing#1", "status": "done", "date": "2026-01-05"}]}, "not a visit or task"),
    ({"steps": [{"key": "dose#c1", "status": "finished"}]}, "status is one of"),
    ({"steps": [{"key": "dose#c1", "status": "done"}]}, "needs the date it was done"),
    ({"bookings": [{"key": "dose#c2", "date": "2026-01-26T10:00"}]}, "YYYY-MM-DD"),
])
def test_what_does_not_fit_the_map_is_refused(bad, message):
    with pytest.raises(RecordError, match=message):
        clean_record(CYCLES, bad, role="crc")


def test_the_record_only_grows_and_a_correction_supersedes_with_a_reason():
    saved = clean_record(CYCLES, {"entries": [entry()]}, role="crc", stamp=STAMP)
    changed = copy.deepcopy(saved)
    changed["entries"][0]["dates"]["effective"] = "2026-01-06"
    with pytest.raises(RecordError, match="cannot be changed"):
        clean_record(CYCLES, changed, previous=saved, role="crc")
    with pytest.raises(RecordError, match="cannot be removed"):
        clean_record(CYCLES, {"entries": []}, previous=saved, role="crc")
    with pytest.raises(RecordError, match="needs a reason"):
        clean_record(CYCLES, {"entries": saved["entries"] + [entry("e2", dates={"effective": "2026-01-06"},
                                                                   supersedes="e1")]}, previous=saved, role="crc")
    fixed = clean_record(CYCLES, {"entries": saved["entries"] + [entry("e2", dates={"effective": "2026-01-06"},
                                                                       supersedes="e1", reason="typed the wrong day")]},
                         previous=saved, role="crc", stamp=STAMP)
    # A non-repeatable input: the corrected entry replaces the first, so one live entry remains.
    assert [e["id"] for e in fixed["entries"]] == ["e1", "e2"]
    assert fixed["entries"][1]["supersedes"] == "e1" and fixed["entries"][0] == saved["entries"][0]


def test_only_the_roles_the_map_names_record_an_input():
    # c1d1 is recorded by the CRC only; adverse events by the PI or CRC.
    with pytest.raises(RecordError, match="CRC only"):
        clean_record(CYCLES, {"entries": [entry()]}, role="pi")
    assert clean_record(CYCLES, {"entries": [entry("a1", "ae", {"onset": "2026-02-01"}, {"grade": 3})]}, role="pi")


def test_study_level_inputs_are_kept_off_the_participant_record():
    m = copy.deepcopy(CYCLES)
    m["inputs"].append({"id": "closure", "kind": "INPUT-EVENT", "scope": "study", "name": "Enrolment closed",
                        "dates": ["effective"], "recordedBy": ["sponsor"], "source": {"page": 1, "quote": "x"}})
    with pytest.raises(RecordError, match="study-level"):
        clean_record(m, {"entries": [entry("s1", "closure")]}, role="crc")
    study = clean_study_record(m, {"entries": [entry("s1", "closure")]}, stamp=STAMP)
    assert study["entries"][0]["input"] == "closure" and study["entries"][0]["recorded"] == STAMP
    with pytest.raises(RecordError, match="not an input"):
        clean_study_record(m, {"entries": [entry("s2", "c1d1")]})


def test_site_settings_are_checked_never_assumed():
    assert clean_site(CYCLES, {}) == {}
    assert clean_site(CYCLES, {"timezone": "Asia/Kolkata", "workingDays": ["fri", "mon"],
                               "holidays": ["2026-01-26", "2026-01-26"]}) == {
        "timezone": "Asia/Kolkata", "workingDays": ["mon", "fri"], "holidays": ["2026-01-26"]}
    for bad, message in (({"timezone": "Mars/Base"}, "not a time zone"), ({"workingDays": ["monday"]}, "Working days"),
                         ({"holidays": ["26/01/2026"]}, "YYYY-MM-DD"), ({"weekend": ["sat"]}, "Unknown site setting")):
        with pytest.raises(RecordError, match=message):
            clean_site(CYCLES, bad)


def test_the_end_of_participation_needs_its_reason_happens_once_and_is_not_study_level():
    from app.flowmap.participation import END_INPUT
    fmap = CYCLES

    def end(eid, fields, **extra):
        return {"id": eid, "input": END_INPUT, "dates": {"effective": "2026-03-01"}, "fields": fields, **extra}

    ok = clean_record(fmap, {"entries": [end("x1", {"reason": "death"})]}, role="pi")
    assert ok["entries"][0]["fields"] == {"reason": "death"}
    with pytest.raises(RecordError, match="reason is required"):
        clean_record(fmap, {"entries": [end("x1", {})]}, role="pi")
    with pytest.raises(RecordError, match="reason: one of"):
        clean_record(fmap, {"entries": [end("x1", {"reason": "moved away"})]}, role="pi")
    with pytest.raises(RecordError, match="details when the reason is other"):
        clean_record(fmap, {"entries": [end("x1", {"reason": "other"})]}, role="pi")
    with pytest.raises(RecordError, match="happens once"):
        clean_record(fmap, {"entries": [end("x1", {"reason": "death"}), end("x2", {"reason": "death"})]}, role="pi")
    with pytest.raises(RecordError, match="recorded by CRC, PI only"):
        clean_record(fmap, {"entries": [end("x1", {"reason": "death"})]}, role="cro")
    with pytest.raises(RecordError, match="record it on the patient"):
        clean_study_record(fmap, {"entries": [end("x1", {"reason": "death"})]})
