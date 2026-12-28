"""The small problems of the profile audit whose fix changes no screen (2026-12-27). The phone's own part is in
frontend/tests/sign-outs.test.ts."""
import json
import sys
import uuid
from datetime import timedelta
from io import BytesIO
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import server  # noqa: E402
import admin_routes  # noqa: E402  (server loads it)
import brief_service  # noqa: E402
import otp_service  # noqa: E402
from test_archived_and_site_numbers import archive, get, name, org, patient, site, someone, trial  # noqa: E402
from test_access_fixes import mail  # noqa: E402,F401
from test_audit_trail import auth  # noqa: E402
from test_registration_fixes import client, run  # noqa: E402
from test_right_numbers import BRIEF  # noqa: E402

db = server.db
NOBODY = {"name": ""}
PDF = b"%PDF-1.4\n1 0 obj<</Type/Catalog>>endobj\ntrailer<</Root 1 0 R>>\n%%EOF"


async def call(who, method, path, status=200, **more):
    async with client() as cli:
        r = await cli.request(method, f"/api{path}", headers=auth(who), **more)
    assert r.status_code == status, (path, r.status_code, r.text)
    return r.json() if "json" in r.headers.get("content-type", "") else r


async def notices(who, word=""):
    rows = await db.notifications.find({"user_id": who["id"], "withdrawn": {"$ne": True}}).to_list(None)
    return [n for n in rows if word in n["title"]]


async def rows_of(action, target):
    return await db.audit_logs.find({"action": action, "target_id": target}).sort("created_at", -1).to_list(None)


async def network():
    pharma, care = await org("Pharma", "sponsor"), await org("Care", "site")
    boss = await someone("sponsor", pharma, "Boss", org_admin=True)
    return pharma, care, boss, await someone("pi", care, "Pi")


def test_an_emptied_trial_field_is_really_emptied():        # 18
    async def flow():
        pharma, _, boss, _ = await network()
        study = await trial(boss, pharma["name"], target_enrollment=40, duration="2 years", recruitment_status="recruiting")
        path = f"/org/{pharma['id']}/trials/{study['id']}"
        got = await call(boss, "PATCH", path, json={"title": "Study", "status": None, "duration": "", "target_enrollment": None})
        assert (got["title"], got["status"], got["duration"], got["target_enrollment"]) == ("Study", "active", "", None)
        assert got["recruitment_status"] == "recruiting"
        await call(boss, "PATCH", path, json={"title": "Study", "duration": "", "target_enrollment": None})
        assert len(await rows_of("org.trial_edit", study["id"])) == 1        # nothing changed: nothing written
        await call(boss, "PATCH", path, 400, json={})
        await db.trials.update_one({"id": study["id"]}, {"$set": {"target_enrollment": 40}})
        await call(boss, "PATCH", f"/trials/{study['id']}", json={"title": "Study", "target_enrollment": None})
        assert (await db.trials.find_one({"id": study["id"]}))["target_enrollment"] is None
    run(flow())


def test_an_archived_trial_takes_no_files_and_offers_nothing():      # 19, 193, 211, 97
    async def flow():
        pharma, care, boss, pi = await network()
        study, called = await trial(boss, pharma["name"]), name("Site")
        await site(pharma, study, pi, called)
        send = {"files": {"file": ("a.pdf", PDF, "application/pdf")}, "data": {"scope_type": "trial", "scope_id": study["id"]}}
        await call(boss, "POST", "/files", **send)

        async def shown():
            return [s for s in (await get(boss, "/sponsor/dashboard"))["sites"] if s["name"] == called][0]
        assert (await shown())["status"] == "active"
        assert (await get(boss, f"/trials/{study['id']}/brief"))["canEdit"] is True
        await archive(study)
        await call(boss, "POST", "/files", 409, **send)
        assert (await shown())["status"] == "archived" and '"can_change_site": true' not in json.dumps(await shown(), default=str)
        assert (await get(boss, f"/trials/{study['id']}/brief"))["canEdit"] is False

        # The team of an archived trial stays as it is until the trial is brought back.
        head, mate = await someone("pi", care, "Head", org_admin=True), await someone("pi", care, "Mate")
        own = await trial(head, care["name"])
        await call(head, "POST", f"/trials/{own['id']}/team", json={"people": [mate["id"]]})
        await archive(own)
        await call(head, "POST", f"/trials/{own['id']}/team", 409, json={"people": [pi["id"]]})
        await call(head, "DELETE", f"/trials/{own['id']}/team/{mate['id']}", 409)
    run(flow())


def test_only_the_uploader_is_offered_to_finish_the_schedule(tmp_path, monkeypatch):      # 17
    async def flow():
        monkeypatch.setenv("BRIEF_WORK_DIR", str(tmp_path))
        pharma, _, boss, _ = await network()
        mate, sha = await someone("sponsor", pharma, "Mate"), "a" * 64
        study = await trial(boss, pharma["name"])
        await call(boss, "POST", f"/trials/{study['id']}/team", json={"people": [mate["id"]]})        # a member needs the trial given
        await db.trial_briefs.update_one({"trial_id": study["id"]}, {"$set": {"file_sha256": sha, "template": {"code": None}}})
        (tmp_path / sha).mkdir()
        (tmp_path / sha / "uploaders.json").write_text(json.dumps([boss["id"]]), encoding="utf-8")
        for who, may in ((boss, True), (mate, False)):
            got = await get(who, f"/trials/{study['id']}/brief")
            assert (got["canEdit"], got["canFinish"]) == (True, may)
    run(flow())


def test_one_hospital_is_one_site_however_it_is_typed(mail):      # 46, 59, 235, 363
    async def flow():
        pharma, care, boss, pi = await network()
        study, called = await trial(boss, pharma["name"], target_enrollment=20), name("Apollo Hospital")
        crc = await someone("crc", care, "Crc")
        add = {"pi_name": pi["full_name"], "pi_email": pi["email"], "pi_confirmed": True}
        for typed in (called, f" {called.upper().replace(' ', '  ')} "):
            await call(boss, "POST", f"/sponsor/trials/{study['id']}/sites", json={"name": typed, **add})
        assert await db.org_sites.count_documents({"org_id": pharma["id"]}) == 1
        [shown] = (await get(boss, "/sponsor/dashboard"))["sites"]
        assert shown["target_enrollment"] is None                          # never the trial's 20
        look = await get(boss, "/sponsor/pi-lookup", email=crc["email"])
        assert (look["found"], look["taken"]) == (False, True) and "not a PI" in look["message"]
        look = await get(boss, "/sponsor/pi-lookup", email=f"{uuid.uuid4().hex}@example.com")
        assert (look["found"], look["taken"]) == (False, False)

        smo = await org("Smo", "smo")
        head, clinic = await someone("smo", smo, "Head", org_admin=True), name("Clinic")
        path = f"/org/{smo['id']}/sites"
        assert (await call(head, "POST", path, json={"name": f"  {clinic} "}))["name"] == clinic
        for refused in (clinic.upper().replace(" ", "  "), "   ", "smo  office"):
            await call(head, "POST", path, 400, json={"name": refused})
    run(flow())


def test_a_pi_who_loses_a_trial_is_told(mail):      # 49
    async def flow():
        pharma, _, boss, pi = await network()
        study, called = await trial(boss, pharma["name"]), name("Site")
        add = {"name": called, "pi_name": pi["full_name"], "pi_email": pi["email"], "pi_confirmed": True}
        await call(boss, "POST", f"/sponsor/trials/{study['id']}/sites", json=add)
        place = await db.org_sites.find_one({"org_id": pharma["id"], "name": called})
        assert len(await notices(pi, "Added to trial")) == 1
        await call(boss, "DELETE", f"/sponsor/trials/{study['id']}/sites/{place['id']}")
        assert len(await notices(pi, "Hospital removed")) == 1 and not await notices(pi, "Added to trial")
        await call(boss, "POST", f"/sponsor/trials/{study['id']}/sites", json=add)
        assert len(await notices(pi, "Added to trial")) == 1
    run(flow())


def test_who_is_on_a_trials_team_and_in_the_member_list():      # 95, 118, 393, 394, 398
    async def flow():
        pharma, care, boss, pi = await network()
        colleague = await someone("sponsor", pharma, "Second", org_admin=True)
        crc2 = await someone("crc", care, "Crc")
        study = await trial(boss, pharma["name"])
        await site(pharma, study, pi, name("Site"))
        assert pi["id"] in [m["id"] for m in await get(boss, "/team")]                    # before the first patient
        await patient(study, pi)
        for who in (boss, colleague, pi):
            team = json.dumps(await get(who, f"/trials/{study['id']}/team"))
            assert all(p["id"] in team for p in (boss, colleague) if p is not who), who["role"]

        head = await someone("site", care, "Head", org_admin=True)
        own = await trial(pi, care["name"])
        [listed] = [m for m in await get(head, "/team") if m["id"] == crc2["id"]]
        assert own["protocol_id"] not in json.dumps(listed, default=str)              # not a trial this CRC may open
        far = await someone("pi", await org("Far", "site"), "Far")
        theirs = await trial(far, care["name"])
        assert (await get(head, f"/trials/{theirs['id']}"))["id"] == theirs["id"]     # their hospital is its sponsor

        smo = await org("Smo", "smo")
        north, south = [await someone("pi", smo, w, site=f"{w} Clinic", sites=[f"{w} Clinic"]) for w in ("North", "South")]
        desk = await someone("crc", smo, "Desk", site="South Clinic", sites=["South Clinic"])
        chief = await someone("smo", smo, "Chief", org_admin=True)
        shared = await trial(north, smo["name"])
        await patient(shared, north)
        await patient(shared, south, crc=desk)
        card = {w["id"]: [t for t in await get(w, "/trials") if t["id"] == shared["id"]][0]["site_name"] for w in (desk, chief)}
        assert card[desk["id"]] == "South Clinic" and all(c in card[chief["id"]] for c in ("North Clinic", "South Clinic"))
    run(flow())


def test_changing_a_member_says_what_changed_and_only_then():      # 98, 99, 200, 202, 368
    async def flow():
        smo = await org("Smo", "smo")
        head = await someone("smo", smo, "Head", org_admin=True)
        member = await someone("crc", smo, "Old Name", site="North", sites=["North"])
        number = f"9{uuid.uuid4().int % 10 ** 9:09d}"
        got = await call(head, "PATCH", f"/team/{member['id']}", json={"full_name": "Zed Yellow", "phone": number})
        assert (await db.users.find_one({"id": member["id"]}))["avatar_initials"] == "ZY" and got["full_name"] == "Zed Yellow"
        assert "phone number was changed" in (await notices(member, "Team profile"))[0]["body"]
        await call(head, "PATCH", f"/team/{member['id']}", json={"full_name": "Zed Yellow", "phone": f"+91{number}"})
        assert len(await notices(member, "Team profile")) == 1 == len(await rows_of("team.member_update", member["id"]))

        for place in ("North", "South"):
            await db.org_sites.insert_one({"id": str(uuid.uuid4()), "org_id": smo["id"], "name": place})
        await call(head, "POST", f"/org/{smo['id']}/members/{member['id']}/assign-site", json={"sites": ["South"]})
        [row] = await rows_of("org.member_assign_site", member["id"])
        [change] = row["diff"]
        assert (change["from"], change["to"]) == ("North", "South")

        care = await org("Care", "site")
        boss, only = await someone("site", care, "Boss", org_admin=True), await someone("pi", care, "Only")
        await call(boss, "DELETE", f"/org/{care['id']}/members/{only['id']}", 409)
    run(flow())


def test_an_invitation_is_renewed_only_when_the_email_went_out(mail, monkeypatch):      # 102, 203
    async def flow():
        care = await org("Care", "site")
        boss, email = await someone("site", care, "Boss", org_admin=True), f"{uuid.uuid4().hex}@example.com"
        invite = {"email": email, "role": "crc", "full_name": "Ravi Kumar"}
        path = f"/org/{care['id']}/members/invite"
        first = await call(boss, "POST", path, json=invite)
        await db.invitations.update_one({"id": first["id"]}, {"$set": {"expires_at": server.now() - timedelta(days=1)}})
        second = await call(boss, "POST", path, json=invite)
        assert [r["id"] for r in await db.invitations.find({"email": email, "status": "pending"}).to_list(None)] == [second["id"]]

        def down(*_a, **_k):
            raise otp_service.OTPDeliveryError("down")
        monkeypatch.setattr(otp_service, "send_invitation_email", down)
        before = await db.invitations.find_one({"id": second["id"]})
        await call(boss, "POST", f"/invitations/{second['id']}/resend", 502)
        assert await db.invitations.find_one({"id": second["id"]}) == before
    run(flow())


def test_admin_messages_reach_who_can_sign_in_and_say_when_nobody_is_left(monkeypatch):      # 31, 40, 226, 228
    async def flow():
        monkeypatch.setattr(admin_routes, "_ring_soon", lambda *_: None)
        mtb, care = await someone("admin", NOBODY, "Mtb"), await org("Care", "site")
        here = await someone("pi", care, "Here")
        await someone("pi", care, "Gone", status="Deactivated")
        await someone("pi", care, "Held", org_suspended=True)
        assert (await get(mtb, "/admin/messages/recipient-count", target=f"org:{care['name']}"))["count"] == 1
        send = {"subject": "Read this", "body": "Now", "target": f"org:{care['name']}", "type": "urgent"}
        await call(mtb, "POST", "/admin/messages", json=send)
        assert (await notices(here, "Read this"))[0]["urgent"] is True
        log = [r for r in await get(mtb, "/admin/notifications/log") if r["recipient"] == here["full_name"]]
        assert log and log[0]["recipient_role"] == "pi"
        assert "in-app" in (await get(mtb, "/admin/notifications/stats"))["by_channel"]

        later = (server.now() + timedelta(hours=1)).isoformat()
        kept = await call(mtb, "POST", "/admin/messages", json={**send, "subject": "Renamed", "scheduleAt": later})
        lost = await call(mtb, "POST", "/admin/messages", json={**send, "subject": "Nobody", "scheduleAt": later, "target": f"user:{here['id']}"})
        await call(mtb, "PATCH", f"/admin/organizations/{care['id']}", json={"name": name("Care New")})
        for sent in (kept, lost):
            await db.broadcast_messages.update_one({"id": sent["id"]}, {"$set": {"scheduleAt": server.now()}})
        await admin_routes.deliver_due_broadcasts(kept["id"])
        assert await notices(here, "Renamed")                              # the message followed the new name
        await db.users.update_one({"id": here["id"]}, {"$set": {"status": "Deactivated"}})
        await admin_routes.deliver_due_broadcasts(lost["id"])
        shown = {m["id"]: m["status"] for m in await get(mtb, "/admin/messages")}
        assert (shown[kept["id"]], shown[lost["id"]]) == ("sent", "failed")
        assert await notices(mtb, "Message not sent")
    run(flow())


def test_mtb_pages_search_count_and_say_what_changed():      # 85, 111, 126, 131, 173, 176, 296
    async def flow():
        mtb = await someone("admin", NOBODY, "Mtb")
        pharma, care, boss, pi = await network()
        for typed in ("(", "+", "[a"):
            await get(mtb, "/admin/organizations", search=typed)
            await get(mtb, "/admin/tickets", search=typed)
        study = await trial(boss, pharma["name"])
        await patient(study, pi)
        [row] = await get(mtb, "/admin/organizations", search=care["name"])
        assert [v for k, v in row.items() if k.lower() in ("trials", "trialscount", "trials_count", "trial_count")] == [1], row
        path = f"/admin/organizations/{care['id']}"
        for address in ("1 Hill Road", "2 Hill Road", "2 Hill Road"):
            await call(mtb, "PATCH", path, json={"name": care["name"], "type": "site", "address": address})
        logged = await db.audit_logs.find({"target_id": care["id"], "changes.address": {"$exists": True}}).sort("created_at", -1).to_list(None)
        assert len(logged) == 2 and logged[0]["before"] == {"address": "1 Hill Road"} and list(logged[0]["changes"]) == ["address"]

        bare = {"id": str(uuid.uuid4()), "protocol_id": "BARE", "title": "Bare", "created_by": boss["id"],
                "sponsor_name": pharma["name"], "created_at": server.now()}
        await db.trials.insert_one(dict(bare))
        assert (await get(mtb, f"/admin/trials/{bare['id']}"))["scheduleVersion"] is None
        assert (await get(mtb, f"/admin/trials/{study['id']}"))["scheduleVersion"] == 1
        await call(boss, "POST", f"/org/{pharma['id']}/trials/{study['id']}/archive", json={"archived": True})
        assert "rchived" in (await get(mtb, f"/admin/trials/{study['id']}"))["changeSummary"]

        sub = {"id": str(uuid.uuid4()), "fieldType": "department", "value": f"Cardio {uuid.uuid4().hex[:5]}", "status": "pending",
               "submittedById": pi["id"], "submittedBy": pi["full_name"], "dateSubmitted": server.now()}
        await db.master_data_submissions.insert_one(dict(sub))
        fixed = f"Cardiology {uuid.uuid4().hex[:5]}"
        await call(mtb, "POST", f"/admin/master-data/submissions/{sub['id']}/approve", json={"value": fixed})
        [row] = [s for s in await get(mtb, "/admin/master-data/submissions") if s["id"] == sub["id"]]
        assert (row["value"], row["typed"]) == (fixed, sub["value"])

        him = await someone("patient", NOBODY, "Him")
        ticket = {"id": str(uuid.uuid4()), "ticket_id": "#TKT-X", "user_id": him["id"], "registered_email": him["email"], "status": "Open",
                  "subject": "Help", "category": "Signing in", "created_at": server.now()}
        await db.support_tickets.insert_one(dict(ticket))
        assert him["email"] not in json.dumps(await get(mtb, f"/admin/tickets/{ticket['id']}"))
        assert [admin_routes._csv_cell(v) for v in ("=1+1", "Asha", "+919000000001", None)] == ["'=1+1", "Asha", "+91 90000 00001", ""]
    run(flow())


def test_a_refused_request_is_closed_not_solved():      # 339, 404
    async def flow():
        mtb, him = await someone("admin", NOBODY, "Mtb"), await someone("cro", await org("Cro", "cro"), "Member")
        sent = await call(him, "POST", "/support/tickets", json={"category": "Organization Change", "subject": "Type", "description": "To sponsor"})
        await call(mtb, "PATCH", f"/admin/tickets/{sent['id']}", json={"status": "Closed"})
        [told] = await notices(him, "upport request")
        words = f"{told['title']} {told['body']}".lower()
        assert "closed" in words and "solved" not in words
        [seen] = await get(him, "/support/tickets")
        assert seen["status"] == "Closed" and seen["updated_at"]
        faq = json.dumps(await get(him, "/faq", audience="hospital"))
        assert "My Trials and tap Add Patient" not in faq and "Who records the visits?" in faq
    run(flow())


def test_cleared_messages_take_their_files_along():      # 285
    async def flow():
        care = await org("Care", "site")
        one, two = await someone("pi", care, "One"), await someone("crc", care, "Two")
        chat = await call(one, "POST", "/conversations", json={"participant_ids": [two["id"]]})
        await db.messages.insert_one({"id": str(uuid.uuid4()), "conversation_id": chat["id"], "sender_id": one["id"], "content": "", "type": "file",
                                      "attachment": {"file_id": "made-up", "name": "scan.pdf", "size": 9}, "created_at": server.now(), "read_by": {}})

        async def files(who):
            return ((await get(who, f"/conversations/{chat['id']}"))["media_count"],
                    "scan.pdf" in json.dumps(await get(who, f"/conversations/{chat['id']}/files")))
        assert await files(one) == (1, True)
        await call(one, "POST", f"/conversations/{chat['id']}/clear")
        assert (await files(one), await files(two)) == ((0, False), (1, True))
    run(flow())


def test_signing_out_later_still_ends_the_session_and_the_phones_notices():      # 231
    async def flow():
        him = await someone("pi", await org("Care", "site"), "Him")
        token, family = uuid.uuid4().hex + uuid.uuid4().hex, str(uuid.uuid4())
        await db.refresh_tokens.insert_one({"token_hash": server._refresh_token_hash(token), "user_id": him["id"], "family_id": family,
                                            "status": "active", "created_at": server.now(), "expires_at": server.now() + timedelta(days=5)})
        phone, other = f"ExponentPushToken[{uuid.uuid4().hex}]", f"ExponentPushToken[{uuid.uuid4().hex}]"
        await db.push_tokens.insert_many([{"user_id": him["id"], "token": t} for t in (phone, other)])
        async with client() as cli:        # no sign-in: the access token was forgotten long ago
            assert (await cli.post("/api/auth/logout", json={"refresh_token": token, "push_token": phone})).status_code == 200
        assert (await db.refresh_tokens.find_one({"family_id": family}))["status"] == "revoked"
        assert [t["token"] for t in await db.push_tokens.find({"user_id": him["id"]}).to_list(None)] == [other]
    run(flow())


def test_the_audit_trail_speaks_plainly():      # 120, 331, 332, 333, 407
    async def flow():
        from openpyxl import load_workbook
        mtb, care = await someone("admin", NOBODY, "Mtb"), await org("Care", "site")
        him, pi = await someone("patient", NOBODY, "Him"), await someone("pi", care, "Pi")
        row = await patient(await trial(pi), pi, user_id=him["id"])
        mark = f"Study{uuid.uuid4().hex[:10]}"
        await server.write_audit(him, "auth.login", "Signed in")
        await server.write_audit(mtb, "admin.org_update", f"Changed {mark}")
        await server.write_audit(pi, "org.member_invite", f"Asked {mark}", org_id=care["id"])
        found = (await get(mtb, "/audit/entries", q=row["subject_id"]))["items"]
        assert found and him["full_name"] not in json.dumps(found)
        assert server.audit_trail.title_of("admin.master_data_approve") != "Master data approve"
        named = server.audit_trail.title_of("admin.org_update")
        assert named in [e["title"] for e in (await get(mtb, "/audit/entries", q=named))["items"]]
        groups = [g["label"] for g in (await get(mtb, "/audit/groups", by="organization", limit=50))["items"]]
        assert "MTB" in groups and "No organization" in groups
        for who, role in ((mtb, "MTB admin"), (pi, "PI")):
            why = (await call(mtb, "POST", "/downloads/why", json={"reason": "monitor"}))["why"]
            book = await call(mtb, "GET", "/audit/export", params={"person": who["id"], "tz": "UTC", "why": why})
            lines = list(load_workbook(BytesIO(book.content)).active.values)[1:]
            assert {line[2] for line in lines} == {role} and any(mark in str(line[8]) for line in lines), lines
    run(flow())


def test_a_date_that_did_not_change_is_not_reported():      # 121
    done = {"inputs": {}, "visits": {"V2": [{"n": 1, "date": "2026-12-01", "status": "done"}]}}
    said = brief_service.record_changes(BRIEF, done, {"inputs": {}, "visits": {}}, {("V2", 1): "2026-12-01"})
    assert said["diff"] and not [c for c in said["diff"] if c["from"] == c["to"]]
