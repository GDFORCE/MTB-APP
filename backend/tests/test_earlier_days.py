"""How a patient's schedule looked on an earlier day, and extra visits taken off (2026-12-28, owner; screen 273)."""
from datetime import datetime, timedelta, timezone

from test_archived_and_site_numbers import get, org, patient, someone, trial
from test_audit_trail import auth
from test_new_schedule_to_confirm import send
from test_registration_fixes import client, run
from test_right_numbers import FRESH, day, record

import server


def ago(days):
    return (datetime.now(timezone.utc) - timedelta(days=days)).replace(hour=9)


def test_an_earlier_day_shows_the_record_of_that_day():
    async def flow():
        pharma, care = await org("Pharma", "sponsor"), await org("Care", "site")
        boss, pi, other = await someone("sponsor", pharma, "boss", org_admin=True), await someone("pi", care, "pi"), await someone("pi", care, "other")
        study = await trial(boss, pharma["name"])
        him = await patient(study, pi, record(-20, -20, -5), created_at=ago(20), brief_revision=2)
        # Day 1 was first typed 10 days later than it was; corrected 12 days ago. Visit 2 was recorded 5 days ago.
        for n, rec, days in ((0, record(-10), 12), (1, record(-20, -20), 5)):
            await server.db.patient_brief_revisions.insert_one({"_id": f"{him['id']}:{n}", "patient_id": him["id"], "revision": n, "record": rec, "replaced_at": ago(days).strftime("%Y-%m-%dT%H:%M:%SZ")})
        at = lambda who, offset: get(who, f"/patients/{him['id']}/brief/on", day=day(offset))  # noqa: E731
        first = await at(pi, -13)
        assert [(v["date"], v["status"]) for v in first["schedule"]["visits"]] == [(day(-10), "planned"), (day(4), "planned"), (day(18), "planned")]
        assert (first["before"], first["after"], first["problem"]) == (day(-20), day(-12), "")
        second = await at(pi, -6)                                              # late on that day, done today
        assert [(v["date"], v["status"]) for v in second["schedule"]["visits"]][:2] == [(day(-20), "done"), (day(-6), "planned")]
        assert (await at(pi, -5))["schedule"]["visits"][1]["status"] == "done"
        assert (await at(pi, -21))["problem"].startswith("This patient had not joined") and (await at(pi, -21))["schedule"] is None
        seen = await at(boss, -6)
        assert "conditions" not in seen["schedule"]["visits"][0] and len(seen["schedule"]["visits"]) == 3
        for who, path, code in ((other, day(-6), 403), (pi, day(0), 200), (boss, day(0), 200), (pi, day(3), 422)):
            async with client() as cli:
                r = await cli.get(f"/api/patients/{him['id']}/brief/on", headers=auth(who), params={"day": path})
            assert r.status_code == code
        # A record that was not kept: the day is not shown, never guessed.
        await server.db.patient_brief_revisions.delete_one({"_id": f"{him['id']}:0"})
        gap = await at(pi, -13)
        assert gap["schedule"] is None and "was not kept" in gap["problem"] and (await at(pi, -4))["schedule"]
    run(flow())


def test_an_extra_visit_that_is_taken_off_stays_stored():
    async def flow():
        care = await org("Care", "site")
        pi, other = await someone("pi", care, "pi"), await someone("pi", care, "other")
        study = await trial(pi)
        him = await patient(study, pi, FRESH, brief=None)
        extra = await send(pi, "POST", f"/patients/{him['id']}/visits", {"name": "Extra visit", "scheduled_date": day(3)}, 201)
        await send(pi, "DELETE", f"/patients/{him['id']}/visits/{extra['id']}", {"reason": "entered twice"})
        assert await get(pi, f"/patients/{him['id']}/visits") == []
        (gone,) = await get(pi, f"/patients/{him['id']}/removed-visits")
        assert (gone["name"], gone["date"][:10], gone["by"], gone["reason"]) == ("Extra visit", day(3), pi["full_name"], "entered twice")
        async with client() as cli:
            assert (await cli.get(f"/api/patients/{him['id']}/removed-visits", headers=auth(other))).status_code == 403
    run(flow())
