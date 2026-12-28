"""Kind of trial and its numbers, a new schedule to confirm, a PI's running trials (2026-12-28, owner; nos. 250, 251, 255)."""
import copy

from test_archived_and_site_numbers import archive, get, org, patient, site, someone, trial
from test_audit_trail import auth
from test_registration_fixes import client, run

import server


async def send(who, method, path, body, code=200):
    async with client() as cli:
        r = await cli.request(method, f"/api{path}", headers=auth(who), json=body)
    assert r.status_code == code, (path, r.text)
    return r.json()


def test_a_replaced_schedule_is_confirmed_by_the_pis_of_the_trial():      # 251
    async def flow():
        pharma, care = await org("Pharma", "sponsor"), await org("Care", "site")
        boss, pi, idle, crc, other = [await someone(r, o, w, **m) for r, o, w, m in (
            ("sponsor", pharma, "boss", {"org_admin": True}), ("pi", care, "pi", {}), ("pi", care, "idle", {}), ("crc", care, "crc", {}), ("pi", care, "other", {}))]
        study = await trial(boss, pharma["name"])
        for _ in range(2):
            await patient(study, pi, crc=crc)
        await server.db.trial_team.insert_one({"id": study["id"], "trial_id": study["id"], "user_id": idle["id"], "organization": care["name"]})
        waits = lambda rows: [r for r in rows if r["type"] == "schedule_confirm"]  # noqa: E731
        assert not waits(await get(pi, "/trial-access/attention"))                       # the first schedule replaces none
        now = await server.db.trial_briefs.find_one({"trial_id": study["id"]}, {"_id": 0})
        await server.db.trial_brief_history.insert_one({"_id": f"{study['id']}:1", **copy.deepcopy(now)})
        said = {"by": boss["id"], "name": boss["full_name"], "organization": pharma["name"]}
        await server.db.trial_briefs.update_one({"trial_id": study["id"]}, {"$set": {"version": 2, "approval": said}})
        await server._brief_notify("brief_saved", trial_id=study["id"], version=2, user=boss)
        told = {n["user_id"]: n for n in await server.db.notifications.find({"code": "S15", "trial_id": {"$exists": False}, "params.id": study["id"]}).to_list(None)}
        assert set(told) == {pi["id"], idle["id"]} and "New patients follow it. 2 of your patients stay on an earlier version." in told[pi["id"]]["body"]
        assert "of your" not in told[idle["id"]]["body"]
        (row,) = waits(await get(pi, "/trial-access/attention"))
        assert row["title"] == f"{pharma['name']} replaced the schedule of {study['protocol_id']}"
        assert row["subtitle"] == "2 of your patients stay on their version. New patients follow version 2. Check it and confirm."
        assert waits(await get(idle, "/trial-access/attention")) and not waits(await get(other, "/trial-access/attention")) and not waits(await get(crc, "/trial-access/attention"))
        assert (await get(pi, f"/trials/{study['id']}/brief/changes"))["confirm"] is True
        await send(pi, "POST", f"/trials/{study['id']}/brief/confirm", {"version": 1})                  # an older app's page: nothing confirmed
        assert waits(await get(pi, "/trial-access/attention"))
        for _ in range(2):
            await send(pi, "POST", f"/trials/{study['id']}/brief/confirm", {"version": 2})
        assert not waits(await get(pi, "/trial-access/attention")) and waits(await get(idle, "/trial-access/attention"))
        assert (await get(pi, f"/trials/{study['id']}/brief/changes"))["confirm"] is False
        assert await server.db.audit_logs.count_documents({"action": "trial.schedule_confirm", "trial_id": study["id"]}) == 1
        await send(crc, "POST", f"/trials/{study['id']}/brief/confirm", {"version": 2}, 403)
    run(flow())


def test_only_the_number_of_running_trials_is_told():      # 255
    async def flow():
        pharma, care = await org("Pharma", "sponsor"), await org("Care", "site")
        boss, pi = await someone("sponsor", pharma, "boss", org_admin=True), await someone("pi", care, "pi")
        named, treats, ended, away = [await trial(boss, pharma["name"], **m) for m in ({}, {}, {"status": "completed"}, {})]
        await site(pharma, named, pi, care["name"])
        for study in (treats, treats, ended, away):
            await patient(study, pi)
        await trial(pi)
        path = {"email": pi["email"], "site": care["name"]}
        found = (await get(boss, "/sponsor/pi-lookup", **path))["pi"]
        assert found["active_trials"] == 4
        await archive(away)
        found = (await get(boss, "/sponsor/pi-lookup", **path))["pi"]
        assert found["active_trials"] == 3 and named["protocol_id"] not in str(found)
    run(flow())


def test_the_numbers_of_a_trial_never_stop_it():      # 250
    async def flow():
        care = await org("Care", "site")
        pi, admin = await someone("pi", care, "pi"), await someone("site", care, "admin", org_admin=True)
        study = await trial(pi)
        saved = await send(pi, "PATCH", f"/trials/{study['id']}", {"trial_kind": "regulatory", "cdsco_number": "CT/ND/000/2026"})
        assert (saved["trial_kind"], saved["cdsco_number"], saved.get("ctri_number")) == ("regulatory", "CT/ND/000/2026", None)
        await send(pi, "PATCH", f"/trials/{study['id']}", {"trial_kind": "something"}, 422)
        await send(admin, "PATCH", f"/org/{care['id']}/trials/{study['id']}", {"trial_kind": "academic", "cdsco_number": "", "ctri_number": "CTRI/2026/01/1"})
        (row,) = [t for t in await get(admin, f"/org/{care['id']}/trials") if t["id"] == study["id"]]
        assert (row["trial_kind"], row["cdsco_number"], row["ctri_number"]) == ("academic", "", "CTRI/2026/01/1")
        assert (await get(pi, f"/trials/{study['id']}"))["trial_kind"] == "academic"
    run(flow())
