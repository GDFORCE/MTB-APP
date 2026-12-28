"""Every 3 months: who may still get in (screen 300), and why somebody was changed (screen 301); 2026-12-28, owner."""
from datetime import datetime, timedelta, timezone

import access_review
import server
from test_archived_and_site_numbers import FRESH, get, org, patient, someone, trial
from test_audit_trail import auth
from test_new_schedule_to_confirm import send
from test_registration_fixes import client, run

NOW = datetime.now(timezone.utc).replace(microsecond=0)


async def begin(at, *orgs):
    """The worker for these organizations only: the shared test database holds others."""
    real = server.db.organizations.find

    class Only:
        def __getattr__(self, key):
            return getattr(server.db, key)

        class organizations:
            find = staticmethod(lambda flt, fields=None: real({**flt, "id": {"$in": [o["id"] for o in orgs]}}, fields))
    return await access_review.run(Only(), at)


async def notices(who):
    return [n["body"] for n in await server.db.notifications.find({"user_id": who["id"], "code": "S33"}).sort("created_at", 1).to_list(None)]


def test_three_months_are_calendar_months():
    day = lambda y, m, d: datetime(y, m, d, tzinfo=timezone.utc)  # noqa: E731
    assert [access_review.in_three_months(day(*x)) for x in ((2026, 12, 28), (2026, 11, 30), (2027, 11, 30), (2026, 1, 31), (2026, 9, 5))] == [
        day(2027, 3, 28), day(2027, 2, 28), day(2028, 2, 29), day(2026, 4, 30), day(2026, 12, 5)]


def test_the_list_is_asked_answered_and_closed():
    async def flow():
        await server.db.app_facts.update_one({"_id": "installed"}, {"$set": {"at": NOW - timedelta(days=200)}}, upsert=True)
        care, new, one = await org("Care", "site"), await org("New", "site"), await org("One", "site")
        for o, days in ((care, 400), (new, 60), (one, 400)):
            await server.db.organizations.update_one({"id": o["id"]}, {"$set": {"created_at": NOW - timedelta(days=days)}})
        head, second = await someone("site", care, "head", org_admin=True), await someone("pi", care, "second", org_admin=True)
        pi, crc = await someone("pi", care, "pi", last_used_at=NOW - timedelta(days=120)), await someone("crc", care, "crc")
        gone = await someone("crc", care, "gone", status="Deactivated")
        await someone("site", new, "newhead", org_admin=True), await someone("site", one, "alone", org_admin=True)
        study = await trial(pi)
        await patient(study, pi, FRESH, crc=crc)
        assert (await get(head, "/access-review"))["open"] is False
        assert await begin(NOW, care, new, one) == 1                    # not the new organization, and nobody goes through a list of one
        assert await begin(NOW, care, new, one) == 0
        assert len(await notices(head)) == len(await notices(second)) == 1 and not await notices(pi)
        path = f"/org/{care['id']}/access-review"
        page = await get(head, path)
        people = {p["id"]: p for p in page["people"]}
        assert set(people) == {head["id"], second["id"], pi["id"], crc["id"]} and gone["id"] not in people
        assert (page["done"], page["all"], people[head["id"]]["you"]) == (0, 4, True)
        assert (people[pi["id"]]["trials"], people[crc["id"]]["trials"], people[head["id"]]["trials"]) == (1, 1, None)
        assert people[pi["id"]]["last_seen"][:10] == (NOW - timedelta(days=120)).date().isoformat() and people[crc["id"]]["last_seen"] is None
        await send(pi, "GET", path, None, 403)
        await send(head, "POST", f"{path}/{head['id']}/keep", {}, 403)                      # nobody for themselves
        assert (await send(head, "POST", f"{path}/{pi['id']}/keep", {}, 200))["done"] == 1
        assert (await send(second, "POST", f"{path}/{pi['id']}/keep", {}, 200))["done"] == 1     # answered already
        assert await server.db.audit_logs.count_documents({"action": "org.access_keep", "target_id": pi["id"]}) == 1
        # The day before the last day, once more; the list stays open after it.
        for days, count in ((12, 1), (13.5, 2), (13.6, 2), (40, 2)):
            await begin(NOW + timedelta(days=days), care)
            assert len(await notices(head)) == count
        assert (await get(head, "/access-review"))["open"] is True and await begin(NOW + timedelta(days=100), care) == 0
        # Remove is the removal of the Members page, with a reason and the handover.
        await send(head, "DELETE", f"/org/{care['id']}/members/{crc['id']}", {"choices": [{"group": care["name"], "to": None}], "reason": "  "}, 422)
        plan = await get(head, f"/org/{care['id']}/members/{crc['id']}/handover", leaving=True)
        await send(head, "DELETE", f"/org/{care['id']}/members/{crc['id']}", {"choices": [{"group": g["key"], "to": None} for g in plan["groups"]], "reason": "Left the hospital"}, 200)
        page = await get(second, path)
        assert {p["id"]: p["answer"] for p in page["people"]}[crc["id"]] == "removed" and page["done"] == 2
        await send(head, "POST", f"{path}/{second['id']}/keep", {}, 200)
        assert (await send(second, "POST", f"{path}/{head['id']}/keep", {}, 200))["open"] is False
        assert (await get(head, path))["finished"]
        assert not await server.db.notifications.count_documents({"user_id": head["id"], "code": "S33", "read": False})
        assert [await begin(NOW + timedelta(days=d), care) for d in (80, 95)] == [0, 1]
    run(flow())


def test_why_somebody_was_changed_is_read_by_administrators_only():
    async def flow():
        care = await org("Care", "site")
        head, pi, crc = await someone("site", care, "head", org_admin=True), await someone("pi", care, "pi"), await someone("crc", care, "crc")
        await send(head, "POST", f"/org/{care['id']}/members/{pi['id']}/make-admin", {"reason": "a"}, 422)
        await send(head, "POST", f"/org/{care['id']}/members/{pi['id']}/make-admin", {"reason": "Runs the study team"}, 200)
        await send(head, "DELETE", f"/org/{care['id']}/members/{crc['id']}", {"reason": "Account not safe"}, 200)
        rows = {r["action"]: r["reason"] for r in (await get(head, "/audit/entries"))["items"] if r["action"].startswith("org.member")}
        assert rows == {"org.member_make_admin": "Runs the study team", "org.member_remove": "Account not safe"}
        told = await server.db.notifications.find({"user_id": {"$in": [pi["id"], crc["id"]]}}).to_list(None)
        assert "Runs the study team" not in str(told) and "not safe" not in str(told)
        async with client() as cli:                                      # an older app asks nothing
            other = await someone("crc", care, "other")
            assert (await cli.delete(f"/api/org/{care['id']}/members/{other['id']}", headers=auth(head))).status_code == 200
        row = await server.db.audit_logs.find_one({"action": "org.member_remove", "target_id": other["id"]})
        assert row["reason"] == access_review.OLDER_APP
    run(flow())
