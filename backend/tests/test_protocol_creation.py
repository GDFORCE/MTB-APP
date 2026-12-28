"""Protocol lookup/extraction and complete Add Trial persistence."""
import asyncio
import sys
import uuid
from pathlib import Path

import pytest

BACKEND_DIR = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND_DIR))

import httpx  # noqa: E402
import server  # noqa: E402

RUN_ID = uuid.uuid4().hex[:8]
ORG = f"PROTOCOL-CREATE-{RUN_ID}"
SITE_ORG = f"PROTOCOL-SITE-{RUN_ID}"
PROTOCOL = f"PROTO-{RUN_ID}"
PASSWORD = "Password1!"
LOOP = asyncio.new_event_loop()
USER_IDS = []
TRIAL_IDS = []


def run(coro):
    return LOOP.run_until_complete(coro)


def client():
    return httpx.AsyncClient(
        transport=httpx.ASGITransport(app=server.app),
        base_url="http://testserver",
    )


@pytest.fixture(scope="module")
def headers():
    async def build():
        async with client() as cli:
            response = await cli.post("/api/auth/register", json={
                "email": f"protocol-{RUN_ID}@example.com",
                "password": PASSWORD,
                "full_name": "Protocol Sponsor",
                "role": "sponsor",
                "organization": ORG,
            })
        assert response.status_code == 200, response.text
        USER_IDS.append(response.json()["user"]["id"])
        return {"Authorization": f"Bearer {response.json()['access_token']}"}
    return run(build())


@pytest.fixture(scope="module")
def site_headers():
    async def build():
        async with client() as cli:
            response = await cli.post("/api/auth/register", json={
                "email": f"protocol-site-{RUN_ID}@example.com",
                "password": PASSWORD,
                "full_name": "Delegated Site Admin",
                "role": "site",
                "organization": SITE_ORG,
            })
        assert response.status_code == 200, response.text
        user = response.json()["user"]
        USER_IDS.append(user["id"])
        await server.db.users.update_one(
            {"id": user["id"]}, {"$set": {"org_admin": True}})
        token = server.make_token(user["id"], "site", "access")
        return {"Authorization": f"Bearer {token}"}
    return run(build())


@pytest.fixture(scope="module", autouse=True)
def cleanup():
    yield

    async def clean():
        await server.db.protocol_registry.delete_many({"protocol_id": PROTOCOL})
        await server.db.trials.delete_many({"id": {"$in": TRIAL_IDS}})
        await server.db.users.delete_many({"id": {"$in": USER_IDS}})
        await server.db.organizations.delete_many({"name": {"$in": [ORG, SITE_ORG]}})
        await server.db.audit_logs.delete_many({"actor_id": {"$in": USER_IDS}})
        await server.db.protocol_extractions.delete_many({"user_id": {"$in": USER_IDS}})
    run(clean())
    LOOP.close()


def test_lookup_found_and_not_found(headers):
    async def exercise():
        await server.db.protocol_registry.insert_one({
            "protocol_id": PROTOCOL,
            "ctri_number": "CTRI/2026/07/123456",
            "title": "Registry-backed protocol",
            "phase": "Phase III",
            "indications": ["Diabetes", "Hypertension"],
            "drug": "Drug X",
            "duration": "18 months",
            "target_enrollment": 100,
            "total_visits": 18,
            "status": "active",
        })
        async with client() as cli:
            found = await cli.get(
                f"/api/protocols/lookup/{PROTOCOL.lower()}", headers=headers)
            found_query = await cli.get(
                "/api/protocols/lookup", headers=headers,
                params={"protocol_id": PROTOCOL.lower()})
            missing = await cli.get(
                f"/api/protocols/lookup/MISSING-{RUN_ID}", headers=headers)
        assert found.status_code == 200, found.text
        assert found_query.status_code == 200, found_query.text
        assert found_query.json() == found.json()
        assert found.json()["found"] is True
        assert found.json()["source"] == "registry"
        assert found.json()["details"]["indications"] == [
            "Diabetes", "Hypertension"]
        assert found.json()["details"]["total_visits"] == 18
        assert missing.status_code == 200, missing.text
        assert missing.json() == {
            "found": False,
            "protocol_id": f"MISSING-{RUN_ID}",
            "source": None,
            "details": None,
            "existing": None,
        }
    run(exercise())


def test_precreation_extraction_reports_the_engine_is_unavailable(headers, monkeypatch):
    """With no extraction provider configured, a valid upload must get a
    clear 503 so the sponsor falls back to manual entry."""
    monkeypatch.delenv("UCTSM_EXTRACTION_PROVIDER", raising=False)
    # Identity verification needs no provider and runs first, so the document must
    # be readable (a corrupt PDF is a 400, not "extraction unavailable").
    from app.extraction import documents
    from app.extraction.contracts import DocumentPage
    monkeypatch.setattr(documents, "pages_from_pdf", lambda data: [DocumentPage(
        page_number=1, text="PROTOCOL\nProtocol Number: PRE-1\nA study.")])

    async def exercise():
        async with client() as cli:
            response = await cli.post(
                "/api/protocols/extract",
                headers=headers,
                files={"file": ("protocol.pdf", b"%PDF-test", "application/pdf")},
            )
        assert response.status_code == 503, response.text
        assert "manually" in response.json()["detail"]
    run(exercise())


def test_create_trial_persists_all_add_trial_fields(headers):
    async def exercise():
        async with client() as cli:
            response = await cli.post("/api/trials", headers=headers, json={
                "title": "Complete Add Trial",
                "protocol_id": f"NEW-{RUN_ID}",
                "phase": "Phase IV",
                "condition": "Cardiology, Hypertension",
                "indications": ["Cardiology", "Hypertension"],
                "drug": "Study Drug Z",
                "duration": "24 months",
                "target_enrollment": 140,
                "total_visits": 20,
                "ctri_number": "CTRI/2026/07/999999",
                "status": "completed",
                "recruitment_status": "closed",
            })
        assert response.status_code == 200, response.text
        trial = response.json()
        TRIAL_IDS.append(trial["id"])
        assert trial["sponsor_name"] == ORG
        assert trial["indications"] == ["Cardiology", "Hypertension"]
        assert trial["drug"] == "Study Drug Z"
        assert trial["duration"] == "24 months"
        assert trial["target_enrollment"] == 140
        assert trial["total_visits"] == 20
        assert trial["ctri_number"] == "CTRI/2026/07/999999"
        assert trial["status"] == "completed"
    run(exercise())


def test_site_trial_creation_is_for_its_administrator(site_headers):
    async def exercise():
        payload = {
            "title": "Delegated Site Trial",
            "protocol_id": f"SITE-{RUN_ID}",
            "phase": "Phase II",
            "condition": "Cardiology",
            "sponsor_name": "Investigator Initiated",
        }
        async with client() as cli:
            organization = await server.db.organizations.find_one(
                {"name": SITE_ORG}, {"_id": 0})
            site_user = await server.db.users.find_one(
                {"email": f"protocol-site-{RUN_ID}@example.com"}, {"_id": 0})
            await server.db.users.update_one(
                {"id": site_user["id"]}, {"$set": {"org_admin": False}})
            non_admin = await cli.post(
                "/api/trials", headers=site_headers, json=payload)
            assert non_admin.status_code == 403, non_admin.text
            assert "administrator" in non_admin.json()["detail"].lower()
            await server.db.users.update_one(
                {"id": site_user["id"]}, {"$set": {"org_admin": True}})
            # An administrator who is not a PI or CRC says who works on the trial; without that nobody could open it.
            nobody = await cli.post(
                "/api/trials", headers=site_headers, json=payload)
            assert nobody.status_code == 422, nobody.text
            assert not await server.db.trials.find_one({"protocol_id": payload["protocol_id"]})
            pi_id = str(uuid.uuid4())
            USER_IDS.append(pi_id)
            await server.db.users.insert_one({
                "id": pi_id, "email": f"protocol-pi-{RUN_ID}@example.com", "full_name": "Site PI",
                "role": "pi", "organization": SITE_ORG, "status": "active", "org_admin": False})
            allowed = await cli.post(
                "/api/trials", headers=site_headers, json={**payload, "team": [pi_id]})
        assert allowed.status_code == 200, allowed.text
        trial = allowed.json()
        TRIAL_IDS.append(trial["id"])
        assert trial["owning_organization_id"] == organization["id"]
        assert trial["owning_organization_name"] == SITE_ORG
        audit = await server.db.audit_logs.find_one({
            "action": "trial.create", "target_id": trial["id"]})
        assert audit, "trial creation must be audited"
    run(exercise())
