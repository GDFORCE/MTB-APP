"""Each hospital's own time zone (2026-12-28, owner; screen 275): "today", "late" and reminders follow the hospital that
treats the patient, for every reader. Without one everything stays as before."""
import uuid
from datetime import datetime, timedelta, timezone

import pytest

import hospital_days
import local_day
import server
from test_archived_and_site_numbers import get, org, patient, someone, trial
from test_audit_trail import auth
from test_new_schedule_to_confirm import send
from test_registration_fixes import client, run
from test_right_numbers import FRESH, day, record

AT = datetime.now(timezone.utc).replace(hour=20, minute=15)         # already tomorrow in India, still today in London


@pytest.fixture(autouse=True)
def evening(monkeypatch):
    class Clock(datetime):
        @classmethod
        def now(cls, tz=None):
            return AT.astimezone(tz) if tz else AT.replace(tzinfo=None)
    monkeypatch.setattr(local_day, "datetime", Clock)
    hospital_days.forget()
    yield
    hospital_days.forget()


async def seen(who, him):
    """What the lists say about this patient: (late visits, the day the schedule is read on)."""
    row = next(p for p in await get(who, "/patients") if p["id"] == him["id"])
    return row["overdue_count"]


def test_every_reader_gets_the_hospitals_day():
    async def flow():
        pharma, care = await org("Pharma", "sponsor"), await org("Care", "site")
        boss, pi = await someone("sponsor", pharma, "boss", org_admin=True), await someone("pi", care, "pi")
        head, plain = await someone("site", care, "head", org_admin=True), await someone("crc", care, "plain")
        study = await trial(boss, pharma["name"])
        asha = await someone("patient", {"name": ""}, "asha")
        him = await patient(study, pi, record(-16, -16), user_id=asha["id"], crc_id=plain["id"])      # Visit 2's last day is today in London
        last = await get(pi, f"/patients/{him['id']}/brief", asOf=day(0))
        window = next(v for v in last["schedule"]["visits"] if v["status"] == "planned")
        away = (datetime.fromisoformat(day(0)) - datetime.fromisoformat((window.get("latest") or window["date"])[:10])).days
        him = him | {"brief": {"record": record(-16 + away, -16 + away)}}
        await server.db.patients.update_one({"id": him["id"]}, {"$set": {"brief": him["brief"]}})
        old = await patient(study, pi, FRESH, brief=None)
        await server.db.visit_instances.insert_one({"id": str(uuid.uuid4()), "patient_id": old["id"], "trial_id": study["id"], "name": "Visit 1", "status": "scheduled",
                                                    "scheduled_date": datetime.fromisoformat(day(0)).replace(tzinfo=timezone.utc)})
        assert [await seen(who, p) for who in (pi, boss) for p in (him, old)] == [0, 0, 0, 0]
        page = await get(head, f"/org/{care['id']}/time-zone")
        assert page["hospitals"] == [{"id": "", "name": care["name"], "zone": "", "words": ""}]
        assert {"id": "Asia/Kolkata", "words": "India (UTC +5:30)"} in page["zones"] and page["suggested"] == ""
        async with client() as cli:
            for who, zone, code in ((plain, "Asia/Kolkata", 403), (boss, "Asia/Kolkata", 403), (head, "Nowhere/Here", 422), (head, "Asia/Calcutta", 200)):
                assert (await cli.put(f"/api/org/{care['id']}/time-zone", json={"zone": zone}, headers=auth(who))).status_code == code
            r = await cli.get(f"/api/org/{care['id']}/time-zone", headers={**auth(head), "X-MTB-Timezone": "Asia/Calcutta"})
        assert r.json()["suggested"] == "Asia/Kolkata" and r.json()["hospitals"][0]["words"] == "India (UTC +5:30)"
        # The hospital's day has begun: late for everybody, also for the sponsor in London.
        assert [await seen(who, p) for who in (pi, boss) for p in (him, old)] == [1, 1, 1, 1]
        for who, path in ((pi, f"/patients/{him['id']}/brief"), (asha, "/me/brief")):
            assert (await get(who, path, asOf=day(0)))["schedule"]["asOf"] == day(1)
        assert [(await get(who, "/system"))["zone"] for who in (pi, asha, boss)] == ["Asia/Kolkata", "Asia/Kolkata", ""]
        row = await server.db.audit_logs.find_one({"action": "org.time_zone", "org_id": care["id"]})
        assert row["diff"][0]["to"] == "India (UTC +5:30)"
        # The visit can be recorded on the hospital's today, not on a later day.
        body = lambda offset: {"record": record(-16 + away, -16 + away, offset), "revision": 1, "reason": "Came one day late"}  # noqa: E731
        await send(pi, "PUT", f"/patients/{him['id']}/brief", body(2), 422)
        await send(pi, "PUT", f"/patients/{him['id']}/brief", body(1), 200)
    run(flow())


def test_each_hospital_of_an_smo_has_its_own_and_reminders_follow_it():
    async def flow():
        smo = await org("Network", "smo")
        for word, zone in (("East", "Asia/Tokyo"), ("West", None)):
            await server.db.org_sites.insert_one({"id": f"{word}-{smo['id']}", "org_id": smo["id"], "name": f"{word} {smo['id'][:4]}", "status": "active", "trial_ids": []})
        head = await someone("smo", smo, "head", org_admin=True)
        east, west = [await someone("pi", smo, w, sites=[f"{w} {smo['id'][:4]}"]) for w in ("East", "West")]
        study = await trial(head)
        a, b = await patient(study, east, FRESH), await patient(study, west, FRESH)
        await send(head, "PUT", f"/org/{smo['id']}/time-zone", {"zone": "Asia/Tokyo", "site_id": f"East-{smo['id']}"}, 200)
        await send(head, "PUT", f"/org/{smo['id']}/time-zone", {"zone": "Asia/Tokyo"}, 404)
        found = await hospital_days.zones(server.db, [a, b])
        assert {k: str(z) for k, z in found.items()} == {a["id"]: "Asia/Tokyo"}
        assert [str(await hospital_days.of_person(server.db, who) or "") for who in (east, west, head)] == ["Asia/Tokyo", "", ""]
        asked = {}
        real = server.brief_routes.schedules_for

        async def watch(db, patients, as_of, memo=None, exact=False):
            asked.update({p["id"]: (as_of, exact) for p in patients})
            return await real(db, patients, as_of, memo, exact)
        server.brief_routes.schedules_for = watch
        try:
            await server.brief_notification_pass(AT)
        finally:
            server.brief_routes.schedules_for = real
        assert (asked[a["id"]], asked[b["id"]]) == ((day(1), True), (day(0), True))
    run(flow())
