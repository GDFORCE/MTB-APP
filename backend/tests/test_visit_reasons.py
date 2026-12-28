"""Why a saved visit is changed, outside its days or missed (2026-12-28, screens 260 and 261): the server decides by
itself, asks once, keeps the words with who and when, and lets only the patient's PI and CRC read them."""
import copy
import sys
import uuid
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import server  # noqa: E402
import visit_reasons as vr  # noqa: E402
from test_archived_and_site_numbers import get, org, patient, someone, trial  # noqa: E402
from test_invitation_details import mobile  # noqa: E402
from test_registration_fixes import run  # noqa: E402
from test_right_numbers import day, record  # noqa: E402
from test_twenty_screen_changes import call, missed  # noqa: E402

db = server.db


def test_the_line_about_the_days():
    line = lambda day, first="2026-12-23", last="2026-12-25", plan=None: vr.outside("Visit 3", first, last, plan, day)  # noqa: E731
    assert line("2026-12-27") == "Visit 3 is allowed from 23 to 25 Dec. You entered 27 Dec, 2 days late."
    assert line("2026-12-22") == "Visit 3 is allowed from 23 to 25 Dec. You entered 22 Dec, 1 day early."
    assert not line("2026-12-23") and not line("2026-12-25")
    assert line("2027-01-04", "2026-12-30", "2027-01-02") == "Visit 3 is allowed from 30 Dec 2026 to 2 Jan 2027. You entered 4 Jan, 2 days late."
    assert line("2026-12-24", None, None, "2026-12-23") == "Visit 3 is planned for 23 Dec. You entered 24 Dec, 1 day late."
    assert not line("2026-12-24", None, None, None)                                   # no date yet: nothing is asked
    assert "until 25 Dec" in line("2026-12-27", None) and not line("2026-12-01", None)


def test_a_reason_is_asked_only_when_one_is_needed():
    async def flow():
        care = await org("Care", "site")
        pi, crc = await someone("pi", care, "Pi"), await someone("crc", care, "Crc")
        study = await trial(pi)
        row = await patient(study, pi, record(-28, -28), crc)

        async def save(rec, **more):
            now = await db.patients.find_one({"id": row["id"]})
            return await call(pi, "PUT", f"/patients/{row['id']}/brief", json={"record": rec, "revision": now["brief_revision"], **more})
        kept = lambda: db.visit_reasons.find({"patient_id": row["id"]}).to_list(None)  # noqa: E731

        # Inside its days, and a save that changes nothing: nothing is asked, also not of an older app.
        assert (await save(record(-28, -28, -13))).status_code == 200
        assert (await save(record(-28, -28, -13))).status_code == 200
        assert not await kept()

        # Changed to another day, and outside its days too: asked once, with what was and what is new.
        late = record(-28, -28, -10)
        assert (await save(late)).status_code == 426                                    # an app that knows no reasons
        r = await save(late, reason="")
        assert r.status_code == 428
        ask = r.json()["detail"]["reason_needed"]
        assert (ask["kind"], ask["title"], ask["question"]) == ("changed", "Change Visit 2", "Why is this changed?")
        assert ask["changes"] == [{"what": "Visit 2", "was": vr.words(day(-13)), "now": vr.words(day(-10))}]
        assert ask["text"].endswith("2 days late.")
        assert (await save(late, reason=" .. ")).status_code == 428                      # not a word
        assert (await db.patients.find_one({"id": row["id"]}))["brief"]["record"]["visits"]["V2"][0]["date"] == day(-13)
        r = await save(late, reason="Hospital record says so")
        assert r.status_code == 200, r.text
        said = r.json()["reasons"]
        assert [(x["kind"], x["about"][0]["visit"], x["text"], x["by"]) for x in said] == [
            ("changed", "V2", "Hospital record says so", pi["full_name"])]

        # Taken away again; then missed for the first time.
        r = await save(record(-28, -28), reason="")
        assert r.json()["detail"]["reason_needed"]["changes"][0]["now"] == "Taken away"
        assert (await save(record(-28, -28), reason="Wrong patient")).status_code == 200
        r = await save(missed(record(-28, -28), "V2", -14), reason="")
        ask = r.json()["detail"]["reason_needed"]
        assert (ask["kind"], ask["title"], ask["question"], ask["text"]) == ("missed", "Visit 2 was missed", "Why was it missed?", "")
        assert (await save(missed(record(-28, -28), "V2", -14), reason="Was in hospital")).status_code == 200

        # An answer: free the first time, a reason when it is changed.
        rec = missed(record(-28, -28), "V2", -14)
        moved = copy.deepcopy(rec)
        moved["inputs"]["day1_date"] = [{"value": day(-27), "date": day(-27)}]
        r = await save(moved, reason="")
        assert r.json()["detail"]["reason_needed"]["changes"] == [
            {"what": "Day 1 date", "was": vr.words(day(-28)), "now": vr.words(day(-27))}]

        # A mark that the patient left is free; taking it back is not.
        assert (await save({**rec, "left": {"how": "withdrawn", "date": day(-2)}})).status_code == 200
        r = await save(rec, reason="")
        assert r.json()["detail"]["reason_needed"]["changes"] == [
            {"what": "how the patient left", "was": f"Withdrawn on {vr.words(day(-2))}", "now": "In the study"}]
        assert [x["text"] for x in sorted(await kept(), key=lambda x: x["at"])] == ["Hospital record says so", "Wrong patient", "Was in hospital"]

        # The care team reads the words in the audit trail; their hospital only sees that there is a reason.
        rows = [i for i in (await get(pi, "/audit/entries"))["items"] if i["patient_id"] == row["id"] and i["reason"]]
        assert "Was in hospital" in {i["reason"] for i in rows}
        boss = await someone("site", care, "Boss", org_admin=True)
        seen = [i for i in (await get(boss, "/audit/entries"))["items"] if i["patient_id"] == row["id"] and i["reason"]]
        assert seen and {i["reason"] for i in seen} == {"A reason was given"}
    run(flow())


def test_the_first_visit_when_a_patient_is_added():
    async def flow():
        care = await org("Care", "site")
        pi = await someone("pi", care, "Pi")
        study = await trial(pi)
        await patient(study, pi)

        async def add(rec, **more):
            return await call(pi, "POST", "/patients/invite", json={
                "full_name": "Asha Rao", "dob": "1990-04-02", "phone": mobile(), "trial_id": study["id"],
                "subject_id": f"N-{uuid.uuid4().hex[:6]}", "brief": {"record": rec, **more}, "brief_version": 1})
        assert (await add(record(-9, -9))).status_code == 200                             # on its day: nothing is asked
        assert (await add(record(-9, -4))).status_code == 426
        r = await add(record(-9, -4), reason="")
        assert r.status_code == 428 and r.json()["detail"]["reason_needed"]["kind"] == "outside", r.text
        r = await add(record(-9, -4), reason="Train was cancelled")
        assert r.status_code == 200, r.text
        inv = await db.invitations.find_one({"id": r.json()["id"]})
        assert "reason" not in inv["patient_data"]
        row = await db.visit_reasons.find_one({"invitation_id": inv["id"]})
        assert (row["text"], row["by"], row["about"][0]["visit"]) == ("Train was cancelled", pi["id"], "V1")
    run(flow())


def test_visits_of_an_older_trial():
    async def flow():
        care = await org("Care", "site")
        pi, crc = await someone("pi", care, "Pi"), await someone("crc", care, "Crc")
        study = await trial(pi)
        who = await patient(study, pi, crc=crc, brief=None)
        at = server.now().replace(hour=0, minute=0, second=0, microsecond=0)

        async def visit(name, offset, **more):
            plan = at + timedelta(days=offset)
            doc = {"id": str(uuid.uuid4()), "patient_id": who["id"], "trial_id": study["id"], "seq": 1, "name": name, "status": "scheduled",
                   "scheduled_date": plan, "window_start": plan - timedelta(days=1), "window_end": plan + timedelta(days=1), **more}
            await db.visit_instances.insert_one(doc)
            return doc["id"]
        patch = lambda vid, **body: call(crc, "PATCH", f"/visit-instances/{vid}", json=body)  # noqa: E731
        one, two, three = await visit("Visit 1", -10), await visit("Visit 2", -20), await visit("Visit 3", 5)
        assert (await patch(one, status="completed", scheduled_date=day(-9))).status_code == 200    # in its days
        assert (await patch(one, note="All fine")).status_code == 200                                # not a result or a date
        assert (await patch(one, status="completed", scheduled_date=day(-8))).status_code == 426
        ask = (await patch(one, status="completed", scheduled_date=day(-8), reason="")).json()["detail"]["reason_needed"]
        assert ask["changes"] == [{"what": "Visit 1", "was": vr.words(day(-9)), "now": vr.words(day(-8))}]
        assert ask["text"].endswith("1 day late.")
        assert (await patch(one, status="completed", scheduled_date=day(-8), reason="Typing mistake")).status_code == 200
        assert (await patch(two, status="completed", scheduled_date=day(-3), reason="")).json()["detail"]["reason_needed"]["kind"] == "outside"
        assert (await patch(two, status="missed", reason="")).json()["detail"]["reason_needed"]["kind"] == "missed"
        assert (await patch(two, status="missed", reason="Could not travel")).status_code == 200
        assert (await patch(three, scheduled_date=day(6))).status_code == 200                       # planned for another day
        rows = {v["id"]: v for v in await get(crc, f"/patients/{who['id']}/visits")}
        assert [r["text"] for r in rows[one]["reasons"]] == ["Typing mistake"] and [r["text"] for r in rows[two]["reasons"]] == ["Could not travel"]
        extra = await visit("Safety check", 3, unscheduled=True)
        away = lambda **more: call(crc, "DELETE", f"/patients/{who['id']}/visits/{extra}", **more)  # noqa: E731
        assert (await away()).status_code == 426
        assert (await away(json={"reason": ""})).json()["detail"]["reason_needed"]["changes"][0]["now"] == "Taken away"
        assert (await away(json={"reason": "Added twice"})).status_code == 200
    run(flow())
