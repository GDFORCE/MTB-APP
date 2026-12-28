"""The trial team (28 December 2026, owner): who is on it, who may add and remove, inviting onto a trial, a PI asking the
administrator, and what other hospitals never see."""
import sys
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parent))
from world_orgs import World, call, db, run, server  # noqa: E402


@pytest.fixture()
def w(monkeypatch):
    world = World()
    world.trial("clinic", "smo_admin", owning_organization_id=world.orgs["smo"]["id"], owning_organization_name=world.name("smo"))
    world.patient("p1", "abc", "apollo_pi")
    world.mails = []
    monkeypatch.setattr(server.otp_service, "send_invitation_email", lambda *a, **k: world.mails.append(a))
    run(world.save())
    yield world
    run(world.clean())


def ok(answer, code=200):
    assert answer.status_code == code, answer.text
    return answer.json()


def get(who, path, code=200):
    return ok(run(call("GET", path, who)), code)


def post(who, path, body=None, code=200):
    return ok(run(call("POST", path, who, json=body or {})), code)


def team(who, trial):
    return {p["name"]: p for p in get(who, f"/trials/{trial['id']}/team")}


def notices(who, code="S17"):
    return run(db.notifications.find({"user_id": who["id"], "code": code}, {"_id": 0}).to_list(None))


def join(invitation_id, name, role):
    """What the end of the sign-up does with an invitation (``_create_account`` without the codes)."""
    async def go():
        inv = await db.invitations.find_one({"id": invitation_id}, {"_id": 0})
        user = {"id": server.uuid.uuid4().hex, "email": inv["email"], "full_name": name, "role": role, "organization": inv["org"], "status": "Active",
                "sites": inv.get("sites") or [], "site": inv.get("site") or "", "created_at": server.now()}
        await db.users.insert_one({**user})
        await db.invitations.update_one({"id": inv["id"]}, {"$set": {"status": "accepted", "accepted_user_id": user["id"]}})
        return user, await server.trial_team.joined(db, user, inv)
    return run(go())


def test_a_colleague_on_the_team_opens_the_trial_but_no_other_patient(w):
    get(w.apollo_crc, f"/trials/{w.abc['id']}", 403)
    who = get(w.apollo_pi, f"/trials/{w.abc['id']}/team/candidates")
    assert [p["name"] for p in who["people"]] == [w.apollo_crc["full_name"]] and who["invite"] == "ask"
    assert post(w.apollo_pi, f"/trials/{w.abc['id']}/team", {"people": [w.apollo_crc["id"]]}) == {"added": [w.apollo_crc["full_name"]]}
    assert get(w.apollo_crc, f"/trials/{w.abc['id']}")["access"] == "full"
    assert w.abc["id"] in [t["id"] for t in get(w.apollo_crc, "/trials")]
    assert run(call("GET", f"/patients/{w.p1['id']}", w.apollo_crc)).status_code == 403
    told = notices(w.apollo_crc)[0]
    assert told["title"] == f"You are on the team of {w.abc['protocol_id']}" and told["params"] == {"id": w.abc["id"]}
    # again: nothing twice
    assert post(w.apollo_pi, f"/trials/{w.abc['id']}/team", {"people": [w.apollo_crc["id"]]}) == {"added": []}
    row = team(w.apollo_pi, w.abc)[w.apollo_crc["full_name"]]
    assert row["state"] == "working" and row["can_remove"]
    assert run(db.audit_logs.count_documents({"trial_id": w.abc["id"], "action": "trial.team_add"})) == 1


def test_the_team_gives_no_right_over_the_protocol(w):
    post(w.apollo_pi, f"/trials/{w.abc['id']}/team", {"people": [w.apollo_crc["id"]]})
    assert not run(server.trial_access.may_change_protocol(db, w.apollo_crc, w.abc))


def test_no_hospital_sees_or_changes_the_team_of_another(w):
    run(db.patients.insert_one({"id": w.run_id, "trial_id": w.abc["id"], "pi_id": w.care_pi["id"], "created_by": w.care_pi["id"], "status": "active"}))
    post(w.apollo_pi, f"/trials/{w.abc['id']}/team", {"people": [w.apollo_crc["id"]]})
    names = set(team(w.care_pi, w.abc))
    assert w.apollo_crc["full_name"] not in names and w.apollo_pi["full_name"] not in names
    post(w.care_pi, f"/trials/{w.abc['id']}/team", {"people": [w.apollo_crc["id"]]}, 403)
    assert run(call("DELETE", f"/trials/{w.abc['id']}/team/{w.apollo_crc['id']}", w.care_pi)).status_code == 404
    get(w.looker_pi, f"/trials/{w.abc['id']}/team/candidates", 403)
    post(w.looker_pi, f"/trials/{w.abc['id']}/team", {"people": [w.looker_pi["id"]]}, 403)
    # The sponsor's administrator chooses among the own company's members only (member_trials.py), never a hospital's people.
    assert get(w.sponsor, f"/trials/{w.abc['id']}/team/candidates")["people"] == []
    for somebody in (w.sponsor, w.apollo_crc):
        post(w.sponsor, f"/trials/{w.abc['id']}/team", {"people": [somebody["id"]]}, 403)
    run(call("DELETE", f"/trials/{w.abc['id']}/team/{w.apollo_crc['id']}", w.sponsor))
    assert w.apollo_crc["full_name"] in set(team(w.apollo_pi, w.abc))


def test_a_place_ends_with_the_trial_at_the_hospital(w):
    post(w.apollo_pi, f"/trials/{w.abc['id']}/team", {"people": [w.apollo_crc["id"]]})
    run(db.patients.delete_many({"trial_id": w.abc["id"]}))
    get(w.apollo_crc, f"/trials/{w.abc['id']}", 403)


def test_the_administrator_opens_a_trial_a_sponsor_just_gave_the_hospital(w):
    for admin, pi in ((w.care_admin, w.care_pi),):
        get(admin, f"/trials/{w.abc['id']}", 403)
        run(db.invitations.insert_one({"id": w.run_id, "token": w.run_id, "trial_id": w.abc["id"], "role": "pi", "status": "accepted",
                                       "accepted_user_id": pi["id"], "invited_by": w.sponsor["id"], "org": w.name("care"), "creates_organization": True}))
        get(admin, f"/trials/{w.abc['id']}")
        assert post(admin, f"/trials/{w.abc['id']}/team", {"people": [w.care_crc["id"]]})["added"] == [w.care_crc["full_name"]]
        get(w.care_crc, f"/trials/{w.abc['id']}")
    # A PI who is the administrator may look, and put people on it.
    run(db.users.update_one({"id": w.care_admin["id"]}, {"$set": {"role": "crc"}}))
    assert get({**w.care_admin, "role": "crc"}, f"/trials/{w.abc['id']}")["access"] == "view"
    get({**w.care_admin, "role": "crc"}, f"/trials/{w.abc['id']}/team/candidates")


def test_who_can_be_taken_off(w):
    base = f"/trials/{w.abc['id']}/team"
    post(w.apollo_pi, base, {"people": [w.apollo_crc["id"]]})
    gone = lambda who, person: run(call("DELETE", f"{base}/{person['id']}", who))  # noqa: E731
    assert gone(w.apollo_crc, w.apollo_crc).status_code == 403
    refused = gone(w.apollo_admin, w.apollo_pi)
    assert refused.status_code == 409 and "1 patient" in refused.json()["detail"]
    assert gone(w.apollo_pi, w.apollo_crc).status_code == 200
    get(w.apollo_crc, f"/trials/{w.abc['id']}", 403)
    assert "no longer on the team" in notices(w.apollo_crc)[-1]["title"]
    # who added the trial stays, and so does the last person on it
    assert gone(w.apollo_admin, w.apollo_pi).status_code == 409
    own = run(call("DELETE", f"/trials/{w.own['id']}/team/{w.apollo_pi['id']}", w.apollo_admin))
    assert own.status_code == 409 and "added this trial" in own.json()["detail"]
    post(w.smo_admin, f"/trials/{w.clinic['id']}/team", {"people": [w.north_pi["id"]]})
    last = run(call("DELETE", f"/trials/{w.clinic['id']}/team/{w.north_pi['id']}", w.smo_admin))
    assert last.status_code == 409 and "last person" in last.json()["detail"]


def test_an_smo_keeps_its_hospitals_apart(w):
    base = f"/trials/{w.clinic['id']}/team"
    detail = get(w.smo_admin, base + "/candidates")
    assert detail["smo"] and detail["hospitals"] == [w.north, w.south] and len(detail["people"]) == 4
    post(w.smo_admin, base, {"people": [w.north_pi["id"], w.south_pi["id"]]})
    assert [p["id"] for p in get(w.north_pi, base + "/candidates")["people"]] == [w.north_crc["id"]]
    assert w.south_pi["full_name"] not in team(w.north_pi, w.clinic)
    assert {w.south_pi["full_name"], w.north_pi["full_name"]} <= set(team(w.smo_admin, w.clinic))
    post(w.north_pi, base, {"people": [w.south_crc["id"]]}, 403)


def test_add_trial_by_an_administrator_needs_a_team(w):
    body = {"title": "Sugar", "protocol_id": f"SC-{w.run_id}", "phase": "II", "condition": "x"}
    post(w.apollo_admin, "/trials", body, 422)
    post(w.apollo_admin, "/trials", {**body, "team": [w.care_pi["id"]]}, 403)
    assert not run(db.trials.find_one({"protocol_id": body["protocol_id"]}))
    names = {p["id"] for p in get(w.apollo_admin, "/trial-team/candidates")["people"]}
    assert names == {w.apollo_pi["id"], w.apollo_crc["id"]}
    made = post(w.apollo_admin, "/trials", {**body, "team": [w.apollo_crc["id"]]})
    get(w.apollo_crc, f"/trials/{made['id']}")
    get(w.apollo_pi, f"/trials/{made['id']}", 403)
    assert notices(w.apollo_crc)
    run(db.trials.delete_one({"id": made["id"]}))
    # A PI is on their own trial's team; a sponsor is asked nothing.
    for who in (w.apollo_pi, w.sponsor):
        made = post(who, "/trials", {**body, "protocol_id": f"{who['role']}-{w.run_id}"})
        run(db.trials.delete_one({"id": made["id"]}))


def test_the_administrator_invites_somebody_onto_a_trial(w):
    org = w.orgs["apollo"]["id"]
    run(db.invitations.delete_many({"org_id": org}))
    body = {"email": f"priya.{w.run_id}@example.com", "full_name": "Priya Nair", "role": "crc", "trials": [w.abc["id"]]}
    post(w.apollo_admin, f"/org/{org}/members/invite", {**body, "trials": [w.clinic["id"]]}, 409)
    assert not w.mails
    inv = post(w.apollo_admin, f"/org/{org}/members/invite", body)
    assert w.mails[0][5]["trials"] == [{"protocol_id": w.abc["protocol_id"], "title": w.abc["title"]}]
    assert get(w.apollo_admin, f"/invitations/{inv['token']}")["trials"][0]["protocol_id"] == w.abc["protocol_id"]
    row = team(w.apollo_pi, w.abc)["Priya Nair"]
    assert row["state"] == "invited" and row["invitation_id"] == inv["id"] and not row["can_manage"]
    assert team(w.apollo_admin, w.abc)["Priya Nair"]["can_manage"]
    # Ticked in another trial's sheet as well.
    post(w.apollo_pi, f"/trials/{w.own['id']}/team", {"invitations": [inv["id"]]})
    person, trials = join(inv["id"], "Priya Nair", "crc")
    assert {t["id"] for t in trials} == {w.abc["id"], w.own["id"]}
    get(person, f"/trials/{w.abc['id']}")
    assert any("Priya Nair joined" in n["body"] for n in notices(w.apollo_pi)) and any("joined" in n["body"] for n in notices(w.apollo_admin))
    run(db.users.delete_one({"id": person["id"]}))


def test_a_trial_the_hospital_lost_meanwhile_is_not_given(w):
    org = w.orgs["apollo"]["id"]
    inv = post(w.apollo_admin, f"/org/{org}/members/invite", {"email": f"q.{w.run_id}@example.com", "role": "crc", "trials": [w.abc["id"]]})
    run(db.patients.delete_many({"trial_id": w.abc["id"]}))
    person, trials = join(inv["id"], "Q", "crc")
    assert trials == []
    get(person, f"/trials/{w.abc['id']}", 403)
    run(db.users.delete_one({"id": person["id"]}))


def ask(w, who=None, code=200, **more):
    return post(who or w.apollo_pi, "/trial-team/requests", {
        "full_name": "Priya Nair", "email": f"priya.{w.run_id}@example.com", "role": "crc", "trials": [w.abc["id"]], **more}, code)


def test_a_pi_asks_and_the_administrator_sends(w):
    options = get(w.apollo_pi, "/trial-team/invite-options")
    assert not options["can_send"] and {t["id"] for t in options["trials"]} == {w.abc["id"], w.own["id"]}
    assert options["administrator"] == w.apollo_admin["full_name"]
    post(w.apollo_pi, f"/org/{w.orgs['apollo']['id']}/members/invite", {"email": "x@example.com", "role": "crc"}, 403)
    rid = ask(w)["id"]
    ask(w, code=409)                                       # asked already
    ask(w, w.looker_pi, 403)                               # not their trial
    assert team(w.apollo_pi, w.abc)["Priya Nair"]["state"] == "waiting"
    row = get(w.apollo_admin, "/trial-access/attention")[0]
    assert row["type"] == "team_request" and row["title"] == f"{w.apollo_pi['full_name']} wants to invite Priya Nair"
    assert notices(w.apollo_admin)[0]["route"] == "/(app)/clinical/team-request"
    for stranger in (w.care_admin, w.apollo_crc):
        get(stranger, f"/trial-team/requests/{rid}", 404)
        post(stranger, f"/trial-team/requests/{rid}/send", code=404)
    post(w.apollo_pi, f"/trial-team/requests/{rid}/send", code=403)
    assert get(w.apollo_admin, f"/trial-team/requests/{rid}")["can_answer"]
    done = post(w.apollo_admin, f"/trial-team/requests/{rid}/send")
    inv = run(db.invitations.find_one({"id": done["invitation_id"]}, {"_id": 0}))
    assert inv["inviter_name"] == w.apollo_pi["full_name"] and inv["supervising_pi_id"] == w.apollo_pi["id"] and inv["team_trials"] == [w.abc["id"]]
    assert team(w.apollo_pi, w.abc)["Priya Nair"]["state"] == "invited"
    assert "already sent" in post(w.apollo_admin, f"/trial-team/requests/{rid}/decline", {"reason": "no"}, 409)["detail"]
    assert get(w.apollo_admin, "/trial-access/attention") == []


def test_no_with_a_reason_and_taking_it_back(w):
    rid = ask(w)["id"]
    post(w.apollo_admin, f"/trial-team/requests/{rid}/decline", {"reason": ""}, 422)
    post(w.apollo_admin, f"/trial-team/requests/{rid}/decline", {"reason": "We have no budget"})
    assert "We have no budget" in notices(w.apollo_pi)[-1]["body"] and "Priya Nair" not in team(w.apollo_pi, w.abc)
    rid = ask(w)["id"]
    post(w.apollo_pi, f"/trial-team/requests/{rid}/cancel")
    assert "took this request back" in post(w.apollo_admin, f"/trial-team/requests/{rid}/send", code=409)["detail"]


def test_an_email_that_fails_leaves_the_request_open(w, monkeypatch):
    rid = ask(w)["id"]

    def down(*a, **k):
        raise server.otp_service.OTPDeliveryError("down")
    monkeypatch.setattr(server.otp_service, "send_invitation_email", down)
    post(w.apollo_admin, f"/trial-team/requests/{rid}/send", code=502)
    row = get(w.apollo_admin, f"/trial-team/requests/{rid}")
    assert row["can_answer"] and "could not be delivered" in row["problem"]
    assert not run(db.invitations.find_one({"email": f"priya.{w.run_id}@example.com"}))


def test_somebody_who_works_here_is_offered_instead(w):
    refused = ask(w, code=409, email=w.apollo_crc["email"])
    assert refused["detail"] == f"{w.apollo_crc['full_name']} already works at {w.name('apollo')}"
    found = get(w.apollo_pi, f"/trial-team/person?email={w.apollo_crc['email']}&trial_id={w.abc['id']}")
    assert found["works_here"] == {"name": w.apollo_crc["full_name"], "id": w.apollo_crc["id"]}


def test_only_looking_people_are_shown_and_can_be_added(w):
    run(db.trial_shares.insert_one({"trial_id": w.abc["id"], "user_id": w.apollo_crc["id"], "organization": w.name("apollo"),
                                    "shared_by": w.apollo_pi["id"], "shared_by_name": "x"}))
    row = team(w.apollo_pi, w.abc)[w.apollo_crc["full_name"]]
    assert row["state"] == "looking" and row["can_remove"]
    post(w.apollo_pi, f"/trials/{w.abc['id']}/team", {"people": [w.apollo_crc["id"]]})
    assert team(w.apollo_pi, w.abc)[w.apollo_crc["full_name"]]["state"] == "working"
    assert not run(db.trial_shares.find_one({"trial_id": w.abc["id"]}))


def test_leaving_hands_over_the_place(w):
    org = w.orgs["smo"]["id"]
    post(w.smo_admin, f"/trials/{w.clinic['id']}/team", {"people": [w.north_crc["id"]]})
    run(db.users.insert_one({"id": f"n2{w.run_id}", "full_name": "New", "email": f"n2{w.run_id}@example.com", "role": "crc", "status": "Active",
                             "organization": w.name("smo"), "sites": [w.north], "created_by": w.smo_admin["id"]}))
    plan = get(w.smo_admin, f"/org/{org}/members/{w.north_crc['id']}/handover?leaving=true")
    assert [t["label"] for t in plan["groups"][0]["trials"]] == [w.clinic["protocol_id"]]
    left = run(call("DELETE", f"/org/{org}/members/{w.north_crc['id']}", w.smo_admin,
                    json={"choices": [{"group": w.north, "to": f"n2{w.run_id}"}]}))
    assert left.status_code == 200, left.text
    rows = run(db.trial_team.find({"trial_id": w.clinic["id"]}, {"_id": 0}).to_list(None))
    assert [r["user_id"] for r in rows] == [f"n2{w.run_id}"]


def test_the_team_follows_a_renamed_or_merged_organization(w):
    post(w.apollo_pi, f"/trials/{w.abc['id']}/team", {"people": [w.apollo_crc["id"]]})
    ask(w)
    run(server.carry_organization_name(w.orgs["apollo"], w.name("care"), w.orgs["care"]["id"]))
    assert run(db.trial_team.find_one({"trial_id": w.abc["id"]}))["organization"] == w.name("care")
    assert run(db.team_requests.find_one({"trial_ids": w.abc["id"]}))["org_id"] == w.orgs["care"]["id"]


def test_the_chat_knows_the_team(w):
    post(w.apollo_pi, f"/trials/{w.abc['id']}/team", {"people": [w.apollo_crc["id"]]})
    crc = run(db.users.find_one({"id": w.apollo_crc["id"]}, {"_id": 0}))
    assert w.abc["id"] in run(server._chat_trial_ids(crc))


def test_a_coordinator_sees_the_pis_they_work_with(w):
    me, pi = w.apollo_crc, w.apollo_pi
    assert get(me, "/crc/pis") == [] and get(me, "/crc/dashboard")["totals"]["pis"] == 0
    get(pi, "/crc/pis", 403)
    # On the same trial, without a patient yet.
    post(pi, f"/trials/{w.abc['id']}/team", {"people": [me["id"]]})
    [row] = get(me, "/crc/pis")
    assert (row["id"], row["patients"], [t["id"] for t in row["trials"]], row["email"]) == (pi["id"], [], [w.abc["id"]], pi["email"])
    # A patient of both; a patient the PI shares with nobody is not told.
    w.patient("shared", "abc", "apollo_pi", "apollo_crc")
    w.patient("other", "abc", "care_pi", "care_crc")
    run(db.patients.insert_many([{**w.patients["shared"]}, {**w.patients["other"]}]))
    [row] = get(me, "/crc/pis")
    assert [p["id"] for p in row["patients"]] == [w.patients["shared"]["id"]] and row["patients"][0]["subject_id"].startswith("shared")
    assert get(me, "/crc/dashboard")["totals"]["pis"] == 1
    assert [r["id"] for r in get(w.care_crc, "/crc/pis")] == [w.care_pi["id"]]       # another hospital in the same trial
    # An archived trial counts only for the patients in it, and a PI who left stays with them, without an address.
    run(db.users.update_one({"id": pi["id"]}, {"$set": {"status": "Removed"}}))
    [row] = get(me, "/crc/pis")
    assert row["works_here"] is False and row["email"] == row["phone"] == "" and len(row["patients"]) == 1
