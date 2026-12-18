"""One-sided date relations (>=, <=, >, <) set the made-up test patient's enrolment dates (2026-12-18, NCT01302080:
`baseline_date >= consent_date` and `baseline_date <= treatment_start_date + 45 days` were not read, so consent and
treatment start were put on the Baseline day and listed to review)."""
from datetime import date

import anchor as an


def test_gap_reads_one_sided_limits_in_either_order():
    g = an._gap
    assert g("baseline_date >= consent_date (after permission)", "baseline_date", "consent_date") == (0, None)
    assert g("baseline_date <= treatment_start_date + 45 days", "baseline_date", "treatment_start_date") == (None, 45)
    assert g("day1_date >= screening_date + 14", "day1_date", "screening_date") == (14, None)
    assert g("day1_date > screening_date", "day1_date", "screening_date") == (1, None)
    assert g("screening_date + 2 weeks <= day1_date", "day1_date", "screening_date") == (14, None)   # reversed order
    assert g("consent_date <= baseline_date", "baseline_date", "consent_date") == (0, None)
    assert g("screening_date + 1 <= day1_date <= screening_date + 28", "day1_date", "screening_date") == (1, 28)
    assert g("day1_date = screening_date + 7", "day1_date", "screening_date") == (7, 7)


def test_gap_ignores_other_inputs_months_and_prose():
    g = an._gap
    assert g("treatment_start_date <= enrollment_date + 45 days", "baseline_date", "consent_date") is None
    assert g("baseline_date <= consent_date + 3 months", "baseline_date", "consent_date") is None   # no fixed day count
    assert g("screening up to 4 weeks before", "day1_date", "screening_date") is None
    assert g("my_baseline_date >= consent_date", "baseline_date", "consent_date") is None           # whole ids only
    assert g("day1_date in [screening_date + 1, screening_date + 28]", "day1_date", "screening_date") == (1, 28)


def _brief(*rules):
    return {"time_convention": {"anchor_visit": "V1", "day_zero_exists": False},
            "inputs": [{"id": "baseline_date", "type": "date", "stage": "initial", "note": "date of the Baseline visit (anchor)"},
                       {"id": "screening_date", "type": "date", "stage": "initial", "note": "screening"}],
            "relations": [{"frm": "screening_date", "to": "V1", "rule": r} for r in rules]}


def test_enrolment_dates_use_one_sided_limits():
    day = date(2026, 1, 15)
    b = _brief("baseline_date >= screening_date + 14")
    assert an.anchor_input_of(b) == "baseline_date"
    assert an.enrolment_dates(b, day) == ({"baseline_date": "2026-01-15", "screening_date": "2026-01-01"}, [])
    same_day_ok = an.enrolment_dates(_brief("baseline_date >= screening_date"), day)
    assert same_day_ok == ({"baseline_date": "2026-01-15", "screening_date": "2026-01-15"}, [])   # stated, not reviewed
    two = an.enrolment_dates(_brief("baseline_date >= screening_date + 3", "baseline_date <= screening_date + 28"), day)
    assert two == ({"baseline_date": "2026-01-15", "screening_date": "2026-01-12"}, [])
    clash = an.enrolment_dates(_brief("baseline_date >= screening_date + 30", "baseline_date <= screening_date + 10"), day)
    assert "cannot all hold" in clash[1][0]
