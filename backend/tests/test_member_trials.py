"""A member of a sponsor sees only the trials they added or were given; the administrator sees all (owner, 2026-12-28;
member_trials.py)."""
import asyncio

import pytest

from world_orgs import World, call, db, run, server


@pytest.fixture()
def w(monkeypatch):
    world = World()
    world.codes = []
    monkeypatch.setattr(server.otp_service, "send_invitation_email", lambda email, *a, **k: world.codes.append((email, a)))
    world.person("nila", "sponsor", "pharma", full_name="Nila Rao")
    world.person("omar", "sponsor", "pharma", full_name="Omar Khan")
    world.trial("two", "sponsor", "pharma")
    world.trial("hers", "nila", "pharma")
    world.trial("ended", "sponsor", "pharma", status="completed")
    world.patient("p1", "abc", "apollo_pi", "apollo_crc")
    world.patient("p2", "two", "care_pi")
    run(world.save())
    run(db.org_sites.insert_many([
        {"id": f"s{i}-{world.run_id}", "org_id": world.orgs["pharma"]["id"], "name": world.name(org), "status": "active", "trial_ids": [world.trials[t]["id"]],
         "user_id": world.people[pi]["id"], "pi_name": "x", "pi_email": world.people[pi]["email"], "created_by": world.sponsor["id"]}
        for i, (org, t, pi) in enumerate((("apollo", "abc", "apollo_pi"), ("care", "two", "care_pi")))]))
    yield world
    run(db.org_sites.delete_many({"org_id": world.orgs["pharma"]["id"]}))
    run(world.clean())


async def ok(method, path, who, code=200, **kw):
    r = await call(method, path, who, **kw)
    assert r.status_code == code, r.text
    await asyncio.sleep(0.05)
    return r.json()


async def sees(w, who):
    """What this person is shown: (Home's totals, trials, hospitals, patients), after checking that every page agrees."""
    home = await ok("GET", "/sponsor/dashboard", who)
    names = {t["id"]: key for key, t in w.trials.items()}
    trials = sorted(names[t["id"]] for t in home["trials"])
    assert trials == sorted(names[t["id"]] for t in await ok("GET", "/trials", who))
    patients = sorted(p["subject_id"][:2] for p in await ok("GET", "/patients", who))
    totals = home["totals"]
    assert (totals["trials"], totals["sites"], totals["pis"]) == (len(trials), len(home["sites"]), len({p["id"] for s in home["sites"] for p in s["pis"]}))
    assert all(names[t["id"]] in trials for s in home["sites"] for t in s["trials"])
    return trials, sorted(s["name"].split()[0] for s in home["sites"]), patients, totals["subjects"], sum(s["recruitment"]["screened"] for s in home["sites"])


def test_every_number_is_of_their_own_trials(w):
    async def go():
        everything = (["abc", "ended", "hers", "two"], ["Apollo", "Care"], ["p1", "p2"], 2, 2)
        assert await sees(w, w.sponsor) == everything
        assert await sees(w, w.nila) == (["hers"], [], [], 0, 0)
        assert await sees(w, w.omar) == ([], [], [], 0, 0)
        tid = w.abc["id"]
        closed = [("GET", f"/trials/{tid}"), ("GET", f"/sponsor/trials/{tid}"), ("GET", f"/trials/{tid}/team"), ("GET", f"/trials/{tid}/documents"),
                  ("GET", f"/patients/{w.p1['id']}"), ("GET", f"/trials/{tid}/subjects")]
        for method, path in closed:
            await ok(method, path, w.nila, 403)
        await ok("PATCH", f"/trials/{tid}", w.nila, 403, json={"title": "Changed"})
        await ok("POST", f"/sponsor/trials/{tid}/sites", w.nila, 403, json={"name": "X", "pi_name": "Y", "pi_email": f"y.{w.run_id}@example.com"})
        # Given to her, everything of that trial opens, and nothing of the others.
        assert (await ok("POST", f"/trials/{tid}/team", w.sponsor, json={"people": [w.nila["id"]]}))["added"] == ["Nila Rao"]
        assert await sees(w, w.nila) == (["abc", "hers"], ["Apollo"], ["p1"], 1, 1)
        for method, path in closed:
            await ok(method, path, w.nila)
        assert await sees(w, w.omar) == ([], [], [], 0, 0) and await sees(w, w.sponsor) == everything
        [notice] = await db.notifications.find({"user_id": w.nila["id"], "code": "S17"}).to_list(None)
        assert notice["body"].endswith("added you. You can open it now.")
        # Taken away again: closed at once.
        await ok("DELETE", f"/trials/{tid}/team/{w.nila['id']}", w.sponsor)
        assert await sees(w, w.nila) == (["hers"], [], [], 0, 0)
        await ok("GET", f"/trials/{tid}", w.nila, 403)
        assert await db.audit_logs.count_documents({"trial_id": tid, "action": {"$in": ["trial.team_add", "trial.team_remove"]}}) == 2
    run(go())


def test_who_gives_and_takes(w):
    async def go():
        path = f"/trials/{w.abc['id']}/team"
        got = await ok("GET", f"{path}/candidates", w.sponsor)
        assert [p["name"] for p in got["people"]] == ["Nila Rao", "Omar Khan"] and got["invite"] == "send"
        assert (await ok("GET", f"/trials/{w.abc['id']}", w.sponsor))["can_add_people"]
        await ok("POST", path, w.sponsor, json={"people": [w.nila["id"]]})
        assert not (await ok("GET", f"/trials/{w.abc['id']}", w.nila))["can_add_people"]
        # Only the administrator, only people of the own company, never on an ended trial.
        await ok("POST", path, w.nila, 403, json={"people": [w.omar["id"]]})
        await ok("DELETE", f"{path}/{w.nila['id']}", w.nila, 403)
        await ok("POST", path, w.sponsor, 403, json={"people": [w.care_crc["id"]]})
        await ok("POST", f"/trials/{w.ended['id']}/team", w.sponsor, 409, json={"people": [w.nila["id"]]})
        assert (await ok("POST", path, w.sponsor, json={"people": [w.nila["id"]]}))["added"] == []
        # The team of the page: who was given the trial can be taken off, who added it stays.
        team = {p["name"]: p for p in await ok("GET", path, w.sponsor)}
        assert team["Nila Rao"]["can_remove"] and "Omar Khan" not in team
        assert not next(p for p in await ok("GET", path, w.nila) if p["name"] == "Nila Rao")["can_remove"]
        assert not next(p for p in await ok("GET", f"/trials/{w.hers['id']}/team", w.sponsor) if p["name"] == "Nila Rao")["can_remove"]
        assert "added this trial" in (await ok("DELETE", f"/trials/{w.hers['id']}/team/{w.nila['id']}", w.sponsor, 409))["detail"]
        # An administrator's rights open everything; without them only the own trials are left.
        await db.users.update_one({"id": w.omar["id"]}, {"$set": {"org_admin": True}})
        assert (await sees(w, w.omar))[0] == ["abc", "ended", "hers", "two"]
    run(go())


def test_a_protocol_the_company_has_already_is_said(w):
    async def go():
        said = (await ok("GET", "/protocols/lookup", w.omar, params={"protocol_id": w.abc["protocol_id"]}))["existing"]
        assert said["id"] == "" and "Ask your administrator" in said["title"] and w.abc["title"] not in str(said)
        assert (await ok("GET", "/protocols/lookup", w.sponsor, params={"protocol_id": w.abc["protocol_id"]}))["existing"]["id"] == w.abc["id"]
    run(go())


def test_an_invited_member_gets_the_trials_on_joining(w):
    async def go():
        options = await ok("GET", "/trial-team/invite-options", w.sponsor)
        assert {t["id"] for t in options["trials"]} == {w.abc["id"], w.two["id"], w.hers["id"]}
        email = f"uma.{w.run_id}@example.com"
        sent = await ok("POST", f"/org/{w.orgs['pharma']['id']}/members/invite", w.sponsor, json={
            "full_name": "Uma Iyer", "email": email, "role": "sponsor", "trials": [w.two["id"]]})
        assert next(p for p in await ok("GET", f"/trials/{w.two['id']}/team", w.sponsor) if p["name"] == "Uma Iyer")["state"] == "invited"
        assert (await ok("POST", f"/trials/{w.abc['id']}/team", w.sponsor, json={"invitations": [sent["id"]]}))["added"] == ["Uma Iyer"]
        uma = w.person("uma", "sponsor", "pharma", full_name="Uma Iyer", email=email)
        await db.users.insert_one({**uma})
        await server.trial_team.joined(db, uma, await db.invitations.find_one({"id": sent["id"]}))
        assert (await sees(w, uma))[:3] == (["abc", "two"], ["Apollo", "Care"], ["p1", "p2"])
        told = await db.notifications.find({"user_id": w.sponsor["id"], "title": "New person on a trial"}).to_list(None)
        assert len(told) == 2
    run(go())
