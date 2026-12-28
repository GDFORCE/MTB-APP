"""Numbers 132 to 200 of the screens (owner, 2026-12-28), the ones without a test file of their own."""
import asyncio

import pytest

import crossed_roles
from world_orgs import World, call, db, run, server


@pytest.fixture()
def w(monkeypatch):
    monkeypatch.setattr(server.otp_service, "send_invitation_email", lambda *a, **k: None)
    world = World()
    world.orgs["cro"] = {**world.orgs["pharma"], "id": world.run_id + "-cro", "name": f"Cro {world.run_id}", "type": "cro",
                         "name_key": server.organization_name_key(f"Cro {world.run_id}")}
    world.person("cro_admin", "cro", "cro", True)
    run(world.save())
    yield world
    run(world.clean())


async def ok(method, path, who, code=200, **kw):
    r = await call(method, path, who, **kw)
    assert r.status_code == code, r.text
    await asyncio.sleep(0)
    return r.json()


def test_a_sponsor_invites_no_cro_and_a_cro_no_sponsor(w):
    async def go():
        for org, boss, other in (("pharma", w.sponsor, "cro"), ("cro", w.cro_admin, "sponsor")):
            path, new = f"/org/{w.orgs[org]['id']}/members/invite", {"full_name": "New Person", "email": f"new.{org}.{w.run_id}@example.com"}
            await ok("POST", path, boss, 400, json={**new, "role": other})
            await ok("POST", path, boss, json={**new, "role": boss["role"]})
            await ok("POST", "/invitations", boss, 400, json={**new, "email": "x" + new["email"], "role": other})
            # Who has such a role keeps it, and their other details can still be changed; nobody else gets it.
            old, own = w.person(f"old_{org}", other, org), w.person(f"own_{org}", boss["role"], org)
            await db.users.insert_many([dict(old), dict(own)])
            await ok("PATCH", f"/team/{old['id']}", boss, json={"full_name": "Changed Name", "role": other})
            assert (await db.users.find_one({"id": old["id"]}))["full_name"] == "Changed Name"
            await ok("PATCH", f"/team/{own['id']}", boss, 400, json={"role": other})
            with pytest.raises(server.HTTPException):
                await server.organization_for_admin(w.name(org), other, {"id": "x", "role": "admin"})
        mine = {w.name("pharma"), w.name("cro")}
        found = await crossed_roles.crossed(db)
        assert {(p["organization"], p["role"]) for p in found["people"] if p["organization"] in mine} == {(w.name("pharma"), "cro"), (w.name("cro"), "sponsor")}
    run(go())


def test_verifying_a_saved_email_changes_nothing_for_the_study_team(w, monkeypatch):
    async def sent(*a, **k):
        pass
    monkeypatch.setattr(server, "_deliver_otp", sent)
    monkeypatch.setattr(server, "_new_otp", lambda *a, **k: "482913")

    async def go():
        who = {**w.person("sick", "patient", "apollo"), "organization": "", "email_verified": False}
        await db.users.insert_one(dict(who))
        patient = w.patient("one", "abc", "apollo_pi", user_id=who["id"], email=who["email"])
        await db.patients.insert_one(dict(patient))
        await ok("POST", "/auth/change-contact/start", who, json={"field": "email", "value": who["email"]})      # no password asked
        await ok("POST", "/auth/change-contact/verify", who, 400, json={"code": "000000"})
        assert (await ok("POST", "/auth/change-contact/verify", who, json={"code": "482913"}))["user"]["email_verified"] is True
        assert [r["action"] async for r in db.audit_logs.find({"user_id": who["id"]})] == ["contact.verify"]
        assert not await db.notifications.find_one({"code": "S22", "user_id": w.apollo_pi["id"]})
    run(go())


def test_a_sponsor_removes_a_hospital_that_has_patients_and_adds_it_again(w):
    async def go():
        async def opens(who):
            return (await call("GET", f"/trials/{w.abc['id']}", who)).status_code

        async def told(who):
            return [n["body"] async for n in db.notifications.find({"user_id": who["id"], "title": "Hospital removed from a trial"})]
        new = w.person("apollo_new", "crc", "apollo")
        await db.users.insert_one(dict(new))
        for name, pi, target in (("apollo", w.apollo_pi, 9), ("care", w.care_pi, 4)):
            await ok("POST", f"/sponsor/trials/{w.abc['id']}/sites", w.sponsor, json={
                "name": w.name(name), "pi_name": "x", "pi_email": pi["email"], "target_enrollment": target})
        apollo = await db.org_sites.find_one({"name": w.name("apollo")})
        await ok("POST", f"/trials/{w.abc['id']}/team", w.apollo_admin, json={"people": [new["id"]]})
        for i in range(2):
            await db.patients.insert_one(dict(w.patient(f"p{i}", "abc", "apollo_pi", "apollo_crc")))
        await db.patients.insert_one(dict(w.patient("other", "abc", "care_pi")))
        guest = {"id": w.run_id + "-inv", "token": "MTB" + w.run_id, "role": "patient", "trial_id": w.abc["id"], "status": "pending",
                 "expires_at": server.now() + server.timedelta(days=3), "invited_by": w.apollo_pi["id"], "phone": "+919812300000", "org": w.name("apollo"),
                 "patient_data": {"pi_id": w.apollo_pi["id"], "crc_id": w.apollo_crc["id"], "subject_id": "G-1"}}
        await db.invitations.insert_one(dict(guest))
        assert [await opens(p) for p in (w.apollo_pi, w.apollo_crc, new, w.apollo_admin)] == [200] * 4

        path = f"/sponsor/trials/{w.abc['id']}/sites/{apollo['id']}"
        seen = await ok("GET", path + "/removal", w.sponsor)
        assert (seen["patients"], seen["invited"], seen["pi_joined"]) == (2, 1, True)
        assert (await ok("DELETE", path, w.sponsor, 409, params={"patients": 1, "invited": 1}))["detail"]["numbers"]["patients"] == 2
        await ok("DELETE", path, w.sponsor, params={"patients": 2, "invited": 1})
        await ok("DELETE", path, w.sponsor, params={"patients": 2, "invited": 1})              # a second tap

        # The PI and the CRC go on with their patients; the colleague without patients is out; nobody is added.
        assert [await opens(p) for p in (w.apollo_pi, w.apollo_crc, new, w.apollo_admin, w.care_pi)] == [200, 200, 403, 200, 200]
        rows = {t["id"]: t for t in await ok("GET", "/trials", w.apollo_pi)}
        assert rows[w.abc["id"]]["removed_here"] is True
        for who in (w.apollo_pi, w.apollo_crc, w.apollo_admin):
            r = await call("POST", "/patients/invite", who, json={"full_name": "Asha Rao", "dob": "1990-04-02", "phone": "+919812345678",
                                                                 "trial_id": w.abc["id"], "pi_id": w.apollo_pi["id"]})
            assert r.status_code == 409 and "removed from this trial" in r.text, r.text
            assert (await call("GET", f"/trials/{w.abc['id']}/team/candidates", who)).status_code == 403
        assert (await ok("GET", f"/invitations/{guest['token']}", w.apollo_pi))["status"] == "cancelled"
        assert "removed from this trial" not in " ".join(await told(w.apollo_pi)) and "You keep your 2 patients. No new patients" in (await told(w.apollo_pi))[0]
        assert "Your hospital keeps its 2 patients" in (await told(w.apollo_admin))[0] and len(await told(w.apollo_crc)) == 1 and not await told(new)
        audit = [r async for r in db.audit_logs.find({"action": "trial.site_remove", "target_id": apollo["id"]})]
        assert len(audit) == 1 and "2 patients stay" in str(audit[0]) and "Secret" not in str(audit[0])

        # The sponsor: only Care runs it, Apollo stands under "Removed", and the patients stay in the numbers.
        page = await ok("GET", f"/sponsor/trials/{w.abc['id']}", w.sponsor)
        assert [s["name"] for s in page["sites"]] == [w.name("care")] and page["site_count"] == 1 and page["enrolled_count"] == 3
        gone = page["removed_sites"][0]
        assert (gone["name"], gone["patients"], gone["can_add_again"]) == (w.name("apollo"), 2, True)
        assert {s["site"] for s in page["subjects"]} == {w.name("apollo"), w.name("care")}
        assert [s["name"] for s in (await ok("GET", "/sponsor/dashboard", w.sponsor))["sites"]] == [w.name("care")]

        # When the PI's patients go to a colleague of the hospital, that colleague opens the trial for them.
        await db.patients.update_many({"trial_id": w.abc["id"], "crc_id": w.apollo_crc["id"]}, {"$set": {"crc_id": new["id"]}})
        assert await opens(new) == 200 and await opens(w.apollo_crc) == 403
        await db.patients.update_many({"trial_id": w.abc["id"], "crc_id": new["id"]}, {"$set": {"crc_id": w.apollo_crc["id"]}})

        await ok("POST", path + "/again", w.sponsor)
        await ok("POST", path + "/again", w.sponsor)
        page = await ok("GET", f"/sponsor/trials/{w.abc['id']}", w.sponsor)
        assert {s["name"]: s["target_enrollment"] for s in page["sites"]} == {w.name("apollo"): 9, w.name("care"): 4} and not page["removed_sites"]
        assert [await opens(p) for p in (w.apollo_pi, w.apollo_crc, new, w.apollo_admin)] == [200] * 4
        assert (await ok("GET", f"/invitations/{guest['token']}", w.apollo_pi))["status"] == "expired"        # it can be sent again
        await ok("POST", f"/invitations/{guest['id']}/resend", w.apollo_pi)
        assert (await ok("GET", f"/invitations/{guest['token']}", w.apollo_pi))["status"] == "pending"
    run(go())


def test_in_an_smo_only_the_removed_hospital_is_out(w):
    async def go():
        rows = [{"id": f"{w.run_id}-{k}", "org_id": w.orgs["smo"]["id"], "name": n, "created_at": server.now()} for k, n in (("n", w.north), ("s", w.south))]
        await db.org_sites.insert_many(rows)
        for name, pi in ((w.north, w.north_pi), (w.south, w.south_pi)):
            await ok("POST", f"/sponsor/trials/{w.abc['id']}/sites", w.sponsor, json={"name": name, "pi_name": "x", "pi_email": pi["email"]})
        await db.patients.insert_one(dict(w.patient("n1", "abc", "north_pi", "north_crc")))
        north = await db.org_sites.find_one({"name": w.north, "org_id": w.orgs["pharma"]["id"]})
        await ok("DELETE", f"/sponsor/trials/{w.abc['id']}/sites/{north['id']}", w.sponsor, params={"patients": 1})
        gone = {k: bool(await server.trial_access.removed_trials(db, w.people[k], [w.abc["id"]])) for k in ("north_pi", "north_crc", "south_pi", "south_crc", "smo_admin", "smo_office")}
        assert gone == {"north_pi": True, "north_crc": True, "south_pi": False, "south_crc": False, "smo_admin": False, "smo_office": False}
        body = {"full_name": "Asha Rao", "dob": "1990-04-02", "phone": "+919812345678", "trial_id": w.abc["id"]}
        assert "Choose another PI" in (await ok("POST", "/patients/invite", w.smo_admin, 409, json={**body, "pi_id": w.north_pi["id"]}))["detail"]
        staff = await ok("GET", f"/patients/invite/staff?trial_id={w.abc['id']}", w.smo_admin)
        assert [p["id"] for p in staff["pis"]] == [w.south_pi["id"]]
        names = {p["id"] for p in (await ok("GET", f"/trials/{w.abc['id']}/team/candidates", w.smo_admin))["people"]}
        assert w.south_crc["id"] in names and w.north_crc["id"] not in names
    run(go())


def test_a_chat_takes_a_file_of_100_mb_and_says_why_it_refuses_another(w):
    async def go():
        chat = await ok("POST", "/conversations", w.apollo_pi, json={"participant_ids": [w.apollo_crc["id"]]})

        async def send(name, data, kind="application/pdf"):
            r = await call("POST", "/files", w.apollo_pi, files={"file": (name, data, kind)}, data={"scope_type": "conversation", "scope_id": chat["id"]})
            return r.status_code, r.json()
        big = b"%PDF-" + b"x" * (server.FILE_MAX_BYTES - 5)
        code, saved = await send("प्रोटोकॉल.pdf", big)
        assert code == 200 and saved["size"] == 100 * 1024 * 1024
        r = await call("GET", f"/files/{saved['id']}", w.apollo_crc)
        assert r.status_code == 200 and len(r.content) == len(big) and r.headers["content-type"] == "application/pdf"
        assert (await call("GET", f"/files/{saved['id']}", w.care_pi)).status_code == 403
        assert await send("a.pdf", big + b"x") == (413, {"detail": "This file is too large (101 MB). The most is 100 MB."})
        for name, data, kind, said in (("a.exe", b"MZ", "application/pdf", "You can send PDF, Word, PNG and JPG"), ("a.pdf", b"", "application/pdf", "is empty"),
                                       ("a.pdf", b"PK\x03\x04", "application/pdf", "damaged")):
            code, body = await send(name, data, kind)
            assert code == 400 and said in body["detail"], body
        await ok("DELETE", f"/files/{saved['id']}", w.apollo_pi)
        await db.conversations.delete_one({"id": chat["id"]})
    run(go())


def test_a_similar_group_names_who_cannot_be_in_it(w):
    async def go():
        members = ["apollo_crc", "apollo_admin"]
        chat = await ok("POST", "/conversations", w.apollo_pi, json={"participant_ids": [w.people[k]["id"] for k in members], "is_group": True, "title": " T" * 60})
        assert len(chat["title"]) <= 80
        path = f"/conversations/{chat['id']}"
        found = await ok("GET", f"{path}/similar", w.apollo_pi)
        assert {p["id"] for p in found["people"]} == {w.people[k]["id"] for k in members} and not found["out"]
        await db.users.update_one({"id": w.apollo_crc["id"]}, {"$set": {"status": "deactivated"}})
        found = await ok("GET", f"{path}/similar", w.apollo_pi)
        assert [(p["id"], p["reason"]) for p in found["out"]] == [(w.apollo_crc["id"], "no longer works here")]
        assert [p["id"] for p in found["people"]] == [w.apollo_admin["id"]]
        await ok("GET", f"{path}/similar", w.care_pi, 403)
        assert (await ok("PATCH", f"{path}/settings", w.apollo_pi, 422, json={"title": "   "}))["detail"] == "Give the group a name."
        await ok("PATCH", f"{path}/settings", w.apollo_pi, 422, json={"title": "a" * 81})
        await ok("DELETE", f"{path}/members/{w.apollo_admin['id']}", w.apollo_admin, 200)      # oneself: leaving
        await ok("DELETE", f"{path}/members/{w.apollo_pi['id']}", w.apollo_crc, 403)      # only the group's admin
        await db.conversations.delete_one({"id": chat["id"]})
    run(go())


def test_a_pasted_invitation_link_and_the_made_up_support_number(w):
    async def go():
        for text in ("https://x.example/api/open/invite#MTB-AB12-CD34", "mytrialboard://join/mtbab12cd34", "https://x/join/MTB-AB12-CD34/?a=1", " mtb ab12 cd34 "):
            assert server.normalize_invite_code(text) == "MTB-AB12-CD34", text
        kept = await db.app_content.find_one({"key": "app_config"})
        try:
            for stored, shown in (("1800-123-4567", ""), ("+91 40 1234 5678", "+91 40 1234 5678")):
                await db.app_content.update_one({"key": "app_config"}, {"$set": {"support_phone": stored}}, upsert=True)
                contact = await ok("GET", "/support/contact", w.sponsor)
                assert contact["phone"] == shown and contact["channels"]["phone"] is bool(shown)
        finally:
            await db.app_content.delete_one({"key": "app_config"})
            if kept:
                await db.app_content.insert_one(kept)
    run(go())


def test_a_cro_names_the_sponsor_and_that_opens_nothing(w):
    async def go():
        pharma, cro = w.name("pharma"), w.name("cro")
        made = await ok("POST", "/trials", w.cro_admin, json={"title": "Run by a CRO", "protocol_id": f"CRO-{w.run_id}", "phase": "2",
                                                              "condition": "x", "sponsor_shown": f"  {pharma} "})
        try:
            assert (made["sponsor_name"], made["cro_name"]) == (pharma, cro)
            assert (await call("GET", f"/trials/{made['id']}", w.sponsor)).status_code == 403       # the named sponsor uses the app
            assert made["id"] not in {t["id"] for t in await ok("GET", "/trials", w.sponsor)}
            seen = await ok("GET", f"/trials/{made['id']}", w.cro_admin)
            assert (seen["sponsor_name"], seen["cro_name"]) == (pharma, cro) and "sponsor_shown" not in seen
            await ok("PATCH", f"/trials/{made['id']}", w.cro_admin, json={"sponsor_shown": ""})
            assert (await ok("GET", f"/trials/{made['id']}", w.cro_admin))["sponsor_name"] == ""
            assert (await db.trials.find_one({"id": made["id"]}))["sponsor_name"] == cro
            # A sponsor's own trial has no such field.
            await ok("PATCH", f"/trials/{w.abc['id']}", w.sponsor, json={"title": "Same", "sponsor_shown": "Other"})
            assert "sponsor_shown" not in await db.trials.find_one({"id": w.abc["id"]})
            assert (await ok("GET", f"/trials/{w.abc['id']}", w.sponsor)).get("cro_name") is None
        finally:
            await db.trials.delete_one({"id": made["id"]})
    run(go())


def test_an_invited_pi_is_sent_the_same_code_again(w, monkeypatch):
    sent = []
    monkeypatch.setattr(server.otp_service, "send_invitation_email", lambda *a, **k: sent.append(a))

    async def go():
        email, hospital = f"new.pi.{w.run_id}@example.com", f"New Hospital {w.run_id}"
        body = {"name": hospital, "pi_name": "Dr New", "pi_email": email}
        site = (await ok("POST", f"/sponsor/trials/{w.abc['id']}/sites", w.sponsor, json=body))["site"]
        before = await db.invitations.find_one({"email": email})
        await db.invitations.update_one({"email": email}, {"$set": {"expires_at": server.now() - server.timedelta(days=2)}})

        async def pi():
            card = next(s for s in (await ok("GET", "/sponsor/dashboard", w.sponsor))["sites"] if s["id"] == site["id"])
            return card["pis"][0]
        shown = await pi()
        assert shown["status"] == "invited" and shown["can_send_again"] and shown["invite_ends_at"] < server.now().isoformat()
        path = f"/sponsor/sites/{site['id']}/pi-invitation"
        assert (await call("POST", path, w.cro_admin, json={"pi_email": email})).status_code == 404
        await ok("POST", path, w.sponsor, 409, json={"pi_email": "somebody.else@example.com"})
        await ok("POST", path, w.sponsor, json={"pi_email": email})
        after = await db.invitations.find_one({"email": email})
        assert after["token"] == before["token"] and after["status"] == "pending" and len(sent) == 2
        assert before["token"] in sent[-1][1] and (await pi())["invite_ends_at"] > server.now().isoformat()

        def fails(*a, **k):
            raise server.otp_service.OTPDeliveryError("no")
        monkeypatch.setattr(server.otp_service, "send_invitation_email", fails)
        await ok("POST", path, w.sponsor, 502, json={"pi_email": email})
        assert (await db.invitations.find_one({"email": email}))["expires_at"] == after["expires_at"]
        await db.invitations.delete_many({"email": email})
    run(go())


def test_a_document_is_removed_by_who_added_it_or_the_trials_owner(w):
    async def go():
        await db.patients.insert_many([dict(w.patient("f1", "abc", "apollo_pi")), dict(w.patient("f2", "abc", "care_pi"))])
        tid, png = w.abc["id"], ("Budget-draft.png", b"\x89PNG\r\n\x1a\n" + b"0" * 40, "image/png")

        async def add(who):
            return (await ok("POST", "/files", who, files={"file": png}, data={"scope_type": "trial", "scope_id": tid}))["id"]

        async def may(who):
            return {d["id"] for d in await ok("GET", f"/trials/{tid}/documents", who) if d["can_remove"]}
        ours, theirs, third = await add(w.apollo_pi), await add(w.sponsor), await add(w.apollo_pi)
        protocol = {"id": f"p{w.run_id}", "key": "none", "owner_id": w.sponsor["id"], "scope": {"type": "trial", "id": tid}, "name": "Protocol.pdf",
                    "kind": "protocol", "size": 1, "content_type": "application/pdf", "created_at": server.now()}
        await db.files.insert_one(dict(protocol))
        assert await may(w.apollo_pi) == {ours, third}
        assert await may(w.sponsor) == {ours, theirs, third}
        await ok("DELETE", f"/files/{theirs}", w.apollo_pi, 403)
        await ok("DELETE", f"/files/{ours}", w.care_pi, 404)                 # another hospital never learns of it
        await ok("DELETE", f"/files/{protocol['id']}", w.sponsor, 409)
        await ok("DELETE", f"/files/{ours}", w.apollo_pi)
        await ok("DELETE", f"/files/{third}", w.sponsor)
        row = await db.audit_logs.find_one({"action": "file.delete", "target_id": third})
        assert "Budget-draft.png" in row["detail"] and row["user_id"] == w.sponsor["id"] and row["trial_id"] == tid
        await ok("GET", f"/files/{third}", w.sponsor, 404)
        await db.files.delete_many({"scope.id": tid})
    run(go())


def test_a_site_names_all_its_coordinators_and_how_each_pi_stands(w):
    async def go():
        second = w.person("apollo_crc_b", "crc", "apollo")
        await db.users.insert_one(dict(second))
        await db.patients.insert_many([dict(w.patient("c1", "abc", "apollo_pi", "apollo_crc")), dict(w.patient("c2", "abc", "apollo_pi", "apollo_crc_b"))])
        card = next(s for s in (await ok("GET", "/sponsor/dashboard", w.sponsor))["sites"] if s["name"] == w.name("apollo"))
        assert {w.apollo_crc["full_name"], second["full_name"]} <= set(card["crc_names"])
        assert {p["status"] for p in card["pis"]} == {"active"}
    run(go())


# ── MTB admin, 175 to 200 ────────────────────────────────────────────────────
@pytest.fixture()
def mtb(w):
    w.person("mtb", "admin", "pharma")
    w.people["mtb"]["organization"] = ""
    run(db.users.insert_one(dict(w.mtb)))
    return w.mtb


def test_one_alert_for_one_failed_email_that_closes_by_itself(w, mtb, monkeypatch):
    fail = {"on": True}

    def mail(*a, **k):
        if fail["on"]:
            raise server.otp_service.OTPDeliveryError("refused")
    monkeypatch.setattr(server.otp_service, "send_invitation_email", mail)
    email = f"lost.{w.run_id}@example.com"

    async def mine():
        rows = await ok("GET", "/admin/alerts", mtb)
        return [a for a in rows if w.apollo_admin["full_name"] == a["person"]]

    async def go():
        monkeypatch.setattr(server.otp_service, "send_invitation_email", lambda *a, **k: None)
        await ok("POST", f"/org/{w.orgs['apollo']['id']}/members/invite", w.apollo_admin, json={"full_name": "Lost Mail", "email": email, "role": "crc"})
        invitation = await db.invitations.find_one({"email": email})
        monkeypatch.setattr(server.otp_service, "send_invitation_email", mail)
        before = (await ok("GET", "/admin/alerts/count", mtb))["open"]
        for _ in range(2):
            assert (await call("POST", f"/invitations/{invitation['id']}/resend", w.apollo_admin)).status_code >= 400
        [alert] = await mine()
        assert alert["count"] == 2 and alert["can_tell"] and alert["place"]["params"] == {"focus": invitation["id"]}
        assert email not in str(alert) and invitation["token"] not in str(alert)
        assert (await ok("GET", "/admin/alerts/count", mtb))["open"] == before + 1
        await ok("POST", f"/admin/alerts/{alert['id']}/notify-user", mtb)
        await ok("POST", f"/admin/alerts/{alert['id']}/notify-user", mtb, 409)
        told = await db.notifications.find({"user_id": w.apollo_admin["id"], "code": "S22"}).to_list(None)
        assert [n["body"] for n in told] == [alert["notice"]] and "address" in alert["notice"]
        fail["on"] = False
        await ok("POST", f"/invitations/{invitation['id']}/resend", w.apollo_admin)
        [alert] = await mine()
        assert alert["status"] == "resolved" and alert["closed_itself"] and not alert["place"] and not alert["can_tell"]
        await db.system_alerts.delete_one({"id": alert["id"]})
    run(go())


def test_an_alert_about_a_patient_shows_a_number_and_never_a_name(w, mtb):
    async def go():
        import system_alerts
        patient = w.patient("one", "abc", "apollo_pi")
        await db.patients.insert_one(dict(patient))
        await db.organizations.update_one({"id": w.orgs["apollo"]["id"]}, {"$set": {"contact": "080 2630 4050"}})
        for _ in range(3):                                    # read three times in a list: counted once
            await system_alerts.failed(db, f"schedule:{patient['id']}", "Visit schedule", "The dates cannot be worked out.", quiet=system_alerts.QUIET,
                                       person=w.apollo_pi["id"], notice="...", patient_id=patient["id"], subject=patient["subject_id"], trial_id=w.abc["id"])
        r = await call("GET", "/admin/alerts?status=open", mtb)
        [alert] = [a for a in r.json() if a.get("subject") == patient["subject_id"]]
        assert "Secret" not in r.text and patient["id"] not in r.text
        assert (alert["count"], alert["hospital"], alert["hospital_phone"], alert["trial"]) == (1, w.name("apollo"), "080 2630 4050", w.abc["protocol_id"])
        await system_alerts.works_if_open(db, f"schedule:{patient['id']}")
        assert (await db.system_alerts.find_one({"id": alert["id"]}))["status"] == "resolved"
        await db.system_alerts.delete_one({"id": alert["id"]})
    run(go())


def test_a_new_answer_is_marked_until_mtb_opens_or_answers(w, mtb):
    async def go():
        made = []
        for n in ("old", "new"):
            made.append(await ok("POST", "/support/tickets", w.apollo_crc, json={"subject": f"{n} {w.run_id}", "description": "Help", "category": "Other"}))
        ids = [(await db.support_tickets.find_one({"subject": f"{n} {w.run_id}"}))["id"] for n in ("old", "new")]

        async def rows():
            return [t for t in await ok("GET", f"/admin/tickets?search={w.apollo_crc['full_name']}", mtb) if t["id"] in ids]
        first = await rows()
        assert [t["id"] for t in first] == ids[::-1] and not any(t["new_answer_at"] for t in first)
        assert first[0]["user"]["organization"] == w.name("apollo")
        await ok("POST", f"/support/tickets/{ids[0]}/messages", w.apollo_crc, json={"text": "Still broken"})
        assert [(t["id"], bool(t["new_answer_at"])) for t in await rows()] == [(ids[0], True), (ids[1], False)]
        await ok("POST", f"/admin/tickets/{ids[0]}/seen", mtb)
        assert not (await rows())[0]["new_answer_at"]
        await ok("POST", f"/support/tickets/{ids[0]}/messages", w.apollo_crc, json={"text": "And again"})
        assert (await rows())[0]["new_answer_at"]
        # Sent again because the first answer never arrived: the sender still gets it once.
        for _ in range(2):
            await ok("POST", f"/admin/tickets/{ids[0]}/notes", mtb, json={"text": "Fixed", "client_id": "same"})
        assert [n["text"] for n in (await db.support_tickets.find_one({"id": ids[0]}))["notes"]].count("Fixed") == 1
        assert not (await rows())[0]["new_answer_at"]
        await db.support_tickets.delete_many({"id": {"$in": ids}})
    run(go())


def test_suspending_a_coordinator_leads_the_administrator_to_the_hand_over_sheet(w, mtb):
    async def go():
        await db.patients.insert_many([dict(w.patient(k, "abc", "apollo_pi", "apollo_crc")) for k in ("a", "b")])
        crc, path = w.apollo_crc, f"/admin/users/{w.apollo_crc['id']}"
        asked = await ok("GET", f"{path}/suspending", mtb)
        assert (asked["patients"], asked["waiting"], asked["administrators"]) == (2, 0, [w.apollo_admin["full_name"]])
        assert "Secret" not in str(asked)
        await ok("PATCH", f"{path}/status", mtb, json={"status": "Suspended"})
        [notice] = await db.notifications.find({"user_id": w.apollo_admin["id"]}).to_list(None)
        assert "2 patients" in notice["body"] and notice["route"] == "/(app)/org-admin/site" and notice["params"]["handover"] == crc["id"]
        sheet = await ok("GET", f"/org/{w.orgs['apollo']['id']}/members/{crc['id']}/handover", w.apollo_admin)
        assert sheet["patients"] == 2
        assert (await db.patients.find_one({"id": w.a["id"]}))["crc_id"] == crc["id"]            # theirs until handed over
        await ok("POST", f"{path}/reset-password", mtb, 409)
        # The administrator of the hospital with nobody beside them.
        assert (await ok("GET", f"/admin/users/{w.apollo_admin['id']}/suspending", mtb))["administrators"] == []
        await ok("PATCH", f"/admin/users/{mtb['id']}/status", mtb, 400, json={"status": "Suspended"})
    run(go())


def test_a_suspended_new_person_comes_back_as_one_who_has_no_password_yet(w, mtb, monkeypatch):
    sent = []
    monkeypatch.setattr(server.otp_service, "send_password_reset_email", lambda *a, **k: sent.append((a, k)))

    async def go():
        await ok("POST", "/admin/users", mtb, 400, json={"email": f"p.{w.run_id}@example.com", "full_name": "A Patient", "role": "patient"})
        made = await ok("POST", "/admin/users", mtb, json={"email": f"n.{w.run_id}@example.com", "full_name": "New Crc", "role": "crc",
                                                           "organization": w.name("apollo")})
        who = w.people["new"] = made["user"]
        path = f"/admin/users/{who['id']}"
        assert (await ok("GET", path, mtb))["link_lives"] == f"{server.INVITE_TTL_DAYS} days"
        assert (await ok("PATCH", f"{path}/status", mtb, json={"status": "Suspended"}))["status"] == "Suspended"
        assert not await db.password_reset_tokens.find_one({"user_id": who["id"], "revoked_at": None})
        assert (await ok("PATCH", f"{path}/status", mtb, json={"status": "Active"}))["status"] == "Pending Verification"
        await ok("POST", f"{path}/reset-password", mtb)
        assert sent[-1][1]["new_account_name"] == "New Crc"                                       # the three-day link again
        await db.password_reset_tokens.delete_many({"user_id": who["id"]})
    run(go())


def test_people_of_a_suspended_organization_say_so_everywhere(w, mtb):
    async def go():
        path = f"/admin/organizations/{w.orgs['care']['id']}"
        was = (await ok("GET", "/admin/users/count", mtb))["statuses"]
        await ok("PATCH", path, mtb, json={"status": "suspended"})
        rows = {u["id"]: u for u in await ok("GET", "/admin/users", mtb)}
        assert (rows[w.care_pi["id"]]["status"], rows[w.care_pi["id"]]["own_status"]) == ("Hospital suspended", "Active")
        assert rows[w.apollo_pi["id"]]["status"] == "Active"
        now_ = (await ok("GET", "/admin/users/count", mtb))["statuses"]
        assert now_["Hospital suspended"] - was.get("Hospital suspended", 0) == 3 == was["Active"] - now_["Active"]
        assert "Hospital suspended" in (await call("GET", "/admin/users/export", mtb)).text
        assert (await db.users.find_one({"id": w.care_pi["id"]}))["status"] == "Active"
        await ok("POST", f"/admin/users/{w.care_pi['id']}/reset-password", mtb, 409)
        await ok("PATCH", path, mtb, json={"status": "active"})
        assert (await ok("GET", f"/admin/users/{w.care_pi['id']}", mtb))["status"] == "Active"
    run(go())


def test_the_last_sign_in_is_written_or_read_from_the_audit_log(w, mtb):
    async def go():
        async def last(who):
            return (await ok("GET", f"/admin/users/{who['id']}", mtb)).get("last_login_at")
        assert not await last(w.apollo_pi)
        await server.write_audit(w.apollo_pi, "auth.login", "Signed in successfully")
        old = await last(w.apollo_pi)
        assert old
        _, session = await server.issue_refresh_token(w.apollo_pi["id"], "pi")
        new = await last(w.apollo_pi)
        await server.issue_refresh_token(w.apollo_pi["id"], "pi", family_id=session["family_id"])    # a session that goes on
        assert new and new >= old and await last(w.apollo_pi) == new
    run(go())


def test_the_type_changes_only_when_nothing_hangs_on_it(w, mtb):
    async def go():
        smo = f"/admin/organizations/{w.orgs['smo']['id']}"
        said = (await ok("PATCH", smo, mtb, 409, json={"type": "sponsor"}))["detail"]
        assert said.startswith(f"The type cannot be changed: {w.name('smo')} has 6 people") and said.endswith("belong to an SMO."), said
        said = (await ok("PATCH", f"/admin/organizations/{w.orgs['pharma']['id']}", mtb, 409, json={"type": "site"}))["detail"]
        assert "1 person and 1 trial that belong to a sponsor." in said
        empty = w.orgs["empty"] = {"id": w.run_id + "-e", "name": f"Empty {w.run_id}", "type": "site", "name_key": f"empty{w.run_id}", "status": "active"}
        await db.organizations.insert_one(dict(empty))
        path = f"/admin/organizations/{empty['id']}"
        assert (await ok("PATCH", path, mtb, json={"type": "smo"}))["type"] == "smo"
        for good in ("080 2630-4050", "+49 (30) 123456", "1800 425 0011"):
            assert (await ok("PATCH", path, mtb, json={"contact": good}))["contact"] == good
        for bad in ("call me", "1234567890123456", "12/34"):
            await ok("PATCH", path, mtb, 400, json={"contact": bad})
    run(go())


@pytest.mark.parametrize("choice", ["target", "both", "only"])
def test_after_a_merge_the_chosen_person_is_the_administrator(w, mtb, choice):
    async def go():
        if choice == "only":
            await db.users.update_one({"id": w.apollo_admin["id"]}, {"$set": {"org_admin": False}})
        body = {"target_org_id": w.orgs["apollo"]["id"], "justification": "The same hospital twice", **({} if choice == "only" else {"administrator": choice})}
        await ok("POST", f"/admin/organizations/{w.orgs['care']['id']}/merge", mtb, json=body)
        rights = {k: (await db.users.find_one({"id": w.people[f"{k}_admin"]["id"]}))["org_admin"] for k in ("apollo", "care")}
        assert rights == {"apollo": choice in ("target", "both"), "care": choice != "target"}
        told = {k: await db.notifications.find({"user_id": w.people[f"{k}_admin"]["id"], "code": "S24"}).to_list(None) for k in ("apollo", "care")}
        assert [len(v) for v in told.values()] == [0 if choice == "only" else 1, 1]
        assert ("You stay a member" in told["care"][0]["body"]) == (choice == "target")
        orgs = {o["id"]: o for o in await ok("GET", "/admin/organizations", mtb)}
        assert orgs[w.orgs["care"]["id"]]["status"] == "merged"
        assert set(orgs[w.orgs["apollo"]["id"]]["admins"]) == {w.people[f"{k}_admin"]["full_name"] for k, v in rights.items() if v}
    run(go())
