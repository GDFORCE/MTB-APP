"""A PI of another hospital at a site is asked about, never forbidden (owner, 2026-12-28; server._pi_works_elsewhere)."""
import asyncio

import pytest

from world_orgs import World, call, db, run, server


@pytest.fixture()
def w(monkeypatch):
    monkeypatch.setattr(server.otp_service, "send_invitation_email", lambda *a, **k: None)
    world = run(World().save())
    run(db.users.update_one({"id": world.care_pi["id"]}, {"$set": {"full_name": "Dr. Arjun Mehta"}}))
    yield world
    run(world.clean())


async def ok(method, path, who, code=200, **kw):
    r = await call(method, path, who, **kw)
    assert r.status_code == code, r.text
    await asyncio.sleep(0)
    return r.json()


def site(w, name, pi, **more):
    return {"name": name, "pi_name": "Typed Name", "pi_email": w.people[pi]["email"], **more}


async def lookup(w, pi, name):
    return (await ok("GET", "/sponsor/pi-lookup", w.sponsor, params={"email": w.people[pi]["email"], "site": name}))["pi"]


def test_the_hospitals_are_compared_as_people_would(w):
    async def go():
        async def other(pi, name):
            return (await lookup(w, pi, name))["not_in_list"]
        apollo, care = w.name("apollo"), w.name("care")
        assert await other("care_pi", apollo) and not await other("apollo_pi", apollo)
        # Where the PI does work is never said.
        assert care not in str(await lookup(w, "care_pi", apollo))
        assert not await other("apollo_pi", f"  {apollo.upper()} ")
        # A PI of an SMO works at its hospital, not at the SMO.
        assert not await other("north_pi", w.north) and await other("north_pi", w.south) and await other("north_pi", w.name("smo"))
        assert (await lookup(w, "north_pi", w.north))["hospital"] == w.north
        # A merged organization is the new one.
        old = {"id": w.orgs["looker"]["id"], "name": f"Old {apollo}"}
        await db.organizations.update_one({"id": old["id"]}, {"$set": {"name": old["name"], "name_key": server.organization_name_key(old["name"]),
                                                                       "status": "merged", "merged_into": w.orgs["apollo"]["id"]}})
        assert not await other("apollo_pi", old["name"])
        rows = [site(w, apollo, "care_pi"), site(w, apollo, "apollo_pi"), {"name": apollo, "pi_email": "nobody@example.com"}, {"name": "", "pi_email": w.care_pi["email"]}]
        asked = {"sites": [{k: r[k] for k in ("name", "pi_email")} for r in rows]}
        assert await ok("POST", "/sponsor/pi-hospitals", w.sponsor, json=asked) == [True, False, False, False]
        assert (await call("POST", "/sponsor/pi-hospitals", w.apollo_admin, json=asked)).status_code == 403
    run(go())


def test_it_is_saved_only_after_it_was_confirmed(w):
    async def go():
        path, apollo, care = f"/sponsor/trials/{w.abc['id']}/sites", w.name("apollo"), w.name("care")
        refused = (await ok("POST", path, w.sponsor, 409, json=site(w, apollo, "care_pi")))["detail"]
        assert refused == f"This PI is not in {apollo}'s list. Check the email, or confirm that this is the right PI."
        await ok("POST", path, w.sponsor, 409, json=site(w, apollo, "care_pi", pi_works_at=care))      # what an older app sends confirms nothing
        assert not await db.org_sites.find_one({"org_id": w.orgs["pharma"]["id"]})
        assert (await call("GET", f"/trials/{w.abc['id']}", w.care_pi)).status_code == 403
        added = (await ok("POST", path, w.sponsor, json=site(w, apollo, "apollo_pi")))["site"]
        # Change PI asks the same.
        change = f"{path}/{added['id']}/pi"
        await ok("PUT", change, w.sponsor, 409, json={"pi_email": w.care_pi["email"]})
        await ok("PUT", change, w.sponsor, json={"pi_email": w.care_pi["email"], "pi_confirmed": True})
        assert (await call("GET", f"/trials/{w.abc['id']}", w.care_pi)).status_code == 200
        row = await db.audit_logs.find_one({"action": "trial.site_pi_change", "target_id": added["id"]})
        assert f"Dr. Arjun Mehta is not in {apollo}'s list: confirmed as the right PI by {w.sponsor['full_name']}" in row["detail"] and care not in str(row)
        await ok("POST", path, w.sponsor, json=site(w, w.name("looker"), "care_pi", pi_confirmed=True))
        assert "confirmed as the right PI by" in (await db.audit_logs.find_one({"action": "trial.site_add", "trial_id": w.abc["id"], "detail": {"$regex": "looker|Looker"}}))["detail"]
    run(go())


def test_rows_of_a_file_wait_for_the_person(w):
    async def go():
        path, apollo, care = f"/sponsor/trials/{w.abc['id']}/sites", w.name("apollo"), w.name("care")
        rows = [site(w, apollo, "care_pi"), site(w, w.north, "north_pi")]
        out = await ok("POST", f"{path}/bulk", w.sponsor, json={"sites": rows})
        words = "This PI is not in this hospital's list. Correct the email, or confirm."
        assert (out["imported"], out["failed"], out["results"][0]) == (1, 1, {"row": 1, "status": "check", "error": words})
        assert (await ok("POST", f"{path}/bulk", w.sponsor, json={"sites": [{**rows[0], "pi_confirmed": True}]}))["imported"] == 1
        # The older CSV import says it too, and a column of the file confirms nothing.
        text = f"name,pi_name,pi_email,pi_confirmed\n{w.south},X,{w.care_pi['email']},True\n"
        out = await ok("POST", f"{path}/import", w.sponsor, files={"file": ("sites.csv", text, "text/csv")})
        assert out["imported"] == 0 and out["results"][0]["error"] == words
    run(go())
