"""Two hospitals of an SMO with the same name (1C), workplaces and hospitals of an SMO (107, 108, 110, 111, 112) and taking
an administrator's rights away (101); owner, 2026-12-28."""
import asyncio
import json
import uuid
from pathlib import Path

import pytest

import hospital_names
from world_orgs import World, call, db, run, server


@pytest.fixture()
def w():
    world = World()
    world.person("second_crc", "crc", "smo", sites=[world.north], site=world.north)
    world.person("admin2", "crc", "smo", True, sites=[world.south], site=world.south)
    for n, pi, crc in (("n1", "north_pi", "north_crc"), ("n2", "north_pi", "north_crc"), ("s1", "south_pi", "south_crc")):
        world.patient(n, "abc", pi, crc)
    run(world.save())
    run(db.org_sites.insert_many([
        {"id": f"{key}-{world.run_id}", "org_id": world.orgs["smo"]["id"], "name": getattr(world, key), "address": place, "created_at": world.start}
        for key, place in (("north", "Baner, Pune"), ("south", "Jubilee Hills, Hyderabad"))]))
    yield world
    run(world.clean())
    run(db.audit_logs.delete_many({"org_id": world.orgs["smo"]["id"]}))


def org(w, tail="", key="smo"):
    return f"/org/{w.orgs[key]['id']}{tail}"


async def ok(method, path, who, code=200, **kw):
    r = await call(method, path, who, **kw)
    assert r.status_code == code, r.text
    await asyncio.sleep(0)
    return r.json()


async def person(w, key):
    return await db.users.find_one({"id": w.people[key]["id"]}, {"_id": 0})


def test_the_shown_names():
    """The same examples as frontend/tests/hospital-names.test.ts."""
    for case in json.loads((Path(__file__).parent / "fixtures" / "hospital_names.json").read_text(encoding="utf-8")):
        assert hospital_names.shown_names([{"name": n, "address": a} for n, a in case["rows"]]) == case["names"]


def test_an_smo_signs_up_with_two_hospitals_of_one_name(w):
    async def go():
        smo = {"id": str(uuid.uuid4()), "name": f"Twins {w.run_id}", "type": "smo"}
        owner = {"id": str(uuid.uuid4()), "role": "pi", "organization": smo["name"], "email": f"o{w.run_id}@example.com", "profile": {"hospitals": [
            {"name": "Sunrise Hospital", "address": "Jubilee Hills", "role": "Administrative", "type": "Private"},
            {"name": "Sunrise Hospital", "address": "Pune", "role": "PI", "type": "Private"}]}}
        w.orgs["twins"], w.people["twin"] = smo, owner
        await db.organizations.insert_one({**smo})
        await db.users.insert_one({**owner})
        await server._add_signup_sites(smo, owner, new_owner=True)
        names = await db.org_sites.distinct("name", {"org_id": smo["id"]})
        assert sorted(names) == ["Sunrise Hospital, Jubilee Hills", "Sunrise Hospital, Pune"]
        assert (await person(w, "twin"))["sites"] == ["Sunrise Hospital, Pune"]      # where they said they are the PI
        with pytest.raises(server.HTTPException) as twice:
            server._smo_hospitals({"hospitals": [{**h, "address": "Pune"} for h in owner["profile"]["hospitals"]]})
        assert twice.value.detail == "This hospital is entered twice. Remove one."
    run(go())


def test_a_second_hospital_of_the_same_name_comes_later(w):
    """The first gets its place too, and its people, invitations, files, a sponsor's list and the numbers follow."""
    async def go():
        old, sid = w.north, f"north-{w.run_id}"
        inv = {"id": str(uuid.uuid4()), "token": uuid.uuid4().hex, "role": "crc", "status": "pending", "org_id": w.orgs["smo"]["id"], "sites": [old, w.south],
               "site": f"{old}, {w.south}", "email": "x@example.com", "invited_by": w.smo_admin["id"], "expires_at": server.now() + server.timedelta(days=2)}
        await db.invitations.insert_one({**inv})
        await db.files.insert_one({"id": str(uuid.uuid4()), "owner_id": w.north_pi["id"], "uploader": {"org_id": w.orgs["smo"]["id"], "sites": [old]}})
        await db.org_sites.insert_one({"id": f"sp-{w.run_id}", "org_id": w.orgs["pharma"]["id"], "name": old, "trial_ids": [w.abc["id"]], "user_id": w.north_pi["id"]})
        bad = await call("POST", org(w, "/sites"), w.smo_admin, json={"name": old})
        assert bad.status_code == 400 and "Enter the address" in bad.json()["detail"]
        bad = await call("POST", org(w, "/sites"), w.smo_admin, json={"name": old, "address": "Pune,  baner"})
        assert bad.status_code == 400 and "already in the network" in bad.json()["detail"]
        new = await ok("POST", org(w, "/sites"), w.smo_admin, json={"name": old, "address": "Andheri, Mumbai"})
        assert new["name"] == f"{old}, Mumbai"
        here = (await db.org_sites.find_one({"id": sid}))["name"]
        assert here in (f"{old}, Pune", f"{old}, Baner")
        assert (await person(w, "north_pi"))["sites"] == [here] and (await person(w, "north_crc"))["site"] == here
        assert (await person(w, "south_pi"))["sites"] == [w.south]
        waits = await db.invitations.find_one({"id": inv["id"]})
        assert waits["sites"] == [here, w.south] and waits["site"] == f"{here}, {w.south}"
        assert (await db.files.find_one({"owner_id": w.north_pi["id"]}))["uploader"]["sites"] == [here]
        assert (await db.org_sites.find_one({"id": f"sp-{w.run_id}"}))["name"] == here
        # A person of the new one is not at the old one, and its patient is counted there only.
        await ok("POST", org(w, f"/members/{w.south_pi['id']}/assign-site"), w.smo_admin, 409, json={"sites": [new["name"]]})
        await db.users.update_one({"id": w.south_pi["id"]}, {"$set": {"sites": [new["name"]], "site": new["name"]}})
        await db.users.update_one({"id": w.south_crc["id"]}, {"$set": {"sites": [new["name"]], "site": new["name"]}})
        trial = next(t for t in await ok("GET", org(w, "/trials"), w.smo_admin) if t["id"] == w.abc["id"])
        assert trial["enrolledAt"] == {here: 2, new["name"]: 1}
        seen = {p["id"] for p in await ok("GET", "/patients", w.south_crc)}
        assert seen == {w.patients["s1"]["id"]}
        # The second one goes again: the first has its plain name back, and so have its people.
        await db.patients.delete_one({"id": w.patients["s1"]["id"]})
        await ok("DELETE", org(w, f"/sites/{new['id']}"), w.smo_admin)
        assert (await db.org_sites.find_one({"id": sid}))["name"] == old and (await person(w, "north_pi"))["sites"] == [old]
    run(go())


def test_a_hospital_is_corrected(w):
    async def go():
        sid = f"north-{w.run_id}"
        after = await ok("PATCH", org(w, f"/sites/{sid}"), w.smo_admin, json={"name": f"New {w.north}", "address": "Baner Road, Pune"})
        assert (after["name"], after["address"]) == (f"New {w.north}", "Baner Road, Pune")
        assert (await person(w, "north_pi"))["sites"] == [f"New {w.north}"]
        # Only the address: nobody moves.
        await ok("PATCH", org(w, f"/sites/{sid}"), w.smo_admin, json={"name": f"New {w.north}", "address": "Wakad, Pune"})
        assert (await person(w, "north_pi"))["sites"] == [f"New {w.north}"]
        # The name of the other hospital, elsewhere: both carry their place.
        await ok("PATCH", org(w, f"/sites/{sid}"), w.smo_admin, json={"name": w.south, "address": "Wakad, Pune"})
        assert (await person(w, "north_pi"))["sites"] == [f"{w.south}, Pune"] and (await person(w, "south_pi"))["sites"] == [f"{w.south}, Hyderabad"]
        rows = await db.audit_logs.count_documents({"action": "org.site_edit", "target_id": sid})
        same = (await db.org_sites.find_one({"id": sid}))
        await ok("PATCH", org(w, f"/sites/{sid}"), w.smo_admin, json={"name": same["name"], "address": same["address"]})
        assert rows == 3 == await db.audit_logs.count_documents({"action": "org.site_edit", "target_id": sid})
        await ok("PATCH", org(w, f"/sites/{sid}"), w.north_pi, 403, json={"name": "X", "address": "Y"})
    run(go())


def test_two_smos_with_one_name_each_become_one(w):
    async def go():
        other = {"id": str(uuid.uuid4()), "name": f"Other {w.run_id}", "type": "smo"}
        w.orgs["other"] = other
        await db.organizations.insert_one({**other})
        w.person("guest", "crc", "other", sites=[w.north], site=w.north)
        await db.users.insert_one({**w.guest})
        await db.org_sites.insert_one({"id": f"o-{w.run_id}", "org_id": other["id"], "name": w.north, "address": "Andheri, Mumbai"})
        await hospital_names.before_merge(db, other, w.orgs["smo"])
        assert (await person(w, "guest"))["sites"] == [f"{w.north}, Mumbai"] and (await person(w, "north_pi"))["sites"] == [f"{w.north}, Pune"]
    run(go())


def test_a_hospital_with_patients_stays(w):
    async def go():
        sid = f"north-{w.run_id}"
        left = await ok("GET", org(w, f"/sites/{sid}/removal"), w.smo_admin)
        assert (left["patients"], left["waiting"], len(left["people"])) == (2, 0, 3) and len(left["only_here"]) == 3
        r = await call("DELETE", org(w, f"/sites/{sid}"), w.smo_admin)
        assert r.status_code == 409 and r.json()["detail"] == "2 patients are treated here. Move them first."
        await db.patients.delete_many({"id": {"$in": [w.patients["n1"]["id"], w.patients["n2"]["id"]]}})
        await db.users.update_one({"id": w.second_crc["id"]}, {"$set": {"sites": [w.north, w.south], "site": f"{w.north}, {w.south}"}})
        await ok("DELETE", org(w, f"/sites/{sid}"), w.smo_admin)
        assert (await person(w, "second_crc"))["sites"] == [w.south]
        # They keep the old name until the administrator chooses, so they never see the patients of all hospitals.
        assert (await person(w, "north_crc"))["sites"] == [w.north] and await ok("GET", "/patients", w.north_crc) == []
    run(go())


def test_changing_a_workplace_asks_for_the_patients_of_that_hospital(w):
    async def go():
        path = org(w, f"/members/{w.north_crc['id']}")
        more = await ok("POST", f"{path}/assign-site", w.smo_admin, json={"sites": [w.north, w.south]})      # nothing to ask
        assert more["sites"] == [w.north, w.south]
        plan = await ok("GET", f"{path}/handover", w.smo_admin, params={"sites": [w.south]})
        assert [g["key"] for g in plan["groups"]] == [w.north] and plan["patients"] == 2
        assert {p["name"] for p in plan["groups"][0]["people"]} == {w.second_crc["full_name"]}
        await ok("POST", f"{path}/assign-site", w.smo_admin, 409, json={"sites": [w.south]})
        assert (await person(w, "north_crc"))["sites"] == [w.north, w.south]                                    # nothing saved before the answer
        await ok("POST", f"{path}/assign-site", w.smo_admin, json={"sites": [w.south], "choices": [{"group": w.north, "to": w.second_crc["id"]}]})
        assert (await person(w, "north_crc"))["sites"] == [w.south]
        assert (await db.patients.find_one({"id": w.patients["n1"]["id"]}))["crc_id"] == w.second_crc["id"]
        # An administrator chooses their own workplace too.
        await ok("POST", org(w, f"/members/{w.smo_admin['id']}/assign-site"), w.smo_admin, json={"sites": [w.north]})
        # Nobody else works there: the colleagues of the other hospital are named.
        plan = await ok("GET", org(w, f"/members/{w.north_pi['id']}/handover"), w.smo_admin)
        assert not plan["groups"][0]["people"] and [p["name"] for p in plan["groups"][0]["elsewhere"]] == [w.south_pi["full_name"]]
    run(go())


def test_admin_rights_are_taken_away(w):
    async def go():
        path = org(w, f"/members/{w.admin2['id']}/remove-admin")
        await ok("POST", path, w.north_pi, 403)
        await ok("POST", org(w, f"/members/{w.smo_admin['id']}/remove-admin"), w.smo_admin, 400)
        await ok("POST", org(w, f"/members/{w.north_pi['id']}/remove-admin"), w.smo_admin, 400)
        await ok("POST", path, w.smo_admin)
        assert (await person(w, "admin2"))["org_admin"] is False
        await ok("GET", org(w, "/members"), await person(w, "admin2"), 403)             # at once
        assert await db.notifications.count_documents({"user_id": w.admin2["id"], "title": f"You are no longer an admin of {w.name('smo')}"}) == 1
        await ok("POST", org(w, f"/members/{w.admin2['id']}/make-admin"), w.smo_admin)
        assert await db.notifications.count_documents({"user_id": w.admin2["id"], "title": f"You are now an admin of {w.name('smo')}"}) == 1
    run(go())


def test_the_list_of_hospitals_lost_at_sign_up(w):
    async def go():
        await db.users.update_one({"id": w.smo_admin["id"]}, {"$set": {"profile": {"hospitals": [
            {"name": w.north, "address": "Baner, Pune"}, {"name": w.north, "address": "Delhi"}, {"name": w.south, "address": "Jubilee Hills, Hyderabad"}]}}})
        rows = [r for r in await hospital_names.lost(db) if r["smo"] == w.name("smo")]
        assert [(r["hospital"], r["address"]) for r in rows] == [(w.north, "Delhi")]
    run(go())
