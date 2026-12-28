"""Serious adverse events: two deadlines and their reminders (2026-12-28, owner; screen 263)."""
import uuid
from datetime import datetime, timedelta, timezone
from zoneinfo import ZoneInfo

from test_archived_and_site_numbers import archive, get, org, patient, someone, trial
from test_audit_trail import auth
from test_registration_fixes import client, run

import serious_events
import server

INDIA = ZoneInfo("Asia/Kolkata")


async def call(who, method, path, body=None, code=200):
    async with client() as cli:
        r = await cli.request(method, f"/api{path}", headers={**auth(who), "X-MTB-Timezone": "Asia/Kolkata"}, json=body)
    assert r.status_code == code, (path, r.text)
    return r.json()


def test_it_has_two_deadlines_and_reminds_until_it_is_reported():
    async def flow():
        care = await org("Care", "site")
        pi, crc, other = [await someone(r, care, w) for r, w in (("pi", "pi"), ("crc", "crc"), ("crc", "other"))]
        study = await trial(pi)
        him = await patient(study, pi, crc=crc)
        path, before = f"/patients/{him['id']}/serious-events", (await get(pi, f"/patients/{him['id']}/brief"))["schedule"]
        heard = datetime.now(INDIA).replace(second=0, microsecond=0) - timedelta(hours=1)
        body = {"id": str(uuid.uuid4()), "happened": (heard - timedelta(days=1)).date().isoformat(), "heard_day": heard.date().isoformat(), "heard_time": f"{heard:%H:%M}"}
        await call(other, "POST", path, body, 403)
        await call(crc, "POST", path, {**body, "heard_day": (heard + timedelta(days=1)).date().isoformat()}, 422)
        await call(crc, "POST", path, {**body, "happened": (heard + timedelta(days=1)).date().isoformat()}, 422)
        for _ in range(2):                                                  # sent twice: one entry
            got = await call(crc, "POST", path, body)
        assert got["first"]["due"] == f"{heard + timedelta(days=1):%Y-%m-%dT%H:%M}" and got["full"]["due"] == (heard.date() + timedelta(days=14)).isoformat()
        assert len(await call(pi, "GET", path)) == 1
        (told,) = await server.db.notifications.find({"code": "S31", "params.id": him["id"]}).to_list(None)
        assert told["user_id"] == pi["id"] and told["urgent"] and "Made Up" not in told["body"]
        after = (await get(pi, f"/patients/{him['id']}/brief"))["schedule"]
        assert after == before                                              # no visit changes

        async def reminded(hours):
            await serious_events.remind(server.db, heard.astimezone(timezone.utc) + timedelta(hours=hours))
            rows = await server.db.notifications.find({"code": "S32", "params.id": him["id"], "user_id": pi["id"]}).to_list(None)
            return [n["title"].split(": ")[1] for n in sorted(rows, key=lambda n: str(n["created_at"]))]
        assert await reminded(2) == [] and await reminded(19) == ["first report due"] and await reminded(20) == ["first report due"]
        assert await reminded(25) == ["first report due", "first report is late"]
        await call(crc, "PUT", f"/serious-events/{body['id']}/reported", {"which": "first", "day": heard.date().isoformat()})
        assert (await reminded(24 * 13 + 1))[2:] == ["full report due"]
        await call(crc, "PUT", f"/serious-events/{body['id']}/reported", {"which": "full", "day": (heard + timedelta(days=3)).date().isoformat()}, 422)
        done = await call(crc, "PUT", f"/serious-events/{body['id']}/reported", {"which": "full", "day": heard.date().isoformat()})
        assert done["full"]["reported"] == heard.date().isoformat() and len(await reminded(24 * 20)) == 3

        # Also in an archived trial; an entry by mistake is taken off with a reason and stays stored.
        await archive(study)
        second = {**body, "id": str(uuid.uuid4())}
        await call(pi, "POST", path, second)
        await call(pi, "POST", f"/serious-events/{second['id']}/remove", {"reason": " "}, 422)
        await call(pi, "POST", f"/serious-events/{second['id']}/remove", {"reason": "Another patient"})
        assert [e["id"] for e in await call(pi, "GET", path)] == [body["id"]] and await server.db.serious_events.find_one({"id": second["id"]})
        rows = (await get(pi, f"/audit/patients/{him['id']}"))["items"]
        assert "Serious adverse event entered" in [r["title"] for r in rows] and any(r["reason"] == "Another patient" for r in rows)
        assert "erious" not in str(await server.audit_trail.present_rows(server.db, server._can_access_patient, {**other, "role": "site"}, "hospital",
                                                                       await server.db.audit_logs.find({"patient_id": him["id"], "action": "patient.entry"}, {"_id": 0}).to_list(None)))
    run(flow())
