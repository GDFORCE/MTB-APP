"""Eleven small problems of the profile audit put right on 27 December 2026: notices after an undone end, invitations
of patients, older visit records, the CRC's Home and the Visit Compliance report."""
import sys
import uuid
from datetime import date, timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import brief_notices as bn  # noqa: E402
import server  # noqa: E402
from test_access_fixes import bearer, hospital, join, mail, org_of, trial_of  # noqa: E402,F401
from test_invitation_details import patient_invited  # noqa: E402
from test_patient_audit_fixes import person, world  # noqa: E402
from test_registration_fixes import client, codes, run  # noqa: E402,F401

db = server.db
TODAY = server.now().date()
PATIENT = {"id": "p1", "subject_id": "S-1", "full_name": "Asha Rao", "user_id": "u1", "pi_id": "pi", "crc_id": "crc", "brief_revision": 4}
BRIEF = {"visits": [{"id": "V2", "name": "Visit 2"}], "events": [{"id": "E1", "name": "Withdrawal", "inputs": []}],
         "inputs": [{"id": "eligible", "type": "yes_no", "stage": "V1"}], "decisions": [], "activities": []}


def schedule(status, ended=None, **more):
    return {"asOf": "2026-12-10", "ended": ended and {"date": ended, "why": "stated"}, "pending": [], "askedAt": {}, **more,
            "visits": [{"visit": "V2", "n": 1, "name": "Visit 2", "status": status, "date": "2026-12-20", "earliest": None, "latest": None}]}


# 74 --------------------------------------------------------------------------------------------------------------
def plan(result, state):
    out, new, _ = bn.plan_patient(BRIEF, result, PATIENT, today=date(2026, 12, 10), patient_hour=10, state=state)
    return [n for n in out if n["kind"] == "P14"], new


def test_a_patient_told_that_the_study_ended_hears_that_it_did_not():
    _, state = plan(schedule("planned"), None)
    (told,), state = plan(schedule("cancelled", "2026-12-10"), state)
    (back,), state = plan(schedule("planned"), state)
    assert told["title"] == "Study participation ended" and back["title"] == "You are still in the study"
    assert "corrected" in back["body"] and "Visit 2 is on" in back["body"]
    assert plan(schedule("planned"), state)[0] == []
    rows = [{"id": n["title"], "code": "P14", "dedupe_key": n["key"]} for n in (told, back)]
    assert bn.outdated(schedule("planned"), rows) == [told["title"]]                          # the wrong one goes
    assert bn.outdated(schedule("cancelled", "2026-12-11"), rows) == [back["title"]]


def test_the_server_corrects_only_what_it_told(codes, monkeypatch):
    async def flow():
        async with client() as cli:
            w = await world(cli)
            pid = str(uuid.uuid4())
            await db.patients.insert_one({**PATIENT, "id": pid, "user_id": w["pt"]["id"], "pi_id": w["pi"]["id"], "crc_id": w["crc"]["id"],
                                          "trial_id": w["trial"]["id"], "brief": {"record": {}}, "created_at": server.now()})
            answer = {}

            async def worked(_db, patients, _day, *_a):
                return {p["id"]: ({"brief": BRIEF}, answer["now"]) for p in patients if p["id"] == pid}
            monkeypatch.setattr(server.brief_routes, "schedules_for", worked)

            async def after(result):
                answer["now"] = result
                await server.brief_notification_pass()
                return sorted([n["title"] async for n in db.notifications.find({"patient_id": pid, "code": "P14", "withdrawn": {"$ne": True}})])
            end, back = "Study participation ended", "You are still in the study"
            assert await after(schedule("cancelled", "2026-12-10")) == []       # already ended when first seen: nothing was said
            assert await after(schedule("planned")) == []
            assert await after(schedule("cancelled", "2026-12-10")) == [end]
            assert await after(schedule("planned")) == [back]
            assert await after(schedule("cancelled", "2026-12-10")) == [end]    # and a real end on that day is told again
    run(flow())


# 386 -------------------------------------------------------------------------------------------------------------
def test_the_pi_reads_that_an_answer_ended_the_study():
    answer = lambda v: {"inputs": {"eligible": [{"value": v, "date": "2026-12-10"}]}, "visits": {}}  # noqa: E731
    save = lambda old, new, a, b: [n for n in bn.record_saved_notices(  # noqa: E731
        BRIEF, PATIENT, old, new, a, b, today=date(2026, 12, 10), actor={"full_name": "Ravi"}) if n["kind"] == "S10"]
    on, off = schedule("planned"), schedule("cancelled", "2026-12-10")
    (n,) = save(answer("yes"), answer("no"), on, off)
    assert n["to"] == "pi" and n["urgent"] and '"Eligible" answered "No"' in n["body"] and "by Ravi" in n["body"]
    assert "ligible" not in n["push_body"] and "Asha" not in n["push_body"]
    (n,) = save(answer("no"), answer("yes"), off, on)
    assert n["title"] == "Patient is back in the study"
    assert save(answer("yes"), answer("yes"), on, off) == []                                   # the last visit was recorded
    assert save(answer("yes"), answer("no"), on, {**off, "finished": True}) == []
    event = {**answer("no"), "inputs": {**answer("no")["inputs"], "E1": [{"value": "2026-12-10", "date": "2026-12-10"}]}}
    assert [x["title"] for x in save(answer("yes"), event, on, off)] == ["Event to review"]    # told once


# 114, 101, 358, 350 ----------------------------------------------------------------------------------------------
def test_an_invitation_to_an_archived_trial_stops_at_once(codes, mail):
    async def flow():
        async with client() as cli:
            pi = await hospital(cli, codes, role='PI')
            trial = await trial_of(cli, pi)
            made = (await patient_invited(cli, pi, trial)).json()
            inv = await db.invitations.find_one({'trial_id': trial['id'], 'role': 'patient'})
            assert (await cli.get(f"/api/invitations/{inv['token']}")).status_code == 200, made
            await db.trials.update_one({'id': trial['id']}, {'$set': {'archived': True}})
            assert (await cli.post(f"/api/invitations/{inv['id']}/resend", headers=bearer(pi))).status_code == 409
            for r in (await cli.get(f"/api/invitations/{inv['token']}"), await cli.post(f"/api/invitations/{inv['token']}/accept", json={})):
                assert r.status_code == 409 and 'closed for new patients' in r.json()['detail']
            with pytest.raises(server.HTTPException) as refused:                              # and in the middle of a sign-up
                await server._still_possible({'id': 'x', 'invitation_id': inv['id']})
            assert refused.value.status_code == 409
            assert (await cli.post(f"/api/invitations/{inv['id']}/cancel", headers=bearer(pi))).status_code == 200
    run(flow())


async def invite(cli, who, trial, **extra):
    r = await cli.post('/api/patients/invite', headers=who['h'], json={
        'full_name': 'Asha Rao', 'dob': '1990-04-02', 'phone': '+919' + str(uuid.uuid4().int)[:9], 'trial_id': trial['id'],
        'subject_id': 'S-' + uuid.uuid4().hex[:6], **extra})
    if r.status_code != 200:
        return r, None
    return r, await db.invitations.find_one({'trial_id': trial['id'], 'role': 'patient', 'invited_by': who['id']}, sort=[('created_at', -1)])


def test_a_patient_gets_no_coordinator_who_has_left(codes):
    async def flow():
        async with client() as cli:
            w = await world(cli)
            assert (await invite(cli, w['pi'], w['trial'], crc_id=w['crc']['id']))[0].status_code == 200
            for gone in ({'status': 'Deactivated'}, {'status': 'Active', 'org_suspended': True}):
                await db.users.update_one({'id': w['crc']['id']}, {'$set': gone})
                r, _ = await invite(cli, w['pi'], w['trial'], crc_id=w['crc']['id'])
                assert r.status_code == 400 and 'no longer works' in r.json()['detail'], r.text
    run(flow())


def test_the_other_one_is_told_of_a_cancelled_invitation(codes):
    async def flow():
        async with client() as cli:
            w = await world(cli)
            pi, crc = w['pi'], w['crc']
            for sender, stops, hears in ((crc, pi, crc), (pi, crc, pi)):
                r, inv = await invite(cli, sender, w['trial'], pi_id=pi['id'], crc_id=crc['id'])
                assert r.status_code == 200, r.text
                for _ in range(2):
                    assert (await cli.post(f"/api/invitations/{inv['id']}/cancel", headers=stops['h'])).status_code == 200
                rows = await db.notifications.find({'dedupe_key': f"S9:{inv['id']}:cancelled"}).to_list(9)
                assert [n['user_id'] for n in rows] == [hears['id']]
                assert stops['full_name'] in rows[0]['body'] and inv['patient_data']['subject_id'] in rows[0]['body']
    run(flow())


def test_a_former_administrator_reads_no_patient_invitation(codes):
    async def flow():
        async with client() as cli:
            w = await world(cli)
            boss = await person(cli, 'site', w['org'])
            await db.users.update_one({'id': boss['id']}, {'$set': {'org_admin': True}})
            r, inv = await invite(cli, boss, w['trial'], pi_id=w['pi']['id'], crc_id=w['crc']['id'])
            if r.status_code == 403:      # the hospital's administrator has no trial here: store what they would have sent
                await invite(cli, w['pi'], w['trial'], crc_id=w['crc']['id'])
                await db.invitations.update_one({'trial_id': w['trial']['id'], 'role': 'patient'}, {'$set': {'invited_by': boss['id']}})
                inv = await db.invitations.find_one({'invited_by': boss['id']})
            seen = lambda who: cli.get('/api/invitations', headers=who['h'])  # noqa: E731
            (row,) = (await seen(boss)).json()
            assert row['token'] and row['full_name'] == 'Asha Rao' and '1990-04-02' not in str(row)
            assert next(x for x in (await seen(w['pi'])).json() if x['id'] == inv['id'])['patient_data']['dob'] == '1990-04-02'
            await db.invitations.update_one({'id': inv['id']}, {'$set': {'status': 'accepted'}})
            (row,) = (await seen(boss)).json()
            assert 'Asha' not in str(row) and inv['phone'] not in str(row) and inv['token'] not in str(row)
            await db.invitations.update_one({'id': inv['id']}, {'$set': {
                'status': 'pending', 'created_at': server.now() - timedelta(days=5), 'expires_at': server.now() + timedelta(days=9)}})
            await db.users.update_one({'id': boss['id']}, {'$set': {'org_admin': False}})
            assert (await seen(boss)).json() == []
            for act in ('resend', 'cancel'):
                assert (await cli.post(f"/api/invitations/{inv['id']}/{act}", headers=boss['h'])).status_code == 403
            await server.invitation_reminder_pass()              # to the PI and the coordinator; the former administrator gets none
            told = await db.notifications.find({'dedupe_key': f"S9:{inv['id']}:pending"}).to_list(9)
            assert {n['user_id'] for n in told} == {w['pi']['id'], w['crc']['id']} and len(told) == 2
            assert all('Asha Rao' in n['body'] and n['route'].endswith('/invited-patients') for n in told)
            await db.users.update_one({'id': boss['id']}, {'$set': {'org_admin': True}})
            await server.invitation_reminder_pass()              # an administrator who still is one: the number, not the name
            (own,) = await db.notifications.find({'dedupe_key': f"S9:{inv['id']}:pending", 'user_id': boss['id']}).to_list(9)
            assert 'Asha' not in own['body'] and '(PI)' in own['body'] and '(CRC)' in own['body'] and own['route'].endswith('/clinical/patients')
    run(flow())


# 209, 290, 357 ---------------------------------------------------------------------------------------------------
async def older_visits(w, *rows):
    """A patient with stored visits: (name, days from today, days its window lasts, status)."""
    pid = str(uuid.uuid4())
    await db.patients.insert_one({'id': pid, 'trial_id': w['trial']['id'], 'pi_id': w['pi']['id'], 'crc_id': w['crc']['id'],
                                  'full_name': 'Old', 'subject_id': 'S-7', 'created_at': server.now()})
    start, ids = server.local_day.start_of_today(), {}
    for seq, (name, offset, window, status) in enumerate(rows, 1):
        at = start + timedelta(days=offset)
        ids[name] = str(uuid.uuid4())
        await db.visit_instances.insert_one({'id': ids[name], 'patient_id': pid, 'trial_id': w['trial']['id'], 'name': name, 'seq': seq,
                                             'status': status, 'scheduled_date': at, 'window_start': at - timedelta(days=window),
                                             'window_end': at + timedelta(days=window), 'window_days': window})
    return ids


def test_completed_with_its_real_day_stays_completed(codes):
    async def flow():
        async with client() as cli:
            w = await world(cli)
            ids = await older_visits(w, ('A', -10, 2, 'planned'), ('B', 5, 2, 'planned'))
            save = lambda name, **body: cli.patch(f'/api/visit-instances/{ids[name]}', headers=w['pi']['h'], json=body)  # noqa: E731
            came = (TODAY - timedelta(days=9)).isoformat()
            before = await db.visit_instances.find_one({'id': ids['A']})
            assert (await save('A', status='completed', scheduled_date=came)).json()['status'] == 'completed'
            row = await db.visit_instances.find_one({'id': ids['A']})
            assert row['status'] == row['operational_status'] == 'completed' and row['completed_by'] == w['pi']['id']
            assert row['actual_visit_at'].date().isoformat() == came and row['window_end'] == before['window_end']
            moved = (await save('B', scheduled_date=(TODAY + timedelta(days=8)).isoformat())).json()
            assert moved['status'] == 'planned' and moved['window_end'][:10] == (TODAY + timedelta(days=10)).isoformat()
    run(flow())


def test_the_compliance_report_counts_every_overdue_visit(codes):
    async def flow():
        async with client() as cli:
            w = await world(cli)
            await older_visits(w, ('late', -10, 2, 'overdue'), ('late too', -10, 2, 'planned'), ('open', -1, 3, 'planned'),
                               ('coming', 20, 2, 'planned'), ('done', -30, 2, 'completed'), ('not come', -20, 2, 'missed'))
            _, rows = await server._role_report_rows(await db.users.find_one({'id': w['pi']['id']}, {'_id': 0}), 'visit-compliance',
                                                     [w['trial']['id']])
            assert rows[0][2:] == [6, 1, 2, 2, 1]
    run(flow())


def test_the_last_day_of_a_window_is_on_home(codes):
    async def flow():
        async with client() as cli:
            w = await world(cli)
            await older_visits(w, ('last day', -3, 3, 'planned'), ('closed', -9, 3, 'planned'), ('done', -2, 3, 'completed'),
                               ('today', 0, 1, 'planned'), ('soon', 2, 4, 'planned'))
            for who in ('pi', 'crc'):
                home = (await cli.get(f'/api/{who}/dashboard', headers=w[who]['h'])).json()
                assert [v['name'] for v in home['today_visits']] == ['last day', 'today'], who
                assert (home['today']['total'], home['today']['pending'], home['today']['overdue']) == (2, 2, 1)
                assert [v['name'] for v in home['upcoming_visits']] == ['today', 'soon']
    run(flow())
