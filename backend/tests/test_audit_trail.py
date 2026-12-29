"""The Audit Trail screens: who sees which actions, and what each action says.

Needs the local Mongo (MONGO_URL); never run it against a shared database.
"""
import asyncio
import io
import re
import sys
import uuid
from datetime import timedelta
from pathlib import Path

import httpx
import pytest

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

import audit_trail  # noqa: E402
import brief_service  # noqa: E402
import server  # noqa: E402

RUN = uuid.uuid4().hex[:6]
LOOP = asyncio.new_event_loop()
NAME = f"Ravi Kumar {RUN}"
SECRET = f"Severe rash {RUN}"


def run(coro):
    return LOOP.run_until_complete(coro)


def client(**headers):
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://testserver", headers=headers)


def auth(user):
    return {"Authorization": f"Bearer {server.make_token(user['id'], user['role'], 'access')}"}


def person(role, org, name, **more):
    return {"id": str(uuid.uuid4()), "email": f"{uuid.uuid4().hex[:8]}@example.com", "full_name": f"{name} {RUN}", "role": role,
            "organization": org, "status": "Active", "created_at": server.now(),
            "hashed_password": server.pwd_ctx.hash("Right@123"), **more}


@pytest.fixture(scope="module")
def world():
    db = server.db
    apollo, care, pharma, smo = (f"{n} {RUN}" for n in ("Apollo", "Care", "Pharma", "Smo"))
    w = {"apollo": apollo, "care": care, "pharma": pharma,
         "pi": person("pi", apollo, "Pi"), "crc": person("crc", apollo, "Crc"), "boss": person("pi", apollo, "Boss", org_admin=True),
         "far": person("crc", care, "Far"), "sponsor": person("sponsor", pharma, "Sponsor", org_admin=True),
         "clerk": person("sponsor", pharma, "Clerk"), "smo": person("pi", smo, "Smo", org_admin=True),
         "admin": person("admin", "", "Admin"), "eye": person("admin", "", "Eye"), "patient_user": person("patient", "", "x")}
    w["patient_user"]["full_name"] = NAME
    people = [v for v in w.values() if isinstance(v, dict)]
    orgs = [{"id": str(uuid.uuid4()), "name": n, "name_key": server.organization_name_key(n), "type": t, "status": "active"}
            for n, t in ((apollo, "site"), (care, "site"), (pharma, "sponsor"), (smo, "smo"))]
    t1, t2 = (str(uuid.uuid4()) for _ in range(2))
    patient = {"id": str(uuid.uuid4()), "full_name": NAME, "subject_id": f"P-{RUN}", "trial_id": t1, "pi_id": w["pi"]["id"],
               "crc_id": w["crc"]["id"], "user_id": w["patient_user"]["id"], "created_at": server.now()}
    w.update(t1=t1, t2=t2, patient=patient)

    async def fill():
        await db.audit_logs.delete_many({})
        await db.users.insert_many([dict(p) for p in people])
        await db.organizations.insert_many([dict(o) for o in orgs])
        await db.trials.insert_many([{"id": t1, "protocol_id": f"ONE-{RUN}", "title": "One", "sponsor_name": pharma, "created_by": w["sponsor"]["id"]},
                                     {"id": t2, "protocol_id": f"TWO-{RUN}", "title": "Two", "sponsor_name": smo, "created_by": w["smo"]["id"]}])
        await db.patients.insert_one(dict(patient))
        await db.org_sites.insert_one({"id": str(uuid.uuid4()), "org_id": orgs[3]["id"], "name": apollo})
        await db.org_trial_access.insert_one({"id": str(uuid.uuid4()), "org_id": orgs[3]["id"], "trial_id": t1, "granted": True})
        a = server.write_audit
        await a(w["crc"], "patient.brief_record", f"Saved for {NAME}", target_id=patient["id"], patient_id=patient["id"], trial_id=t1,
                title="Patient record updated", private_title=f"{SECRET} recorded",
                diff=[{"what": "Visit 3: status", "from": "Planned", "to": "Done"}, {"what": SECRET, "from": "", "to": "Yes", "private": True}])
        # As older app versions wrote them.
        await a(w["pi"], "patient.invite", f"Invited {NAME} to register for trial {t1}", target_id="inv", trial_id=t1)
        await a(w["pi"], "patient.enroll", f"Enrolled {NAME} in trial", target_id=patient["id"], trial_id=t1)
        await a(w["far"], "trial.update", "Updated trial TWO", trial_id=t2, changes={"phase": "3"})
        await a(w["far"], "trial.update", "Updated trial ONE", trial_id=t1, changes={"phase": "3"}, before={"phase": "2"})
        await a(w["patient_user"], "dose.log", "Logged X", patient_id=patient["id"], trial_id=t1)
        await a(w["clerk"], "report.generate", "Generated enrolment PDF report")
    run(fill())
    yield w


async def everything(user, path="/api/audit/entries", **params):
    async with client() as cli:
        r = await cli.get(path, headers=auth(user), params={"limit": 100, **params})
        assert r.status_code == 200, r.text
        return r.json()


def whos(body):
    return {i["who"] for i in body["items"]}


def test_sign_ins_keep_phone_address_and_wrong_passwords(world):
    async def flow():
        async with client(**{"X-MTB-Device": "Samsung SM-A546E, Android 14"}) as cli:
            for password, status in [("nope", 401)] * 5 + [("Right@123", 200)]:
                r = await cli.post("/api/auth/login", json={"email": world["crc"]["email"], "password": password})
                assert r.status_code == status
            assert (await cli.post("/api/auth/login", json={"email": f"none-{RUN}@example.com", "password": "x"})).status_code == 401
        mine = (await everything(world["crc"], area="account"))["items"]
        assert [i["title"] for i in mine] == ["Signed in"] + ["Wrong password entered"] * 5
        assert mine[0]["device"] == "Samsung SM-A546E, Android 14" and mine[0]["ip"] == "127.0.0.1"
        assert mine[1]["failed"] and not mine[0]["failed"]
        assert not await server.db.audit_logs.count_documents({"action": "auth.login_failed", "user_id": None})
        for user, count in ((world["admin"], 1), (world["boss"], 1), (world["crc"], 0), (world["sponsor"], 0)):
            alerts = (await everything(user, "/api/audit/scope"))["alerts"]
            assert len(alerts) == count and all(a["count"] == 5 for a in alerts)
    run(flow())


def test_who_sees_what(world):
    async def flow():
        w = world
        kinds = {k: (await everything(w[k], "/api/audit/scope"))["kind"] for k in ("pi", "clerk", "boss", "sponsor", "smo", "admin")}
        assert kinds == {"pi": "mine", "clerk": "mine", "boss": "hospital", "sponsor": "hospital", "smo": "network", "admin": "admin"}
        assert whos(await everything(w["pi"])) == {w["pi"]["full_name"]}
        assert whos(await everything(w["clerk"])) == {w["clerk"]["full_name"]}
        assert whos(await everything(w["boss"])) == {w["pi"]["full_name"], w["crc"]["full_name"]}
        # A sponsor: only its own people (owner, 2026-12-28); nothing a hospital did, also not in the sponsor's own trial.
        assert whos(await everything(w["sponsor"])) == {w["clerk"]["full_name"]}
        for asked in ({"trial": w["t1"]}, {"person": w["pi"]["id"]}, {"organization": w["apollo"]}, {"q": "ONE-" + RUN}, {"q": w["far"]["full_name"]}):
            assert (await everything(w["sponsor"], **asked))["items"] == [], asked
        # The rows stay: the hospital's administrator still reads them.
        assert await server.db.audit_logs.count_documents({"trial_id": w["t1"], "org": w["apollo"]})
        # An SMO: everybody's work on the trial it owns. A hospital name it typed itself, in a trial it was given, opens
        # nothing (profile audit 401).
        theirs = await everything(w["smo"])
        assert whos(theirs) == {w["far"]["full_name"]} and {i["trial_id"] for i in theirs["items"]} == {w["t2"]}
        assert {w["far"]["full_name"], f"Patient P-{RUN}"} <= whos(await everything(w["admin"]))
        # A filter never widens what a person may see.
        assert (await everything(w["pi"], person=w["crc"]["id"]))["items"] == []
        assert (await everything(w["sponsor"], trial=w["t2"]))["items"] == []
        assert (await everything(w["boss"], organization=w["care"]))["items"] == []
    run(flow())


def test_patient_names_and_answers_stay_with_the_care_team(world):
    async def flow():
        w = world
        for who in ("sponsor", "smo", "admin"):
            text = str([await everything(w[who]), await everything(w[who], "/api/audit/options"),
                        await everything(w[who], "/api/audit/groups", by="person", limit=50),
                        await everything(w[who], "/api/audit/groups", by="organization", limit=50) if who != "sponsor" else ""])
            assert NAME not in text and SECRET not in text and (f"Patient P-{RUN}" in text) == (who == "admin"), who
            assert (await everything(w[who], q=NAME))["items"] == []           # searching cannot confirm a name either
        mine = (await everything(w["crc"], area="patients"))["items"][0]
        assert mine["title"] == f"{SECRET} recorded" and len(mine["changes"]) == 2
        async with client() as cli:
            r = await cli.get(f"/api/patients/{w['patient']['id']}/audit-trail", headers=auth(w["sponsor"]))   # older apps
            assert r.status_code == 200 and NAME not in r.text and SECRET not in r.text
            # The oldest address showed a hospital administrator other hospitals' patients; it is gone for everybody.
            for who in ("boss", "sponsor", "clerk", "pi", "admin"):
                assert (await cli.get("/api/audit-logs", headers=auth(w[who]))).status_code == 404, who
            # The care team sees everyone's work on the patient; nobody else can open it.
            url = f"/api/audit/patients/{w['patient']['id']}"
            r = await cli.get(url, headers=auth(w["pi"]))
            assert {i["who"] for i in r.json()["items"]} == {w["pi"]["full_name"], w["crc"]["full_name"], f"Patient P-{RUN}"}
            for other in ("far", "sponsor", "admin", "smo"):
                assert (await cli.get(url, headers=auth(w[other]))).status_code == 403, other
    run(flow())


def test_an_mtb_admin_never_reads_a_patients_name_or_contact(world):
    async def flow():
        w, him = world, world["patient_user"]
        mail, phone = him["email"], "+919811100002"
        a = server.write_audit
        await a(him, "auth.login", f"Signed in successfully as {NAME}", category="login")
        for _ in range(3):
            await a(him, "auth.login_failed", f"Wrong password for {mail}", status="failure", category="login")
        await a(w["admin"], "admin.user_status", f"Set {mail} status to Suspended — {NAME} asked, {phone}", target_id=him["id"])
        await a(w["admin"], "admin.user_status", f"Set {w['crc']['email']} status to Active", target_id=w["crc"]["id"])
        await a(w["admin"], "admin.invitation_resend", f"Resent invitation for {phone}", target_id="inv")
        other = {**w["admin"], "id": str(uuid.uuid4()), "email": f"second-{RUN}@example.com"}   # another MTB admin looks
        await server.db.users.insert_one(dict(other))
        async with client() as cli:
            for path in ("/api/admin/audit-logs", "/api/admin/audit-logs/export", "/api/admin/audit-logs/security-alerts",
                         "/api/audit/entries"):
                r = await cli.get(path, headers=auth(other))
                assert r.status_code == 200, r.text
                for secret in (NAME, mail, phone, SECRET):
                    assert secret not in r.text, (path, secret)
                assert f"Patient P-{RUN}" in r.text, path
            rows = (await cli.get("/api/admin/audit-logs", headers=auth(other), params={"limit": 8})).json()
            assert {"id", "created_at", "user_name", "detail", "category", "status"} <= set(rows[0])      # what Home draws
            said = {r["detail"] for r in rows}
            assert f"Set {w['crc']['email']} status to Active" in said                                   # staff stay readable
            assert f"Set Patient P-{RUN} status to Suspended — Patient P-{RUN} asked, Patient P-{RUN}" in said
            assert f"Signed in successfully as Patient P-{RUN}" in said
            assert (await cli.get("/api/users", headers=auth(other))).status_code == 404
    run(flow())


def test_groups_pages_filters_and_download(world):
    async def flow():
        w = world
        by_patient = (await everything(w["pi"], "/api/audit/groups", by="patient", limit=50))["items"]
        assert [g["label"] for g in by_patient] == [f"Patient P-{RUN}", "Other actions"]
        assert by_patient[0]["count"] == 1 and by_patient[1]["items"][0]["title"] == "Patient invited"
        others = (await everything(w["pi"], patient="-"))["items"]                  # "See all" under Other actions
        assert len(others) == by_patient[1]["count"] and not any(i["patient_id"] for i in others)
        orgs = {g["label"]: g for g in (await everything(w["admin"], "/api/audit/groups", by="organization", limit=50))["items"]}
        assert {w["apollo"], w["care"], w["pharma"]} <= set(orgs) and orgs[w["care"]]["items"][0]["changes"] == [{"what": "Phase", "from": "2", "to": "3"}]
        people = (await everything(w["boss"], "/api/audit/groups", by="person", limit=50))["items"]
        assert {p["label"] for p in people} == {w["pi"]["full_name"], w["crc"]["full_name"]}
        async with client() as cli:
            get = lambda path, who, **p: cli.get(path, headers=auth(w[who]), params=p)
            assert (await get("/api/audit/groups", "pi", by="person")).status_code == 403
            assert (await get("/api/audit/export", "clerk")).status_code == 403
            assert (await get("/api/audit/groups", "sponsor", by="organization")).status_code == 403      # there is only its own
            # A PI or CRC who is not an admin downloads their own actions only.
            from openpyxl import load_workbook
            assert (await get("/api/audit/export", "pi")).status_code == 426          # an app that does not ask what it is for

            async def why(who):
                return (await cli.post("/api/downloads/why", headers=auth(w[who]), json={"reason": "ethics"})).json()["why"]
            own = load_workbook(io.BytesIO((await get("/api/audit/export", "pi", why=await why("pi"))).content)).active
            assert {row[1].value for row in own.iter_rows(min_row=2)} == {w["pi"]["full_name"]}
            assert (await get("/api/audit/entries", "pi", **{"from": "soon"})).status_code == 400
            # Every action once, page by page, although others were busy in between (the page used to come up empty).
            await server.db.audit_logs.insert_many([{"id": str(uuid.uuid4()), "user_id": "busy", "action": "report.generate", "org": "Z",
                                                     "status": "success", "created_at": server.now()} for _ in range(700)])
            at = server.now()
            await server.db.audit_logs.insert_many([{"id": f"same-{n}", "user_id": w["far"]["id"], "org": w["care"], "action": "report.generate",
                                                     "status": "success", "created_at": at} for n in range(7)])
            ids, before = [], None
            while True:
                body = (await get("/api/audit/entries", "far", limit=3, **({"before": before} if before else {}))).json()
                ids += [i["id"] for i in body["items"]]
                before = body["next"]
                if not before:
                    break
            assert len(ids) == len(set(ids)) == 9
            assert (await get("/api/audit/entries", "far", **{"from": (at + timedelta(minutes=1)).isoformat()})).json()["items"] == []
            assert len((await get("/api/audit/entries", "far", q="two-" + RUN)).json()["items"]) == 1
            f = await get("/api/audit/export", "sponsor", why=await why("sponsor"))
            assert {row[1].value for row in load_workbook(io.BytesIO(f.content)).active.iter_rows(min_row=2)} <= {w["clerk"]["full_name"], w["sponsor"]["full_name"]}
            f = await get("/api/audit/export", "eye", tz="Asia/Kolkata", why=await why("eye"))
            sheet = load_workbook(io.BytesIO(f.content)).active
            cells = str([c.value for row in sheet for c in row])
            assert sheet["A1"].value == "When (Asia/Kolkata)" and "Phase: 2 -> 3" in cells and NAME not in cells and SECRET not in cells
    run(flow())


def test_missing_actions_are_recorded(world):
    async def flow():
        w = world
        async with client() as cli:
            h = auth(w["pi"])
            await cli.patch("/api/auth/me", headers=h, json={"full_name": w["pi"]["full_name"], "language": "hi"})
            await cli.patch("/api/auth/me", headers=h, json={"language": "hi"})             # nothing new: no row
            await cli.post("/api/legal/accept", headers=h)
            await cli.post("/api/support/tickets", headers=h, json={"category": "Other", "subject": "Hi", "description": SECRET})
        rows = (await everything(w["pi"], area="account"))["items"]
        assert [r["title"] for r in rows] == ["Support request sent", "Terms accepted", "Profile updated"]
        assert rows[2]["changes"] == [{"what": "Language", "from": "", "to": "hi"}]
        assert SECRET not in str(rows)
        for _ in range(3):
            await server.write_audit(w["pi"], "patient.view", "Opened", target_id="p1", once="day")
        assert await server.db.audit_logs.count_documents({"action": "patient.view", "target_id": "p1"}) == 1
    run(flow())


BRIEF = {"visits": [{"id": "V1", "name": "Visit 1"}, {"id": "V2", "name": "Visit 2"}],
         "inputs": [{"id": "rash", "type": "yes_no"}], "events": [{"id": "E1", "name": "Dose hold"}]}


def test_a_patient_save_says_what_changed():
    say = lambda old, new, planned=None: brief_service.record_changes(BRIEF, old, new, planned)
    done = {"visits": {"V1": [{"n": 1, "date": "2026-12-22", "status": "done"}]}}
    got = say({}, done, {("V1", 1): "2026-12-21"})
    assert got == {"title": "Visit 1 marked as done", "diff": [
        {"what": "Visit 1: status", "from": "Planned", "to": "Done"}, {"what": "Visit 1: date", "from": "2026-12-21", "to": "2026-12-22"}]}
    assert say(done, {"visits": {"V1": [{"n": 1, "date": "2026-12-23", "status": "done"}]}})["title"] == "Visit 1 date changed"
    assert say(done, {})["title"] == "Visit 1 record removed"
    two = {"visits": {**done["visits"], "V2": [{"n": 1, "date": "2026-12-25", "status": "missed"}]}}
    assert say({}, two)["title"] == "2 visits updated"
    event = say({}, {"inputs": {"E1": [{"value": "2026-12-22", "date": "2026-12-22"}]}})
    assert event["title"] == "Patient record updated" and event["private_title"] == "Dose hold recorded" and event["diff"][0]["private"]
    answer = say({"inputs": {"rash": [{"value": "no", "date": "2026-12-01"}]}},
                 {"inputs": {"rash": [{"value": "no", "date": "2026-12-01"}, {"value": "yes", "date": "2026-12-22"}]}})
    assert (answer["diff"][0]["from"], answer["diff"][0]["to"]) == ("No", "Yes")


def test_the_app_never_changes_or_deletes_an_audit_row():
    bad = re.compile(r"audit_logs\s*\.\s*(update|delete|replace|drop|rename|bulk_write|find_one_and)")
    files = [p for p in BACKEND.rglob("*.py") if "tests" not in p.parts and "node_modules" not in p.parts and ".venv" not in p.parts]
    assert len(files) > 50
    assert not [str(p) for p in files if bad.search(p.read_text(encoding="utf-8", errors="ignore"))]


def test_forwarded_address_is_believed_only_behind_the_host(monkeypatch):
    monkeypatch.delenv("RENDER", raising=False)
    assert audit_trail._ip({"x-forwarded-for": "9.9.9.9"}, "10.0.0.1") == "10.0.0.1"
    monkeypatch.setenv("RENDER", "true")
    assert audit_trail._ip({"x-forwarded-for": "9.9.9.9, 1.1.1.1"}, "10.0.0.1") == "9.9.9.9"
    assert audit_trail._ip({"cf-connecting-ip": "8.8.8.8", "x-forwarded-for": "9.9.9.9"}, "10.0.0.1") == "8.8.8.8"
    assert audit_trail._ip({"cf-connecting-ip": "<script>"}, "") == ""
    assert audit_trail._device({"user-agent": "Mozilla/5.0 (Windows NT 10.0) Chrome/120 Safari/537"}) == "Chrome on Windows"


def test_a_patient_in_two_studies_has_the_number_of_the_study_it_is_about(world):
    async def flow():
        w, him = world, world["patient_user"]
        other = {**w["patient"], "id": str(uuid.uuid4()), "trial_id": w["t2"], "subject_id": f"Q-{RUN}", "pi_id": "x", "crc_id": w["far"]["id"]}
        await server.db.patients.insert_one(dict(other))
        try:
            a = server.write_audit
            await a(him, "patient.enroll", "Joined", target_id=w["patient"]["id"], trial_id=w["t1"])
            await a(him, "patient.enroll", "Joined", target_id=other["id"], trial_id=w["t2"])
            await a(him, "invitation.accept", "Invitation accepted", trial_id=w["t1"])
            await a(him, "invitation.accept", "Invitation accepted")                       # an older row: no study in it
            here = await everything(w["pi"], f"/api/audit/patients/{w['patient']['id']}")
            assert f"Patient P-{RUN}" in whos(here) and f"Q-{RUN}" not in str(here)
            there = await everything(w["far"], f"/api/audit/patients/{other['id']}")
            assert whos(there) == {f"Patient Q-{RUN}"} and f"P-{RUN}" not in str(there)
            rows = (await everything(w["admin"], person=him["id"]))["items"]
            said = {(r["trial_id"], r["who"]) for r in rows if r["action"] in ("patient.enroll", "invitation.accept")}
            assert said == {(w["t1"], f"Patient P-{RUN}"), (w["t2"], f"Patient Q-{RUN}"), ("", f"Patient SUBJ-{him['id'][-3:].upper()}")}
        finally:
            await server.db.patients.delete_one({"id": other["id"]})
    run(flow())


def test_notes_are_said_in_plain_words():
    """What is stored stays; the reader gets no words of the program (2026-12-29)."""
    import audit_trail
    for stored, said in (
            ("Granted org-admin to a.b@x.in in Care Hospital", "a.b@x.in is an administrator now"),
            ("Removed org-admin from a.b@x.in in Care Hospital", "a.b@x.in is no longer an administrator"),
            ("Archived trial HOS-310 for Care Hospital", "HOS-310 was archived"), ("Unarchived trial HOS-310 for Care", "HOS-310 is active again"),
            ("Uploaded Study manual.pdf (44 bytes, scope trial)", "Uploaded Study manual.pdf"),
            ("Generated visit-list PDF report (87 rows)", "Visit list, PDF, 87 rows"),
            ("Invited a@x.in to Care as crc, for ABC-101", "Invited a@x.in to Care as coordinator, for ABC-101"),
            ("Created trial ABC-101", "Created trial ABC-101")):
        assert audit_trail.plain(stored) == said
    assert audit_trail.plain("Revoked refresh-token family: user logout") == audit_trail.plain("Signed in successfully") == ""


def test_the_circle_of_a_person_leaves_out_the_title():
    for name, letters in (("Dr. Kiran Das", "KD"), ("Dr Lila Bose", "LB"), ("Priya Shah", "PS"), ("Prof. Rao", "R"), ("", "U")):
        assert server.staff_initials(name) == letters
