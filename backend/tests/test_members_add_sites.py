"""Every member of a sponsor or CRO may add hospitals to their own trials (owner, 2026-12-28; server._trial_for_new_sites)."""
import asyncio

import pytest

from world_orgs import World, call, db, run, server


@pytest.fixture()
def w(monkeypatch):
    world = World()
    world.sent = []
    monkeypatch.setattr(server.otp_service, "send_invitation_email", lambda email, *a, **k: world.sent.append(email))
    world.person("member", "sponsor", "pharma", full_name="Nila Rao")
    world.orgs["research"] = {"id": f"cro-{world.run_id}", "name": f"Research {world.run_id}", "type": "cro",
                              "name_key": server.organization_name_key(f"Research {world.run_id}")}
    world.person("cro_admin", "cro", "research", True)
    world.person("cro_member", "cro", "research", full_name="Ravi Iyer")
    world.trial("cro", "cro_admin", "research")
    world.trial("ended", "sponsor", "pharma", status="completed")
    world.trial("ended_too", "sponsor", "pharma", recruitment_status="Terminated")
    run(world.save())
    # A sponsor's member works on the trials the administrator gave them (member_trials.py).
    run(db.trial_team.insert_many([{"id": f"{t}-{world.run_id}", "trial_id": world.trials[t]["id"], "user_id": world.member["id"],
                                    "organization": world.name("pharma")} for t in ("abc", "ended", "ended_too")]))
    yield world
    run(world.clean())


async def ok(method, path, who, code=200, **kw):
    r = await call(method, path, who, **kw)
    assert r.status_code == code, r.text
    await asyncio.sleep(0.05)
    return r.json()


def new(w, name="New Hospital", who="new"):
    return {"name": f"{name} {w.run_id}", "pi_name": "Dr. Asha Menon", "pi_email": f"{who}.{w.run_id}@example.com", "city": "Pune"}


def known(w, org="apollo", pi="apollo_pi"):
    return {"name": w.name(org), "pi_name": "x", "pi_email": w.people[pi]["email"]}


async def told(who):
    return await db.notifications.find({"user_id": who["id"], "code": "S25"}).to_list(None)


@pytest.mark.parametrize("trial,member,admin", [("abc", "member", "sponsor"), ("cro", "cro_member", "cro_admin")])
def test_a_member_adds_known_and_new_hospitals(w, trial, member, admin):
    async def go():
        who, boss, tid = w.people[member], w.people[admin], w.trials[trial]["id"]
        path = f"/sponsor/trials/{tid}/sites"
        assert (await ok("GET", "/sponsor/dashboard", who))["capabilities"]["can_add_site"]
        assert (await ok("GET", f"/sponsor/trials/{tid}", who))["capabilities"]["can_add_site"]
        assert (await ok("GET", "/sponsor/pi-lookup", who, params={"email": w.apollo_pi["email"]}))["found"]
        # A PI with an account opens the trial at once, a new one is invited.
        assert (await call("GET", f"/trials/{tid}", w.apollo_pi)).status_code == 403
        assert (await ok("POST", path, who, json=known(w)))["invitation"]["status"] == "accepted"
        assert (await call("GET", f"/trials/{tid}", w.apollo_pi)).status_code == 200 and not w.sent
        assert (await ok("POST", path, who, json=new(w)))["invitation"]["status"] == "pending"
        assert w.sent == [new(w)["pi_email"]]
        # The administrator hears of both, by the member's name; the audit trail has it too. The member gets no notice.
        name = who["full_name"]
        assert sorted(n["body"] for n in await told(boss)) == sorted(
            f"{name} added {h} to {w.trials[trial]['protocol_id']}." for h in (known(w)["name"], new(w)["name"]))
        assert not await told(who)
        rows = await db.audit_logs.find({"action": "trial.site_add", "trial_id": tid}).to_list(None)
        assert len(rows) == 2 and {r["user_id"] for r in rows} == {who["id"]}
        # A hospital is in a trial once and its PI invited once, also with another PI.
        for again in (new(w), known(w), {**new(w), "name": new(w)["name"].upper(), "pi_email": w.care_pi["email"], "pi_confirmed": True}):
            assert "already in this trial" in (await ok("POST", path, who, 409, json=again))["detail"]
        assert len(w.sent) == 1 and await db.org_sites.count_documents({"trial_ids": tid}) == 2
        # What the administrator does brings them no notice.
        await ok("POST", path, boss, json=known(w, "care", "care_pi"))
        assert len(await told(boss)) == 2
    run(go())


def test_two_at_the_same_moment_add_it_once(w):
    async def go():
        path = f"/sponsor/trials/{w.abc['id']}/sites"
        codes = [r.status_code for r in await asyncio.gather(*(call("POST", path, w.member, json=new(w)) for _ in range(3)))]
        assert sorted(codes) == [200, 409, 409] and len(w.sent) == 1
        assert await db.org_sites.count_documents({"trial_ids": w.abc["id"]}) == 1
        assert await db.invitations.count_documents({"trial_id": w.abc["id"]}) == 1
    run(go())


def test_several_from_a_file_are_one_notice(w):
    async def go():
        path = f"/sponsor/trials/{w.abc['id']}/sites"
        out = await ok("POST", f"{path}/bulk", w.member, json={"sites": [
            known(w), new(w), {**new(w, "Second", "second"), "pi_email": "wrong"}, new(w, "Third", "third")]})
        assert [r["status"] for r in out["results"]] == ["imported", "imported", "error", "imported"]
        [notice] = await told(w.sponsor)
        assert notice["body"] == f"Nila Rao added 3 hospitals to {w.abc['protocol_id']}: {known(w)['name']}, {new(w)['name']}, {new(w, 'Third')['name']}."
        out = await ok("POST", f"{path}/bulk", w.member, json={"sites": [known(w)]})
        assert out["imported"] == 0 and "already in this trial" in out["results"][0]["error"]
        assert len(await told(w.sponsor)) == 1
    run(go())


def test_only_their_own_running_trials(w):
    async def go():
        file = {"files": {"file": ("sites.csv", b"name,pi_name,pi_email\nX,Y,y@example.com\n", "text/csv")}}
        async def refused(trial, who, code):
            path = f"/sponsor/trials/{trial['id']}/sites"
            answers = [await ok("POST", path, who, code, json=new(w)), await ok("POST", f"{path}/bulk", who, code, json={"sites": [new(w)]}),
                       await ok("POST", f"{path}/read-file", who, code, **file), await ok("POST", f"{path}/import", who, code, **file)]
            return {a["detail"] for a in answers}
        for who in (w.cro_member, w.cro_admin, w.apollo_pi, w.apollo_admin):
            await refused(w.abc, who, 403)
        # The administrator neither: a trial that has ended takes no hospital.
        for who in (w.member, w.sponsor):
            assert await refused(w.ended, who, 409) == {"This trial is completed: no hospitals can be added."}
            assert await refused(w.ended_too, who, 409) == {"This trial is terminated: no hospitals can be added."}
            assert not (await ok("GET", f"/sponsor/trials/{w.ended['id']}", who))["capabilities"]["can_add_site"]
        await ok("POST", f"/org/{w.orgs['pharma']['id']}/trials/{w.abc['id']}/archive", w.sponsor, json={"archived": True})
        assert await refused(w.abc, w.member, 409) == {server.ARCHIVED}
        # Somebody who moved to another organization adds nothing to the trial they once made.
        await db.trials.update_one({"id": w.cro["id"]}, {"$set": {"created_by": w.member["id"]}})
        await refused(w.cro, w.member, 403)
        assert not w.sent and not await db.org_sites.find_one({"created_by": {"$in": [p["id"] for p in w.people.values()]}})
    run(go())


def test_changing_the_pi_and_removing_stay_with_the_administrator(w):
    async def go():
        path = f"/sponsor/trials/{w.abc['id']}/sites"
        site = (await ok("POST", path, w.member, json=new(w)))["site"]["id"]
        await ok("PUT", f"{path}/{site}/pi", w.member, 403, json={"pi_email": w.apollo_pi["email"], "pi_confirmed": True})
        await ok("GET", f"{path}/{site}/removal", w.member, 403)
        await ok("DELETE", f"{path}/{site}", w.member, 403)
        await ok("POST", f"/sponsor/sites/{site}/pi-invitation", w.member, 403, json={"pi_email": new(w)["pi_email"]})
        # Removed by the administrator, a member may add it again.
        await ok("DELETE", f"{path}/{site}", w.sponsor)
        await ok("POST", path, w.member, json=new(w))
    run(go())
