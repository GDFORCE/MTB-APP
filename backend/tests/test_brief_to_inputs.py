"""brief_service.to_inputs: every answer kept in date order, and each event occurrence carries its own answers
(2026-12-16: before this a second dose hold gave the first one its resume date)."""
import brief_service

BRIEF = {
    "inputs": [
        {"id": "day1_date", "type": "date", "stage": "initial"},
        {"id": "d5_answer", "type": "choice", "stage": "V6", "choices": ["CR", "PR", "SD", "PD"]},
        {"id": "e8_case", "type": "choice", "stage": "any", "choices": ["anc", "platelets"]},
        {"id": "e8_resume_date", "type": "date", "stage": "any"},
        {"id": "consented", "type": "bool", "stage": "initial"},
    ],
    "events": [{"id": "E8", "name": "Dose held", "inputs": ["e8_case", "e8_resume_date"]},
               {"id": "E1", "name": "Withdrawal", "inputs": []}],
    "visits": [{"id": "V6"}],
}


def _rec(**inputs):
    return {"inputs": inputs, "visits": {}}


def test_history_keeps_every_answer_oldest_first_and_latest_stays():
    out = brief_service.to_inputs(BRIEF, _rec(
        d5_answer=[{"value": "PD", "date": "2027-04-01"}, {"value": "SD", "date": "2027-02-01"}],
        consented=[{"value": "yes", "date": "2027-01-01"}]))
    assert out["d5_answer"] == "PD" and out["consented"] is True
    assert [h["value"] for h in out["history"]["d5_answer"]] == ["SD", "PD"]
    assert out["history"]["consented"] == [{"value": True, "date": "2027-01-01"}]


def test_two_occurrences_of_an_event_keep_their_own_answers():
    out = brief_service.to_inputs(BRIEF, _rec(
        E8=[{"value": "2027-02-10", "date": "2027-02-10"}, {"value": "2027-05-03", "date": "2027-05-03"}],
        e8_case=[{"value": "anc", "date": "2027-02-10"}, {"value": "platelets", "date": "2027-05-03"}],
        e8_resume_date=[{"value": "2027-02-17", "date": "2027-02-12"}, {"value": "2027-05-20", "date": "2027-05-15"}]))
    first, second = out["events"]
    assert (first["date"], first["e8_case"], first["e8_resume_date"]) == ("2027-02-10", "anc", "2027-02-17")
    assert (second["date"], second["e8_case"], second["e8_resume_date"]) == ("2027-05-03", "platelets", "2027-05-20")
    assert out["e8_resume_date"] == "2027-05-20"     # the top-level latest is unchanged


def test_an_occurrence_without_its_own_answer_keeps_the_earlier_one_never_a_later_one():
    out = brief_service.to_inputs(BRIEF, _rec(
        E8=[{"value": "2027-02-10", "date": "2027-02-10"}, {"value": "2027-05-03", "date": "2027-05-03"}],
        e8_case=[{"value": "anc", "date": "2027-02-10"}]))
    assert [e.get("e8_case") for e in out["events"]] == ["anc", "anc"]
    out = brief_service.to_inputs(BRIEF, _rec(
        E8=[{"value": "2027-02-10", "date": "2027-02-10"}, {"value": "2027-05-03", "date": "2027-05-03"}],
        e8_case=[{"value": "platelets", "date": "2027-05-03"}]))
    assert "e8_case" not in out["events"][0] and out["events"][1]["e8_case"] == "platelets"


def test_a_date_is_never_carried_over_to_a_later_occurrence():
    out = brief_service.to_inputs(BRIEF, _rec(
        E8=[{"value": "2027-02-10", "date": "2027-02-10"}, {"value": "2027-05-03", "date": "2027-05-03"}],
        e8_resume_date=[{"value": "2027-02-24", "date": "2027-02-24"}]))
    assert out["events"][0]["e8_resume_date"] == "2027-02-24"
    assert "e8_resume_date" not in out["events"][1]    # the second hold's resume date is not known yet


def test_an_answer_entered_before_the_first_occurrence_goes_to_it():
    out = brief_service.to_inputs(BRIEF, _rec(
        E8=[{"value": "2027-02-10", "date": "2027-02-10"}],
        e8_case=[{"value": "anc", "date": "2027-02-09"}]))
    assert out["events"][0]["e8_case"] == "anc"
