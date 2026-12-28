"""Role-scoped report exports (POST /api/reports/generate).

Verifies: role gating, trial-relationship scoping, Sponsor/CRO
de-identification inside the generated file, owner-only recent/download,
and audit records for generation and download.

Same harness as the other modules: in-process ASGITransport, RUN_ID-marked
data, one module-level event loop, module teardown cleanup.
"""
import asyncio
import io
import sys
import uuid
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

import httpx  # noqa: E402
import server  # noqa: E402

RUN_ID = uuid.uuid4().hex[:8]
PASSWORD = "Password1!"
ORG = f"ROLE-REPORTS-{RUN_ID} Pharma"
FOREIGN_ORG = f"ROLE-REPORTS-{RUN_ID} Other"
PATIENT_NAME = f"Report Patient {RUN_ID}"
LOOP = asyncio.new_event_loop()

TRIAL_IDS = []
USER_IDS = []
PATIENT_IDS = []
REPORT_IDS = []


def run(coro):
    return LOOP.run_until_complete(coro)


def client():
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=server.app),
        base_url="http://testserver",
    )


async def register(role, org):
    email = f"rolerep-{RUN_ID}-{role}-{uuid.uuid4().hex[:5]}@example.com"
    async with client() as cli:
        r = await cli.post("/api/auth/register", json={
            "email": email, "password": PASSWORD,
            "full_name": f"RoleRep {role} {RUN_ID}", "role": role,
            "organization": org,
        })
    assert r.status_code == 200, r.text
    j = r.json()
    USER_IDS.append(j["user"]["id"])
    return j["user"], {"Authorization": f"Bearer {j['access_token']}"}


@pytest.fixture(scope="module")
def world():
    async def build():
        sponsor, sponsor_h = await register("sponsor", ORG)
        foreign, foreign_h = await register("sponsor", FOREIGN_ORG)
        async with client() as cli:
            r = await cli.post("/api/trials", headers=sponsor_h, json={
                "title": f"Role Report Trial {RUN_ID}",
                "protocol_id": f"RR-{RUN_ID}",
                "phase": "Phase II", "condition": "Testing",
                "drug": "Study Drug", "target_enrollment": 20,
            })
        assert r.status_code == 200, r.text
        trial = r.json()
        TRIAL_IDS.append(trial["id"])
        pid = str(uuid.uuid4())
        PATIENT_IDS.append(pid)
        await server.db.patients.insert_one({
            "id": pid, "trial_id": trial["id"], "full_name": PATIENT_NAME,
            "status": "Active", "enrolled_date": "2026-07-01",
            "avatar_initials": "RP", "created_at": server.now(),
        })
        return {"sponsor": sponsor, "sponsor_h": sponsor_h,
                "foreign_h": foreign_h, "trial": trial}
    return run(build())


@pytest.fixture(scope="module", autouse=True)
def cleanup():
    yield
    async def clean():
        db = server.db
        await db.trials.delete_many({"id": {"$in": TRIAL_IDS}})
        await db.users.delete_many({"id": {"$in": USER_IDS}})
        await db.organizations.delete_many({"name": {"$in": [ORG, FOREIGN_ORG]}})
        await db.patients.delete_many({"id": {"$in": PATIENT_IDS}})
        await db.audit_logs.delete_many({"user_id": {"$in": USER_IDS}})
        try:
            import storage as storage_mod
            st = storage_mod.get_storage()
            reports = await db.role_reports.find(
                {"id": {"$in": REPORT_IDS}}, {"_id": 0}).to_list(50)
            for rep in reports:
                await st.delete(rep["key"])
        except Exception:
            pass
        await db.role_reports.delete_many({"id": {"$in": REPORT_IDS}})
    run(clean())
    LOOP.close()


def test_patient_role_cannot_generate(world):
    async def flow():
        patient, patient_h = await register("patient", None)
        async with client() as cli:
            r = await cli.post("/api/reports/generate", headers=patient_h,
                               json={"type": "patient-status", "format": "pdf"})
            assert r.status_code == 403, r.text
    run(flow())


def test_sponsor_report_is_scoped_deidentified_and_audited(world):
    async def flow():
        async with client() as cli:
            r = await cli.post("/api/reports/generate", headers=world["sponsor_h"],
                               json={"type": "patient-status", "format": "xlsx", "why": {"reason": "monitor"}})
            assert r.status_code == 200, r.text
            rep = r.json()
            REPORT_IDS.append(rep["id"])
            assert rep["deidentified"] is True
            assert rep["rows"] >= 1
            # generation is audited
            audit = await server.db.audit_logs.find_one(
                {"action": "report.generate", "target_id": rep["id"]})
            assert audit and audit.get("user_id") == world["sponsor"]["id"]
            # the exported workbook is scoped + de-identified
            dl = await cli.get(f"/api/reports/{rep['id']}/download",
                               headers=world["sponsor_h"])
            assert dl.status_code == 200, dl.text
            from openpyxl import load_workbook
            wb = load_workbook(io.BytesIO(dl.content))
            cells = " | ".join(
                str(c) for row in wb.active.iter_rows(values_only=True) for c in row if c)
            assert PATIENT_NAME not in cells, "sponsor export must be de-identified"
            assert "SUBJ-" in cells
            assert f"RR-{RUN_ID}" in cells
            # download is audited
            dl_audit = await server.db.audit_logs.find_one(
                {"action": "report.download", "target_id": rep["id"]})
            assert dl_audit and dl_audit.get("user_id") == world["sponsor"]["id"]
    run(flow())


def test_recent_and_download_are_owner_scoped(world):
    async def flow():
        async with client() as cli:
            r = await cli.post("/api/reports/generate", headers=world["sponsor_h"],
                               json={"type": "enrolment-summary", "format": "pdf"})
            assert r.status_code == 200, r.text
            rep = r.json()
            REPORT_IDS.append(rep["id"])
            assert rep["rows"] == 1  # exactly the sponsor's one trial
            # PDF binary signature
            dl = await cli.get(f"/api/reports/{rep['id']}/download",
                               headers=world["sponsor_h"])
            assert dl.status_code == 200 and dl.content[:5] == b"%PDF-"
            # a different account cannot list or download it
            other_recent = await cli.get("/api/reports/recent",
                                         headers=world["foreign_h"])
            assert rep["id"] not in {x["id"] for x in other_recent.json()}
            stolen = await cli.get(f"/api/reports/{rep['id']}/download",
                                   headers=world["foreign_h"])
            assert stolen.status_code == 403, stolen.text
            # a foreign sponsor's scope must not include this trial at all
            foreign_rep = await cli.post(
                "/api/reports/generate", headers=world["foreign_h"],
                json={"type": "enrolment-summary", "format": "pdf"})
            assert foreign_rep.status_code == 200, foreign_rep.text
            REPORT_IDS.append(foreign_rep.json()["id"])
            assert foreign_rep.json()["rows"] == 0
    run(flow())


def test_names_only_for_patients_the_reader_may_open(world):
    """A trial of two hospitals: each one's report lists its own patients only (owner, 2026-12-24); SMO never sees a name."""
    async def flow():
        pi, pi_h = await register("pi", f"{FOREIGN_ORG} A")
        other, _ = await register("pi", f"{FOREIGN_ORG} B")
        smo, smo_h = await register("smo", f"{FOREIGN_ORG} A")
        for n, owner in enumerate((pi, other)):
            pid = str(uuid.uuid4())
            PATIENT_IDS.append(pid)
            await server.db.patients.insert_one({
                "id": pid, "trial_id": world["trial"]["id"], "full_name": f"रवि Person{n}", "subject_id": f"IN-0{n}",
                "pi_id": owner["id"], "status": "active", "enrolled_date": f"2026-12-0{n + 1}", "created_at": server.now()})
        from openpyxl import load_workbook

        async def cells(headers, **body):
            async with client() as cli:
                r = await cli.post("/api/reports/generate", headers=headers,
                                   json={"type": "patient-status", "format": "xlsx", "why": {"reason": "monitor"}, **body})
                assert r.status_code == 200, r.text
                REPORT_IDS.append(r.json()["id"])
                book = load_workbook(io.BytesIO((await cli.get(r.json()["download_url"], headers=headers)).content))
                return r.json()["id"], [" | ".join(str(c) for row in s.iter_rows(values_only=True) for c in row) for s in book]
        rid, (text, about) = await cells(pi_h)
        assert "Person0" in text and "Person1" not in text and "IN-01" not in text and PATIENT_NAME not in text
        assert "Trials: All trials" in about and "Enrolment dates: Any date" in about and "Made by RoleRep pi" in about
        _, (text, _about) = await cells(smo_h)
        assert "Person" not in text and "IN-00" in text and "IN-01" not in text
        _, (text, about) = await cells(pi_h, trial_ids=[world["trial"]["id"]], date_from="2026-12-02")
        assert "IN-01" not in text and "Person0" not in text
        assert f"Trials: RR-{RUN_ID}" in about and "From 2 Dec 2026" in about
        async with client() as cli:
            for kind in ("patient-status", "enrolment-summary", "visit-compliance"):
                r = await cli.post("/api/reports/generate", headers=pi_h, json={"type": kind, "format": "pdf", "why": {"reason": "monitor"}})
                REPORT_IDS.append(r.json()["id"])
                assert (await cli.get(r.json()["download_url"], headers=pi_h)).content.startswith(b"%PDF")
            # a list made before names were checked is neither shown nor opened
            await server.db.role_reports.update_one({"id": rid}, {"$unset": {"names_checked": ""}})
            assert rid not in [x["id"] for x in (await cli.get("/api/reports/recent", headers=pi_h)).json()]
            assert (await cli.get(f"/api/reports/{rid}/download", headers=pi_h)).status_code == 410
    run(flow())
