"""The sponsor's trial page by hospital, and the sponsor's Audit Trail (owner, 2026-12-28; trial_hospitals.py)."""
import uuid

import pytest

import trial_hospitals
from world_orgs import World, call, db, run, server


@pytest.fixture()
def w():
    world = World()
    world.person("sponsor_member", "sponsor", "pharma")
    world.person("both_pi", "pi", "smo", sites=[world.north, world.south])
    world.patient("a1", "abc", "apollo_pi", "apollo_crc")
    world.patient("a2", "abc", "apollo_pi", None)
    world.patient("n1", "abc", "north_pi", "north_crc")
    world.patient("x1", "abc", "both_pi", None)                         # two hospitals: not guessed
    run(world.save())
    # The administrator gave the member this trial (member_trials.py).
    run(db.trial_team.insert_one({"id": f"t-{world.run_id}", "trial_id": world.abc["id"], "user_id": world.sponsor_member["id"], "organization": world.name("pharma")}))

    def site(org, pi, **more):
        return {"id": str(uuid.uuid4()), "org_id": world.orgs["pharma"]["id"], "name": org, "trial_ids": [world.abc["id"]], "status": "active", **(
            {"user_id": pi["id"], "pi_name": pi["full_name"], "pi_email": pi["email"]} if pi else {}), **more}
    run(db.org_sites.insert_many([
        site(world.name("apollo"), world.apollo_pi), site(world.name("care"), None, pi_name="Dr Not Joined", pi_email="nj@example.com", user_id=None),
        site(world.name("smo"), world.south_pi)]))                       # the sponsor typed the company's name
    yield world
    run(db.audit_logs.delete_many({"user_id": {"$in": [p["id"] for p in world.people.values()]}}))
    run(world.clean())


async def page(w, who):
    out = {}
    for part in ("recruitment", "subjects", "team"):
        r = await call("GET", f"/trials/{w.abc['id']}/{part}", w.people[who])
        assert r.status_code == 200, r.text
        out[part] = r.json()
    return out


def test_every_patient_and_person_stands_at_a_hospital(w):
    async def go():
        for who in ("sponsor", "sponsor_member"):
            got = await page(w, who)
            cards = {c["name"]: c["patients"] for c in got["recruitment"]["hospitals"]}
            assert cards == {w.name("apollo"): 2, w.name("care"): 0, w.north: 1, w.south: 0, trial_hospitals.NOT_KNOWN: 1}
            assert list(cards)[-1] == trial_hospitals.NOT_KNOWN and w.name("smo") not in cards
            assert sum(cards.values()) == got["recruitment"]["recruitment"]["screened"] == len(got["subjects"]) == 4
            assert {s["subject_id"].split("-")[0]: s["hospital"] for s in got["subjects"]} == {
                "a1": w.name("apollo"), "a2": w.name("apollo"), "n1": w.north, "x1": trial_hospitals.NOT_KNOWN}
            at = {p["name"]: p["hospitals"] for p in got["team"]}
            assert at[w.apollo_pi["full_name"]] == at[w.apollo_crc["full_name"]] == [w.name("apollo")]
            assert at["Dr Not Joined"] == [w.name("care")] and at[w.south_pi["full_name"]] == [w.south]
            assert at[w.both_pi["full_name"]] == [trial_hospitals.NOT_KNOWN] and at[w.sponsor["full_name"]] == []
            assert [p["name"] for p in got["team"] if p.get("state") == "invited"] == ["Dr Not Joined"]
            assert "Secret" not in str(got), "a patient's name"
    run(go())


def test_a_hospital_that_archived_the_trial_says_so(w):
    async def go():
        assert not any(c["archived"] for c in (await page(w, "sponsor"))["recruitment"]["hospitals"])
        r = await call("POST", f"/org/{w.orgs['apollo']['id']}/trials/{w.abc['id']}/archive", w.apollo_admin, json={"archived": True})
        assert r.status_code == 200, r.text
        assert [c["name"] for c in (await page(w, "sponsor"))["recruitment"]["hospitals"] if c["archived"]] == [w.name("apollo")]
        await db.trial_archives.delete_many({"trial_id": w.abc["id"]})
    run(go())


def test_nobody_elses_page_changes(w):
    async def go():
        for who in ("apollo_pi", "apollo_crc", "apollo_admin", "smo_admin"):
            got = await page(w, who)
            assert "hospitals" not in got["recruitment"] and all("hospital" not in s for s in got["subjects"])
            assert all("hospitals" not in p for p in got["team"])
    run(go())


def test_the_sponsors_audit_trail_holds_only_its_own_people(w):
    async def go():
        for who in ("sponsor", "sponsor_member", "apollo_pi", "north_pi"):
            await server.write_audit(w.people[who], "trial.update", f"By {who}", trial_id=w.abc["id"])
        ours = {w.sponsor["full_name"], w.sponsor_member["full_name"]}

        async def get(path, who="sponsor", **params):
            r = await call("GET", f"/audit/{path}", w.people[who], params=params)
            assert r.status_code == 200, r.text
            return r.json()
        scope = await get("scope")
        assert scope["kind"] == "hospital" and "organization" not in scope["groups"]
        assert {i["who"] for i in (await get("entries"))["items"]} == ours
        for params in ({"person": w.apollo_pi["id"]}, {"organization": w.name("apollo")}, {"q": w.apollo_pi["full_name"]}, {"role": "pi"}):
            assert (await get("entries", **params))["items"] == [] and (await get("count", **params))["count"] == 0
        assert (await get("count", trial=w.abc["id"]))["count"] == 2
        assert {g["label"] for g in (await get("groups", by="person"))["items"]} == ours
        options = await get("options")
        assert {p["label"] for p in options["people"]} == ours and "organizations" not in options
        older = await call("GET", f"/org/{w.orgs['pharma']['id']}/audit-trail", w.sponsor)
        assert {r["actor"] for r in older.json()} == ours
        assert {i["who"] for i in (await get("entries", "sponsor_member"))["items"]} == {w.sponsor_member["full_name"]}
        # Nothing is lost: each hospital's administrator still reads what their own people did.
        assert {i["who"] for i in (await get("entries", "apollo_admin"))["items"]} == {w.apollo_pi["full_name"]}
    run(go())


def test_a_pi_without_patients_stands_there_as_their_account_says(w):
    """Until 2026-12-29 the page kept the name, email and phone typed when the hospital was added; Home had the new ones."""
    async def go():
        await db.org_sites.insert_one({
            "id": f"new-{w.run_id}", "org_id": w.orgs["pharma"]["id"], "name": w.name("looker"), "status": "active", "trial_ids": [w.abc["id"]],
            "user_id": w.looker_pi["id"], "pi_name": "Dr Old Name", "pi_email": "old@example.com", "pi_phone": "1", "created_by": w.sponsor["id"]})
        got = await page(w, "sponsor")
        [site] = [s for s in got["recruitment"]["sites"] if s["name"] == w.name("looker")]
        assert (site["pi_name"], site["pi_email"], site["pi_phone"]) == (w.looker_pi["full_name"], w.looker_pi["email"], "1")
        assert w.looker_pi["full_name"] in [p["name"] for p in got["team"]] and "Dr Old Name" not in str(got)
        await db.org_sites.delete_one({"id": f"new-{w.run_id}"})
    run(go())
