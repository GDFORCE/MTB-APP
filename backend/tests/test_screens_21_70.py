"""The agreed screen changes 21 to 70 of 28 December 2026, the server's side: adding a patient while no PI is there, the
whole audit trail in one file, a trial's versions, leaving the study in older trials, tasks done today, shared trials."""
import io
import sys
import uuid
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import server  # noqa: E402
from test_archived_and_site_numbers import get, org, patient, someone, trial  # noqa: E402
from test_audit_trail import auth  # noqa: E402
from test_invitation_details import mobile  # noqa: E402
from test_registration_fixes import client, codes, run, start, PASSWORD  # noqa: E402,F401
from test_right_numbers import LATE, day, record  # noqa: E402
from test_twenty_screen_changes import ON_BRIEF, call  # noqa: E402

db = server.db


async def invited(who, study, **extra):
    return await call(who, "POST", "/patients/invite", json={
        "full_name": "Asha Rao", "dob": "1990-04-02", "phone": mobile(), "trial_id": study["id"],
        "subject_id": f"N-{uuid.uuid4().hex[:6]}", **ON_BRIEF, **extra})


# 33, 34 ----------------------------------------------------------------------------------------------------------
def test_a_patient_can_be_invited_before_a_pi_works_there(codes):
    async def flow():
        care = await org("Care", "site")
        desk = await someone("site", care, "Desk", org_admin=True)
        study = await trial(desk)
        staff = await get(desk, "/patients/invite/staff", trial_id=study["id"])
        assert (staff["pi"], staff["pis"]) == (None, [])
        r = await invited(desk, study, brief={"record": {"inputs": {}, "visits": {}}})
        assert r.status_code == 200, r.text
        inv = await db.invitations.find_one({"id": r.json()["id"]})
        assert not inv["patient_data"].get("pi_id")
        listed = [i for i in await get(desk, "/invitations") if i["id"] == inv["id"]]
        assert listed and listed[0].get("protocol_id") == study["protocol_id"]
        # A PI joined the hospital meanwhile: the patient gets them, with the coordinator beside them.
        pi = await someone("pi", care, "Pi")
        async with client() as cli:
            r, _ = await start(cli, role="patient", invite_token=inv["token"], phone=inv["phone"], full_name="Asha Rao", profile={"dob": "1990-04-02"})
            assert r.status_code == 200, r.text
            rid = r.json()["registration_id"]
            for channel in r.json()["channels"]:
                await cli.post("/api/auth/register/verify", json={"registration_id": rid, f"{channel}_otp": codes[channel]})
            await cli.post("/api/auth/register/security-questions", json={"registration_id": rid, "security_questions": [
                {"question": f"Question {i}?", "answer": f"answer {i}"} for i in range(3)]})
            done = await cli.post("/api/auth/register/complete", json={"registration_id": rid, "password": PASSWORD})
            assert done.status_code == 200, done.text
        row = await db.patients.find_one({"trial_id": study["id"]})
        assert row["pi_id"] == pi["id"]
        # A patient who joined while there still was no PI gets the one who joins later; another hospital's is not touched.
        far = await someone("site", await org("Far", "site"), "Far")
        mine, theirs, held = [await patient(study, {"id": None}, created_by=by["id"]) for by in (desk, far, pi)]
        new = await someone("pi", care, "New")
        await server._take_patients_without_pi(new)
        assert [(await db.patients.find_one({"id": p["id"]}))["pi_id"] for p in (mine, theirs, held)] == [new["id"], None, None]
        assert await db.notifications.count_documents({"user_id": new["id"], "code": "S8"}) == 1
        await db.patients.delete_many({"id": {"$in": [p["id"] for p in (mine, theirs, held)]}})
    run(flow())


def test_an_administrator_sees_each_pi_with_their_hospital():
    async def flow():
        smo = await org("Smo", "smo")
        east, west = [await someone("pi", smo, w, sites=[w]) for w in ("East", "West")]
        crc = await someone("crc", smo, "Helper", sites=["East"])
        boss = await someone("smo", smo, "Boss", org_admin=True)
        study = await trial(east)
        await patient(study, east, crc=crc)
        body = await get(boss, "/patients/invite/staff", trial_id=study["id"])
        assert {(p["full_name"], p["hospital"]) for p in body["pis"]} == {(east["full_name"], "East"), (west["full_name"], "West")}
        picked = await get(boss, "/patients/invite/staff", trial_id=study["id"], pi_id=east["id"])
        assert (picked["pi"]["id"], picked["crc"]["id"]) == (east["id"], crc["id"])
    run(flow())


# 37, 53-56 -------------------------------------------------------------------------------------------------------
def test_the_audit_file_has_every_row_and_words_people_read():
    async def flow():
        from openpyxl import load_workbook
        care = await org("Care", "site")
        boss = await someone("site", care, "Boss", org_admin=True)
        at = server.now()
        await db.audit_logs.insert_many([{
            "id": str(uuid.uuid4()), "user_id": boss["id"], "user_name": boss["full_name"], "role": "site", "org": care["name"],
            "action": "report.generate", "status": "success", "created_at": at - timedelta(minutes=n)} for n in range(5200)])
        assert (await get(boss, "/audit/count"))["count"] == 5200
        week = (at - timedelta(minutes=60)).isoformat()
        assert (await get(boss, "/audit/count", **{"from": week}))["count"] == 61
        async with client() as cli:
            why = (await cli.post("/api/downloads/why", headers=auth(boss), json={"reason": "monitor"})).json()["why"]
            r = await cli.get("/api/audit/export", headers=auth(boss), params={"why": why})
        sheet = load_workbook(io.BytesIO(r.content), read_only=True).active
        assert sum(1 for _ in sheet.iter_rows()) == 5201                                              # nothing is cut off
        await db.audit_logs.delete_many({"user_id": boss["id"]})
    run(flow())
    assert server.audit_trail.dates_in_words("Screen failure on 2026-12-25, S-2026-12-25x") == "Screen failure on 25 Dec 2026, S-2026-12-25x"


# 42, 50 ----------------------------------------------------------------------------------------------------------
def test_a_trial_says_which_version_is_used_and_who_added_it():
    async def flow():
        care = await org("Care", "site")
        pi = await someone("pi", care, "Pi")
        study = await trial(pi)
        await db.trial_briefs.update_one({"trial_id": study["id"]}, {"$set": {"version": 2, "saved_at": server.now()}})
        await db.trial_brief_history.insert_one({"trial_id": study["id"], "version": 1, "saved_at": server.now() - timedelta(days=9)})
        rows = [v for v in await get(pi, f"/trials/{study['id']}/versions") if str(v["id"]).startswith("brief:")]
        assert [(v["version"], v["in_use"]) for v in rows] == [(2, True), (1, False)]
        body = await get(pi, f"/trials/{study['id']}")
        assert (body["created_by_name"], body["created_by_organization"]) == (pi["full_name"], care["name"])
    run(flow())


# 26 --------------------------------------------------------------------------------------------------------------
def test_a_patient_stays_on_their_version_and_reads_whether_the_new_one_is_ready():
    async def flow():
        care = await org("Care", "site")
        pi = await someone("pi", care, "Pi")
        study = await trial(pi)
        row = await patient(study, pi)
        first = await db.trial_briefs.find_one({"trial_id": study["id"]}, {"_id": 0})
        await db.trial_brief_history.insert_one({**first, "_id": f"{study['id']}:1"})
        states = []
        for template in ({}, first["template"]):                                     # saved, then with its schedule
            await db.trial_briefs.update_one({"trial_id": study["id"]}, {"$set": {"version": 2, "template": template}})
            body = await get(pi, f"/patients/{row['id']}/brief")
            assert body["version"] == 1 and body["schedule"]["visits"]
            states.append((body["latest"]["version"], body["latest"]["status"]))
        assert states == [(2, "template_missing"), (2, "ready")]
    run(flow())


# 61 --------------------------------------------------------------------------------------------------------------
def test_an_older_late_visit_is_saved_with_the_day_it_took_place():
    async def flow():
        care = await org("Care", "site")
        pi, crc = await someone("pi", care, "Pi"), await someone("crc", care, "Crc")
        study = await trial(pi)
        who = await patient(study, pi, crc=crc, brief=None)
        at, vid = server.now() - timedelta(days=10), str(uuid.uuid4())
        await db.visit_instances.insert_one({"id": vid, "patient_id": who["id"], "trial_id": study["id"], "seq": 0, "name": "Week 2",
                                             "status": "scheduled", "scheduled_date": at, "window_start": at, "window_end": at + timedelta(days=2)})
        task = next(t for t in await get(crc, "/tasks") if t.get("visit_instance_id") == vid)
        assert (task["type"], task["window_start"][:10]) == ("overdue_visit", at.date().isoformat())
        took = (at + timedelta(days=1)).date().isoformat()
        r = await call(crc, "PATCH", f"/visit-instances/{vid}", json={"status": "completed", "actual_visit_at": took, "reason": ""})
        assert r.status_code == 200, r.text
        row = await db.visit_instances.find_one({"id": vid})
        assert (row["status"], row["actual_visit_at"].date().isoformat()) == ("completed", took)
    run(flow())


def test_leaving_the_study_ends_an_older_patients_visits_and_can_be_undone():
    async def flow():
        care = await org("Care", "site")
        pi, crc = await someone("pi", care, "Pi"), await someone("crc", care, "Crc")
        study = await trial(pi)
        who = await patient(study, pi, crc=crc, brief=None)
        ids = []
        for n, offset in enumerate((-20, -3, 0, 14, 28)):
            ids.append(str(uuid.uuid4()))
            at = server.now() + timedelta(days=offset)
            await db.visit_instances.insert_one({
                "id": ids[-1], "patient_id": who["id"], "trial_id": study["id"], "seq": n, "name": f"Visit {n + 1}",
                "status": "completed" if n == 0 else "scheduled", "scheduled_date": at, "window_end": at + timedelta(hours={1: 1, 2: 0}.get(n, 48))})      # today's visit is on its last day: a task
        states = lambda: db.visit_instances.find({"patient_id": who["id"]}, {"_id": 0}).sort("seq", 1).to_list(None)  # noqa: E731

        async def mark(status):
            r = await call(crc, "PATCH", f"/visit-instances/{ids[2]}", json={"status": status, "reason": "saved wrongly"})
            assert r.status_code == 200, r.text
            return [v["status"] for v in await states()], (await db.patients.find_one({"id": who["id"]}))["status"]
        assert await mark("withdrawn") == (["completed", "missed", "withdrawn", "cancelled", "cancelled"], "withdrawn")
        assert (await mark("dropout"))[1] == "dropout"
        row = lambda: get(crc, "/patients")  # noqa: E731
        assert [(p["status"], p["next_visit"], p["overdue_count"]) for p in await row()] == [("dropout", None, 0)]     # not "Active"
        home = await get(crc, "/crc/dashboard")
        assert not [t for t in home["tasks"] if t.get("patient_id") == who["id"]] and home["tasks_done_today"] >= 1
        assert await mark("completed") == (["completed", "scheduled", "completed", "scheduled", "scheduled"], "active")
        assert (await row())[0]["next_visit"]["name"] == "Visit 4"
        told = await db.notifications.find({"user_id": pi["id"], "code": "S10"}).sort("created_at", 1).to_list(None)
        assert [n["title"] for n in told] == ["Patient marked as withdrawn", "Patient marked as dropout", "Patient is back in the study"]
        shown = [i for i in (await get(crc, "/audit/entries"))["items"] if i["action"] == "patient.study_status"]
        assert shown and shown[0]["title"] == "Patient is back in the study"
        boss = await someone("site", care, "Boss", org_admin=True)
        seen = [i for i in (await get(boss, "/audit/entries"))["items"] if i["action"] == "patient.study_status"]
        assert seen and {i["title"] for i in seen} == {"Study status changed"}                       # how is for the care team
    run(flow())


# 58, 60, 65 ------------------------------------------------------------------------------------------------------
def test_home_counts_what_was_done_today():
    async def flow():
        care = await org("Care", "site")
        pi, crc = await someone("pi", care, "Pi"), await someone("crc", care, "Crc")
        desk = await someone("site", care, "Desk")
        study = await trial(pi)
        row = await patient(study, pi, LATE, crc)
        home = await get(crc, "/crc/dashboard")
        late = [t for t in home["tasks"] if t["type"] == "overdue_visit"]
        assert late and home["tasks_done_today"] == 0
        # The coordinator sees which PI the patient is for: on the task, on Actions and in the visit's pop-up. A PI does not need it.
        assert late[0]["pi_name"] == pi["full_name"]
        assert [p["pi"] for p in (await get(crc, "/brief/attention"))["patients"]] == [pi["full_name"]]
        assert (await get(crc, f"/patients/{row['id']}/brief"))["pi"] == pi["full_name"]
        assert (await get(pi, f"/patients/{row['id']}/brief"))["pi"] == ""
        vid, n = late[0]["visit_key"].split("#")
        rec = {"inputs": LATE["inputs"], "visits": {**LATE["visits"], vid: [{"n": int(n), "date": day(0), "status": "done"}]}}
        r = await call(crc, "PUT", f"/patients/{row['id']}/brief", json={"record": rec, "revision": 1, "reason": "was ill"})
        assert r.status_code == 200, r.text
        after = await get(crc, "/crc/dashboard")
        assert after["tasks_done_today"] == 1 and len(after["tasks"]) == len(home["tasks"]) - 1
        # Undone again: it is a task again, and no longer counted as done.
        r = await call(crc, "PUT", f"/patients/{row['id']}/brief", json={"record": LATE, "revision": 2, "reason": "wrong patient"})
        assert r.status_code == 200, r.text
        back = await get(crc, "/crc/dashboard")
        assert (back["tasks_done_today"], len(back["tasks"])) == (0, len(home["tasks"]))
        # The hospital's Home: today's visits for its ring.
        await patient(study, pi, {"inputs": record(0)["inputs"], "visits": {}})
        assert (await get(desk, "/site/dashboard"))["today"]["total"] == 1
    run(flow())


# 62 --------------------------------------------------------------------------------------------------------------
def test_whoever_is_put_on_a_team_is_told_and_opens_the_trial():
    """No. 34, since 2026-12-28: a colleague is put on the trial's team; a trial is no longer shared to look at."""
    async def flow():
        care = await org("Care", "site")
        pi, crc = await someone("pi", care, "Pi"), await someone("crc", care, "Crc")
        study = await trial(pi)
        assert study["id"] not in {t["id"] for t in await get(crc, "/trials")}
        async with client() as cli:
            added = await cli.post(f"/api/trials/{study['id']}/team", json={"people": [crc["id"]]},
                                   headers={"Authorization": f"Bearer {server.make_token(pi['id'], 'pi', 'access')}"})
        assert added.status_code == 200, added.text
        assert (await get(crc, "/crc/dashboard"))["access_tasks"] == []       # nothing to answer: it is told in a notice
        assert study["id"] in {t["id"] for t in await get(crc, "/trials")}
        note = await db.notifications.find_one({"user_id": crc["id"], "code": "S17"})
        assert note["title"] == f"You are on the team of {study['protocol_id']}"
    run(flow())


# 52, 57, 67 ------------------------------------------------------------------------------------------------------
def test_staff_read_their_own_privacy_notice_and_who_made_a_group():
    async def flow():
        care = await org("Care", "site")
        pi, crc = await someone("pi", care, "Pi"), await someone("crc", care, "Crc")
        async with client() as cli:
            staff = (await cli.get("/api/legal/privacy", params={"audience": "staff"})).json()
            patients = (await cli.get("/api/legal/privacy")).json()
        assert staff["blocks"] != patients["blocks"]
        study = await trial(pi)
        cid = str(uuid.uuid4())
        await db.conversations.insert_one({"id": cid, "type": "group", "title": "Team", "created_by": pi["id"], "trial_id": study["id"],
                                           "participant_ids": [pi["id"], crc["id"]], "created_at": server.now()})
        assert (await get(crc, f"/conversations/{cid}"))["created_by_name"] == pi["full_name"]
    run(flow())
