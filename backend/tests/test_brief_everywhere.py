"""Protocol-brief patients on the screens that used to read only legacy visit rows (2026-12-21): staff tasks and
dashboard overdue, sponsor/report visit counts, and visit reminders. No database: the schedule is a fixed result."""

import asyncio
import sys
from datetime import date
from pathlib import Path
from types import SimpleNamespace
from unittest.mock import AsyncMock, Mock

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import brief_service as bs
import server

BRIEF = {
    "inputs": [{"id": "eligible", "name": "Eligible?", "type": "choice", "stage": "V2", "choices": ["yes", "no"]}],
    "events": [],
    "visits": [{"id": "V1", "name": "Screening", "mode": "onsite"}, {"id": "V2", "name": "Baseline", "mode": "onsite"},
               {"id": "V3", "name": "Call", "mode": "telephone"}, {"id": "V4", "name": "Week 4", "mode": "other"},
               {"id": "V5", "name": "Week 12", "mode": "onsite"}],
}


def visit(vid, status, date, earliest=None, latest=None, n=1):
    return {"visit": vid, "n": n, "name": f"Visit {vid}", "status": status, "date": date,
            "earliest": earliest, "latest": latest}


RESULT = {"asOf": "2026-12-21", "ended": None, "askedAt": {}, "pending": [{"input": "eligible", "neededFor": ["V3"]}],
          "visits": [
              visit("V1", "done", "2026-12-01"),
              visit("V2", "planned", "2026-12-10", "2026-12-08", "2026-12-12"),   # overdue (window closed)
              visit("V3", "planned", "2026-12-21"),                               # today
              visit("V4", "planned", "2026-12-28", "2026-12-26", "2026-12-30"),   # in 7 days
              visit("V5", "planned", "2027-03-01"),                               # far ahead
              visit("V6", "not_applicable", "2026-12-22"),                         # another arm
              visit("V7", "waiting", None),                                         # waits for an entry
          ]}


def test_visit_counts():
    assert bs.visit_counts(RESULT) == {"total": 6, "completed": 1, "upcoming": 4, "overdue": 1, "missed": 0}
    assert bs.visit_counts({"error": "x"})["total"] == 0


def test_reminder_visits_window_and_modes():
    got = {v["visit"]: v for v in bs.reminder_visits(BRIEF, RESULT)}
    # V2 closed 9 days ago (> 7 back), V5 is > 14 days ahead, V7 has no date, V1 done
    assert sorted(got) == ["V3", "V4"]
    assert got["V3"]["mode"] == "TELEPHONE" and got["V4"]["mode"] is None
    assert got["V3"]["key"] == "brief:V3#1"
    # a visit still planned after participation ended (early termination, follow-up) is reminded about too (2026-12-24)
    assert {v["visit"] for v in bs.reminder_visits(BRIEF, {**RESULT, "ended": {"date": "2026-12-20"}})} == {"V3", "V4"}


def test_brief_tasks(monkeypatch):
    patient = {"id": "p1", "trial_id": "t1", "subject_id": "S-001", "brief": {"record": {}}}
    schedule = AsyncMock(return_value=({"brief": BRIEF}, RESULT))
    monkeypatch.setattr(server.brief_routes, "schedule_for", schedule)
    monkeypatch.setattr(server.local_day, "today", lambda: date(2026, 12, 21))
    tasks = asyncio.run(server._brief_tasks([patient, {"id": "legacy", "trial_id": "t1"}]))
    by_type = {t["type"]: t for t in tasks}
    assert set(by_type) == {"overdue_visit", "visit_today", "brief_decision"}
    assert by_type["overdue_visit"]["days_overdue"] == 9 and by_type["overdue_visit"]["source"] == "brief"
    assert by_type["overdue_visit"]["visit_key"] == "V2#1"
    assert by_type["visit_today"]["due_label"] == "Today"
    assert by_type["brief_decision"]["input"] == "eligible"
    assert all("visit_instance_id" not in t for t in tasks)
    schedule.assert_awaited_once()   # the legacy patient is not worked out


def test_schedules_for_memo(monkeypatch):
    patient = {"id": "p1", "trial_id": "t1", "brief": {"record": {}}}
    schedule = AsyncMock(return_value=({"brief": BRIEF}, RESULT))
    monkeypatch.setattr(server.brief_routes, "schedule_for", schedule)
    memo: dict = {}
    asyncio.run(server.brief_routes.schedules_for(None, [patient], "2026-12-21", memo))
    again = asyncio.run(server.brief_routes.schedules_for(None, [patient], "2026-12-21", memo))
    assert again["p1"][1] is RESULT and schedule.await_count == 1


def test_brief_reminders_created(monkeypatch):
    inserted = []
    notes = Mock()
    notes.find.return_value = SimpleNamespace(to_list=AsyncMock(return_value=[]))
    notes.insert_many = AsyncMock(side_effect=lambda docs: inserted.extend(docs))
    notes.update_many = AsyncMock()
    monkeypatch.setattr(server, "db", SimpleNamespace(notifications=notes, users=Mock()))
    monkeypatch.setattr(server.local_day, "today", lambda: date(2026, 12, 21))
    patient = {"id": "p1", "trial_id": "t1", "user_id": "u1", "brief": {"record": {}}}
    asyncio.run(server._sync_brief_reminders_for_one_patient(patient, ({"brief": BRIEF}, RESULT)))
    by_key = {d["logical_key"]: d for d in inserted}
    assert sorted(by_key) == ["brief:V3#1", "brief:V4#1"]
    # a telephone call never asks the patient to come in; no stated mode gets the neutral wording
    assert by_key["brief:V3#1"]["title"] == "Study contact" and "contact you" in by_key["brief:V3#1"]["body"]
    assert by_key["brief:V4#1"]["requires_attendance"] is False
    assert all(d["user_id"] == "u1" and d["type"] == "visit_reminder" and d["source"] == "brief" for d in inserted)
