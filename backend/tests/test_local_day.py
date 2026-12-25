"""Which day it is (whole-app check, no. 71): at 1:45 am in India the server's own clock still says yesterday."""
import sys
from datetime import date, datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import local_day  # noqa: E402
import server  # noqa: E402
import test_right_numbers as rn  # noqa: E402
from test_access_fixes import bearer, hospital, join, mail, trial_of  # noqa: E402,F401
from test_registration_fixes import client, codes, run  # noqa: E402,F401
from test_trials_and_pis import add_site  # noqa: E402

AT = datetime(2026, 12, 24, 20, 15, tzinfo=timezone.utc)          # 25 December, 1:45 am in India
INDIA = {"X-MTB-Timezone": "Asia/Kolkata"}


@pytest.fixture
def night(monkeypatch):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return AT.astimezone(tz) if tz else AT.replace(tzinfo=None)
    monkeypatch.setattr(local_day, "datetime", Clock)


def test_the_day_is_the_callers_and_never_leaks_into_the_next_request(night):
    assert local_day.today() == date(2026, 12, 24)
    token = local_day.begin("Asia/Kolkata")
    assert local_day.today() == date(2026, 12, 25)
    assert local_day.start_of_today() == datetime(2026, 12, 25, tzinfo=timezone.utc)
    local_day.fallback("America/New_York")                        # the request's own zone wins
    assert local_day.today() == date(2026, 12, 25)
    local_day.end(token)
    assert local_day.today() == date(2026, 12, 24)
    for bad in ("", None, "../../etc/passwd", "Nowhere/At all", "x" * 500):
        token = local_day.begin(bad)
        assert local_day.today() == date(2026, 12, 24)
        local_day.end(token)


def test_a_stored_visit_is_overdue_only_after_its_last_day(night):
    def status(day):
        return server._effective_visit_status({"status": "scheduled", "scheduled_date": datetime(2026, 12, day, tzinfo=timezone.utc)})
    assert [status(d) for d in (23, 24, 25)] == ["overdue", "due", "planned"]
    token = local_day.begin("Asia/Kolkata")
    assert [status(d) for d in (24, 25, 26)] == ["overdue", "due", "planned"]
    local_day.end(token)


def test_home_shows_todays_visits_just_after_midnight(codes, mail, night, monkeypatch):
    monkeypatch.setattr(rn, "TODAY", date(2026, 12, 25))
    late, today = rn.record(-22, -22), rn.record(0, 0)            # Visit 2 closed on 19 December; Visit 1 done today

    async def flow():
        async with client() as cli:
            sponsor, pi = await join(cli, codes), await hospital(cli, codes, role="PI")
            trial = await trial_of(cli, sponsor)
            await add_site(cli, sponsor, trial, pi["user"]["email"], pi["user"]["organization"])
            await rn.patients_of(trial, pi, late, today)

            async def home(**headers):
                r = await cli.get("/api/pi/dashboard", headers={**bearer(pi), **headers})
                assert r.status_code == 200, r.text
                return r.json(), [t["days_overdue"] for t in r.json()["tasks"] if t.get("days_overdue")]
            body, days = await home(**INDIA)
            assert (body["today"]["completed"], body["today"]["total"], days) == (1, 1, [6])
            # an older app does not say where it is: the zone the phone registered for push is used
            assert (await home())[1] == [5]
            await server.db.users.update_one({"id": pi["user"]["id"]}, {"$set": {"timezone": "Asia/Kolkata"}})
            assert (await home())[1] == [6]
            attention = await cli.get("/api/brief/attention", headers={**bearer(pi), **INDIA})
            assert attention.json()["asOf"] == "2026-12-25"
    run(flow())
