"""The template check's nominal dates (2026-12-16, CRD-09 hand run: a correct template failed Dates 0/4 and wasted 3 fix
rounds): counted from the anchor visit's own day, and only within the anchor's period when day numbers restart."""
import sys
from datetime import date
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "codegen"))
from check_coverage import expected_dates  # noqa: E402

A = date(2027, 1, 4)


def _v(i, period, day, anchor, schedule="main"):
    return {"id": i, "period": period, "day": day, "anchor": anchor, "schedule": schedule}


def test_crossover_days_restart_each_period_and_the_anchor_is_day_1():
    brief = {"time_convention": {"anchor_visit": "V3", "day_zero_exists": True},
             "visits": [_v("V2", "P1", 0, "V3"), _v("V3", "P1", 1, "dose"), _v("V4", "P1", 2, "V3"), _v("V5", "P1", 3, "V3"),
                        _v("V6", "P2", 0, "V7"), _v("V7", "P2", 1, "V3"), _v("V8", "P2", 2, "V7")]}
    assert expected_dates(brief, A) == {"V2": "2027-01-03", "V4": "2027-01-05", "V5": "2027-01-06"}


def test_one_running_day_count_is_unchanged():
    brief = {"time_convention": {"anchor_visit": "BL", "day_zero_exists": False},
             "visits": [_v("SCR", "S", -14, "BL"), _v("BL", "T", 1, "start"), _v("W1", "T", 8, "BL"), _v("W20", "E", 141, "BL"),
                        _v("M1", "M", 1, "X", "other"), _v("M8", "M", 8, "M1", "other")]}
    assert expected_dates(brief, A) == {"SCR": "2026-12-21", "W1": "2027-01-11", "W20": "2027-05-24"}


def test_day_zero_anchor_counts_from_itself():
    brief = {"time_convention": {"anchor_visit": "D0", "day_zero_exists": True},
             "visits": [_v("D0", "P", 0, "start"), _v("D7", "P", 7, "D0")]}
    assert expected_dates(brief, A) == {"D7": "2027-01-11"}
