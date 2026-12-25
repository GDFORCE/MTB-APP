"""Visits after participation ended (2026-12-24): an early-termination visit due on the day of the stop, and the
follow-up after it, were shown as cancelled to the patient and the staff."""
import brief_service as bs

BRIEF = {"visits": [{"id": v} for v in ("V1", "V2", "V3", "ET", "FU")], "decisions": [], "activities": [],
         "events": [{"id": "E1", "name": "Withdrawal", "inputs": []}],
         "inputs": [{"id": "day1_date", "type": "date", "stage": "initial"}]}
CODE = '''
from datetime import date, timedelta

def generate_schedule(inputs, today):
    d1 = date.fromisoformat(inputs["day1_date"])
    done = inputs.get("actual_visit_dates") or {}
    gone = next((e["date"] for e in inputs.get("events") or [] if e["id"] == "E1"), None)
    rows = []
    def row(v, day, status="planned"):
        rows.append({"id": v, "visit": v, "n": 1, "name": v, "status": "done" if v in done else status, "actual": done.get(v),
                     "target": day.isoformat() if day else None, "window_start": None, "window_end": None})
    row("V1", d1)
    row("V2", d1 + timedelta(days=14))                      # not touched by the withdrawal: the template forgot it
    row("V3", d1 + timedelta(days=28), "cancelled" if gone else "planned")
    row("ET", date.fromisoformat(gone) if gone else None, "planned" if gone else "not_applicable")
    row("FU", d1 + timedelta(days=60))                      # a safety call that keeps its date
    return {"visits": rows, "ended": {"date": gone, "why": "withdrawal"} if gone else None, "pending_inputs": [], "flags": []}
'''


def rows(record, as_of, root):
    out = bs.dates({"brief": BRIEF, "template": {"code": CODE}}, record, as_of, root)
    assert not out.get("error"), out
    return {v["visit"]: v["status"] for v in out["visits"]}, out


def record(end=None):
    return {"visits": {"V1": [{"n": 1, "date": "2026-12-01", "status": "done"}]},
            "inputs": {"day1_date": [{"value": "2026-12-01", "date": "2026-12-01"}],
                       **({"E1": [{"value": end, "date": end}]} if end else {})}}


def test_the_early_stop_visit_and_the_follow_up_stay_planned(tmp_path):
    assert rows(record(), "2026-12-10", tmp_path)[0] == {"V1": "done", "V2": "planned", "V3": "planned",
                                                        "ET": "not_applicable", "FU": "planned"}
    got, out = rows(record("2026-12-10"), "2026-12-10", tmp_path)
    assert got == {"V1": "done", "V2": "cancelled", "V3": "cancelled", "ET": "planned", "FU": "planned"}
    assert [v["visit"] for v in bs.attention(BRIEF, out)["today"]] == ["ET"]
    assert bs.summary(out)["status"] == "ended" and bs.summary(out)["next_visit"]["name"] == "ET"


def test_a_visit_before_a_stop_still_ahead_is_not_missed(tmp_path):
    assert rows(record("2026-12-20"), "2026-12-10", tmp_path)[0]["V2"] == "planned"     # 15 Dec, stop on 20 Dec
    assert rows(record("2026-12-20"), "2026-12-21", tmp_path)[0]["V2"] == "missed"


def test_a_template_that_forgot_the_end_keeps_nothing_planned():
    value = {"visits": [{"visit": "V3", "status": "planned", "target": "2027-01-10"}], "ended": {"date": "2027-01-01"}}
    assert bs.visits_after_end(value, {"visits": value["visits"]}) == set()
    # what the template answered stands when the schedule before the end is not known
    assert bs.visits_after_end(value, None) == {("V3", 1)}
