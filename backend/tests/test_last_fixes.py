"""The rest of the whole-app check of 24 December 2026: patients of someone who leaves (4, 19, 22), archived trials (7),
lists for hospital and SMO administrators (13), the same protocol twice (33), and the MTB admin pages (16, 17, 40, 43, 66)."""
import asyncio
import sys
import uuid
from datetime import timedelta
from pathlib import Path

import httpx
import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import server  # noqa: E402

LOOP, db, KEEP = asyncio.new_event_loop(), server.db, []


def run(coro):
    return LOOP.run_until_complete(coro)


def call(method, path, who, ok=200, **kw):
    async def go():
        async with httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url="http://t") as client:
            return await client.request(method, f"/api{path}", headers={
                "Authorization": f"Bearer {server.make_token(who['id'], who['role'], 'access')}"}, **kw)
    r = run(go())
    assert r.status_code == ok, r.text
    return r.json()


def add(table, **row):
    row = {"id": str(uuid.uuid4()), "created_at": server.now(), **row}
    run(db[table].insert_one(dict(row)))
    KEEP.append((table, row["id"]))
    return row


def one(table, row):
    return run(db[table].find_one({"id": row["id"]}))


@pytest.fixture()
def w():
    """Care Hospital with an administrator, two PIs and two coordinators; a trial; two patients of one coordinator."""
    tag = uuid.uuid4().hex[:8]
    org = add("organizations", name=f"Care {tag}", type="site")

    def person(name, role, admin=False, where=org["name"]):
        return add("users", full_name=name, role=role, organization=where, org_admin=admin, status="Active", phone="",
                   email=f"{uuid.uuid4().hex}@example.com")
    people = {"admin": person("Asha Admin", "site", True), "pi": person("Meera Rao", "pi"), "pi2": person("Anil Das", "pi", True),
              "crc": person("Ravi Kumar", "crc"), "crc2": person("Sita Devi", "crc"), "mtb": person("Mtb Admin", "admin", where="MTB"),
              "mtb2": person("Second Admin", "admin", where="MTB"), "sponsor": person("Sun Sponsor", "sponsor", True, f"Sun {tag}")}
    add("organizations", name=f"Sun {tag}", type="sponsor")
    trial = add("trials", title="Heart tablet", protocol_id=f"CARDIO-{tag}", created_by=people["pi"]["id"], status="active", sponsor_name="")
    patients = [add("patients", trial_id=trial["id"], pi_id=people["pi"]["id"], crc_id=people["crc"]["id"], user_id=str(uuid.uuid4()),
                    created_by=people["pi"]["id"], full_name=f"Secret Patient{i}", avatar_initials="SP", subject_id=f"S-{i}-{tag}") for i in (1, 2)]
    yield {**people, "org": org, "trial": trial, "patients": patients, "tag": tag}
    for table, row in KEEP:
        run(db[table].delete_one({"id": row}))
    KEEP.clear()


def test_someone_who_leaves_gives_their_patients_to_a_colleague(w):
    base, waiting = f"/org/{w['org']['id']}/members", add("invitations", role="patient", status="pending", token=uuid.uuid4().hex,
                                                          trial_id=w["trial"]["id"], patient_data={"crc_id": w["crc"]["id"]})
    rows = {m["id"]: m for m in call("GET", base, w["admin"])}
    assert (rows[w["crc"]["id"]]["patients"], rows[w["crc2"]["id"]]["patients"]) == (2, 0)
    asked = call("GET", f"{base}/{w['crc']['id']}/handover", w["admin"])
    assert (asked["patients"], asked["waiting"], [[c["name"] for c in g["people"]] for g in asked["groups"]]) == (2, 1, [["Sita Devi"]])
    # patients never stay with somebody whose role changed
    assert "still looks after patients" in call("PATCH", f"/team/{w['crc']['id']}", w["admin"], 409, json={"role": "pi"})["detail"]
    # nothing happens until somebody is chosen, and it must be a coordinator of this hospital
    said = call("DELETE", f"{base}/{w['crc']['id']}", w["admin"], 409)["detail"]
    assert "Choose the coordinator who takes over 2 patients and 1 waiting invitation." in said
    call("DELETE", f"{base}/{w['crc']['id']}?successor_id={w['pi2']['id']}", w["admin"], 409)
    assert one("users", w["crc"])["status"] == "Active" and one("patients", w["patients"][0])["crc_id"] == w["crc"]["id"]
    done = call("DELETE", f"{base}/{w['crc']['id']}?successor_id={w['crc2']['id']}", w["admin"])
    assert (done["moved"], done["to"]) == (2, "Sita Devi") and one("users", w["crc"])["status"] == "Deactivated"
    assert {one("patients", p)["crc_id"] for p in w["patients"]} == {w["crc2"]["id"]}
    assert one("invitations", waiting)["patient_data"]["crc_id"] == w["crc2"]["id"]
    # the new coordinator and both patients are told, and each patient's history says who changed it
    assert run(db.notifications.find_one({"user_id": w["crc2"]["id"], "title": "Patients given to you"}))
    assert all(run(db.notifications.find_one({"user_id": p["user_id"], "title": "Your study contact has changed"})) for p in w["patients"])
    row = run(db.audit_logs.find_one({"action": "patient.staff_change", "patient_id": w["patients"][0]["id"]}))
    assert "Ravi Kumar" in row["detail"] and "Secret" not in str(row)


def test_the_last_pi_cannot_leave_patients_behind_and_old_ones_can_still_be_moved(w):
    base = f"/org/{w['org']['id']}/members"
    # another administrator can be deactivated too (no. 22)
    call("DELETE", f"{base}/{w['pi2']['id']}", w["admin"])
    assert "There is no other PI to take over" in call("DELETE", f"{base}/{w['pi']['id']}", w["admin"], 409)["detail"]
    # someone who left before this was built still holds patients: they move from the list of former members
    run(db.users.update_one({"id": w["crc"]["id"]}, {"$set": {"status": "Deactivated"}}))
    assert call("POST", f"{base}/{w['crc']['id']}/handover", w["admin"], json={"successor_id": w["crc2"]["id"]})["moved"] == 2
    # the last coordinator may leave: the PI looks after the patients until another one joins
    call("DELETE", f"{base}/{w['crc2']['id']}", w["admin"])
    assert one("patients", w["patients"][0])["crc_id"] is None


def test_an_archived_trial_is_read_only_until_it_comes_back(w):
    trial, patient = w["trial"]["id"], w["patients"][0]["id"]
    new = {"full_name": "Asha Rao", "phone": "+9198" + str(uuid.uuid4().int)[:8], "trial_id": trial, "subject_id": f"N-{w['tag']}"}
    run(db.trials.update_one({"id": trial}, {"$set": {"archived": True}}))
    for method, path, body in (("POST", "/patients/invite", new), ("PATCH", f"/trials/{trial}", {"title": "Changed"}),
                               ("PUT", f"/patients/{patient}/brief", {"record": {}, "revision": 1})):
        assert "archived" in call(method, path, w["pi"], 409, json=body)["detail"], path
    assert one("trials", w["trial"])["title"] == "Heart tablet"
    assert call("GET", f"/trials/{trial}", w["pi"])["archived"] is True
    assert len(call("GET", "/patients", w["pi"])) == 2
    run(db.trials.update_one({"id": trial}, {"$set": {"archived": False}}))
    call("PATCH", f"/trials/{trial}", w["pi"], json={"title": "Changed"})
    KEEP.append(("invitations", call("POST", "/patients/invite", w["pi"], json=new).get("id")))


def test_a_hospital_administrator_sees_its_patients_without_names(w):
    rows = call("GET", "/patients", w["admin"])
    assert {r["subject_id"] for r in rows} == {p["subject_id"] for p in w["patients"]}
    assert "Secret" not in str(rows)
    day = server.now().date()
    seen = call("GET", f"/calendar/team?from={day - timedelta(days=20)}&to={day + timedelta(days=20)}", w["admin"])
    assert "Secret" not in str(seen)


def test_the_same_protocol_is_added_twice_only_on_purpose(w):
    body = {"title": "Again", "protocol_id": w["trial"]["protocol_id"].lower(), "phase": "Phase 2", "condition": "Heart"}
    found = call("GET", f"/protocols/lookup/{body['protocol_id']}", w["pi"])["existing"]
    assert (found["id"], found["title"]) == (w["trial"]["id"], "Heart tablet")
    assert "already has" in call("POST", "/trials", w["pi"], 409, json=body)["detail"]
    twice = call("POST", "/trials", w["pi"], json={**body, "allow_duplicate": True})
    KEEP.append(("trials", twice["id"]))
    assert "allow_duplicate" not in one("trials", twice)
    # another organization's trial is never mentioned
    assert call("GET", f"/protocols/lookup/{body['protocol_id']}", w["sponsor"])["existing"] is None


def test_a_row_of_the_site_file_is_explained_in_plain_words(w):
    run(db.trials.update_one({"id": w["trial"]["id"]}, {"$set": {"created_by": w["sponsor"]["id"], "sponsor_name": w["sponsor"]["organization"]}}))
    table = "name,pi_name,pi_email,address,city\nNorth Clinic,Kiran Das,not-an-email,Main Road,Pune\n"
    out = str(call("POST", f"/sponsor/trials/{w['trial']['id']}/sites/import", w["sponsor"], files={"file": ("s.csv", table, "text/csv")}))
    assert "is not a real email address" in out and "value_error" not in out and "pydantic" not in out


def test_a_message_is_picked_from_a_list_and_a_waiting_one_can_be_cancelled(w):
    names = lambda kind, q: [r["label"] for r in call("GET", f"/admin/messages/targets?kind={kind}&q={q}", w["mtb"])]  # noqa: E731
    assert names("org", w["tag"]) == [f"Care {w['tag']}", f"Sun {w['tag']}"] and names("site", w["tag"]) == [f"Care {w['tag']}"]
    assert names("trial", w["trial"]["protocol_id"]) == [w["trial"]["protocol_id"]] and names("user", w["crc"]["email"]) == ["Ravi Kumar"]
    assert names("user", "(") == []                                   # typed characters are never a search pattern
    message = {"subject": "Hello", "body": "Hello", "type": "general"}
    said = call("POST", "/admin/messages", w["mtb"], 400, json={**message, "target": "org:Nobody here"})["detail"]
    assert "Nobody matches" in said
    later = (server.now() + timedelta(days=1)).isoformat()
    sent = call("POST", "/admin/messages", w["mtb"], json={**message, "target": f"user:{w['crc']['id']}", "scheduleAt": later})
    KEEP.append(("broadcast_messages", sent["id"]))
    assert call("POST", f"/admin/messages/{sent['id']}/cancel", w["mtb"])["status"] == "cancelled"
    call("POST", f"/admin/messages/{sent['id']}/cancel", w["mtb"], 409)
    import admin_routes
    run(db.broadcast_messages.update_one({"id": sent["id"]}, {"$set": {"scheduleAt": server.now() - timedelta(minutes=5)}}))
    assert run(admin_routes.deliver_due_broadcasts(sent["id"])) == 0
    assert [m["status"] for m in call("GET", "/admin/messages", w["mtb"]) if m["id"] == sent["id"]] == ["cancelled"]


def test_a_note_uses_the_question_and_never_its_code_name():
    import brief_service
    plain = brief_service._plain_names({"inputs": [{"id": "baseline_date", "type": "date"}]})
    assert plain("Counted from baseline_date.") == "Counted from Baseline date."
    assert plain("old_baseline_date stays") == "old_baseline_date stays"


def test_only_organizations_of_one_type_can_be_merged(w):
    sun = run(db.organizations.find_one({"name": f"Sun {w['tag']}"}))
    said = call("POST", f"/admin/organizations/{w['org']['id']}/merge", w["mtb"], 400,
                json={"target_org_id": sun["id"], "justification": "Same organization twice"})["detail"]
    assert "same type" in said and one("organizations", w["org"]).get("status") != "merged"


def test_emergency_access_is_found_again_and_shows_the_names(w):
    ask = {"reason_category": "patient_safety", "reason_text": "A patient is in danger", "trial_id": w["trial"]["id"]}
    now = lambda who="mtb": call("GET", "/admin/emergency/current", w[who])  # noqa: E731
    assert now() == {"request": None, "session": None}
    first = call("POST", "/admin/emergency/requests", w["mtb"], json=ask)
    assert now()["request"]["id"] == first["id"] and now("mtb2")["request"] is None
    call("POST", f"/admin/emergency/requests/{first['id']}/cancel", w["mtb2"], 403)
    call("POST", f"/admin/emergency/requests/{first['id']}/cancel", w["mtb"])
    call("POST", f"/admin/emergency/requests/{first['id']}/approve", w["mtb2"], 400)
    second = call("POST", "/admin/emergency/requests", w["mtb"], json=ask)
    call("POST", f"/admin/emergency/requests/{second['id']}/approve", w["mtb2"])
    running = now()
    assert running["session"]["status"] == "active" and running["request"]["id"] == second["id"]
    seen = lambda who: call("GET", f"/admin/trials/{w['trial']['id']}", w[who])  # noqa: E731
    assert {s["full_name"] for s in seen("mtb")["subjects"]} == {"Secret Patient1", "Secret Patient2"}
    assert "Secret" not in str(seen("mtb2"))
    call("POST", f"/admin/emergency/sessions/{running['session']['id']}/end", w["mtb"])
    assert now()["session"] is None and "Secret" not in str(seen("mtb"))
