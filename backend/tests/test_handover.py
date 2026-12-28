"""Handing over patients per hospital, per patient and with the PI's trials (owner, 2026-12-28; handover.py)."""
import asyncio
import uuid

import pytest

from world_orgs import World, call, db, run, server


@pytest.fixture()
def w():
    world = World()
    for key, role, places in (("ravi", "crc", "NS"), ("anita", "crc", "N"), ("suresh", "crc", "S"), ("both_pi", "pi", "NS")):
        world.person(key, role, "smo", sites=[{"N": world.north, "S": world.south}[x] for x in places])
    world.person("apollo_pi2", "pi", "apollo")
    for n, pi, crc in (("n1", "north_pi", "ravi"), ("n2", "north_pi", "ravi"), ("s1", "south_pi", "ravi"), ("u1", "both_pi", "ravi"),
                       ("a1", "apollo_pi", "apollo_crc"), ("a2", "apollo_pi", "apollo_crc")):
        world.patient(n, "abc", pi, crc)
        world.person(f"p_{n}", "patient", "apollo")["organization"] = ""
        world.patients[n]["user_id"] = world.people[f"p_{n}"]["id"]
    run(world.save())
    yield world
    run(world.clean())
    run(db.conversations.delete_many({"made_by": world.run_id}))


def member(w, who, org="smo", tail="/handover"):
    return f"/org/{w.orgs[org]['id']}/members/{w.people[who]['id']}{tail}"


async def ok(method, path, who, code=200, **kw):
    r = await call(method, path, who, **kw)
    assert r.status_code == code, r.text
    await asyncio.sleep(0)
    return r.json()


async def staff(w, patient, field="crc_id"):
    at = (await db.patients.find_one({"id": w.patients[patient]["id"]}))[field]
    return next((k for k, p in w.people.items() if p["id"] == at), at)


async def waiting(w, pi, crc, trial="abc"):
    row = {"id": str(uuid.uuid4()), "token": uuid.uuid4().hex, "role": "patient", "status": "pending", "trial_id": w.trials[trial]["id"],
           "invited_by": w.smo_admin["id"], "expires_at": server.now() + server.timedelta(days=3), "full_name": "Secret Waiting",
           "patient_data": {"pi_id": w.people[pi]["id"], "crc_id": crc and w.people[crc]["id"]}}
    await db.invitations.insert_one({**row})
    return row["id"]


def picks(plan, **who):
    """One choice for each group of the sheet, everything ticked."""
    return [{"group": g["key"], "to": who.get(name), "patients": [p["id"] for p in g["patients"]], "waiting": [i["id"] for i in g["waiting"]]}
            for g, name in zip(plan["groups"], who)]


def test_one_person_for_each_hospital(w):
    async def go():
        invited = await waiting(w, "north_pi", "ravi")
        chat = {"id": str(uuid.uuid4()), "made_by": w.run_id, "is_group": True, "created_by": w.ravi["id"], "participant_ids": [
            w.ravi["id"], w.p_n1["id"], w.p_s1["id"]]}
        await db.conversations.insert_one({**chat})
        plan = await ok("GET", member(w, "ravi") + "?leaving=true", w.smo_admin)
        north, south, unclear = plan["groups"]
        assert (plan["patients"], plan["waiting"]) == (4, 1) and "Secret" not in str(plan)
        assert (north["hospital"], south["hospital"], unclear["unclear"]) == (w.north, w.south, True)
        assert [len(g["patients"]) for g in plan["groups"]] == [2, 1, 1] and [i["number"] for i in north["waiting"]] == [w.abc["protocol_id"]]

        def names(g):
            return {p["id"] for p in g["people"]}
        assert names(north) == {w.anita["id"], w.north_crc["id"]} and names(south) == {w.suresh["id"], w.south_crc["id"]}
        assert names(unclear) == names(north) | names(south)
        path, a, s = member(w, "ravi", tail=""), w.anita["id"], w.suresh["id"]
        # Nothing is saved while one hospital is open, a person works elsewhere, or the sheet is out of date.
        for choices, words in ((picks(plan, n=a, s=s), "Choose the coordinator who takes over 1 patient."), (picks(plan, n=s, s=s, u=a), f"at {w.north}."),
                               ([{**c, "patients": []} for c in picks(plan, n=a, s=s, u=a)], "Something changed")):
            assert words in (await ok("DELETE", path, w.smo_admin, 409, json={"choices": choices}))["detail"]
        assert await staff(w, "n1") == "ravi" and (await db.users.find_one({"id": w.ravi["id"]}))["status"] == "Active"
        done = await ok("DELETE", path, w.smo_admin, json={"choices": picks(plan, n=a, s=s, u=a)})
        assert [await staff(w, p) for p in ("n1", "n2", "s1", "u1")] == ["anita", "anita", "suresh", "anita"]
        assert done["given"] == [{"to": w.anita["full_name"], "patients": 3, "waiting": 1, "trials": []},
                                 {"to": w.suresh["full_name"], "patients": 1, "waiting": 0, "trials": []}]
        assert (await db.invitations.find_one({"id": invited}))["patient_data"]["crc_id"] == a
        # The group follows its patients, each new person hears of their own, and the history names the right person.
        now = await db.conversations.find_one({"id": chat["id"]})
        assert set(now["participant_ids"]) == {a, s, w.p_n1["id"], w.p_s1["id"]} and now["created_by"] in (a, s)
        told = {n["user_id"]: n["body"] for n in await db.notifications.find({"title": "Patients given to you"}).to_list(None)}
        assert told[a].startswith("You now look after 3 patients and 1 waiting invitation of") and told[s].startswith("You now look after 1 patient of")
        row = await db.audit_logs.find_one({"action": "patient.staff_change", "patient_id": w.patients["s1"]["id"]})
        assert row["detail"].endswith(f"to {w.suresh['full_name']}")
    run(go())


def test_only_the_ticked_patients_move(w):
    async def go():
        chat = {"id": str(uuid.uuid4()), "made_by": w.run_id, "is_group": True, "created_by": w.ravi["id"], "participant_ids": [
            w.ravi["id"], w.p_n1["id"], w.p_n2["id"]]}
        await db.conversations.insert_one({**chat})
        plan = await ok("GET", member(w, "ravi"), w.smo_admin)
        n1, choice = w.patients["n1"]["id"], {"group": w.north, "to": w.anita["id"]}
        refused = [([{**choice, "patients": [w.patients["a1"]["id"]]}], "Something changed"), ([{**choice, "patients": [w.patients["s1"]["id"]]}], "Something changed"),
                   ([{**choice, "patients": []}], "Choose the patients to move."), ([{**choice, "patients": [n1], "to": w.suresh["id"]}], w.north)]
        for choices, words in refused:
            assert words in (await ok("POST", member(w, "ravi"), w.smo_admin, 409, json={"choices": choices}))["detail"]
        done = await ok("POST", member(w, "ravi"), w.smo_admin, json={"choices": [{**choice, "patients": [n1]}]})
        assert done["given"] == [{"to": w.anita["full_name"], "patients": 1, "waiting": 0, "trials": []}] and len(plan["groups"]) == 3
        assert [await staff(w, p) for p in ("n1", "n2", "s1")] == ["anita", "ravi", "ravi"]
        assert {w.ravi["id"], w.anita["id"]} <= set((await db.conversations.find_one({"id": chat["id"]}))["participant_ids"])       # still n2's
        # Outside an SMO there is one group without a name; only an invitation is moved and said.
        one = (await ok("GET", member(w, "apollo_pi", "apollo"), w.apollo_admin))["groups"]
        assert [(g["key"], g["hospital"], [p["id"] for p in g["people"]]) for g in one] == [("", "", [w.apollo_pi2["id"]])]
        ask = await waiting(w, "apollo_pi", "apollo_crc")
        done = await ok("POST", member(w, "apollo_pi", "apollo"), w.apollo_admin, json={"choices": [{"group": "", "to": w.apollo_pi2["id"], "waiting": [ask]}]})
        assert done["given"] == [{"to": w.apollo_pi2["full_name"], "patients": 0, "waiting": 1, "trials": []}] and await staff(w, "a1", "pi_id") == "apollo_pi"
    run(go())


def test_nobody_to_take_over_at_one_hospital(w):
    async def go():
        said = (await ok("DELETE", member(w, "south_pi", tail=""), w.smo_admin, 409, json={"choices": [{"group": w.south, "to": None}]}))["detail"]
        assert said.startswith("Choose the PI")                    # both_pi works there too
        await db.users.update_one({"id": w.both_pi["id"]}, {"$set": {"sites": [w.north]}})
        said = (await ok("DELETE", member(w, "south_pi", tail=""), w.smo_admin, 409, json={"choices": [{"group": w.south, "to": None}]}))["detail"]
        assert said == f"There is no other PI at {w.south} to take over 1 patient. Invite one first."
        # A coordinator may go: the PI looks after those patients until one joins, and the card then gives them one.
        await db.users.update_many({"id": {"$in": [w.suresh["id"], w.south_crc["id"]]}}, {"$set": {"status": "Deactivated"}})
        plan = await ok("GET", member(w, "ravi") + "?leaving=true", w.smo_admin)
        assert [len(g["people"]) for g in plan["groups"]] == [2, 0]          # u1's PI now works only at North
        await ok("DELETE", member(w, "ravi", tail=""), w.smo_admin, json={"choices": picks(plan, n=w.anita["id"], s=None)})
        assert await staff(w, "s1") is None and await staff(w, "u1") == "anita"
        card = f"/org/{w.orgs['smo']['id']}/no-coordinator/handover"
        left = await ok("GET", card, w.smo_admin)
        assert [(g["hospital"], [p["number"] for p in g["patients"]], g["people"]) for g in left["groups"]] == [(w.south, [w.patients["s1"]["subject_id"]], [])]
        await db.users.update_one({"id": w.south_crc["id"]}, {"$set": {"status": "Active"}})
        body = {"choices": [{"group": w.south, "to": w.south_crc["id"], "patients": [w.patients["s1"]["id"]]}]}
        await ok("POST", card, w.apollo_admin, 403, json=body)
        assert (await ok("POST", card, w.smo_admin, json=body))["given"][0]["patients"] == 1
        assert await staff(w, "s1") == "south_crc" and (await ok("GET", card, w.smo_admin))["groups"] == []
    run(go())


async def give(w, trial, hospital, pi):
    site = {"id": str(uuid.uuid4()), "org_id": w.orgs["pharma"]["id"], "name": hospital, "user_id": pi["id"], "pi_name": pi["full_name"],
            "pi_email": pi["email"], "trial_ids": [trial["id"]], "status": "active"}
    await db.org_sites.insert_one({**site})
    await db.invitations.insert_one({"id": str(uuid.uuid4()), "token": uuid.uuid4().hex, "role": "pi", "status": "accepted", "trial_id": trial["id"],
                                     "accepted_user_id": pi["id"], "invited_by": w.sponsor["id"], "org": hospital, "inviter_organization": w.name("pharma")})
    return site["id"]


def test_a_trial_without_patients_goes_along(w):
    async def go():
        klm = {**w.abc, "id": str(uuid.uuid4()), "protocol_id": f"KLM-{w.run_id}"}
        w.trials["klm"] = klm
        await db.trials.insert_one({**klm})
        site = await give(w, klm, w.north, w.north_pi)
        path = member(w, "north_pi")
        assert not any(g["trials"] for g in (await ok("GET", path, w.smo_admin))["groups"])        # "Move patients" moves no trials
        [group] = (await ok("GET", path + "?leaving=true", w.smo_admin))["groups"]
        assert group["trials"] == [{"id": klm["id"], "label": klm["protocol_id"], "from": w.name("pharma")}] and len(group["patients"]) == 2
        assert (await call("GET", f"/trials/{klm['id']}", w.both_pi)).status_code == 403
        done = await ok("DELETE", member(w, "north_pi", tail=""), w.smo_admin, json={"choices": [{"group": w.north, "to": w.both_pi["id"]}]})
        assert done["given"][0]["trials"] == [klm["protocol_id"]]
        assert (await call("GET", f"/trials/{klm['id']}", w.both_pi)).json()["access"] == "full"
        assert (await db.org_sites.find_one({"id": site}))["user_id"] == w.both_pi["id"]
        note = await db.notifications.find_one({"user_id": w.sponsor["id"], "title": "New PI at a hospital"})
        assert klm["protocol_id"] in note["body"] and w.both_pi["full_name"] in note["body"]
        # Only a trial, no patient: somebody is still asked for, and nobody means stop.
        lone = {**klm, "id": str(uuid.uuid4()), "protocol_id": f"LONE-{w.run_id}"}
        w.trials["lone"] = lone
        await db.trials.insert_one({**lone})
        await give(w, lone, w.name("apollo"), w.apollo_pi2)
        said = await ok("DELETE", member(w, "apollo_pi2", "apollo", ""), w.apollo_admin, 409, json={"choices": []})
        assert said["detail"] == "Choose the PI who takes over 1 trial."
    run(go())


def test_the_choices_of_an_ownership_transfer(w):
    async def go():
        await db.users.update_many({"id": {"$in": [w.ravi["id"]]}}, {"$set": {"org_admin": True}})
        path, ask = f"/org/{w.orgs['smo']['id']}/ownership-transfer", {"successor_id": w.north_pi["id"], "reason": "Leaving the company"}
        plan = await ok("GET", member(w, "ravi") + "?leaving=true", w.ravi)
        assert "Choose the coordinator" in (await ok("POST", path, w.ravi, 409, json={**ask, "handover": "remove"}))["detail"]
        started = await ok("POST", path, w.ravi, json={**ask, "handover": "remove", "choices": picks(plan, n=w.anita["id"], s=w.suresh["id"], u=w.north_crc["id"])})
        assert [c["to"] for c in started["choices"]] == [w.anita["id"], w.suresh["id"], w.north_crc["id"]]
        waits = {"id": str(uuid.uuid4()), "token": uuid.uuid4().hex, "status": "pending", "invited_by": w.ravi["id"]}
        site_pi, colleague = {**waits, "role": "pi", "trial_id": w.abc["id"]}, {**waits, "id": str(uuid.uuid4()), "role": "crc", "trial_id": None}
        await db.invitations.insert_many([{**site_pi}, {**colleague}])
        await db.users.update_one({"id": w.suresh["id"]}, {"$set": {"status": "Deactivated"}})       # left before it was accepted
        await ok("POST", f"{path}/{started['id']}/accept", w.north_pi)
        assert [await staff(w, p) for p in ("n1", "n2", "s1", "u1")] == ["anita", "anita", "ravi", "north_crc"]
        note = await db.notifications.find_one({"user_id": w.north_pi["id"], "title": {"$regex": "^Patients still to move"}})
        assert note["body"].startswith("1 patient of ")
        assert (await db.users.find_one({"id": w.ravi["id"]}))["status"] == "Removed"
        # 97: a PI invited for a trial's hospital keeps the invitation, now from the new administrator.
        assert (await db.invitations.find_one({"id": site_pi["id"]}))["invited_by"] == w.north_pi["id"]
        assert [(await db.invitations.find_one({"id": i["id"]}))["status"] for i in (site_pi, colleague)] == ["pending", "cancelled"]
        # Staying is the first choice and changes no patient.
        await db.users.update_one({"id": w.north_pi["id"]}, {"$set": {"org_admin": True}})
        stays = await ok("POST", path, w.north_pi, json={"successor_id": w.anita["id"], "reason": "A new administrator"})
        assert stays["handover"] == "keep"
        await ok("POST", f"{path}/{stays['id']}/accept", w.anita)
        kept = await db.users.find_one({"id": w.north_pi["id"]})
        assert (kept["status"], kept["org_admin"], await staff(w, "n1", "pi_id")) == ("Active", False, "north_pi")
    run(go())
