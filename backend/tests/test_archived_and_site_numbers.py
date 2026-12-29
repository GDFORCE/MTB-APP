"""Twelve wrong lists and numbers of the profile audit (2026-12-27): 51, 52, 56, 113, 119, 122, 137, 266, 355, 359 (401 is
in test_audit_trail.py, 243 in the app's trial-filters.test.ts)."""
import sys
import uuid
from datetime import timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import local_day  # noqa: E402
import server  # noqa: E402
import admin_routes  # noqa: E402  (server loads it)
from test_audit_trail import auth, person  # noqa: E402
from test_registration_fixes import client, run  # noqa: E402
from test_right_numbers import BRIEF, CODE, FRESH, LATE, day  # noqa: E402


def name(word):
    return f"{word} {uuid.uuid4().hex[:6]}"


async def org(word, kind):
    row = {"id": str(uuid.uuid4()), "name": name(word), "type": kind, "status": "active"}
    row["name_key"] = server.organization_name_key(row["name"])
    await server.db.organizations.insert_one(dict(row))
    return row


async def someone(role, organization, word, **more):
    row = person(role, organization["name"], word, **more)
    await server.db.users.insert_one(dict(row))
    return row


async def trial(by, sponsor="", **more):
    row = {"id": str(uuid.uuid4()), "protocol_id": f"P-{uuid.uuid4().hex[:6]}", "title": "Study", "created_by": by["id"],
           "sponsor_name": sponsor, "status": "active", "created_at": server.now(), **more}
    await server.db.trials.insert_one(dict(row))
    await server.db.trial_briefs.insert_one({"trial_id": row["id"], "version": 1, "view": {}, "brief_md": "",
                                             "brief": BRIEF, "template": {"code": CODE}})
    return row


async def patient(study, pi, rec=FRESH, crc=None, **more):
    row = {"id": str(uuid.uuid4()), "trial_id": study["id"], "pi_id": pi["id"], "crc_id": (crc or {}).get("id"),
           "full_name": "Made Up", "subject_id": f"S-{uuid.uuid4().hex[:6]}", "status": "active", "brief": {"record": rec},
           "brief_version": 1, "brief_revision": 1, "created_at": server.now(), **more}
    await server.db.patients.insert_one(dict(row))
    return row


async def site(owner, study, pi, called, **more):
    row = {"id": str(uuid.uuid4()), "org_id": owner["id"], "name": called, "user_id": pi["id"], "pi_name": pi["full_name"],
           "pi_email": pi["email"], "trial_ids": [study["id"]], "status": "active", **more}
    await server.db.org_sites.insert_one(dict(row))
    return row


async def get(who, path, **params):
    async with client() as cli:
        r = await cli.get(f"/api{path}", headers=auth(who), params=params)
    assert r.status_code == 200, (path, r.text)
    return r.json()


async def archive(study, on=True):
    await server.db.trials.update_one({"id": study["id"]}, {"$set": {"archived": on}})


def test_an_archived_trial_asks_for_nothing_until_it_is_back():
    async def flow():
        care = await org("Care", "site")
        pi, crc, desk = [await someone(r, care, r) for r in ("pi", "crc", "site")]
        study = await trial(pi)
        late = await patient(study, pi, LATE, crc)
        old = await patient(study, pi, crc=crc, brief=None)
        await server.db.visit_instances.insert_one({
            "id": str(uuid.uuid4()), "patient_id": old["id"], "trial_id": study["id"], "name": "Old visit", "status": "scheduled",
            "scheduled_date": server.now() - timedelta(days=9), "window_end": server.now() - timedelta(days=6)})

        async def asked():
            out = []
            for who, home in ((pi, "/pi/dashboard"), (crc, "/crc/dashboard")):
                body = await get(who, home)
                coming = [v for v in await get(who, "/calendar/team", **{"from": day(-30), "to": day(30)}) if v["status"] != "completed"]
                out += [len(await get(who, "/tasks")), body["today"]["overdue"], len(coming),
                        len((await get(who, "/brief/attention"))["patients"]),
                        sum(p["overdue_count"] for p in await get(who, "/patients"))]
            return out, len((await get(desk, "/site/dashboard"))["tasks"])
        before = await asked()
        assert min(before[0]) > 0 and before[1] > 0, before
        await archive(study)
        assert await asked() == ([0] * 10, 0)
        kept = await get(pi, "/calendar/team", **{"from": day(-30), "to": day(30)})
        assert [(v["patient_id"], v["status"]) for v in kept] == [(late["id"], "completed")]        # what was recorded stays
        assert len(await get(pi, "/patients")) == 2
        await archive(study, False)
        assert await asked() == before
    run(flow())


def test_an_archived_trial_sends_no_notices(monkeypatch):
    async def flow():
        care = await org("Care", "site")
        pi, him = await someone("pi", care, "Pi"), await someone("patient", {"name": ""}, "Him")
        study = await trial(pi)
        row = await patient(study, pi, FRESH, user_id=him["id"])
        at = server.now().replace(hour=9)
        shown = {"visit": "V2", "n": 1, "name": "Visit 2", "status": "planned", "date": at.date().isoformat(),
                 "earliest": at.date().isoformat(), "latest": at.date().isoformat()}

        async def worked(_db, patients, _day, memo=None):
            return {p["id"]: ({"brief": BRIEF}, {"asOf": _day, "ended": None, "pending": [], "visits": [shown]}) for p in patients}
        monkeypatch.setattr(server.brief_routes, "schedules_for", worked)

        async def titles():
            rows = await server.db.notifications.find({"patient_id": row["id"], "user_id": him["id"], "withdrawn": {"$ne": True}}).to_list(None)
            return [n["title"] for n in rows]
        await archive(study)
        await server.brief_notification_pass(at)
        assert await titles() == []
        await archive(study, False)
        await server.brief_notification_pass(at)
        assert "Visit today" in await titles()
        await archive(study)                                         # taken back, and said again once it returns
        await server.brief_notification_pass(at)
        assert "Visit today" not in await titles()
        await archive(study, False)
        await server.brief_notification_pass(at)
        assert (await titles()).count("Visit today") == 1
    run(flow())


def test_portfolio_numbers_leave_out_archived_trials_and_missing_parts():
    async def flow():
        pharma, care = await org("Pharma", "sponsor"), await org("Care", "site")
        boss, pi = await someone("sponsor", pharma, "Boss", org_admin=True), await someone("pi", care, "Pi")
        empty = (await get(boss, "/sponsor/dashboard"))["portfolio"]
        assert (empty["health_score"], empty["status"]) == (None, "no_portfolio_data")
        aimed, open_, gone = [await trial(boss, pharma["name"], **more) for more in (
            {"target_enrollment": 4}, {}, {"target_enrollment": 100, "archived": True})]
        assert (await get(boss, "/sponsor/dashboard"))["portfolio"]["health_score"] == 0     # 0 of 4, nothing else known
        for study in (aimed, open_, gone):
            await patient(study, pi, LATE if study is gone else FRESH)
        body = await get(boss, "/sponsor/dashboard")
        total = body["portfolio"]
        assert (total["enrolled"], total["target"], total["enrollment_pct"], total["alerts"]) == (1, 4, 25, 0)
        assert (total["compliance_pct"], total["adherence_pct"]) == (100, None)
        assert total["health_score"] == 62 and total["recruitment"]["active"] == 2           # (25 + 100) / 2, not 75
        assert {t["status"] for t in body["trials"]} == {"active", "archived"} and body["totals"]["subjects"] == 2      # as Patient Stats says at its top
        [card] = body["sites"]
        assert (card["performance_score"], card["enrolled"], card["target_enrollment"], card["overdue_visits"]) == (100, 2, None, 0)
        # The site has no target of its own: the trial's 4 is never shown as the site's.
    run(flow())


def test_scores_use_only_what_is_known():
    assert server._score(None, None, None) is None and server._score(50, None, None) == 50
    assert server._score(250, 50, None) == 75 and server._score(0, None, None) == 0
    rows = [{"trial_id": t} for t in ("a", "a", "b", "c")]
    assert server._enrolment(rows, {"a": 10, "b": None}) == (2, 10, 20)
    assert server._enrolment(rows, {"a": None, "b": 0}) == (3, 0, None)


def test_patients_are_counted_at_the_site_of_their_pi_however_it_is_written():
    async def flow():
        pharma, apollo, other = await org("Pharma", "sponsor"), await org("Apollo Hospitals", "site"), await org("Other", "site")
        boss = await someone("sponsor", pharma, "Boss", org_admin=True)
        pi, colleague, stranger = await someone("pi", apollo, "Pi"), await someone("pi", apollo, "Mate"), await someone("pi", other, "Far")
        study = await trial(boss, pharma["name"], target_enrollment=10)
        called = name("Apollo, Chennai")
        await site(pharma, study, pi, called)
        for who in (pi, colleague, stranger):
            await patient(study, who)
        for body in (await get(boss, "/sponsor/dashboard"), await get(boss, f"/sponsor/trials/{study['id']}")):
            assert {s["name"]: s["enrolled"] for s in body["sites"]} == {called: 2, other["name"]: 1}
    run(flow())


def test_a_cro_sees_the_hospitals_of_a_trial_shared_with_it_and_only_of_that_one():
    async def flow():
        pharma, cro, care = await org("Pharma", "sponsor"), await org("Cro", "cro"), await org("Care", "site")
        boss, helper = await someone("sponsor", pharma, "Boss", org_admin=True), await someone("cro", cro, "Cro", org_admin=True)
        pi, secret, mate = [await someone("pi", care, w) for w in ("Named", "Secret", "Mate")]
        shared, private = await trial(boss, pharma["name"]), await trial(boss, pharma["name"])
        called = name("Care City")
        row = await site(pharma, shared, pi, called, trial_ids=[shared["id"], private["id"]],
                         trial_pis=[{"trial_id": private["id"], "user_id": secret["id"], "pi_name": secret["full_name"], "pi_email": secret["email"]}])
        await site(pharma, private, secret, name("Hidden"))
        assert (await get(helper, "/sponsor/dashboard"))["sites"] == []
        await server.db.org_trial_access.insert_one({"id": str(uuid.uuid4()), "org_id": cro["id"], "trial_id": shared["id"],
                                                     "granted": True, "owner_org_name": pharma["name"]})
        home, page = await get(helper, "/sponsor/dashboard"), await get(helper, f"/sponsor/trials/{shared['id']}")
        # A trial the organization may only look at is in no number or list of Home (2026-12-28, no. 126); it can be opened.
        assert (home["sites"], home["trials"], [t["id"] for t in home["looking_trials"]]) == ([], [], [shared["id"]])
        assert [(s["id"], s["name"], s["pi_name"]) for s in page["sites"]] == [(row["id"], called, pi["full_name"])]
        for unwanted in (secret, mate):
            assert unwanted["full_name"] not in str(home) + str(page) and unwanted["email"] not in str(home) + str(page)
        # The sponsor itself still changes it, and a hospital in the trial does not see the others.
        mine = next(s for s in (await get(boss, "/sponsor/dashboard"))["sites"] if s["name"] == called)
        assert all(t["can_change_site"] for t in mine["trials"])
        far = await someone("pi", await org("Far", "site"), "Far")
        await patient(shared, far)
        theirs = [await get(far, f"/trials/{shared['id']}/{part}") for part in ("recruitment", "team")]
        assert called not in str(theirs) and pi["full_name"] not in str(theirs)
    run(flow())


def test_an_smo_is_not_one_of_its_hospitals():
    async def flow():
        smo = await org("Smo", "smo")
        east, west = name("East"), name("West")
        desk, pi, both, crc = [await someone(r, smo, w, sites=s) for r, w, s in (
            ("smo", "Desk", ["SMO office"]), ("pi", "Pi", [east]), ("pi", "Both", [east, west]), ("crc", "Crc", [west]))]
        study = await trial(pi)
        for called in (east, west):
            await site(smo, study, pi, called)
        rows = {(await patient(study, who, crc=helper))["id"]: at for who, helper, at in (
            (pi, crc, east), (both, crc, west), (both, None, ""))}                    # two hospitals: not guessed
        home = await get(desk, "/smo/dashboard")
        assert home["totals"]["sites"] == 2 and {s["id"]: s["site"] for s in home["subjects"]} == rows
        # The Sites page names the same hospitals as the number on Home, each once; one without a trial yet as well.
        assert await get(desk, "/my-sites") == sorted([east, west], key=str.lower)
        far = name("Far")
        await server.db.org_sites.insert_one({"id": far, "org_id": smo["id"], "name": far, "trial_ids": []})
        assert (await get(desk, "/smo/dashboard"))["totals"]["sites"] == 3 == len(await get(desk, "/my-sites"))
        boss = await someone("smo", smo, "Boss", org_admin=True)
        assert [t["own_sites"] for t in await get(boss, "/trials")] == [sorted([east, west])]
        [listed] = await get(pi, "/trials")
        assert listed["site_names"] == [east] and listed["site_name"] == east          # the patient of West is not theirs to see
        assert smo["name"] not in (await get(pi, "/pi/dashboard"))["sites"]
    run(flow())


def test_home_counts_every_row_and_new_trials_do_not_vanish():
    async def flow():
        care = await org("Care", "site")
        pi, desk = await someone("pi", care, "Pi"), await someone("site", care, "Desk")
        noise = [{"id": str(uuid.uuid4()), "protocol_id": "NOISE", "title": "x", "created_by": "nobody", "sponsor_name": "Nobody"}
                 for _ in range(1010)]
        await server.db.trials.insert_many([dict(t) for t in noise])
        try:
            study = await trial(pi)
            old = await patient(study, pi, brief=None)
            start = local_day.start_of_today()
            await server.db.visit_instances.insert_many([
                {"id": str(uuid.uuid4()), "patient_id": old["id"], "trial_id": study["id"], "name": "Visit", "status": status,
                 "scheduled_date": start + timedelta(days=shift)}
                for status, shift, n in (("overdue", -9, 130), ("scheduled", 0, 5), ("scheduled", 60, 3)) for _ in range(n)])
            home = await get(desk, "/site/dashboard")
            kinds = [t["type"] for t in home["tasks"]]
            assert (kinds.count("overdue_visit"), kinds.count("visit_today")) == (130, 5)
            assert [t["id"] for t in home["trials"]] == [study["id"]] == [t["id"] for t in await get(pi, "/trials")]
        finally:
            await server.db.trials.delete_many({"id": {"$in": [t["id"] for t in noise]}})
    run(flow())


def test_the_sign_in_report_has_the_sign_ins_of_the_readers_days():
    async def flow():
        care = await org("Care", "site")
        who = await someone("pi", care, "Reader")
        async with client() as cli:
            for password in ("wrong", "Right@123"):
                await cli.post("/api/auth/login", json={"email": who["email"], "password": password})
        # 1 March, 22:00 UTC is already 2 March in India.
        await server.db.audit_logs.insert_one({"id": str(uuid.uuid4()), "user_id": who["id"], "user_name": who["full_name"], "role": "pi",
                                               "action": "auth.login", "created_at": server.datetime(2026, 3, 1, 22, tzinfo=server.timezone.utc)})

        async def rows(*days):
            return [r[3] for r in (await admin_routes._report_rows("login-activity", *days))[1] if r[1] == who["full_name"]]
        assert sorted(await rows(None, None)) == ["auth.login", "auth.login", "auth.login_failed"]
        token = local_day.begin("Asia/Kolkata")
        try:
            assert await rows("2026-03-02", "2026-03-02") == ["auth.login"] and await rows("2026-03-01", "2026-03-01") == []
        finally:
            local_day.end(token)
        with pytest.raises(server.HTTPException):
            await admin_routes._report_rows("login-activity", "2026-03-02", "2026-03-01")
    run(flow())
