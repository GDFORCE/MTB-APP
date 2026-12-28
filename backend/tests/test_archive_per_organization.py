"""Archiving counts only for the organization that archives (owner, 2026-12-28; trial_access.py)."""
import json
import uuid

import pytest

import trial_access
from test_right_numbers import BRIEF, CODE, LATE
from world_orgs import World, call, db, run, server


@pytest.fixture()
def w():
    world = World()
    for n, trial, (pi, crc) in (("a1", "abc", ("apollo_pi", "apollo_crc")), ("c1", "abc", ("care_pi", "care_crc")),
                                ("n1", "abc", ("north_pi", "north_crc")), ("s1", "abc", ("south_pi", "south_crc")),
                                ("a2", "own", ("apollo_pi", None)), ("c2", "own", ("care_pi", None))):
        world.patient(n, trial, pi, crc, brief={"record": LATE}, brief_version=1, brief_revision=1)
        world.people[f"p_{n}"] = {**world.person(f"p_{n}", "patient", "apollo"), "organization": ""}
        world.patients[n]["user_id"] = world.people[f"p_{n}"]["id"]
    run(world.save())
    run(db.org_trial_access.insert_one({"id": str(uuid.uuid4()), "org_id": world.orgs["looker"]["id"], "granted": True,
                                        "trial_id": world.abc["id"], "owner_org_name": world.name("pharma")}))
    run(db.trial_briefs.insert_many([{"trial_id": t["id"], "version": 1, "view": {}, "brief_md": "", "brief": BRIEF,
                                      "template": {"code": CODE}} for t in world.trials.values()]))
    yield world
    run(world.clean())


async def archive(w, org, on=True, trial="abc", expect=200, who=None):
    r = await call("POST", f"/org/{w.orgs[org]['id']}/trials/{w.trials[trial]['id']}/archive",
                   w.people[who or ("sponsor" if org == "pharma" else f"{org}_admin")], json={"archived": on})
    assert r.status_code == expect, r.text
    return r


async def saved(w, who, patient):
    """What the server answers when this person saves the patient's record as it is."""
    r = await call("PUT", f"/patients/{w.patients[patient]['id']}/brief", w.people[who],
                   json={"record": LATE, "revision": (await db.patients.find_one({"id": w.patients[patient]["id"]}))["brief_revision"]})
    return r.status_code, r.json().get("detail") if r.status_code != 200 else None


async def may_add(w, who, trial="abc"):
    r = await call("POST", "/patients/invite", w.people[who], json={
        "trial_id": w.trials[trial]["id"], "full_name": "New Person", "phone": f"+9198{uuid.uuid4().int % 10**8:08d}"})
    assert r.status_code == 409 or "archived" not in r.text, r.text
    return "archived" not in r.text


async def told(w, patient):
    rows = await db.notifications.find({"user_id": w.people[f"p_{patient}"]["id"], "withdrawn": {"$ne": True}}).to_list(None)
    return [n["title"] for n in rows]


def due(monkeypatch):
    at = server.now().replace(hour=9)
    day = at.date().isoformat()
    shown = {"visit": "V2", "n": 1, "name": "Visit 2", "status": "planned", "date": day, "earliest": day, "latest": day}

    async def worked(_db, patients, _day, memo=None):
        return {p["id"]: ({"brief": BRIEF}, {"asOf": _day, "ended": None, "pending": [], "visits": [shown]}) for p in patients}
    monkeypatch.setattr(server.brief_routes, "schedules_for", worked)
    return at


def test_one_hospital_archives_and_the_others_go_on(w):
    async def go():
        await archive(w, "apollo")
        refused, why = await saved(w, "apollo_pi", "a1")
        assert refused == 409 and why == server.ARCHIVED and why.startswith("Your organization archived this trial")
        assert not await may_add(w, "apollo_pi") and not await may_add(w, "apollo_admin")
        for who, patient in (("care_pi", "c1"), ("north_pi", "n1")):
            assert await saved(w, who, patient) == (200, None)
            assert await may_add(w, who)
        # The patient is only sent to the study team.
        said = await call("POST", f"/trials/{w.abc['id']}/anything", w.p_a1, json={})
        assert said.status_code == 404                      # no such route: nothing to refuse
        # Nothing is asked for at Apollo any more; Care's lists are as before.
        for key, some in (("apollo", False), ("care", True)):
            pi = w.people[f"{key}_pi"]
            mine = {p["id"]: p for p in (await call("GET", "/patients", pi)).json()}
            assert len((await call("GET", "/brief/attention", pi)).json()["patients"]) == (2 if some else 1)   # the trial "own" stays
            assert bool(mine[w.patients[f"{key[0]}1"]["id"]]["overdue_count"]) is some
            trial = (await call("GET", f"/trials/{w.abc['id']}", pi)).json()
            assert trial["archived"] is (not some) and "archived_by" not in trial
            admin = (await call("GET", f"/org/{w.orgs[key]['id']}/trials", w.people[f"{key}_admin"])).json()
            assert next(t for t in admin if t["id"] == w.abc["id"])["archived"] is (not some)
        # Nothing tells another hospital.
        for who in ("care_pi", "care_crc", "care_admin", "north_pi", "smo_admin", "smo_office", "looker_admin"):
            for path in (f"/trials/{w.abc['id']}", "/trials", f"/audit/entries?trial={w.abc['id']}"):
                words = json.dumps((await call("GET", path, w.people[who])).json())
                assert '"archived": true' not in words and "rchived" not in words.replace('"archived": false', ""), (who, path)
        await archive(w, "apollo", False)
        assert (await saved(w, "apollo_pi", "a1"))[0] == 200 and await may_add(w, "apollo_pi")
        assert await db.trial_archives.count_documents({"trial_id": w.abc["id"]}) == 0
        assert await db.trials.find_one({"id": w.abc["id"], "archived": {"$exists": True}}) is None
    run(go())


def test_reminders_stop_only_for_the_patients_of_that_hospital(w, monkeypatch):
    at = due(monkeypatch)

    async def go():
        await server.brief_notification_pass(at)
        assert ["Visit today" in await told(w, p) for p in ("a1", "c1", "n1")] == [True] * 3
        await archive(w, "apollo")
        await server.brief_notification_pass(at)
        assert "Visit today" not in await told(w, "a1") and "Visit today" in await told(w, "c1")
        await archive(w, "apollo", False)
        await server.brief_notification_pass(at)
        assert (await told(w, "a1")).count("Visit today") == 1
        await archive(w, "smo")                                        # one organization, all its hospitals
        await archive(w, "pharma")                                     # the sponsor's own: no hospital's patient notices it
        await server.brief_notification_pass(at)
        assert [("Visit today" in await told(w, p)) for p in ("a1", "c1", "n1", "s1")] == [True, True, False, False]
    run(go())


def test_the_sponsor_archives_for_itself_and_leaves_paused_visits_out(w):
    async def go():
        site = {"id": str(uuid.uuid4()), "org_id": w.orgs["pharma"]["id"], "name": w.name("apollo"), "user_id": w.apollo_pi["id"],
                "pi_name": w.apollo_pi["full_name"], "pi_email": w.apollo_pi["email"], "trial_ids": [w.abc["id"]], "status": "active"}
        await db.org_sites.insert_one({**site})

        async def home():
            body = (await call("GET", "/sponsor/dashboard", w.sponsor)).json()
            return body, {s["name"]: s for s in body["sites"]}
        before, sites = await home()
        late, done = before["portfolio"]["alerts"], before["portfolio"]["compliance_pct"]
        assert sites[w.name("apollo")]["overdue_visits"] > 0 and sites[w.name("apollo")]["trials"][0]["archived_by_site_at"] is None
        await archive(w, "apollo")
        after, sites = await home()
        assert after["portfolio"]["alerts"] == late - 1 and sites[w.name("apollo")]["overdue_visits"] == 0
        assert after["portfolio"]["enrolled"] == before["portfolio"]["enrolled"] and after["portfolio"]["compliance_pct"] >= done
        [row] = sites[w.name("apollo")]["trials"]
        assert row["archived_by_site_at"] and row["status"] == "active" and row["can_change_site"] is True
        assert all(not t["archived_by_site_at"] for name, s in sites.items() if name != w.name("apollo") for t in s["trials"])
        page = (await call("GET", f"/sponsor/trials/{w.abc['id']}", w.sponsor)).json()
        assert page["capabilities"]["can_manage_schedule"] is True
        await archive(w, "apollo", False)
        # Now the sponsor: both hospitals go on.
        await archive(w, "pharma")
        assert next(t for t in (await home())[0]["trials"] if t["id"] == w.abc["id"])["status"] == "archived"
        for who, patient in (("apollo_pi", "a1"), ("care_pi", "c1")):
            assert await saved(w, who, patient) == (200, None) and await may_add(w, who)
        locked = await call("PATCH", f"/org/{w.orgs['pharma']['id']}/trials/{w.abc['id']}", w.sponsor, json={"title": "Other"})
        assert locked.status_code == 409
    run(go())


def test_a_trial_a_hospital_added_goes_on_at_the_other(w):
    async def go():
        await archive(w, "apollo", trial="own")
        assert (await saved(w, "apollo_pi", "a2"))[0] == 409 and (await saved(w, "care_pi", "c2"))[0] == 200
        # Two archives of one trial, and each ends its own.
        await archive(w, "care", trial="own")
        await archive(w, "apollo", False, trial="own")
        assert (await saved(w, "apollo_pi", "a2"))[0] == 200 and (await saved(w, "care_pi", "c2"))[0] == 409
    run(go())


def test_who_may_archive(w):
    async def go():
        for org, who, code in (("apollo", "apollo_pi", 403), ("apollo", "apollo_crc", 403), ("looker", "looker_admin", 403), ("smo", "smo_office", 403)):
            await archive(w, org, who=who, expect=code)
        for org in ("apollo", "care", "smo", "pharma"):
            await archive(w, org)
            await archive(w, org, expect=409)
            row = await db.audit_logs.find_one({"trial_id": w.abc["id"], "action": "org.trial_archive", "org_id": w.orgs[org]["id"]})
            assert w.name(org) in row["detail"]
        rows = (await call("GET", f"/org/{w.orgs['apollo']['id']}/trials", w.apollo_admin)).json()
        assert next(t for t in rows if t["id"] == w.abc["id"])["permissions"]["canArchive"] is True
        rows = (await call("GET", f"/org/{w.orgs['looker']['id']}/trials", w.looker_admin)).json()
        assert next(t for t in rows if t["id"] == w.abc["id"])["permissions"]["canArchive"] is False
        import admin_routes
        [row] = await admin_routes._trials_aggregates([w.abc])
        assert row["archivedBy"] == sorted(w.name(x) for x in ("apollo", "care", "smo", "pharma"))
    run(go())


def test_a_waiting_invitation_waits_with_its_hospital(w):
    async def go():
        def waiting(pi):
            return {"id": str(uuid.uuid4()), "role": "patient", "trial_id": w.abc["id"], "invited_by": w.people[f"{pi}_admin"]["id"],
                    "status": "pending", "patient_data": {"pi_id": w.people[f"{pi}_pi"]["id"]}}
        await archive(w, "apollo")
        with pytest.raises(server.HTTPException) as no:
            await server._still_takes_patients(waiting("apollo"))
        assert no.value.detail == server.NO_NEW_PATIENTS and "rchive" not in no.value.detail
        await server._still_takes_patients(waiting("care"))
        await archive(w, "apollo", False)
        await server._still_takes_patients(waiting("apollo"))
    run(go())


def test_the_old_mark_counts_as_before_until_it_is_settled(w):
    async def go():
        await db.trials.update_one({"id": w.abc["id"]}, {"$set": {"archived": True, "archived_at": server.now(), "archived_by": w.sponsor["id"]}})
        assert (await saved(w, "apollo_pi", "a1"))[0] == 409 and (await saved(w, "care_pi", "c1"))[0] == 409
        await archive(w, "apollo", False, expect=403)                  # only its owner brings it back
        [row] = [r for r in await trial_access.old_archives(db) if r["trial_id"] == w.abc["id"]]
        assert (row["organization"], row["others"]) == (w.name("pharma"), {w.name("apollo"): 1, w.name("care"): 1, w.name("smo"): 2})
        await trial_access.settle_old_archives(db)
        assert (await saved(w, "apollo_pi", "a1"))[0] == 200 and (await saved(w, "care_pi", "c1"))[0] == 200
        assert (await call("GET", f"/trials/{w.abc['id']}", w.sponsor)).json()["archived"] is True
        # Merging two organizations moves the rows.
        await archive(w, "care")
        await trial_access.merge_organizations(db, w.orgs["care"], w.orgs["apollo"])
        held = {r["org_id"] for r in await db.trial_archives.find({"trial_id": w.abc["id"]}).to_list(None)}
        assert held == {w.orgs["pharma"]["id"], w.orgs["apollo"]["id"]}
    run(go())


def test_an_smo_counts_each_patient_at_one_hospital(w):
    async def go():
        """PDF 105: a hospital's page prints its own patients; hospitals and unclear ones add up to the SMO's total."""
        both = {**w.person("both_pi", "pi", "smo", sites=[w.north, w.south]), "id": str(uuid.uuid4())}
        await db.users.insert_one({**both})
        for n, (pi, crc, state) in enumerate(((both, w.south_crc, "active"), (both, None, "active"), (w.north_pi, None, "screen_fail"))):
            await db.patients.insert_one({"id": str(uuid.uuid4()), "trial_id": w.abc["id"], "pi_id": pi["id"], "crc_id": (crc or {}).get("id"),
                                          "created_by": pi["id"], "status": state, "subject_id": f"x{n}", "full_name": "Secret x"})
        rows = (await call("GET", f"/org/{w.orgs['smo']['id']}/trials", w.smo_admin)).json()
        row = next(t for t in rows if t["id"] == w.abc["id"])
        assert row["enrolledAt"] == {w.north: 1, w.south: 2} and row["unclearHospital"] == 1
        assert row["enrolled"] == row["ownEnrolled"] == 4
        await db.users.delete_one({"id": both["id"]})
        rows = (await call("GET", f"/org/{w.orgs['apollo']['id']}/trials", w.apollo_admin)).json()
        assert next(t for t in rows if t["id"] == w.abc["id"])["ownEnrolled"] == 1
    run(go())


def test_the_numbers_on_the_sponsors_home_belong_together(w):
    """Home, its lists and the pages behind them say the same (owner, 2026-12-28)."""
    async def go():
        async def home():
            return (await call("GET", "/sponsor/dashboard", w.sponsor)).json()
        old = w.patient("old1", "abc", "care_pi", "care_crc")               # an older trial's patient: stored visits
        await db.patients.insert_one({**old})
        await db.visit_instances.insert_one({"id": str(uuid.uuid4()), "patient_id": old["id"], "trial_id": w.abc["id"], "status": "scheduled",
                                             "scheduled_date": "2026-01-05T00:00:00+00:00"})
        before = await home()
        await archive(w, "care")                                            # a late stored visit is not late while its hospital stopped
        after = await home()
        assert after["portfolio"]["alerts"] == before["portfolio"]["alerts"] - 2
        await archive(w, "care", False)
        # The end written as the recruitment status ends the trial on Home too, as on its own page.
        await db.trials.update_one({"id": w.abc["id"]}, {"$set": {"recruitment_status": "Completed"}})
        ended = await home()
        assert ended["portfolio"]["active_trials"] == before["portfolio"]["active_trials"] - 1
        assert next(t for t in ended["trials"] if t["id"] == w.abc["id"])["status"] == "completed"
        assert ended["portfolio"]["active_trials"] == sum(t["status"] == "active" for t in ended["trials"])
        await archive(w, "pharma")
        body = await home()
        assert body["totals"]["subjects"] == sum(t["recruitment"]["screened"] for t in body["trials"] if t["status"] != "archived")
        assert body["totals"]["trials"] == len(body["trials"]) and body["totals"]["sites"] == len(body["sites"])
        assert body["portfolio"]["alerts"] == sum(s["overdue_visits"] for s in body["sites"])
    run(go())
