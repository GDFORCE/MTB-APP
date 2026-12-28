"""Wrong numbers (whole-app check of 24 December 2026, nos. 11, 28, 29, 31 and 70): how far each patient is, what
compliance counts, which study ID and which PI and hospital are shown."""
import sys
import uuid
from datetime import timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import brief_service as bs  # noqa: E402
import server  # noqa: E402
from test_access_fixes import address, bearer, hospital, invite, join, mail, org_of, trial_of  # noqa: E402,F401
from test_registration_fixes import client, codes, run  # noqa: E402,F401
from test_trials_and_pis import add_site  # noqa: E402

BRIEF = {"visits": [{"id": v} for v in ("V1", "V2", "V3")], "decisions": [], "activities": [],
         "events": [{"id": "E1", "name": "Withdrawal", "inputs": []}],
         "inputs": [{"id": "day1_date", "type": "date", "stage": "initial"}]}
# Three visits two weeks apart, +/- 2 days. The study ends with the last one, or with a withdrawal.
CODE = '''
from datetime import date, timedelta

def generate_schedule(inputs, today):
    d1 = date.fromisoformat(inputs["day1_date"])
    done = inputs.get("actual_visit_dates") or {}
    gone = next((e["date"] for e in inputs.get("events") or [] if e["id"] == "E1"), None)
    rows = []
    for i, v in enumerate(("V1", "V2", "V3")):
        day = d1 + timedelta(days=14 * i)
        rows.append({"id": v, "visit": v, "n": 1, "name": "Visit %d" % (i + 1), "actual": done.get(v),
                     "status": "done" if v in done else "cancelled" if gone else "planned", "target": day.isoformat(),
                     "window_start": (day - timedelta(days=2)).isoformat(), "window_end": (day + timedelta(days=2)).isoformat()})
    end = gone or done.get("V3")
    return {"visits": rows, "ended": {"date": end, "why": "stated"} if end else None, "pending_inputs": [], "flags": []}
'''
TODAY = server.now().date()


def day(offset):
    return (TODAY + timedelta(days=offset)).isoformat()


def record(start, *done, left=None):
    """A patient whose Day 1 was ``start`` days from today; ``done`` = the days (from today) visits took place."""
    return {"inputs": {"day1_date": [{"value": day(start), "date": day(start)}],
                       **({"E1": [{"value": day(left), "date": day(left)}]} if left is not None else {})},
            "visits": {f"V{i + 1}": [{"n": 1, "date": day(d), "status": "done"}] for i, d in enumerate(done)}}


FINISHED, LEFT = record(-40, -40, -26, -12), record(-40, -40, left=-30)
LATE, FRESH = record(-20, -20), record(0, 0)          # Visit 2 closed 4 days ago; 1 of 3 done and nothing else due


def dates(rec, root):
    out = bs.dates({"brief": BRIEF, "template": {"code": CODE}}, rec, TODAY.isoformat(), root)
    assert not out.get("error"), out
    return out


@pytest.mark.parametrize("rec, status, done", [(FINISHED, "completed", 3), (LEFT, "ended", 1), (LATE, "active", 1),
                                               (FRESH, "active", 1)])
def test_a_finished_patient_is_completed_and_one_who_left_is_not(rec, status, done, tmp_path):
    out = dates(rec, tmp_path)
    assert bs.study_status(out) == status and bs.visit_counts(out)["completed"] == done


def test_leaving_on_the_day_of_the_last_visit_or_after_two_of_three_is_not_completed(tmp_path):
    assert bs.study_status(dates(record(-40, -40, -26, left=-26), tmp_path)) == "ended"
    assert bs.study_status(dates(record(-40, -40, -26, left=-20), tmp_path)) == "ended"


def test_the_overdue_visit_is_the_one_that_is_late(tmp_path):
    late = bs.first_overdue(dates(LATE, tmp_path))
    assert (late["id"], late["status"], late["window_end"]) == ("V2#1", "overdue", day(-4))
    assert bs.first_overdue(dates(FRESH, tmp_path)) is None and bs.first_overdue(dates(LEFT, tmp_path)) is None


def test_the_patient_list_names_the_late_visit_and_the_next_one(tmp_path, monkeypatch):
    """Profile audit 36 (owner, 2026-12-27): the late visit stays on the card beside the next one until it is recorded."""
    import brief_routes
    from fake_db import DB

    def card(rec):
        async def schedule(_db, _patient, _day):
            return {}, dates(rec, tmp_path)
        monkeypatch.setattr(brief_routes, "schedule_for", schedule)
        p = {"trial_id": "t", "brief": {"record": rec}}
        run(brief_routes.summarize_patients(DB(), [p], TODAY.isoformat()))
        name = lambda v: v and (v["name"], v["scheduled_date"])  # noqa: E731
        return p["status"], name(p["overdue_visit"]), p["overdue_count"], name(p["next_visit"])
    late, last = ("Visit 2", day(-6)), ("Visit 3", day(8))
    assert card(LATE) == ("overdue", late, 1, last)
    assert card(record(-20, -20, -6)) == ("active", None, 0, last)                     # recorded: only the next one
    assert card(record(-20)) == ("overdue", ("Visit 1", day(-20)), 2, last)           # two late: the first, and how many
    assert card(record(-40, -40, -26)) == ("overdue", ("Visit 3", day(-12)), 1, ("Visit 3", day(-12)))   # nothing after it
    assert card(LEFT)[1:3] == (None, 0)


def test_a_dated_visit_that_waits_for_an_entry_is_next_after_a_late_one():
    row = lambda v, status, d: {"visit": v, "n": 1, "name": v, "status": status, "date": d, "earliest": d, "latest": d}  # noqa: E731
    out = {"asOf": "2027-01-10", "visits": [row("V1", "planned", "2027-01-05"), row("V2", "waiting", "2027-01-20")]}
    assert bs.summary(out)["next_visit"]["name"] == "V2" and bs.first_overdue(out)["name"] == "V1"


def test_compliance_counts_only_visits_that_were_due():
    # nothing was due yet: there is no number, not 100 %
    score = lambda done, missed=0, overdue=0: server._visit_compliance(  # noqa: E731
        {"completed": done, "missed": missed, "overdue": overdue})
    assert [score(1), score(0), score(1, missed=1), score(3, overdue=1), score(0, overdue=2)] == [100, None, 50, 75, 0]


async def patients_of(trial, pi, *records, crc=None):
    await server.db.trial_briefs.insert_one({"trial_id": trial["id"], "version": 1, "view": {}, "brief_md": "",
                                             "brief": BRIEF, "template": {"code": CODE}})
    rows = [{"id": str(uuid.uuid4()), "trial_id": trial["id"], "pi_id": pi["user"]["id"], "crc_id": crc,
             "full_name": f"Patient {i}", "avatar_initials": "PA", "subject_id": f"SUBJ-{i + 1:04d}", "status": "active",
             "brief": {"record": rec}, "brief_version": 1, "brief_revision": 1, "created_at": server.now()}
            for i, rec in enumerate(records)]
    await server.db.patients.insert_many([dict(r) for r in rows])
    return rows


async def get(cli, who, path, **params):
    r = await cli.get(f"/api{path}", headers=bearer(who), params=params)
    assert r.status_code == 200, (path, r.text)
    return r.json()


def test_the_trial_page_and_the_dashboards_show_how_far_patients_are(codes, mail):
    async def flow():
        async with client() as cli:
            sponsor, pi = await join(cli, codes), await hospital(cli, codes, role="PI")
            trial = await trial_of(cli, sponsor)
            await add_site(cli, sponsor, trial, pi["user"]["email"], pi["user"]["organization"])
            await patients_of(trial, pi, FINISHED, LEFT, LATE, FRESH)

            page = await get(cli, sponsor, f"/sponsor/trials/{trial['id']}")
            seen = {s["subject_id"]: s for s in page["subjects"]}
            assert [seen[f"SUBJ-000{i}"]["visits_completed"] for i in (1, 2, 3, 4)] == [3, 1, 1, 1], seen
            assert [seen[f"SUBJ-000{i}"]["status"] for i in (1, 2, 3, 4)] == ["completed", "ended", "active", "active"]
            assert seen["SUBJ-0003"]["current_visit"]["status"] == "overdue"
            assert "Patient 0" not in str(page)
            # 3 + 1 + 1 + 1 done, Visit 2 of the late patient overdue: 6 of 7
            assert [s["visit_compliance"] for s in page["sites"]] == [86], page["sites"]

            home = await get(cli, sponsor, "/sponsor/dashboard")
            assert "86" in str(home) and "Patient 0" not in str(home)

            report = await server._role_report_rows(await server.db.users.find_one({"id": sponsor["user"]["id"]}, {"_id": 0}),
                                                    "patient-status", None)
            assert sorted((row[0], row[2]) for row in report[1]) == [
                ("01-SUBJ-0001", "Completed"), ("01-SUBJ-0002", "Ended"), ("01-SUBJ-0003", "Active"),
                ("01-SUBJ-0004", "Active")]

            seats = await get(cli, pi, "/calendar/team", **{"from": day(-45), "to": day(45)})
            assert {i["subject_label"] for i in seats} <= {f"SUBJ-000{i}" for i in (1, 2, 3, 4)} and seats
    run(flow())


def test_the_trial_card_names_the_hospitals_own_pi(codes, mail):
    async def flow():
        async with client() as cli:
            sponsor, pi = await join(cli, codes), await hospital(cli, codes, role="PI")
            other = await hospital(cli, codes, role="PI")
            trial = await trial_of(cli, sponsor)
            await server.db.users.update_one({"id": other["user"]["id"]}, {"$set": {"profile.department": "Oncology"}})
            for who in (other, pi):
                await add_site(cli, sponsor, trial, who["user"]["email"], who["user"]["organization"])
            cards = {t["id"]: t for t in await get(cli, pi, "/trials")}
            card = cards[trial["id"]]
            assert (card["pi_name"], card["site_name"], card["department"]) == (
                pi["user"]["full_name"], pi["user"]["organization"], "Cardiology")
            theirs = {t["id"]: t for t in await get(cli, other, "/trials")}[trial["id"]]
            assert (theirs["site_name"], theirs["department"]) == (other["user"]["organization"], "Oncology")

            # their coordinator sees the same PI, and never the other hospital's
            email = address()
            code = (await invite(cli, pi, email)).json()
            token = (await server.db.invitations.find_one({"email": email}))["token"]
            crc = await join(cli, codes, token, email=email)
            await patients_of(trial, pi, FRESH, crc=crc["user"]["id"])
            card = {t["id"]: t for t in await get(cli, crc, "/trials")}[trial["id"]]
            assert code and (card["pi_name"], card["site_name"]) == (pi["user"]["full_name"], pi["user"]["organization"])
            assert "pi_name" not in {t["id"]: t for t in await get(cli, sponsor, "/trials")}[trial["id"]]
    run(flow())


def test_a_schedule_that_fails_never_shows_programmer_words(tmp_path):
    code = "def generate_schedule(inputs, today):\n    return {'schedule': [inputs['day1_date']]}\n"
    out = bs.dates({"brief": BRIEF, "template": {"code": code}}, {"inputs": {}, "visits": {}}, TODAY.isoformat(), tmp_path)
    assert out["error"] == bs.NOT_WORKED_OUT and "Error" not in out["error"] and "day1_date" not in out["error"]
