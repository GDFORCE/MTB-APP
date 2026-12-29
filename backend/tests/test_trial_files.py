"""A trial's files: hospitals never see each other's (owner, 2026-12-28; trial_files.py)."""
import uuid
from datetime import timedelta

import pytest

import trial_access
import trial_files
from world_orgs import World, call, db, run, server

PDF = b"%PDF-1.4 made up"


async def up(who, trial, name):
    r = await call("POST", "/files", who, files={"file": (name, PDF, "application/pdf")},
                   data={"scope_type": "trial", "scope_id": trial["id"]})
    assert r.status_code == 200, r.text
    return r.json()["id"]


async def old(who_id, trial, name, days=3, **more):
    """A file from before the uploader's organization was kept."""
    row = {"id": str(uuid.uuid4()), "key": "none", "owner_id": who_id, "scope": {"type": "trial", "id": trial["id"]}, "name": name,
           "content_type": "application/pdf", "size": 5, "created_at": server.now() - timedelta(days=days), **more}
    await db.files.insert_one({**row})
    return row["id"]


async def names(who, trial):
    """What this person's list, trial page and organization page say; all three must agree."""
    listed = (await call("GET", f"/files?scope_type=trial&scope_id={trial['id']}", who)).json()
    page = (await call("GET", f"/trials/{trial['id']}/documents", who)).json()
    assert [r["id"] for r in listed] == [r["id"] for r in page]
    assert not any({"owner_id", "uploader", "key"} & set(r) for r in listed)
    for row in listed:
        assert (await call("GET", f"/files/{row['id']}", who)).status_code in (200, 404)
    return {r["name"]: r["audience"] for r in listed}


@pytest.fixture()
def w():
    world = World()
    for n, (pi, crc) in {"a1": ("apollo_pi", "apollo_crc"), "c1": ("care_pi", "care_crc"), "n1": ("north_pi", "north_crc"),
                         "s1": ("south_pi", "south_crc")}.items():
        world.patient(n, "abc", pi, crc)
    world.patient("c2", "own", "care_pi")
    run(world.save())
    run(db.org_trial_access.insert_one({"id": str(uuid.uuid4()), "org_id": world.orgs["looker"]["id"], "granted": True,
                                        "trial_id": world.abc["id"], "owner_org_name": world.name("pharma")}))
    yield world
    run(world.clean())


def test_hospitals_do_not_see_each_others_files(w):
    async def go():
        ids = {n: await up(p, w.abc, n) for n, p in (("sponsor.pdf", w.sponsor), ("apollo.pdf", w.apollo_pi), ("care.pdf", w.care_crc))}
        ids["protocol.pdf"] = await old(w.sponsor["id"], w.abc, "protocol.pdf", kind="protocol")
        # The protocol the schedule was read from is listed for nobody and opened by nobody (owner, 2026-12-28).
        for who in (w.sponsor, w.apollo_pi, w.apollo_crc, w.care_admin):
            assert (await call("GET", f"/files/{ids['protocol.pdf']}", who)).status_code == 404
        shared = {"sponsor.pdf": "everyone"}
        for who in (w.apollo_pi, w.apollo_crc, w.apollo_admin):
            assert await names(who, w.abc) == {**shared, "apollo.pdf": "own"}
        for who in (w.care_pi, w.care_admin):
            assert await names(who, w.abc) == {**shared, "care.pdf": "own"}
        assert await names(w.looker_admin, w.abc) == shared
        assert await names(w.sponsor, w.abc) == {**shared, "apollo.pdf": "hospital", "care.pdf": "hospital"}
        said = (await call("GET", f"/trials/{w.abc['id']}/documents", w.sponsor)).json()
        assert {r["name"]: r.get("from_org") for r in said}["care.pdf"] == w.name("care")
        # Refused and not there: the same answer.
        gone = await call("GET", f"/files/{uuid.uuid4()}", w.apollo_pi)
        for method in ("GET", "DELETE"):
            no = await call(method, f"/files/{ids['care.pdf']}", w.apollo_pi)
            assert (no.status_code, no.json()) == (gone.status_code, gone.json())
        assert (await call("GET", f"/files/{ids['care.pdf']}", w.care_pi)).status_code == 200
        assert (await call("GET", f"/files/{ids['care.pdf']}", w.sponsor)).status_code == 200
        # The number of documents in Organization Admin > Trials follows the same rule.
        for key, n in (("apollo", 2), ("care", 2), ("looker", 1)):
            rows = (await call("GET", f"/org/{w.orgs[key]['id']}/trials", w.people[f"{key}_admin"])).json()
            assert next(r for r in rows if r["id"] == w.abc["id"])["documentCount"] == n
    run(go())


def test_the_hospitals_of_an_smo_are_apart(w):
    async def go():
        await up(w.north_pi, w.abc, "north.pdf")
        await up(w.south_crc, w.abc, "south.pdf")
        assert await names(w.north_crc, w.abc) == {"north.pdf": "own"}
        assert await names(w.south_pi, w.abc) == {"south.pdf": "own"}
        for who in (w.smo_admin, w.smo_office):
            assert await names(who, w.abc) == {"north.pdf": "own", "south.pdf": "own"}
        # What the office uploads is for all its hospitals.
        await up(w.smo_admin, w.abc, "office.pdf")
        assert await names(w.north_crc, w.abc) == {"north.pdf": "own", "office.pdf": "own"}
        assert await names(w.south_pi, w.abc) == {"south.pdf": "own", "office.pdf": "own"}
        assert await names(w.apollo_pi, w.abc) == {}
        # In a trial a hospital added itself, too.
        await up(w.apollo_pi, w.own, "apollo.pdf")
        await up(w.care_pi, w.own, "care.pdf")
        assert await names(w.apollo_admin, w.own) == {"apollo.pdf": "own"}
        assert await names(w.care_pi, w.own) == {"care.pdf": "own"}
        assert (await call("GET", f"/trials/{w.own['id']}", w.care_pi)).json()["has_sponsor"] is False
        assert (await call("GET", f"/trials/{w.abc['id']}", w.care_pi)).json()["has_sponsor"] is True
    run(go())


def test_a_colleague_the_trial_was_shared_with_sees_no_hospital_file(w):
    async def go():
        w.person("new_pi", "pi", "apollo")
        await db.users.insert_one({**w.new_pi})
        await db.trial_shares.insert_one({"id": str(uuid.uuid4()), "trial_id": w.abc["id"], "user_id": w.new_pi["id"],
                                          "organization": w.name("apollo"), "shared_by": w.apollo_pi["id"]})
        await up(w.sponsor, w.abc, "sponsor.pdf")
        await up(w.apollo_pi, w.abc, "apollo.pdf")
        assert await names(w.new_pi, w.abc) == {"sponsor.pdf": "everyone"}
    run(go())


def test_the_file_stays_with_the_hospital(w):
    """The uploader leaves for another hospital; the hospital is renamed, then merged."""
    async def go():
        fid = await up(w.care_crc, w.abc, "care.pdf")
        await db.users.update_one({"id": w.care_crc["id"]}, {"$set": {"organization": w.name("apollo")}})
        assert await names(w.care_pi, w.abc) == {"care.pdf": "own"}
        assert await names(w.apollo_pi, w.abc) == {}
        moved = await db.users.find_one({"id": w.care_crc["id"]}, {"_id": 0})
        assert (await call("GET", f"/files/{fid}", moved)).status_code == 404
        new = f"Care Two {w.run_id}"
        await db.organizations.update_one({"id": w.orgs["care"]["id"]}, {"$set": {"name": new}})
        await server.carry_organization_name(w.orgs["care"], new)
        assert await names(w.care_pi, w.abc) == {"care.pdf": "own"}
        target = w.orgs["looker"]
        source = {**w.orgs["care"], "name": new}
        await server.carry_organization_name(source, target["name"], target["id"])
        await trial_access.merge_organizations(db, source, target)
        await db.organizations.delete_one({"id": source["id"]})
        assert await names(w.care_pi, w.abc) == {"care.pdf": "own"}
        assert await names(w.apollo_pi, w.abc) == {}
    run(go())


def test_files_from_before(w):
    async def go():
        # A hospital's trial whose protocol was uploaded by hand: every hospital downloads it.
        await old(w.apollo_pi["id"], w.own, "ABC Protocol v1.pdf")
        await old(w.care_pi["id"], w.own, "Protocol deviations of Ravi.pdf", days=1)
        await old("somebody-gone", w.own, "lost.pdf")
        assert await names(w.care_pi, w.own) == {"ABC Protocol v1.pdf": "everyone", "Protocol deviations of Ravi.pdf": "own"}
        assert await names(w.apollo_pi, w.own) == {"ABC Protocol v1.pdf": "everyone"}
        # Whose uploader is unknown: only the trial's sponsor.
        await old("somebody-gone", w.abc, "lost.pdf")
        assert await names(w.apollo_pi, w.abc) == {}
        assert await names(w.sponsor, w.abc) == {"lost.pdf": "hospital"}
        found = await trial_files.unclear(db)
        own = next(r for r in found["several"] if r["trial"] == w.own["protocol_id"])
        assert own["organizations"] == sorted([w.name("apollo"), w.name("care")])
        assert {r["trial"] for r in found["unknown"]} >= {w.own["protocol_id"], w.abc["protocol_id"]}
    run(go())


def test_sharing_a_schedule_with_a_document(w):
    async def go():
        care, mine = await up(w.care_pi, w.abc, "care.pdf"), await up(w.apollo_pi, w.abc, "apollo.pdf")
        everyone = await up(w.sponsor, w.abc, "manual.pdf")
        share = lambda who, doc: call("POST", "/shares", who, json={  # noqa: E731
            "trial_id": w.abc["id"], "via": "link", "recipients": [], "document_id": doc})
        assert (await share(w.apollo_pi, care)).json() == (await share(w.apollo_pi, str(uuid.uuid4()))).json()
        assert (await share(w.apollo_pi, mine)).status_code == 400
        assert (await share(w.apollo_pi, everyone)).status_code == 200
        # An older version that names a hospital's file does not name it to the others.
        await db.schedule_versions.insert_one({"id": str(uuid.uuid4()), "trial_id": w.abc["id"], "version": 9, "document_id": care,
                                               "document_name": "care.pdf", "document": {"id": care, "name": "care.pdf"}})
        seen = lambda rows: "care.pdf" in str(rows)  # noqa: E731
        assert not seen((await call("GET", f"/trials/{w.abc['id']}/versions", w.apollo_pi)).json())
        assert seen((await call("GET", f"/trials/{w.abc['id']}/versions", w.care_pi)).json())
        assert seen((await call("GET", f"/sponsor/trials/{w.abc['id']}", w.sponsor)).json())
    run(go())
