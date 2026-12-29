"""29 December 2026 (owner): an administrator of a hospital or SMO invites a second person for the office, who is no
administrator; and "Needs your action" on their Home (office_work.py)."""
import uuid
from datetime import timedelta

import pytest

from world_orgs import World, call, db, run, server


@pytest.fixture()
def w(monkeypatch):
    world = World()
    world.sent = []
    monkeypatch.setattr(server.otp_service, "send_invitation_email", lambda email, *a, **k: world.sent.append((email, a)))
    world.person("apollo_office", "site", "apollo")
    run(world.save())
    yield world
    run(db.org_sites.delete_many({"org_id": world.orgs["smo"]["id"]}))
    run(world.clean())


async def ok(method, path, who, code=200, **kw):
    r = await call(method, path, who, **kw)
    assert r.status_code == code, r.text
    return r.json()


async def waiting(w, org, role, email, ends=timedelta(days=2), **more):
    await db.invitations.insert_one({
        "id": str(uuid.uuid4()), "token": f"MTB-{uuid.uuid4().hex[:8]}", "email": f"{email}.{w.run_id}@example.com", "full_name": email.title(), "role": role,
        "org": w.name(org), "org_id": w.orgs[org]["id"], "status": "pending", "created_at": server.now(), "expires_at": server.now() + ends,
        "invited_by": w.people[f"{org}_admin"]["id"], **more})


@pytest.mark.parametrize("org,role", [("apollo", "site"), ("smo", "smo")])
def test_the_administrator_invites_a_second_office_person(w, org, role):
    async def go():
        boss, path = w.people[f"{org}_admin"], f"/org/{w.orgs[org]['id']}/members/invite"
        body = {"email": f"desk.{w.run_id}@example.com", "full_name": "Desk Two", "role": role, "trials": []}
        assert (await call("POST", path, w.people[f"{org}_office"], json=body)).status_code == 403          # not an administrator
        assert (await call("POST", path, w.apollo_pi, json=body)).status_code == 403
        other = "smo" if role == "site" else "site"
        assert (await call("POST", path, boss, json={**body, "role": other})).status_code == 400
        saved = await ok("POST", path, boss, json=body)
        inv = await db.invitations.find_one({"id": saved["id"]})
        assert (inv["role"], inv["status"], bool(inv.get("grants_org_admin")), bool(inv.get("creates_organization"))) == (role, "pending", False, False)
        assert inv.get("sites") == (["SMO office"] if role == "smo" else None) and "team_trials" not in inv
        assert w.sent[0][0] == body["email"] and w.sent[0][1][-1]["role"] == "Office staff"
        assert (await ok("GET", "/trial-team/person", boss, params={"email": body["email"]}))["invited"]["name"] == "Desk Two"
        # A PI or CRC cannot ask for one.
        ask = await call("POST", "/trial-team/requests", w.apollo_pi, json={**body, "email": f"x.{w.run_id}@example.com", "trials": [w.own["id"]]})
        assert ask.status_code == 422
        # The person joins: office staff of that organization, and no administrator.
        account = await server._finalize_registration({
            "full_name": "Desk Two", "role": role, "email": body["email"], "phone": "", "organization": w.name(org), "hashed_password": "x",
            **({"sites": inv["sites"], "site": inv["site"]} if inv.get("sites") else {})}, inv)
        me = await db.users.find_one({"id": account["user"]["id"]})
        try:
            assert (me["role"], me["organization"], me["org_admin"]) == (role, w.name(org), False)
        finally:
            await db.users.delete_one({"id": me["id"]})
            await db.refresh_tokens.delete_many({"user_id": me["id"]})
    run(go())


def test_office_staff_read_and_cannot_do_the_administrators_work(w):
    async def go():
        w.patient("one", "own", "apollo_pi", "apollo_crc")
        await db.patients.insert_one({**w.one})
        desk = w.apollo_office
        home = await ok("GET", "/site/dashboard", desk)
        assert home["totals"]["subjects"] == 1 and home["to_do"] == [] == await ok("GET", "/site/to-do", desk) and "Secret" not in str(home)
        org = w.orgs["apollo"]["id"]
        for method, path, body in (
                ("GET", f"/org/{org}/members", None), ("DELETE", f"/org/{org}/members/{w.apollo_pi['id']}", None),
                ("POST", f"/org/{org}/members/{w.apollo_pi['id']}/make-admin", {"reason": "because"}), ("GET", f"/patients/{w.one['id']}/brief", None),
                ("POST", "/trials", {"title": "New", "protocol_id": f"N-{w.run_id}", "phase": "II", "condition": "x"})):
            r = await call(method, path, desk, **({"json": body} if body else {}))
            assert r.status_code in (403, 404), (path, r.status_code, r.text)
        assert (await call("GET", "/site/to-do", w.apollo_pi)).status_code == 403
    run(go())


def test_office_staff_see_a_trial_a_sponsor_just_gave_the_hospital(w):
    """Before its first patient too: the same number of trials as on the administrator's Home."""
    async def go():
        row = {"id": str(uuid.uuid4()), "org_id": w.orgs["pharma"]["id"], "name": w.name("apollo"), "user_id": w.apollo_pi["id"],
               "pi_name": w.apollo_pi["full_name"], "pi_email": w.apollo_pi["email"], "trial_ids": [w.abc["id"]], "status": "active"}
        await db.org_sites.insert_one(row)
        try:
            homes = [await ok("GET", "/site/dashboard", who) for who in (w.apollo_admin, w.apollo_office)]
            assert homes[0]["totals"] == homes[1]["totals"] and w.abc["id"] in {t["id"] for t in homes[1]["trials"]}
        finally:
            await db.org_sites.delete_one({"id": row["id"]})
        assert w.abc["id"] not in {t["id"] for t in (await ok("GET", "/site/dashboard", w.apollo_office))["trials"]}
    run(go())


def test_a_hospitals_home_counts_its_pis_and_an_smo_its_sites(w):
    async def go():
        w.patient("one", "own", "apollo_pi", "apollo_crc")
        await db.patients.insert_one({**w.one})
        for who in (w.apollo_admin, w.apollo_office):
            home, page = await ok("GET", "/site/dashboard", who), await ok("GET", "/site/pis", who)
            assert home["totals"]["pis"] == len(page) >= 1 and {p["id"] for p in page} >= {w.apollo_pi["id"]}
            mine = next(p for p in page if p["id"] == w.apollo_pi["id"])
            assert [p["subject_id"] for p in mine["patients"]] == [w.one["subject_id"]] and w.own["id"] in [t["id"] for t in mine["trials"]]
            assert mine["works_here"] and "Secret" not in str(page) and mine["patients"][0]["full_name"] is None
        # Somebody who left is neither counted nor listed; other roles have no such page.
        await db.users.update_one({"id": w.apollo_pi["id"]}, {"$set": {"status": "Removed"}})
        assert w.apollo_pi["id"] not in {p["id"] for p in await ok("GET", "/site/pis", w.apollo_admin)}
        assert (await ok("GET", "/site/dashboard", w.apollo_admin))["totals"]["pis"] == len(page) - 1
        assert (await ok("GET", "/smo/dashboard", w.smo_admin))["totals"]["pis"] is None
        for who in (w.smo_admin, w.apollo_crc):
            assert (await call("GET", "/site/pis", who)).status_code == 403
    run(go())


def kinds(rows):
    return sorted(r["kind"] for r in rows)


def test_what_waits_for_a_hospitals_administrator(w):
    async def go():
        boss = w.apollo_admin
        assert await ok("GET", "/site/to-do", boss) == []
        # No PI: added by the coordinator. No coordinator: the PI's own patient. One who left, and another hospital's, never.
        for key, pi, crc, more in (("nopi", None, "apollo_crc", {}), ("nocrc", "apollo_pi", None, {}), ("left", None, "apollo_crc", {"status": "withdrawn"}),
                                   ("theirs", None, "care_crc", {})):
            await db.patients.insert_one({**w.patient(key, "own", pi, crc, **more)})
        w.trial("alone", "apollo_admin")
        w.trial("over", "apollo_admin", status="completed")
        await db.trials.insert_many([{**w.alone}, {**w.over}])
        await waiting(w, "apollo", "crc", "fresh")
        await waiting(w, "apollo", "crc", "soon", timedelta(hours=5))
        await waiting(w, "apollo", "site", "ended", timedelta(days=-3))
        rows = await ok("GET", "/site/to-do", boss)
        by = {r["kind"]: r for r in rows}
        assert kinds(rows) == ["invitation", "invitation", "no_crc", "no_pi", "trial_no_pi"], rows
        assert by["no_pi"]["numbers"] == [w.nopi["subject_id"]] and by["no_crc"]["numbers"] == [w.nocrc["subject_id"]] and by["no_crc"]["can_choose"]
        assert by["trial_no_pi"]["trial_id"] == w.alone["id"]
        assert [r["name"] for r in rows if r["kind"] == "invitation"] == ["Ended", "Soon"]          # the oldest first; "Fresh" has time
        assert (await ok("GET", "/site/dashboard", boss))["to_do"] == rows and "Secret" not in str(rows)
        # Once a PI is invited, the patient waits for them, not for the administrator; the trial only when it is named.
        await waiting(w, "apollo", "pi", "newpi", team_trials=[w.alone["id"]])
        assert kinds(await ok("GET", "/site/to-do", boss)) == ["invitation", "invitation", "no_crc"]
        await db.invitations.update_one({"email": f"newpi.{w.run_id}@example.com"}, {"$set": {"expires_at": server.now() - timedelta(hours=1)}})
        assert kinds(await ok("GET", "/site/to-do", boss)) == ["invitation"] * 3 + ["no_crc", "no_pi", "trial_no_pi"]
        # Each is done with the buttons of the page.
        await ok("POST", f"/trials/{w.alone['id']}/team", boss, json={"people": [w.apollo_pi["id"]], "invitations": []})
        for r in await ok("GET", "/site/to-do", boss):
            if r["kind"] == "invitation":
                await ok("POST", f"/invitations/{r['invitation_id']}/cancel", boss)
        assert kinds(await ok("GET", "/site/to-do", boss)) == ["no_crc", "no_pi"]
        assert await ok("GET", "/site/to-do", w.looker_admin) == []
    run(go())


def test_an_smo_by_hospital(w):
    async def go():
        boss = w.smo_admin
        w.trial("net", "north_pi")
        await db.trials.insert_one({**w.net})
        await db.org_sites.insert_many([{"id": str(uuid.uuid4()), "org_id": w.orgs["smo"]["id"], "name": n} for n in (w.north, w.south)])
        for key, pi, crc in (("n1", None, "north_crc"), ("s1", None, "south_crc"), ("s2", "south_pi", None)):
            await db.patients.insert_one({**w.patient(key, "net", pi, crc)})
        rows = await ok("GET", "/site/to-do", boss)
        assert {r["hospital"]: r["numbers"] for r in rows if r["kind"] == "no_pi"} == {w.north: [w.n1["subject_id"]], w.south: [w.s1["subject_id"]]}
        assert [(r["hospital"], r["numbers"]) for r in rows if r["kind"] == "no_crc"] == [(w.south, [w.s2["subject_id"]])]
        await waiting(w, "smo", "pi", "north", sites=[w.north], site=w.north)              # counts for its own hospital only
        assert [r["hospital"] for r in await ok("GET", "/site/to-do", boss) if r["kind"] == "no_pi"] == [w.south]
        assert await ok("GET", "/site/to-do", w.smo_office) == []
    run(go())
