"""Nineteen agreed screen changes of 27 December 2026, the server's side: a missed last visit, closed trials, right counts,
Home's days, a visit on a day still to come, who looks after a new patient, invitations sent again, new terms."""
import copy
import sys
import uuid
from datetime import timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import brief_service as bs  # noqa: E402
import new_terms  # noqa: E402
import server  # noqa: E402
from test_archived_and_site_numbers import get, org, patient, site, someone, trial  # noqa: E402
from test_audit_trail import auth  # noqa: E402
from test_invitation_details import mobile  # noqa: E402
from test_registration_fixes import client, run  # noqa: E402
from test_right_numbers import FINISHED, FRESH, LATE, LEFT, day, record  # noqa: E402

db = server.db
ON_BRIEF = {"brief": {"record": {"inputs": record(0)["inputs"], "visits": {}}}, "brief_version": 1}
FAILED = {**record(-10, -10), "left": {"how": "screen_fail", "date": day(-5)}}
# As CODE of test_right_numbers, but a missed visit counts as over and nobody ends the study by hand.
MISSING = '''
from datetime import date, timedelta

def generate_schedule(inputs, today):
    d1 = date.fromisoformat(inputs["day1_date"])
    done, missed = inputs.get("actual_visit_dates") or {}, inputs.get("missed_visits") or {}
    rows = []
    for i, v in enumerate(("V1", "V2", "V3")):
        at = d1 + timedelta(days=14 * i)
        rows.append({"id": v, "visit": v, "n": 1, "name": "Visit %d" % (i + 1), "actual": done.get(v), "target": at.isoformat(),
                     "status": "done" if v in done else "missed" if v in missed else "planned",
                     "window_start": (at - timedelta(days=2)).isoformat(), "window_end": (at + timedelta(days=2)).isoformat()})
    return {"visits": rows, "ended": None, "pending_inputs": [], "flags": []}
'''


async def call(who, method, path, **more):
    async with client() as cli:
        return await cli.request(method, f"/api{path}", headers=auth(who), **more)


def missed(rec, vid, on):
    out = copy.deepcopy(rec)
    out["visits"][vid] = [{"n": 1, "date": day(on), "status": "missed"}]
    return out


# 65 --------------------------------------------------------------------------------------------------------------
def test_only_a_missed_last_visit_means_not_completed(tmp_path):
    from test_right_numbers import BRIEF
    worked = lambda rec: bs.dates({"brief": BRIEF, "template": {"code": MISSING}}, rec, day(0), tmp_path)  # noqa: E731
    two = record(-40, -40, -26)
    last, middle = worked(missed(two, "V3", -12)), worked(missed(FINISHED, "V2", -26))
    assert (last["lastMissedOn"], bs.study_status(last)) == (day(-12), "ended")
    assert "lastMissedOn" not in middle and bs.study_status(middle) == "completed"
    assert "lastMissedOn" not in worked(two) and bs.study_status(worked(two)) == "active"          # still to come
    put_right = worked(FINISHED)                                                                    # changed back to done
    assert "lastMissedOn" not in put_right and bs.study_status(put_right) == "completed"
    assert bs.for_sponsor(last)["lastMissedOn"] == day(-12) and "lastMissedOn" not in bs.for_patient(last)


# 147 -------------------------------------------------------------------------------------------------------------
def test_a_closed_trial_takes_no_new_patients_until_it_opens_again(monkeypatch):
    async def flow():
        care = await org("Care", "site")
        pi = await someone("pi", care, "Pi")
        study = await trial(pi)
        old = await patient(study, pi)
        body = lambda: {"full_name": "Asha Rao", "dob": "1990-04-02", "phone": mobile(), "trial_id": study["id"],  # noqa: E731
                        "subject_id": f"N-{uuid.uuid4().hex[:6]}", **ON_BRIEF}
        waiting = await call(pi, "POST", "/patients/invite", json=body())
        assert waiting.status_code == 200, waiting.text
        inv = waiting.json()
        for field, word in (("status", "terminated"), ("recruitment_status", "Completed")):
            await db.trials.update_one({"id": study["id"]}, {"$set": {field: word}})
            again = await call(pi, "POST", "/patients/invite", json=body())
            assert again.status_code == 409 and word.lower() in again.json()["detail"], again.text
            assert (await call(pi, "POST", f"/invitations/{inv['id']}/resend")).status_code == 409
            async with client() as cli:
                for r in (await cli.get(f"/api/invitations/{inv['token']}"),
                          await cli.post(f"/api/invitations/{inv['token']}/accept", json={})):
                    assert r.status_code == 409 and "closed for new patients" in r.json()["detail"]
            assert [p["id"] for p in await get(pi, "/patients")] == [old["id"]]                    # stays, and can be worked on
            r = await call(pi, "PUT", f"/patients/{old['id']}/brief", json={
                "record": record(0, 0), "revision": (await db.patients.find_one({"id": old["id"]}))["brief_revision"]})
            assert r.status_code == 200, r.text
            await db.trials.update_one({"id": study["id"]}, {"$set": {field: "active" if field == "status" else "Recruiting"}})
        async with client() as cli:
            assert (await cli.get(f"/api/invitations/{inv['token']}")).status_code == 200
        assert (await call(pi, "POST", "/patients/invite", json=body())).status_code == 200
    run(flow())


# 50, 53, 54, 45 --------------------------------------------------------------------------------------------------
def test_a_sponsor_counts_no_screen_failure_as_enrolled_and_sees_who_ended():
    async def flow():
        pharma, care = await org("Pharma", "sponsor"), await org("Care", "site")
        boss = await someone("sponsor", pharma, "Boss", org_admin=True)
        one, two = await someone("pi", care, "One"), await someone("pi", care, "Two")
        study, bare = await trial(boss, pharma["name"], target_enrollment=4), await trial(boss, pharma["name"])
        await site(pharma, study, one, f"{care['name']}, Pune")                # the other PI works there too
        for rec, pi in ((FRESH, one), (FAILED, one), (LEFT, two), (FINISHED, two)):
            await patient(study, pi, rec)
        await patient(bare, one)
        home = await get(boss, "/sponsor/dashboard")
        cards = {t["id"]: t for t in home["trials"]}
        assert (cards[study["id"]]["enrolled_count"], cards[study["id"]]["target_enrollment"]) == (3, 4)
        assert not cards[bare["id"]]["target_enrollment"]
        assert (home["portfolio"]["enrolled"], home["portfolio"]["enrollment_pct"]) == (3, 75)
        there = {t["id"]: t["pi_names"] for card in home["sites"] for t in card["trials"]}
        assert sorted(there[study["id"]]) == sorted([one["full_name"], two["full_name"]])
        assert there[bare["id"]] == [one["full_name"]]                            # only the PI of that trial
        funnel = cards[study["id"]]["recruitment"]
        assert (funnel["ended"], funnel["completed"]) == (1, 1), funnel
        await db.trials.update_one({"id": bare["id"]}, {"$set": {"status": "terminated"}})
        assert next(t for t in await get(one, "/trials") if t["id"] == bare["id"])["status"] == "terminated"
    run(flow())


# 3, 4, 5, 112 ----------------------------------------------------------------------------------------------------
def test_home_counts_every_visit_of_every_day_and_names_the_next_ones():
    async def flow():
        care, other = await org("Care", "site"), await org("Other", "site")
        pi, desk, far = await someone("pi", care, "Pi"), await someone("site", care, "Desk"), await someone("pi", other, "Far")
        study = await trial(pi)
        for _ in range(12):                                                  # 12 come today, their Visit 2 is in 14 days
            await patient(study, pi, {"inputs": record(0)["inputs"], "visits": {}})
        await patient(study, pi, {"inputs": record(4)["inputs"], "visits": {}})                      # day 4 and day 18
        await patient(study, pi, record(-15, -15))                                                   # Visit 2 was yesterday
        await patient(study, far, {"inputs": record(0)["inputs"], "visits": {}})                     # another hospital's
        gone = await trial(pi, archived=True)
        await patient(gone, pi, {"inputs": record(0)["inputs"], "visits": {}})
        want = {day(-1): 1, day(0): 12, day(4): 1, day(13): 1, day(14): 12, day(18): 1}
        for who, path in ((pi, "/pi/dashboard"), (desk, "/site/dashboard")):
            body = await get(who, path)
            assert len(body["day_counts"]) == 21 and {k: v for k, v in body["day_counts"].items() if v} == want, path
        still_open, first, *_ = shown = body["next_visits"]
        assert len(shown) == 3
        # Yesterday's visit can still take place today: it is counted at the top and named first (2026-12-28).
        assert (still_open["name"], still_open["scheduled_date"][:10]) == ("Visit 2", day(-1))
        assert body["today"] == {"total": 13, "completed": 0, "pending": 13, "overdue": 0}
        assert (first["name"], first["scheduled_date"][:10], first["pi_name"], first["trial_title"]) == (
            "Visit 1", day(0), pi["full_name"], "Study")
        assert "Made Up" not in str(body)                                                            # numbers, never names
    run(flow())


# 71 --------------------------------------------------------------------------------------------------------------
def test_a_visit_cannot_be_recorded_on_a_day_still_to_come():
    async def flow():
        care = await org("Care", "site")
        pi = await someone("pi", care, "Pi")
        row = await patient(await trial(pi), pi, record(-14, -14))

        async def save(rec):
            now = await db.patients.find_one({"id": row["id"]})
            return await call(pi, "PUT", f"/patients/{row['id']}/brief", json={"record": rec, "revision": now["brief_revision"], "reason": "wrong day typed"})
        for ahead in (1, 365):
            for rec in (record(-14, -14, ahead), missed(record(-14, -14), "V2", ahead)):
                r = await save(rec)
                assert r.status_code == 422 and "still to come" in r.json()["detail"], r.text
        assert (await save(record(-14, -14, -7))).status_code == 200                                 # outside its days: allowed
        assert (await save(record(-14, -14, 0))).status_code == 200                                  # today
        # A future day saved before this rule does not block the next change.
        await db.patients.update_one({"id": row["id"]}, {"$set": {"brief.record": record(-14, -14, 9)}})
        kept = {**record(-14, -14, 9)}
        kept["inputs"] = {**kept["inputs"], "E1": [{"value": day(0), "date": day(0)}]}
        assert (await save(kept)).status_code == 200
        # The same when the patient is added: the first visit cannot be on a day still to come.
        study = await db.trials.find_one({"id": row["trial_id"]})

        async def add(rec):
            return await call(pi, "POST", "/patients/invite", json={
                "full_name": "Asha Rao", "dob": "1990-04-02", "phone": mobile(), "trial_id": study["id"],
                "subject_id": f"N-{uuid.uuid4().hex[:6]}", **ON_BRIEF, "brief": {"record": rec}})
        late = await add(record(5, 5))
        assert late.status_code == 422 and "still to come" in late.json()["detail"], late.text
        assert (await add(record(-3, -3))).status_code == 200
    run(flow())


# 167 -------------------------------------------------------------------------------------------------------------
def test_who_looks_after_a_new_patient_is_shown_and_a_crc_picks_a_pi_of_their_hospital():
    async def flow():
        care, other = await org("Care", "site"), await org("Other", "site")
        one, two, crc = [await someone(r, care, w) for r, w in (("pi", "One"), ("pi", "Two"), ("crc", "Crc"))]
        gone, far = await someone("pi", care, "Gone", status="Deactivated"), await someone("pi", other, "Far")
        study = await trial(one)
        await patient(study, one, crc=crc)
        await patient(study, far)
        body = await get(crc, "/patients/invite/staff", trial_id=study["id"])
        assert (body["pi"]["id"], body["crc"]["id"]) == (one["id"], crc["id"])
        # Only One works on this trial, so the app takes them and asks nothing (owner, 2026-12-28).
        assert {p["id"]: p["on_trial"] for p in body["pis"]} == {one["id"]: True, two["id"]: False}
        # A trial without patients goes to the PI who works on it, not to the first who joined the hospital.
        fresh = await trial(two)
        await db.trial_team.insert_one({"id": str(uuid.uuid4()), "trial_id": fresh["id"], "user_id": crc["id"], "organization": care["name"]})
        body = await get(crc, "/patients/invite/staff", trial_id=fresh["id"])
        assert body["pi"]["id"] == two["id"]
        assert {p["id"]: p["on_trial"] for p in body["pis"]} == {one["id"]: False, two["id"]: True}
        mine = await get(one, "/patients/invite/staff", trial_id=study["id"])
        assert (mine["pi"]["id"], mine["crc"]["id"], mine["pis"]) == (one["id"], crc["id"], [])

        async def invite(pi):
            return await call(crc, "POST", "/patients/invite", json={
                "full_name": "Asha Rao", "dob": "1990-04-02", "phone": mobile(), "trial_id": study["id"], "pi_id": pi["id"],
                "subject_id": f"N-{uuid.uuid4().hex[:6]}", **ON_BRIEF})
        r = await invite(two)
        assert r.status_code == 200, r.text
        kept = await db.invitations.find_one({"id": r.json()["id"]})
        assert kept["patient_data"]["pi_id"] == two["id"] and kept["patient_data"]["crc_id"] == crc["id"]
        assert [(await invite(pi)).status_code for pi in (far, gone)] == [403, 400]
        # In an SMO only the PIs of the hospital the CRC works at.
        smo = await org("Smo", "smo")
        east, west = [await someone("pi", smo, w, sites=[w]) for w in ("East", "West")]
        helper = await someone("crc", smo, "Helper", sites=["East"])
        study = await trial(east)
        await patient(study, east, crc=helper)
        assert [p["id"] for p in (await get(helper, "/patients/invite/staff", trial_id=study["id"]))["pis"]] == [east["id"]]
        crc = helper
        assert (await invite(west)).status_code == 403
    run(flow())


# 35 --------------------------------------------------------------------------------------------------------------
def test_sending_again_says_what_really_went_out(monkeypatch):
    sent = []
    monkeypatch.setattr(server.otp_service, "send_invitation_sms", lambda *a, **k: sent.append(a))
    monkeypatch.setenv("MSG91_AUTHKEY", "")

    async def flow():
        care = await org("Care", "site")
        pi = await someone("pi", care, "Pi")
        study = await trial(pi)
        inv = (await call(pi, "POST", "/patients/invite", json={
            "full_name": "Asha Rao", "dob": "1990-04-02", "phone": mobile(), "trial_id": study["id"], "subject_id": "N-1", **ON_BRIEF})).json()

        async def again():
            r = (await call(pi, "POST", f"/invitations/{inv['id']}/resend")).json()
            return r["sms_sent"], r["sms_limit"], r["email_sent"]
        assert await again() == (False, None, False) and not sent                                    # SMS not set up yet
        monkeypatch.setenv("MSG91_AUTHKEY", "x")
        monkeypatch.setenv("MSG91_INVITE_TEMPLATE_ID", "x")
        assert [await again() for _ in range(4)] == [(True, None, False)] * 3 + [(False, 3, False)] and len(sent) == 3
    run(flow())


# 37 --------------------------------------------------------------------------------------------------------------
@pytest.fixture
def versions():
    """The published versions as they were are put back afterwards."""
    async def read():
        return await db.terms_versions.find({}).to_list(None)

    async def back(rows):
        await db.terms_versions.delete_many({})
        if rows:
            await db.terms_versions.insert_many(rows)
    rows = run(read())
    run(back([]))
    yield
    run(back(rows))


def test_everyone_is_asked_once_for_each_new_version_and_every_acceptance_is_kept(versions):
    async def flow():
        care = await org("Care", "site")
        them = [await someone(role, care, role) for role in ("pi", "crc", "site", "patient", "sponsor", "admin")]
        him = them[3]
        before = server.now() - timedelta(days=90)
        await db.users.update_one({"id": him["id"]}, {"$set": {"terms_accepted_at": before, "terms_version": "1.0"}})

        async def publish(kind, version, **more):
            row = {"id": str(uuid.uuid4()), "type": kind, "version": version, "content": f"Text {version}", "status": "active",
                   "asksEveryone": True, "changeSummary": "Shorter", "activatedAt": server.now(), **more}
            await db.terms_versions.update_many({"type": kind, "status": "active"}, {"$set": {"status": "superseded"}})
            await db.terms_versions.insert_one(dict(row))
            return row
        asked = lambda who: get(who, "/auth/new-terms")  # noqa: E731
        await publish("ToS", "1.0", asksEveryone=False)                                              # one of before: nobody
        assert [await asked(who) for who in them] == [[]] * 6
        privacy, terms = await publish("Privacy", "2.0"), await publish("ToS", "2.0")
        for who in them:
            assert [r["id"] for r in await asked(who)] == [terms["id"], privacy["id"]]
            left = await call(who, "POST", f"/auth/new-terms/{terms['id']}/accept")
            assert [r["id"] for r in left.json()] == [privacy["id"]]
            assert (await call(who, "POST", f"/auth/new-terms/{privacy['id']}/accept")).json() == []
            assert await asked(who) == []
        newest = await publish("ToS", "3.0")
        assert [r["version"] for r in await asked(him)] == ["3.0"]
        assert (await call(him, "POST", f"/auth/new-terms/{newest['id']}/accept")).json() == []
        kept = [(r["type"], r["version"]) for r in await new_terms.history(db) if r["user_id"] == him["id"]]
        assert kept == [("ToS", "3.0"), ("Privacy", "2.0"), ("ToS", "2.0"), ("ToS", "1.0")]
        assert (await call(him, "POST", "/auth/new-terms/nothing/accept")).status_code == 404
        assert await new_terms.accepted_by(db, terms) == 6 and await new_terms.accepted_by(db, newest) == 1
    run(flow())
