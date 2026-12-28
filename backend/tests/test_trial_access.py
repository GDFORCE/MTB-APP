"""Who may only look at a trial: people given it before sharing ended (28 December 2026), and what ended with it."""
import asyncio
import sys
import uuid
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server  # noqa: E402

LOOP = asyncio.new_event_loop()
RUN = uuid.uuid4().hex[:8]
HOSPITAL, PHARMA, SMO = f"Hospital {RUN}", f"Pharma {RUN}", f"SMO {RUN}"
db = server.db


def run(coro):
    return LOOP.run_until_complete(coro)


def user(role, org, admin=False, name=""):
    return {"id": str(uuid.uuid4()), "email": f"{uuid.uuid4().hex}@example.com", "full_name": name or f"{role} {RUN}",
            "role": role, "organization": org, "org_admin": admin, "status": "Active", "phone": ""}


async def call(method, path, who, **kw):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://t") as client:
        return await client.request(method, f"/api{path}", headers={
            "Authorization": f"Bearer {server.make_token(who['id'], who['role'], 'access')}"}, **kw)


@pytest.fixture(scope="module")
def w():
    people = {
        "admin": user("pi", HOSPITAL, True), "pi": user("pi", HOSPITAL, name="Dr Owner"), "pi2": user("pi", HOSPITAL),
        "crc": user("crc", HOSPITAL), "crc2": user("crc", HOSPITAL), "pharma": user("sponsor", PHARMA, True),
        "smo": user("smo", SMO, True), "smo_member": user("smo", SMO), "smo_pi": user("pi", SMO, True), "smo_crc": user("crc", SMO)}
    orgs = {name: {"id": str(uuid.uuid4()), "name": name, "type": kind}
            for name, kind in ((HOSPITAL, "site"), (PHARMA, "sponsor"), (SMO, "smo"))}
    # own: the hospital's own trial; paid: added by the hospital's PI for a sponsor that is in the app
    trials = {key: {"id": str(uuid.uuid4()), "title": f"Trial {key}", "protocol_id": f"{key.upper()}-{RUN}",
                    "created_by": people["pi"]["id"], "sponsor_name": sponsor, "created_at": server.now()}
              for key, sponsor in (("own", HOSPITAL), ("paid", PHARMA))}
    patient = {"id": str(uuid.uuid4()), "trial_id": trials["own"]["id"], "pi_id": people["pi"]["id"], "crc_id": None,
               "full_name": f"Secret Patient {RUN}", "avatar_initials": "SP", "subject_id": "S-1", "status": "active",
               "email": "", "phone": "+910000000000"}
    document = {"id": str(uuid.uuid4()), "key": "k", "owner_id": people["pi"]["id"], "name": "protocol.pdf", "content_type": "application/pdf",
                "scope": {"type": "trial", "id": trials["own"]["id"]}, "created_at": server.now()}

    async def build():
        await db.users.insert_many([dict(p) for p in people.values()])
        await db.organizations.insert_many([dict(o) for o in orgs.values()])
        await db.trials.insert_many([dict(t) for t in trials.values()])
        await db.patients.insert_one(dict(patient))
        await db.files.insert_one(dict(document))
        await db.trial_briefs.insert_one({"trial_id": trials["own"]["id"], "version": 1, "view": {}, "brief_md": "", "brief": {}})

    async def clean():
        ids = [p["id"] for p in people.values()]
        tids = [t["id"] for t in trials.values()]
        await db.users.delete_many({"id": {"$in": ids}})
        await db.organizations.delete_many({"id": {"$in": [o["id"] for o in orgs.values()]}})
        await db.trials.delete_many({"id": {"$in": tids}})
        await db.notifications.delete_many({"user_id": {"$in": ids}})
        await db.audit_logs.delete_many({"user_id": {"$in": ids}})
        await db.files.delete_many({"id": document["id"]})
        for name in ("patients", "trial_briefs", "trial_shares", "org_trial_access", "trial_access_requests"):
            await db[name].delete_many({"trial_id": {"$in": tids}})
    run(build())
    yield {**people, **trials, "orgs": orgs, "patient": patient, "document": document}
    run(clean())
    LOOP.close()


async def view_only(w, who):
    """The trial opens for ``who`` with masked patients, and nothing in it can be changed."""
    tid = w["own"]["id"]
    opened = await call("GET", f"/trials/{tid}", who)
    assert opened.status_code == 200 and opened.json()["access"] == "view" and opened.json()["shared_by"]
    listed = {t["id"]: t for t in (await call("GET", "/trials", who)).json()}
    assert listed[tid]["access"] == "view"
    for part in ("recruitment", "subjects", "team", "documents", "versions", "brief"):
        answer = await call("GET", f"/trials/{tid}/{part}", who)
        assert answer.status_code == 200, (part, answer.text)
        assert w["patient"]["full_name"] not in answer.text and w["patient"]["phone"] not in answer.text
        if part == "brief":
            assert answer.json()["canEdit"] is False
        if part == "team":
            assert who["id"] not in [m["id"] for m in answer.json() if m.get("state") != "looking"]
    assert await server._file_access_allowed(who, w["document"])
    assert not await server._can_work_on_trial(who, w["own"])
    assert not await server._caller_in_trial(who, tid, work=True)
    assert not await server._can_access_patient(who, w["patient"])     # only the patient's own PI and CRC
    with pytest.raises(server.HTTPException) as refused:
        await server._trial_for(who, tid)      # saving a brief, enrolling
    assert refused.value.status_code == 403
    if who["role"] in ("pi", "crc", "smo", "site"):
        for path in ("/patients", "/patients/invite"):
            body = {"full_name": "X Y", "email": "x@example.com", "phone": "+919876543210", "trial_id": tid}
            assert (await call("POST", path, who, json=body)).status_code == 403, path


async def closed(w, who, trial="own"):
    assert (await call("GET", f"/trials/{w[trial]['id']}", who)).status_code == 403
    assert w[trial]["id"] not in [t["id"] for t in (await call("GET", "/trials", who)).json()]
    assert not await server._caller_in_trial(who, w[trial]["id"])


def test_an_admin_opens_the_trials_their_own_people_treat_patients_in(w):
    """No request needed: view only, and only their own organization's patients. Colleagues and other trials stay closed."""
    async def flow():
        tid, admin = w["own"]["id"], w["smo_pi"]
        await closed(w, admin)
        ours = {"id": str(uuid.uuid4()), "trial_id": tid, "pi_id": None, "crc_id": w["smo_crc"]["id"], "full_name": f"Ours {RUN}",
                "avatar_initials": "OU", "subject_id": "OURS-1", "status": "active", "email": "", "phone": ""}
        await db.patients.insert_one(dict(ours))
        try:
            opened = (await call("GET", f"/trials/{tid}", admin)).json()
            assert opened["access"] == "view" and opened["shared_by"] == ""
            assert tid in [t["id"] for t in (await call("GET", "/trials", admin)).json()]
            subjects = await call("GET", f"/trials/{tid}/subjects", admin)
            assert "OURS-1" in subjects.text and "S-1" not in subjects.text.replace("OURS-1", "")
            assert ours["full_name"] not in subjects.text
            team = (await call("GET", f"/trials/{tid}/team", admin)).json()
            assert w["pi"]["id"] not in [m["id"] for m in team]
            assert (await call("GET", f"/trials/{tid}/recruitment", admin)).json()["recruitment"]["screened"] == 1
            assert not await server._can_work_on_trial(admin, w["own"])
            assert (await call("POST", "/patients/invite", admin, json={
                "full_name": "X Y", "email": "x@example.com", "phone": "+919876543210", "trial_id": tid})).status_code == 403
            await closed(w, admin, "paid")                       # nobody of the SMO works there
            plain = {**user("pi", SMO)}
            await db.users.insert_one(dict(plain))
            await closed(w, plain)                               # an ordinary doctor of the SMO still needs a share
            await db.users.delete_one({"id": plain["id"]})
        finally:
            await db.patients.delete_one({"id": ours["id"]})
        await closed(w, admin)
    run(flow())


async def look(w, org, *people):
    """What the app stored while trials were still shared."""
    tid = w["own"]["id"]
    if org:
        await db.org_trial_access.insert_one({"id": str(uuid.uuid4()), "org_id": w["orgs"][org]["id"], "trial_id": tid, "granted": True,
                                              "owner_org_name": HOSPITAL, "granted_at": server.now()})
    for person in people:
        await db.trial_shares.insert_one({"trial_id": tid, "user_id": person["id"], "organization": person["organization"], "shared_by_name": "Dr Owner"})


async def forget(w):
    for name in ("org_trial_access", "trial_access_requests", "trial_shares"):
        await db[name].delete_many({"trial_id": w["own"]["id"]})


def test_people_who_were_given_a_trial_to_look_at_keep_it(w):
    async def flow():
        for who in (w["pi2"], w["crc"], w["smo"]):
            await closed(w, who)
        await look(w, SMO, w["pi2"], w["crc"])
        for who in (w["pi2"], w["crc"], w["smo"], w["smo_member"], w["smo_pi"]):
            await view_only(w, who)
        await closed(w, w["smo_crc"])
        # a share belongs to the organization it was made in
        await db.users.update_one({"id": w["crc"]["id"]}, {"$set": {"organization": SMO}})
        assert not await server._can_access_trial({**w["crc"], "organization": SMO}, w["own"])
        await db.users.update_one({"id": w["crc"]["id"]}, {"$set": {"organization": HOSPITAL}})
        # only looking is not working: it is in no total
        home = (await call("GET", "/smo/dashboard", w["smo"])).json()
        assert home["totals"]["trials"] == 0 and home["trials"] == [] and [t["id"] for t in home["looking_trials"]] == [w["own"]["id"]]
        await forget(w)
    run(flow())


def test_nothing_can_be_shared_or_asked_for_any_more(w):
    async def flow():
        hospital, tid = w["orgs"][HOSPITAL]["id"], w["own"]["id"]
        gone, team = "Trials are no longer shared between organizations.", "Add the person to the trial's team."
        for method, path, body, words in (
                ("GET", f"/org/{hospital}/share-options", None, gone),
                ("POST", f"/org/{hospital}/trial-access-requests", {"organization_id": "x", "protocol_id": "x", "reason": "hello"}, gone),
                ("POST", f"/org/{hospital}/trials/{tid}/organizations", {"org_id": w["orgs"][SMO]["id"]}, gone),
                ("POST", f"/trials/{tid}/access-requests", {"org_id": hospital}, gone),
                *(("POST", f"/trials/{tid}/access-requests/r/{answer}", {}, gone) for answer in ("grant", "reject", "revoke")),
                ("POST", f"/trials/{tid}/shares", {"user_ids": [w["pi2"]["id"]]}, team)):
            answer = await call(method, path, w["admin"], **({"json": body} if body is not None else {}))
            assert answer.status_code == 410 and answer.json()["detail"] == words, (path, answer.text)
        assert (await call("GET", f"/org/{hospital}/trial-access-requests", w["admin"])).json() == []
        assert not await db.trial_shares.find_one({"trial_id": tid}) and not await db.org_trial_access.find_one({"trial_id": tid})
    run(flow())


def test_waiting_requests_are_closed_not_deleted(w):
    async def flow():
        await db.trial_access_requests.insert_one({"id": RUN, "trial_id": w["own"]["id"], "org_id": w["orgs"][SMO]["id"], "status": "pending"})
        assert await server.old_access.close_waiting(db) >= 1 and await server.old_access.close_waiting(db) == 0
        assert (await db.trial_access_requests.find_one({"id": RUN}))["status"] == "closed"
        await forget(w)
    run(flow())


def test_the_list_of_access_given_before_and_ending_it(w):
    async def flow():
        tid = w["own"]["id"]
        await look(w, SMO, w["smo_crc"])
        await look(w, PHARMA)
        rows = {r["to"]: r for r in await server.old_access.given(db) if r["trial_id"] == tid}
        assert set(rows) == {SMO, PHARMA}
        assert rows[SMO]["given_by"] == HOSPITAL and rows[SMO]["type"] == "smo" and rows[SMO]["patients"] == 0
        assert rows[SMO]["people"] == [w["smo_crc"]["full_name"]] and not rows[SMO]["sponsor_and_cro"]
        assert f"OWN-{RUN}" in server.old_access.words(list(rows.values()))
        assert await db.org_trial_access.count_documents({"trial_id": tid, "granted": True}) == 2      # the list changes nothing
        await server.old_access.end(db, [rows[SMO]["id"]], server.write_audit, w["pharma"])
        for who in (w["smo"], w["smo_pi"], w["smo_crc"]):
            await closed(w, who)
            assert await db.notifications.count_documents({"user_id": who["id"], "title": "Trial access removed"}) == 1
        await view_only(w, w["pharma"])                                                                # not on the list that was ended
        assert (await db.org_trial_access.find_one({"trial_id": tid, "org_id": w["orgs"][SMO]["id"]}))["granted"] is False
        await db.trial_shares_ended.delete_many({"trial_id": tid})
        await forget(w)
    run(flow())


def test_a_merge_takes_shared_trials_sites_and_ownership_along(w):
    async def flow():
        a, b = ({"id": str(uuid.uuid4()), "name": f"{x} {RUN}", "type": "sponsor", "status": "active"} for x in ("Dup", "Real"))
        c = {**w["orgs"][PHARMA]}
        boss, person = user("admin", ""), user("sponsor", a["name"])
        t = {k: {"id": str(uuid.uuid4()), "protocol_id": f"{k}-{RUN}", "title": k, "created_by": w["pharma"]["id"],
                 "sponsor_name": PHARMA} for k in ("given", "both", "asked", "back")}
        t["owned"] = {"id": str(uuid.uuid4()), "protocol_id": f"owned-{RUN}", "title": "owned", "created_by": "gone",
                      "sponsor_name": "", "owning_organization_id": a["id"], "owning_organization_name": a["name"]}
        ids = {k: v["id"] for k, v in t.items()}

        def grant(org, trial, granted=True, owner=PHARMA):
            return {"id": str(uuid.uuid4()), "org_id": org["id"], "trial_id": ids[trial], "granted": granted, "owner_org_name": owner}

        def ask(org, trial, status):
            return {"id": str(uuid.uuid4()), "org_id": org["id"], "org_name": org["name"], "trial_id": ids[trial],
                    "status": status, "created_at": server.now()}

        def site(org, name, trials, email, **more):
            return {"id": str(uuid.uuid4()), "org_id": org["id"], "name": name, "trial_ids": trials, "pi_email": email,
                    "pi_name": email, "trial_targets": {x: 5 for x in trials}, "status": "active", **more}
        sites = [site(a, "Apollo", ["t1"], "one@x.in"), site(b, "Apollo", ["t2"], "two@x.in"), site(a, "Care", ["t3"], "three@x.in"),
                 site(a, "Clinic", ["t4"], "four@x.in"), site(b, "Clinic", ["t4"], "five@x.in"),
                 {"id": str(uuid.uuid4()), "org_id": b["id"], "name": "Bare"}, site(a, "Bare", ["t5"], "six@x.in")]
        try:
            await db.organizations.insert_many([dict(a), dict(b)])
            person["org_admin"] = True          # a sponsor's member sees only the trials they were given (member_trials.py)
            await db.users.insert_many([dict(boss), dict(person)])
            await db.trials.insert_many([dict(x) for x in t.values()])
            # "owned" was shared by the duplicate with the real one: after the merge it is simply their own
            await db.org_trial_access.insert_many([grant(a, "given"), grant(a, "both"), grant(b, "both", False),
                                                   grant(b, "owned", owner=a["name"]), grant(c, "owned", owner=a["name"])])
            await db.trial_access_requests.insert_many([ask(a, "given", "granted"), ask(b, "both", "pending"),
                                                        ask(a, "asked", "pending"), ask(b, "asked", "pending"), ask(b, "owned", "granted")])
            await db.org_sites.insert_many([dict(s) for s in sites])
            assert (await call("GET", f"/trials/{ids['given']}", person)).status_code == 200
            r = await call("POST", f"/admin/organizations/{a['id']}/merge", boss, json={
                "target_org_id": b["id"], "justification": "The same company twice"})
            assert r.status_code == 200, r.text

            for key, code in (("given", 200), ("both", 200), ("asked", 403), ("back", 403)):
                assert (await call("GET", f"/trials/{ids[key]}", person)).status_code == code, key
            grants = await db.org_trial_access.find({"trial_id": {"$in": list(ids.values())}}).to_list(None)
            assert {(g["org_id"], g["trial_id"], g["granted"], g["owner_org_name"]) for g in grants} == {
                (b["id"], ids["given"], True, PHARMA), (b["id"], ids["both"], True, PHARMA), (c["id"], ids["owned"], True, b["name"])}
            assert len(grants) == 3
            asked = await db.trial_access_requests.find({"trial_id": {"$in": list(ids.values())}}).to_list(None)
            assert {(q["org_id"], q["org_name"]) for q in asked} == {(b["id"], b["name"])}
            assert sorted((q["trial_id"], q["status"]) for q in asked) == sorted([
                (ids["given"], "granted"), (ids["both"], "granted"), (ids["asked"], "pending"), (ids["asked"], "rejected"),
                (ids["owned"], "revoked")])
            owned = await db.trials.find_one({"id": ids["owned"]})
            assert (owned["owning_organization_id"], owned["owning_organization_name"]) == (b["id"], b["name"])
            assert (await server.trial_access.owner_orgs(db, [owned]))[ids["owned"]]["id"] == b["id"]

            rows = await db.org_sites.find({"org_id": {"$in": [a["id"], b["id"]]}}).to_list(None)
            assert {s["org_id"] for s in rows} == {b["id"]}
            assert sorted(s["name"] for s in rows) == ["Apollo", "Bare", "Care", "Clinic", "Clinic"]       # two PIs in one trial: both stay
            apollo, bare = (next(s for s in rows if s["name"] == n) for n in ("Apollo", "Bare"))
            assert set(apollo["trial_ids"]) == {"t1", "t2"} == set(apollo["trial_targets"])
            assert [server.trial_access.site_pi(apollo, x)["pi_email"] for x in ("t1", "t2")] == ["one@x.in", "two@x.in"]
            assert bare["trial_ids"] == ["t5"] and server.trial_access.site_pi(bare, "t5")["pi_email"] == "six@x.in"
        finally:
            for name in ("org_trial_access", "trial_access_requests"):
                await db[name].delete_many({"trial_id": {"$in": list(ids.values())}})
            await db.org_sites.delete_many({"org_id": {"$in": [a["id"], b["id"]]}})
            await db.trials.delete_many({"id": {"$in": list(ids.values())}})
            await db.organizations.delete_many({"id": {"$in": [a["id"], b["id"]]}})
            await db.users.delete_many({"id": {"$in": [boss["id"], person["id"]]}})
    run(flow())
