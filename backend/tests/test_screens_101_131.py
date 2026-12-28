"""Numbers 101 to 131 of the screens PDF, as built on 28 December 2026: the coordinator a PI chooses, the hospitals of an SMO on
its trial page, numbers and reports, who has left."""
import uuid

import server

from test_archived_and_site_numbers import get, name, org, patient, run, someone, trial
from test_invitation_details import mobile
from test_twenty_screen_changes import ON_BRIEF, call, db


# 104 -------------------------------------------------------------------------------------------------------------
def test_a_pi_chooses_the_coordinator_and_the_chosen_one_joins_the_team():
    async def flow():
        care, other = await org("Care", "site"), await org("Other", "site")
        pi = await someone("pi", care, "Pi")
        anna, bela = [await someone("crc", care, w) for w in ("Anna", "Bela")]
        far, gone = await someone("crc", other, "Far"), await someone("crc", care, "Gone", status="Deactivated")
        study = await trial(pi)
        await patient(study, pi, crc=bela)
        rows = (await get(pi, "/patients/invite/staff", trial_id=study["id"]))["crcs"]
        assert [(r["id"], r["on_team"]) for r in rows] == [(bela["id"], True), (anna["id"], False)]       # the team comes first

        async def invite(crc):
            return await call(pi, "POST", "/patients/invite", json={
                "full_name": "Asha Rao", "dob": "1990-04-02", "phone": mobile(), "trial_id": study["id"], "crc_id": crc["id"],
                "subject_id": f"N-{uuid.uuid4().hex[:6]}", **ON_BRIEF})
        assert [(await invite(c)).status_code for c in (far, gone)] == [403, 400]
        assert await db.trial_team.count_documents({"trial_id": study["id"]}) == 0
        for chosen, new in ((bela, 0), (anna, 1), (anna, 1)):
            r = await invite(chosen)
            assert r.status_code == 200, r.text
            assert (await db.invitations.find_one({"id": r.json()["id"]}))["patient_data"]["crc_id"] == chosen["id"]
            assert await db.trial_team.count_documents({"trial_id": study["id"]}) == new
        assert await db.notifications.count_documents({"user_id": anna["id"], "title": {"$regex": "^You are on the team of"}}) == 1
        # Another role gets no such list.
        assert "crcs" not in await get(bela, "/patients/invite/staff", trial_id=study["id"])
    run(flow())


# 106 -------------------------------------------------------------------------------------------------------------
def test_the_trial_page_of_an_smo_has_a_card_for_each_hospital():
    async def flow():
        smo = await org("Smo", "smo")
        north, south, west = name("North"), name("South"), name("West")
        for called in (north, south, west):
            await db.org_sites.insert_one({"id": str(uuid.uuid4()), "org_id": smo["id"], "name": called, "address": "Pune"})
        boss = await someone("smo", smo, "Boss", org_admin=True, sites=["SMO office"])
        leela, nitin = await someone("pi", smo, "Leela", sites=[north]), await someone("crc", smo, "Nitin", sites=[north])
        farah, both = await someone("crc", smo, "Farah", sites=[south]), await someone("pi", smo, "Both", sites=[north, south])
        study = await trial(leela)
        await patient(study, leela, crc=nitin)
        await patient(study, both)
        await db.trial_team.insert_one({"id": str(uuid.uuid4()), "trial_id": study["id"], "user_id": farah["id"], "organization": smo["name"]})
        cards = {s["name"]: s for s in (await get(boss, f"/trials/{study['id']}/recruitment"))["sites"]}
        assert set(cards) == {north, south, "Hospital not clear"}                    # nobody works on it at West
        assert (cards[north]["recruitment"]["screened"], cards[south]["recruitment"]["screened"], cards["Hospital not clear"]["recruitment"]["screened"]) == (1, 0, 1)
        assert (cards[north]["pi_names"], cards[north]["crc_names"]) == ([both["full_name"], leela["full_name"]], [nitin["full_name"]])
        assert (cards[south]["pi_names"], cards[south]["crc_names"]) == ([both["full_name"]], [farah["full_name"]])
        # The same as Organization admin, Trials, says.
        row = next(t for t in await get(boss, f"/org/{smo['id']}/trials") if t["id"] == study["id"])
        assert row["enrolledAt"].get(north, 0) == 1 and row["unclearHospital"] == 1
        # A coordinator sees only the hospital they work at, and nobody of the other one.
        mine = await get(farah, f"/trials/{study['id']}/recruitment")
        assert [s["name"] for s in mine["sites"] if not s["unclear"]] == [south] and leela["full_name"] not in str(mine)
        # No person is on the team twice.
        team = (await get(boss, f"/trials/{study['id']}/team"))
        rows = team["team"] if isinstance(team, dict) else team
        assert len({p["id"] for p in rows}) == len(rows) == len({p["name"] for p in rows})
    run(flow())


# 116 -------------------------------------------------------------------------------------------------------------
def test_an_smo_report_has_a_row_for_each_hospital_and_the_rows_add_up():
    async def flow():
        smo, care = await org("Smo", "smo"), await org("Care", "site")
        north, south = name("North"), name("South")
        for called in (north, south):
            await db.org_sites.insert_one({"id": str(uuid.uuid4()), "org_id": smo["id"], "name": called, "address": "Pune"})
        boss = await someone("smo", smo, "Boss", org_admin=True, sites=["SMO office"])
        leela, both = await someone("pi", smo, "Leela", sites=[north]), await someone("pi", smo, "Both", sites=[north, south])
        farah = await someone("crc", smo, "Farah", sites=[south])
        study = await trial(leela, target_enrollment=30)
        for pi, crc in ((leela, None), (leela, None), (both, None), (both, farah)):
            await patient(study, pi, crc=crc)
        assert await get(boss, "/reports/hospitals") == sorted([north, south]) and await get(leela, "/reports/hospitals") == [north]
        for kind in ("enrolment-summary", "visit-compliance"):
            headers, rows = await server._role_report_rows(boss, kind, [study["id"]])
            assert headers[1] == "Hospital" and [r[1] for r in rows] == [north, south, "Hospital not clear"]
        headers, rows = await server._role_report_rows(boss, "enrolment-summary", [study["id"]])
        assert [r[headers.index("Enrolled")] for r in rows] == [2, 1, 1] and [r[headers.index("Target")] for r in rows] == [30, "", ""]
        headers, rows = await server._role_report_rows(boss, "patient-status", [study["id"]], hospitals=[south])
        assert "Hospital" in headers and len(rows) == 1
        # A hospital is one hospital: no such column, nothing to choose.
        doc = await someone("pi", care, "Doc")
        own = await trial(doc)
        await patient(own, doc)
        assert await get(doc, "/reports/hospitals") == [] and "Hospital" not in (await server._role_report_rows(doc, "enrolment-summary", [own["id"]]))[0]
    run(flow())


# 119 -------------------------------------------------------------------------------------------------------------
def test_the_administrator_edits_phase_and_ctri_number_and_an_unchanged_save_writes_nothing():
    async def flow():
        care = await org("Care", "site")
        boss = await someone("site", care, "Boss", org_admin=True)
        pi = await someone("pi", care, "Pi")
        study = await trial(pi, phase="Phase 2", ctri_number="CTRI/1", condition="Asthma")
        path = f"/org/{care['id']}/trials/{study['id']}"
        row = next(t for t in await get(boss, f"/org/{care['id']}/trials") if t["id"] == study["id"])
        assert (row["phase"], row["ctri_number"], row["condition"]) == ("Phase 2", "CTRI/1", "Asthma")
        audits = lambda: db.audit_logs.count_documents({"trial_id": study["id"]})  # noqa: E731
        before = await audits()
        assert (await call(boss, "PATCH", path, json={"phase": "Phase 2", "ctri_number": "CTRI/1", "condition": "Asthma"})).status_code == 200
        assert await audits() == before
        assert (await call(boss, "PATCH", path, json={"phase": "Phase 3", "ctri_number": ""})).status_code == 200
        kept = await db.trials.find_one({"id": study["id"]})
        assert (kept["phase"], kept.get("ctri_number") or "", kept["condition"]) == ("Phase 3", "", "Asthma") and await audits() == before + 1
    run(flow())


# 121 -------------------------------------------------------------------------------------------------------------
def test_the_chat_with_somebody_who_left_says_who_to_write_to_now():
    async def flow():
        care = await org("Care", "site")
        await db.organizations.update_one({"id": care["id"]}, {"$set": {"phone": "+912012345678"}})
        old, new = await someone("crc", care, "Old"), await someone("crc", care, "New")
        pi = await someone("pi", care, "Pi")
        study, asha = await trial(pi), await someone("patient", {"name": ""}, "Asha")
        treated = await patient(study, pi, crc=old, user_id=asha["id"])
        chat = (await call(asha, "POST", "/conversations", json={"participant_ids": [old["id"]]})).json()
        listed = lambda: get(asha, f"/conversations/{chat['id']}")  # noqa: E731
        assert "closed" not in await listed()
        await db.patients.update_one({"id": treated["id"]}, {"$set": {"crc_id": new["id"]}})
        await db.users.update_one({"id": old["id"]}, {"$set": {"status": "Deactivated"}})
        shut = (await listed())["closed"]
        assert shut == {"name": old["full_name"], "left": True, "next": {"id": new["id"], "name": new["full_name"], "role": "crc"}, "phone": ""}
        assert next(c for c in await get(asha, "/conversations") if c["id"] == chat["id"])["closed"] == shut
        assert (await call(asha, "POST", f"/conversations/{chat['id']}/messages", json={"content": "Hello"})).status_code == 403
        assert (await call(asha, "GET", f"/conversations/{chat['id']}/messages")).status_code == 200
        # Nobody yet: the hospital's phone.
        await db.patients.update_one({"id": treated["id"]}, {"$set": {"crc_id": None, "pi_id": None}})
        shut = (await listed())["closed"]
        assert shut["next"] is None and shut["phone"] == "+912012345678"
    run(flow())
