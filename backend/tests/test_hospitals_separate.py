"""Each hospital works with its own patients and staff, also when several run the same trial (owner, 2026-12-24)."""
import asyncio
import sys
import uuid
from datetime import timedelta
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server  # noqa: E402
import trial_access  # noqa: E402

LOOP = asyncio.new_event_loop()
RUN = uuid.uuid4().hex[:8]
APOLLO, CARE, PHARMA, SMO, NORTH, SOUTH = (f"{n} {RUN}" for n in ("Apollo", "Care", "Pharma", "SMO", "North", "South"))
db = server.db


def run(coro):
    return LOOP.run_until_complete(coro)


async def call(method, path, who, **kw):
    async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://t") as client:
        return await client.request(method, f"/api{path}", headers={
            "Authorization": f"Bearer {server.make_token(who['id'], who['role'], 'access')}"}, **kw)


@pytest.fixture(scope="module")
def w():
    start, people = server.now() - timedelta(days=30), {}

    def person(key, role, org, admin=False, **more):
        people[key] = {"id": str(uuid.uuid4()), "email": f"{uuid.uuid4().hex}@example.com", "full_name": f"{key} {RUN}",
                       "role": role, "organization": org, "org_admin": admin, "status": "Active", "phone": "",
                       "created_at": start + timedelta(minutes=len(people)), **more}
    person("sponsor", "sponsor", PHARMA, True)
    for name, org in (("a", APOLLO), ("c", CARE)):
        person(f"{name}_admin", "site", org, True)
        person(f"{name}_pi", "pi", org)
    person("a_crc", "crc", APOLLO)
    person("c_left", "crc", CARE, status="Deactivated")
    person("smo_admin", "smo", SMO, True)
    for place in (NORTH, SOUTH):
        key = place.split()[0].lower()
        person(f"{key}_pi", "pi", SMO, sites=[place], site=place)
        person(f"{key}_crc", "crc", SMO, sites=[place], site=place)
    orgs = [{"id": str(uuid.uuid4()), "name": n, "type": k}
            for n, k in ((APOLLO, "site"), (CARE, "site"), (PHARMA, "sponsor"), (SMO, "smo"))]
    trials = {key: {"id": str(uuid.uuid4()), "title": key, "protocol_id": f"{key}-{RUN}", "created_by": people[by]["id"],
                    "sponsor_name": sponsor, "created_at": start} for key, by, sponsor in (
                        ("paid", "sponsor", PHARMA), ("smo", "smo_admin", SMO))}
    ids, tids = [p["id"] for p in people.values()], [t["id"] for t in trials.values()]
    patients = {}

    def patient(key, trial, pi, crc, day):
        patients[key] = {"id": str(uuid.uuid4()), "trial_id": trials[trial]["id"], "pi_id": people[pi]["id"],
                         "crc_id": people[crc]["id"] if crc else None, "created_by": people[pi]["id"],
                         "full_name": f"Secret {key}", "avatar_initials": "SP", "subject_id": f"{key}-{RUN}",
                         "status": "active", "email": "", "phone": "", "created_at": start + timedelta(days=day)}
    patient("care1", "paid", "c_pi", None, 1)
    patient("apollo1", "paid", "a_pi", "a_crc", 2)     # the trial's latest patient is Apollo's
    patient("north1", "smo", "north_pi", "north_crc", 1)
    patient("south1", "smo", "south_pi", "south_crc", 2)

    async def build():
        await db.users.insert_many([dict(p) for p in people.values()])
        await db.organizations.insert_many([dict(o) for o in orgs])
        await db.trials.insert_many([dict(t) for t in trials.values()])
        await db.patients.insert_many([dict(p) for p in patients.values()])

    async def clean():
        for name, query in (("users", {"id": {"$in": ids}}), ("organizations", {"id": {"$in": [o["id"] for o in orgs]}}),
                            ("trials", {"id": {"$in": tids}}), ("patients", {"trial_id": {"$in": tids}}),
                            ("invitations", {"trial_id": {"$in": tids}}), ("org_trial_access", {"trial_id": {"$in": tids}}),
                            ("role_reports", {"created_by": {"$in": ids}}), ("audit_logs", {"user_id": {"$in": ids}}),
                            ("notifications", {"user_id": {"$in": ids}})):
            await db[name].delete_many(query)
    run(build())
    yield {"people": people, "trials": trials, "patients": patients, "orgs": {o["name"]: o for o in orgs}}
    run(clean())
    LOOP.close()


def invited(w, who, trial, **more):
    """The PI and CRC the new patient got, by name; or the refusal."""
    async def go():
        phone = "+9198" + str(uuid.uuid4().int)[:8]
        answer = await call("POST", "/patients/invite", w["people"][who], json={
            "full_name": "Asha Rao", "phone": phone, "trial_id": w["trials"][trial]["id"],
            "subject_id": f"N-{uuid.uuid4().hex[:6]}", **more})
        if answer.status_code != 200:
            return answer.status_code, answer.text
        data = (await db.invitations.find_one({"trial_id": w["trials"][trial]["id"], "phone": phone}))["patient_data"]
        name = {p["id"]: key for key, p in w["people"].items()}
        return name.get(data.get("pi_id")), name.get(data.get("crc_id"))
    return run(go())


def test_a_new_patient_gets_staff_of_the_same_hospital(w):
    # Care's only coordinator has left: nobody is chosen, and Apollo's is never taken.
    assert invited(w, "c_pi", "paid") == ("c_pi", None)
    assert invited(w, "a_pi", "paid") == ("a_pi", "a_crc")
    # A coordinator joins Care: chosen from now on, and beside that coordinator goes Care's own PI.
    crc = {**w["people"]["a_crc"], "id": str(uuid.uuid4()), "organization": CARE, "email": f"{uuid.uuid4().hex}@example.com"}
    w["people"]["c_crc"] = crc
    run(db.users.insert_one(dict(crc)))
    assert invited(w, "c_pi", "paid") == ("c_pi", "c_crc")
    assert invited(w, "c_admin", "paid", pi_id=w["people"]["c_pi"]["id"]) == ("c_pi", "c_crc")
    mine = {**w["patients"]["care1"], "id": str(uuid.uuid4()), "subject_id": f"care2-{RUN}", "crc_id": crc["id"],
            "created_at": w["patients"]["care1"]["created_at"] - timedelta(days=1)}
    run(db.patients.insert_one(dict(mine)))
    assert invited(w, "c_crc", "paid") == ("c_pi", "c_crc")
    run(db.patients.delete_one({"id": mine["id"]}))
    run(db.users.delete_one({"id": crc["id"]}))
    del w["people"]["c_crc"]
    # Someone else's staff cannot be chosen on purpose either.
    assert invited(w, "c_pi", "paid", crc_id=w["people"]["a_crc"]["id"])[0] == 403


def test_an_smo_keeps_its_hospitals_apart(w):
    assert invited(w, "north_pi", "smo") == ("north_pi", "north_crc")     # South has the latest patient
    assert invited(w, "south_crc", "smo") == ("south_pi", "south_crc")
    assert invited(w, "smo_admin", "smo", pi_id=w["people"]["north_pi"]["id"]) == ("north_pi", "north_crc")
    people, patients = w["people"], w["patients"]
    assert subjects(w, "north_crc", "smo") == {"north1"}
    assert subjects(w, "smo_admin", "smo") == {"north1", "south1"}
    assert run(server._can_access_patient(people["north_crc"], patients["north1"]))
    assert not run(server._can_access_patient(people["north_crc"], patients["south1"]))


def test_a_coordinator_of_two_hospitals_does_not_mix_their_patients(w):
    """The PI's hospital decides (2026-12-29): the shared coordinator brought South's patients to the PI of North."""
    people, trial = w["people"], w["trials"]["smo"]
    both = {**people["north_crc"], "id": str(uuid.uuid4()), "email": f"{uuid.uuid4().hex}@example.com", "sites": [NORTH, SOUTH], "site": NORTH}
    both.pop("_id", None)
    rows = [{**w["patients"][old], "id": str(uuid.uuid4()), "subject_id": f"{new}-{RUN}", "crc_id": both["id"]}
            for new, old in (("north2", "north1"), ("south2", "south1"))]
    for row in rows:
        row.pop("_id", None)

    async def add():
        await db.users.insert_one(dict(both))
        await db.patients.insert_many([dict(r) for r in rows])
    async def away():
        await db.users.delete_one({"id": both["id"]})
        await db.patients.delete_many({"id": {"$in": [r["id"] for r in rows]}})
    async def sites(who):
        return (await call("GET", "/my-sites", who)).json()
    run(add())
    people["both_crc"] = both
    try:
        assert subjects(w, "north_pi", "smo") == subjects(w, "north_crc", "smo") == {"north1", "north2"}
        assert subjects(w, "south_pi", "smo") == {"south1", "south2"}
        assert subjects(w, "both_crc", "smo") == subjects(w, "smo_admin", "smo") == {"north1", "north2", "south1", "south2"}
        assert run(sites(people["north_pi"])) == [NORTH] and run(sites(both)) == [NORTH, SOUTH]
        assert run(trial_access.at_another_hospital(db, people["north_pi"], rows[1]))
        assert not run(trial_access.at_another_hospital(db, people["north_pi"], rows[0])) and not run(trial_access.at_another_hospital(db, both, rows[1]))
    finally:
        people.pop("both_crc")
        run(away())


def test_only_the_patients_own_pi_and_crc_open_the_record(w):
    people, patient = w["people"], w["patients"]["apollo1"]
    others = {role: {**people["a_pi"], "id": str(uuid.uuid4()), "role": role, "email": f"{uuid.uuid4().hex}@example.com",
                     "org_admin": role == "pi"} for role in ("pi", "crc")}        # colleagues at Apollo; one is its administrator
    run(db.users.insert_many([dict(p) for p in others.values()]))
    status = lambda who, p=patient: run(call("GET", f"/patients/{p['id']}", who)).status_code
    assert (status(people["a_pi"]), status(people["a_crc"])) == (200, 200)
    assert (status(others["pi"]), status(others["crc"])) == (403, 403)
    row = next(r for r in run(call("GET", f"/trials/{patient['trial_id']}/subjects", others["pi"])).json()
               if r["id"] == patient["id"])
    assert row["can_open"] is False                                 # the trial page offers no dead link
    row = next(r for r in run(call("GET", f"/trials/{patient['trial_id']}/subjects", people["a_pi"])).json()
               if r["id"] == patient["id"])
    assert row["can_open"] is True
    # Whoever added the patient has the empty place of their role, until somebody gets it.
    alone = {**patient, "id": str(uuid.uuid4()), "crc_id": None, "created_by": others["crc"]["id"]}
    run(db.patients.insert_one(dict(alone)))
    assert status(others["crc"], alone) == 200
    run(db.patients.update_one({"id": alone["id"]}, {"$set": {"crc_id": people["a_crc"]["id"]}}))
    assert (status(others["crc"], alone), status(people["a_crc"], alone)) == (403, 200)
    run(db.patients.delete_one({"id": alone["id"]}))
    run(db.users.delete_many({"id": {"$in": [p["id"] for p in others.values()]}}))


def subjects(w, who, trial):
    rows = run(call("GET", f"/trials/{w['trials'][trial]['id']}/subjects", w["people"][who]))
    assert rows.status_code == 200, rows.text
    return {r["subject_id"].rsplit("-", 1)[0] for r in rows.json()}


@pytest.mark.parametrize("who,own,other", [("c_pi", "care1", "apollo1"), ("a_crc", "apollo1", "care1"),
                                           ("c_admin", "care1", "apollo1")])
def test_a_hospital_sees_and_counts_only_its_own_patients(w, who, own, other):
    person, tid, mine, theirs = w["people"][who], w["trials"]["paid"]["id"], w["patients"][own], w["patients"][other]
    assert subjects(w, who, "paid") == {own}
    visits = lambda p: run(call("GET", f"/trials/{tid}/subjects/{p['id']}/visits", person)).status_code
    assert (visits(mine), visits(theirs)) == (200, 404)
    trial = next(t for t in run(call("GET", "/trials", person)).json() if t["id"] == tid)
    assert trial["enrolled_count"] == 1 and trial["site_names"] == [person["organization"]]
    report = run(server._role_report_rows(person, "patient-status"))[1]
    assert len(report) == 1 and theirs["subject_id"] not in str(report) and theirs["full_name"] not in str(report)
    assert run(server._role_report_rows(person, "enrolment-summary"))[1][0][3] == 1
    others = {p["id"] for k, p in w["people"].items() if p["organization"] in (APOLLO, CARE)
              and p["organization"] != person["organization"]}
    assert not others & {m["id"] for m in run(call("GET", f"/trials/{tid}/team", person)).json()}
    if person["role"] == "site":
        home = run(call("GET", "/site/dashboard", person))
        assert mine["subject_id"] in home.text and theirs["subject_id"] not in home.text
    else:
        assert not others & {m["id"] for m in run(call("GET", "/team", person)).json()}


def test_the_sponsor_still_sees_every_hospital(w):
    assert subjects(w, "sponsor", "paid") == {"care1", "apollo1"}
    trial = next(t for t in run(call("GET", "/trials", w["people"]["sponsor"])).json() if t["id"] == w["trials"]["paid"]["id"])
    assert trial["enrolled_count"] == 2 and trial["site_names"] == [APOLLO, CARE]


def test_a_trial_the_owner_opened_for_a_hospital_shows_what_was_shared(w):
    tid, care = w["trials"]["paid"]["id"], w["orgs"][CARE]["id"]
    run(db.org_trial_access.insert_one({"org_id": care, "trial_id": tid, "granted": True, "owner_org_name": PHARMA}))
    assert subjects(w, "c_admin", "paid") == {"care1", "apollo1"}
    assert subjects(w, "c_pi", "paid") == {"care1"}
    run(db.org_trial_access.delete_many({"org_id": care}))
    assert subjects(w, "c_admin", "paid") == {"care1"}


def test_the_organization_page_of_a_hospital_that_added_the_trial(w):
    """Apollo added the trial itself; Care treats patients in it too."""
    tid = w["trials"]["paid"]["id"]
    run(db.trials.update_one({"id": tid}, {"$set": {"created_by": w["people"]["a_pi"]["id"]}}))
    rows = run(call("GET", f"/org/{w['orgs'][APOLLO]['id']}/trials", w["people"]["a_admin"])).json()
    row = next(r for r in rows if r["id"] == tid)
    assert row["enrolled"] == 1 and [s["subject"] for s in row["subjects"]] == [w["patients"]["apollo1"]["subject_id"]]
    assert [p["id"] for p in row["pis"]] == [w["people"]["a_pi"]["id"]]
    run(db.trials.update_one({"id": tid}, {"$set": {"created_by": w["people"]["sponsor"]["id"]}}))
