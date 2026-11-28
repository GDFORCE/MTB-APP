"""A flow-map trial end to end on a real database: save and approve the drawn map, enrol a patient through the real
invitation and registration (OTP wizard), list them, record what happened, and read the schedule as staff, sponsor
and the patient.

Runs the real ``server.app`` on the LOCAL MongoDB replica set only (it refuses a remote cluster). No model is called:
the drawn map is the cycles example placed in the upload work folder the way a finished analysis leaves it, and the
analysis endpoint is only checked for refusing to start without an AI key. Everything created is tagged with this
run's id and deleted at the end.

    set MONGO_URL=mongodb://127.0.0.1:27017/?replicaSet=rs0 & set DB_NAME=mtb_flowmap_e2e
    python -m pytest -q -p no:cacheprovider tests/test_flowmap_e2e.py

Dates (worked out by hand from the example): Cycle 1 Day 1 on Mon 5 Jan 2026, 21-day cycles, so Cycle 2 Day 1 is
5 Jan + 21 = Mon 26 Jan, each ±2 days."""

from __future__ import annotations

import asyncio
import hashlib
import json
import os
import uuid
from pathlib import Path

import httpx
import pytest

import server  # noqa: I001 - server first: it imports the route modules at its end

if not any(host in os.environ.get("MONGO_URL", "") for host in ("127.0.0.1", "localhost")):
    pytest.skip("runs only against the local MongoDB replica set (set MONGO_URL)", allow_module_level=True)

RUN = uuid.uuid4().hex[:8]
LOOP = asyncio.new_event_loop()
EXAMPLE = Path(__file__).resolve().parents[1] / "app" / "flowmap" / "examples" / "cycles_toxicity.map.json"
PASSWORD = "Password1!"
J: dict = {}
CREATED: dict[str, list] = {"users": [], "trials": [], "orgs": []}
OTP: list = []


def run(coro):
    return LOOP.run_until_complete(coro)


def call(method, path, who=None, **kwargs):
    headers = {"Authorization": f"Bearer {J[who]['token']}"} if who else {}

    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://testserver") as cli:
            return await cli.request(method, path, headers=headers, timeout=120, **kwargs)
    return run(go())


def ok(response, status=200):
    assert response.status_code == status, f"{response.status_code}: {response.text[:1500]}"
    return response.json()


@pytest.fixture(scope="module", autouse=True)
def world(tmp_path_factory):
    patch = pytest.MonkeyPatch()
    work = tmp_path_factory.mktemp("flowmap-work")
    patch.setenv("FLOWMAP_WORK_DIR", str(work))
    patch.setenv("FLOWMAP_UPLOAD", "1")
    patch.delenv("UCTSM_AUTHORITATIVE", raising=False)

    async def capture(channel, target, code, **_):
        OTP.append((target, code))

    async def no_throttle(*_args, **_kwargs):
        return None

    patch.setattr(server, "_deliver_otp", capture)
    patch.setattr(server, "_enforce_rate_limit", no_throttle)
    sponsor_org, site_org = f"FM E2E Sponsor {RUN}", f"FM E2E Site {RUN}"
    for who, role, org in (("sponsor", "sponsor", sponsor_org), ("pi", "pi", site_org), ("crc", "crc", site_org),
                           ("other_pi", "pi", f"FM E2E Elsewhere {RUN}")):
        body = ok(call("POST", "/api/auth/register", json={
            "email": f"fm-e2e-{RUN}-{who.replace('_', '-')}@example.com", "password": PASSWORD,
            "full_name": f"FM E2E {who} {RUN}", "role": role, "organization": org}))
        J[who] = {"token": body["access_token"], "id": body["user"]["id"], "email": body["user"]["email"]}
        CREATED["users"].append(body["user"]["id"])
        CREATED["orgs"].append(org)

    async def trials():
        tid = f"fm-e2e-{RUN}"
        await server.db.trials.insert_one({"id": tid, "title": f"FM E2E {RUN}", "protocol_id": "SYNTHETIC-CYCLES",
                                           "created_by": J["sponsor"]["id"], "sponsor_name": sponsor_org,
                                           "created_at": server.now()})
        CREATED["trials"].append(tid)
        J["trial"] = tid
        for who in ("pi", "crc"):
            await server.db.invitations.insert_one({"id": f"fm-e2e-team-{RUN}-{who}", "trial_id": tid, "status": "accepted",
                                                    "email": J[who]["email"], "role": who, "created_at": server.now()})
    run(trials())
    # A finished analysis, as the upload leaves it: the PDF's folder, its drawn map and who uploaded it.
    data = EXAMPLE.read_bytes()
    sha = hashlib.sha256(data + RUN.encode()).hexdigest()
    folder = work / sha / "step1" / "flowmap"
    folder.mkdir(parents=True)
    (folder / "map.json").write_bytes(data)
    (work / sha / "uploaders.json").write_text(json.dumps([J["sponsor"]["id"]]), encoding="utf-8")
    J["sha"] = sha
    yield
    patch.undo()

    async def clean():
        trials = CREATED["trials"]
        users = CREATED["users"] + [p["user_id"] async for p in server.db.patients.find({"trial_id": {"$in": trials}},
                                                                                         {"_id": 0, "user_id": 1})
                                    if p.get("user_id")]
        for name, query in (("patients", {"trial_id": {"$in": trials}}), ("invitations", {"trial_id": {"$in": trials}}),
                            ("visit_instances", {"trial_id": {"$in": trials}}),
                            ("trial_flowmaps", {"trial_id": {"$in": trials}}),
                            ("trial_flowmap_history", {"trial_id": {"$in": trials}}),
                            ("trial_flowmap_study", {"trial_id": {"$in": trials}}),
                            ("notifications", {"trial_id": {"$in": trials}}), ("trials", {"id": {"$in": trials}}),
                            ("audit_logs", {"user_id": {"$in": users}}), ("audit_logs", {"trial_id": {"$in": trials}}),
                            ("refresh_tokens", {"user_id": {"$in": users}}), ("users", {"id": {"$in": users}}),
                            ("organizations", {"name": {"$in": CREATED["orgs"]}})):
            await server.db[name].delete_many(query)
    run(clean())


def test_1_the_analysis_refuses_to_start_without_an_ai_key(monkeypatch):
    monkeypatch.delenv("OPENAI_API_KEY", raising=False)
    refused = call("POST", "/api/flowmap/analyze", "sponsor", files={"file": ("p.pdf", b"%PDF-1.4 x", "application/pdf")})
    assert refused.status_code == 503 and "OPENAI_API_KEY" in refused.json()["detail"]["message"]
    readiness = ok(call("GET", "/api/flowmap/readiness", "sponsor"))
    assert readiness["ready"] is False and "OPENAI_API_KEY" not in json.dumps(readiness).replace("OPENAI_API_KEY is", "")


def test_2_a_draft_cannot_enrol_and_the_approved_map_can():
    trial = J["trial"]
    ok(call("PUT", f"/api/trials/{trial}/flowmap", "sponsor", json={"fileSha256": J["sha"], "action": "draft",
                                                                    "expectedVersion": 0}))
    assert "draft" in ok(call("GET", f"/api/trials/{trial}/flowmap/enrolment", "crc"))["problem"]
    refused = call("POST", "/api/patients/invite", "crc", json={
        "full_name": "Synthetic FM-1", "phone": "+12025550101", "trial_id": trial, "flowmap": {"record": {}},
        "flowmap_version": 1})
    assert refused.status_code == 409 and "draft" in refused.json()["detail"]
    approved = ok(call("POST", f"/api/trials/{trial}/flowmap/approve", "sponsor", json={"expectedVersion": 1}))
    assert (approved["version"], approved["status"]) == (2, "approved")
    assert ok(call("GET", f"/api/trials/{trial}/flowmap/enrolment", "crc"))["problem"] is None
    assert call("GET", f"/api/trials/{trial}/flowmap/enrolment", "other_pi").status_code == 403


def test_3_enrol_through_the_invitation_and_registration():
    trial = J["trial"]
    c1d1 = {"id": f"e-{RUN}", "input": "c1d1", "dates": {"effective": "2026-01-05"}, "fields": {}}
    preview = ok(call("POST", f"/api/trials/{trial}/flowmap/preview", "crc",
                      json={"record": {"entries": [c1d1]}, "asOf": "2026-01-04"}))
    assert {o["key"]: o["target"] for o in preview["schedule"]["occurrences"]}["dose#c2"] == "2026-01-26"
    stale = call("POST", "/api/patients/invite", "crc", json={
        "full_name": "Synthetic FM-1", "phone": "+12025550101", "trial_id": trial,
        "flowmap": {"record": {"entries": [c1d1]}}, "flowmap_version": 1})
    assert stale.status_code == 409 and "has changed" in stale.json()["detail"]
    phone = f"+1202{int(uuid.uuid4().int % 10_000_000):07d}"
    invite = ok(call("POST", "/api/patients/invite", "crc", json={
        "full_name": "Synthetic FM-1", "phone": phone, "trial_id": trial, "subject_id": f"FM-{RUN}", "pi_id": J["pi"]["id"],
        "flowmap": {"record": {"entries": [c1d1]}, "site": {}}, "flowmap_version": 2}))
    stored = run(server.db.invitations.find_one({"id": invite["id"]}, {"_id": 0}))["patient_data"]
    assert stored["flowmap_version"] == 2 and stored["flowmap"]["record"]["entries"][0]["recorded"]["role"] == "crc"
    OTP.clear()
    started = ok(call("POST", "/api/auth/register/start", json={
        "full_name": "Synthetic FM-1", "role": "patient", "phone": phone, "invite_token": invite["token"],
        "profile": {"dob": "1960-01-01", "gender": "Female"}}))
    registration = started["registration_id"]
    [(_, code)] = OTP
    ok(call("POST", "/api/auth/register/verify", json={"registration_id": registration, "phone_otp": code}))
    ok(call("POST", "/api/auth/register/security-questions", json={"registration_id": registration, "security_questions": [
        {"question": "Question one?", "answer": "First answer"}, {"question": "Question two?", "answer": "Second answer"},
        {"question": "Question three?", "answer": "Third answer"}]}))
    session = ok(call("POST", "/api/auth/register/complete", json={"registration_id": registration, "password": PASSWORD}))
    patient = run(server.db.patients.find_one({"trial_id": trial, "subject_id": f"FM-{RUN}"}, {"_id": 0}))
    assert patient["flowmap_version"] == 2 and patient["flowmap_revision"] == 0
    assert run(server.db.visit_instances.count_documents({"patient_id": patient["id"]})) == 0
    J["patient"] = {"token": session["access_token"], "id": patient["user_id"]}
    J["pid"] = patient["id"]


def test_4_staff_list_record_and_read_the_schedule():
    pid = J["pid"]
    listed = {p["id"]: p for p in ok(call("GET", "/api/patients", "crc"))}
    assert listed[pid]["flowmap_schedule"] is True and listed[pid]["next_visit"]
    view = ok(call("GET", f"/api/patients/{pid}/flowmap", "crc", params={"asOf": "2026-01-20"}))
    occ = {o["key"]: o for o in view["schedule"]["occurrences"]}
    assert occ["dose#c1"]["status"] == "overdue" and view["patient"]["full_name"] == "Synthetic FM-1"
    record = view["record"]
    record["steps"] = [{"key": "dose#c1", "status": "done", "date": "2026-01-06T09:15"}]
    saved = ok(call("PUT", f"/api/patients/{pid}/flowmap", "crc", params={"asOf": "2026-01-20"},
                    json={"record": record, "site": {}, "revision": 0}))
    assert saved["revision"] == 1
    assert {o["key"]: o["status"] for o in saved["schedule"]["occurrences"]}["dose#c1"] == "done"
    assert call("PUT", f"/api/patients/{pid}/flowmap", "crc", json={"record": record, "site": {}, "revision": 0}).status_code == 409
    assert call("GET", f"/api/patients/{pid}/flowmap", "other_pi").status_code == 403
    sponsor_view = ok(call("GET", f"/api/patients/{pid}/flowmap", "sponsor"))
    assert "full_name" not in sponsor_view["patient"]
    subjects = ok(call("GET", f"/api/sponsor/trials/{J['trial']}/subjects", "sponsor"))
    rows = subjects.get("subjects", subjects) if isinstance(subjects, dict) else subjects
    mine = next(s for s in rows if s["id"] == pid)
    assert mine["flowmap_schedule"] is True and mine["current_visit"]


def test_5_the_patient_reads_their_own_schedule():
    mine = ok(call("GET", "/api/me/flowmap", "patient", params={"asOf": "2026-01-20"}))
    assert "record" not in mine and mine["patient"]["id"] == J["pid"]
    assert {o["key"]: o["status"] for o in mine["schedule"]["occurrences"]}["dose#c1"] == "done"
    assert call("PUT", f"/api/patients/{J['pid']}/flowmap", "patient", json={"record": {}, "site": {}, "revision": 1}).status_code == 403
