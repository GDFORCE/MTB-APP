"""Sharing a trial: picked PIs/CRCs of one's own organization, another organization, and asking for one - all view only."""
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
    document = {"id": str(uuid.uuid4()), "key": "k", "owner_id": people["pi"]["id"], "name": "protocol.pdf",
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
            assert who["id"] not in [m["id"] for m in answer.json()]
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


def test_only_the_picked_colleagues_can_open_it(w):
    async def flow():
        tid = w["own"]["id"]
        for who in (w["pi2"], w["crc"], w["crc2"]):          # the sponsor name alone opens nothing any more
            await closed(w, who)
        for who in (w["pi"], w["admin"]):                    # who added it, and the administrator
            assert (await call("GET", f"/trials/{tid}", who)).json()["access"] == "full"
        choices = (await call("GET", "/trial-shares", w["pi"])).json()
        own = next(t for t in choices["trials"] if t["id"] == tid)
        assert set(own["people_ids"]) == {w["pi2"]["id"], w["crc"]["id"], w["crc2"]["id"]} and own["shared"] == []
        assert set(choices["people"][0]) == {"id", "full_name", "role", "designation"}

        for bad in (w["smo_pi"]["id"], w["pharma"]["id"], "nobody"):
            assert (await call("POST", f"/trials/{tid}/shares", w["pi"], json={"user_ids": [bad]})).status_code == 400
        body = {"user_ids": [w["pi2"]["id"], w["crc"]["id"]]}
        assert (await call("POST", f"/trials/{tid}/shares", w["pi2"], json=body)).status_code == 403
        assert len((await call("POST", f"/trials/{tid}/shares", w["pi"], json=body)).json()["added"]) == 2
        assert (await call("POST", f"/trials/{tid}/shares", w["pi"], json=body)).json()["added"] == []   # told once

        rows = (await call("GET", "/trial-access/attention", w["pi2"])).json()
        assert [(r["type"], r["subtitle"], r["trial_id"]) for r in rows] == [("trial_access_allowed", "Dr Owner", tid)]
        assert (await call("GET", "/pi/dashboard", w["pi2"])).json()["access_tasks"] == rows
        await view_only(w, w["pi2"])
        assert (await call("GET", "/trial-access/attention", w["pi2"])).json() == []                     # opened
        await view_only(w, w["crc"])
        await closed(w, w["crc2"])
        assert (await call("POST", f"/trials/{tid}/shares", w["pi2"], json={"user_ids": [w["crc2"]["id"]]})).status_code == 403

        # a share belongs to the organization it was made in
        await db.users.update_one({"id": w["crc"]["id"]}, {"$set": {"organization": SMO}})
        assert not await server._can_access_trial({**w["crc"], "organization": SMO}, w["own"])
        await db.users.update_one({"id": w["crc"]["id"]}, {"$set": {"organization": HOSPITAL}})

        assert (await call("DELETE", f"/trials/{tid}/shares/{w['pi2']['id']}", w["admin"])).status_code == 200
        await closed(w, w["pi2"])
        last = await db.notifications.find_one({"user_id": w["pi2"]["id"]}, sort=[("created_at", -1)])
        assert last["title"] == "Trial access removed" and last["route"] == "/(app)/clinical/my-trials"
        for action in ("trial.share", "trial.unshare"):
            assert await db.audit_logs.find_one({"action": action, "target_id": tid})
    run(flow())


def test_another_organization_asks_and_the_owner_decides(w):
    async def flow():
        smo, hospital, tid = w["orgs"][SMO]["id"], w["orgs"][HOSPITAL]["id"], w["own"]["id"]
        ask = {"organization_id": hospital, "protocol_id": f" own-{RUN} ", "reason": "We manage the coordinators."}
        path = f"/org/{smo}/trial-access-requests"
        assert (await call("POST", path, w["smo_crc"], json=ask)).status_code == 403
        assert (await call("POST", path, w["smo"], json={**ask, "protocol_id": "NOPE"})).status_code == 404
        # the sponsor decides this one, so the hospital "has" no such trial and never sees a request for it
        assert (await call("POST", path, w["smo"], json={**ask, "protocol_id": f"PAID-{RUN}"})).status_code == 404
        paid = await call("POST", path, w["smo"], json={**ask, "protocol_id": f"PAID-{RUN}", "organization_id": w["orgs"][PHARMA]["id"]})
        assert paid.status_code == 200
        asked = await call("POST", path, w["smo"], json=ask)
        assert asked.status_code == 200, asked.text
        assert (await call("POST", path, w["smo"], json=ask)).status_code == 400
        rid = asked.json()["id"]
        inbox = (await call("GET", f"/org/{hospital}/trial-access-requests", w["admin"])).json()
        assert [r["id"] for r in inbox] == [rid] and inbox[0]["reason"] == ask["reason"]
        rows = (await call("GET", "/trial-access/attention", w["admin"])).json()
        assert [(r["type"], r["subtitle"]) for r in rows] == [("trial_access_request", SMO)]
        assert await db.notifications.find_one({"user_id": w["admin"]["id"], "request_id": rid, "code": "S20"})
        sent = {r["id"]: r for r in (await call("GET", f"{path}/sent", w["smo_pi"])).json()}
        assert sent[rid]["owner_org_name"] == HOSPITAL and sent[rid]["trial_title"] == ""   # nothing leaks before a yes
        await closed(w, w["smo"])

        assert (await call("POST", f"/trials/{tid}/access-requests/{rid}/grant", w["smo"])).status_code == 403
        assert (await call("POST", f"/trials/{tid}/access-requests/{rid}/grant", w["pi2"])).status_code == 403
        assert (await call("POST", f"/trials/{tid}/access-requests/{rid}/grant", w["admin"])).status_code == 200
        assert (await call("GET", "/trial-access/attention", w["admin"])).json() == []
        for who in (w["smo"], w["smo_pi"]):
            assert [r["title"] for r in (await call("GET", "/trial-access/attention", who)).json()] == [f"Allowed you to open OWN-{RUN}"]
        for who in (w["smo"], w["smo_member"], w["smo_pi"]):
            await view_only(w, who)
        await closed(w, w["smo_crc"])
        assert (await call("POST", path, w["smo"], json=ask)).status_code == 409

        assert (await call("POST", f"/trials/{tid}/access-requests/{rid}/revoke", w["smo"])).status_code == 403
        assert (await call("POST", f"/trials/{tid}/access-requests/{rid}/revoke", w["admin"])).status_code == 200
        for who in (w["smo"], w["smo_pi"]):
            await closed(w, who)
        assert (await call("POST", f"/trials/{tid}/access-requests/{rid}/revoke", w["admin"])).status_code == 400
        again = (await call("POST", path, w["smo"], json=ask)).json()["id"]                  # may ask again
        assert (await call("POST", f"/trials/{tid}/access-requests/{again}/reject", w["admin"], json={"reason": "Not now"})).status_code == 200
        sent = (await call("GET", f"{path}/sent", w["smo"])).json()
        assert [(r["status"], r.get("decision_reason")) for r in sent if r["trial_id"] == tid] == [("rejected", "Not now")]
    run(flow())


def test_the_owner_shares_without_being_asked(w):
    async def flow():
        hospital, pharma, tid = w["orgs"][HOSPITAL]["id"], w["orgs"][PHARMA]["id"], w["own"]["id"]
        options = (await call("GET", f"/org/{hospital}/share-options", w["admin"])).json()
        assert [t["id"] for t in options["trials"]] == [tid]            # not the one whose sponsor decides
        assert hospital not in [o["id"] for o in options["organizations"]]
        path = f"/org/{hospital}/trials/{tid}/organizations"
        assert (await call("POST", path, w["pi"], json={"org_id": pharma})).status_code == 403
        assert (await call("POST", f"/org/{hospital}/trials/{w['paid']['id']}/organizations", w["admin"],
                           json={"org_id": w["orgs"][SMO]["id"]})).status_code == 403
        shared = await call("POST", path, w["admin"], json={"org_id": pharma})
        assert shared.status_code == 200, shared.text
        assert (await call("POST", path, w["admin"], json={"org_id": pharma})).status_code == 409
        await view_only(w, w["pharma"])
        patients = await call("GET", "/patients", w["pharma"])
        assert w["patient"]["full_name"] not in patients.text
        row = next(r for r in (await call("GET", f"/org/{hospital}/trial-access-requests?status=granted", w["admin"])).json()
                   if r["org_id"] == pharma)
        assert row["shared_directly"] and row["granted_by_name"]
        # sharing answers a request that is already waiting
        smo = w["orgs"][SMO]["id"]
        waiting = (await call("POST", f"/org/{smo}/trial-access-requests", w["smo"], json={
            "organization_id": hospital, "protocol_id": f"OWN-{RUN}", "reason": "Asking first"})).json()["id"]
        assert (await call("POST", path, w["admin"], json={"org_id": smo})).json()["id"] == waiting
        assert await db.trial_access_requests.count_documents({"trial_id": tid, "org_id": smo, "status": "pending"}) == 0
    run(flow())


def test_an_smo_picks_which_of_its_people_see_a_trial_shared_with_it(w):
    async def flow():
        tid, boss, crc, smo = w["own"]["id"], w["smo"], w["smo_crc"], w["orgs"][SMO]["id"]
        offered = lambda: call("GET", "/trial-shares", boss)  # noqa: E731
        for name in ("org_trial_access", "trial_access_requests", "trial_shares"):      # what the tests above shared
            await db[name].delete_many({"trial_id": tid})
        assert tid not in [t["id"] for t in (await offered()).json()["trials"]]
        body = {"user_ids": [crc["id"]]}
        assert (await call("POST", f"/trials/{tid}/shares", boss, json=body)).status_code == 403
        given = await call("POST", f"/org/{w['orgs'][HOSPITAL]['id']}/trials/{tid}/organizations", w["admin"], json={"org_id": smo})
        assert given.status_code == 200, given.text
        card = next(t for t in (await offered()).json()["trials"] if t["id"] == tid)
        assert card["shared_by"] == HOSPITAL and card["shared"] == [] and crc["id"] in card["people_ids"]
        await closed(w, crc)                                            # nobody sees it before being picked
        assert (await call("GET", "/trial-shares", w["smo_member"])).json()["trials"] == []       # administrators only
        assert (await call("POST", f"/trials/{tid}/shares", boss, json={"user_ids": [w["pi2"]["id"]]})).status_code == 400
        assert (await call("POST", f"/trials/{tid}/shares", boss, json=body)).json()["added"] == [crc["id"]]
        await view_only(w, crc)
        assert (await call("GET", f"/trials/{tid}/subjects", crc)).json() == []                   # not the hospital's patients
        assert (await call("GET", "/trial-shares", crc)).json()["trials"] == []                   # and cannot pass it on
        request = next(r for r in (await call("GET", f"/org/{w['orgs'][HOSPITAL]['id']}/trial-access-requests", w["admin"])).json()
                       if r["trial_id"] == tid and r["status"] == "granted")
        assert (await call("POST", f"/trials/{tid}/access-requests/{request['id']}/revoke", w["admin"])).status_code == 200
        await closed(w, crc)                                            # taken back from everybody at once
        assert not await db.trial_shares.find_one({"trial_id": tid, "organization": SMO})
        last = await db.notifications.find_one({"user_id": crc["id"]}, sort=[("created_at", -1)])
        assert last["title"] == "Trial access removed"
    run(flow())
