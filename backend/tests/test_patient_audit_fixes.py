"""The patient app audit of 24 December 2026: what is sent, kept and told, without a change on any screen."""
import sys
import uuid
from datetime import timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import brief_notices  # noqa: E402
import brief_service  # noqa: E402
import server  # noqa: E402
from test_registration_fixes import PASSWORD, client, codes, run  # noqa: E402,F401


async def person(cli, role, org, **extra):
    uid, email = str(uuid.uuid4()), f'pa-{uuid.uuid4().hex[:10]}@example.com'
    phone = '+9198' + str(uuid.uuid4().int)[:8]
    await server.db.users.insert_one({
        'id': uid, 'email': email, 'phone': phone, 'full_name': f'{role.title()} {uid[:6]}', 'role': role, 'organization': org,
        'hashed_password': server.pwd_ctx.hash(PASSWORD), 'status': 'Active', 'created_at': server.now(), 'profile': {},
        'avatar_initials': 'PA', 'phone_verified': True, 'email_verified': True, **extra})
    r = await cli.post('/api/auth/login', json={'email': email, 'password': PASSWORD})
    assert r.status_code == 200, r.text
    return {**r.json()['user'], 'refresh': r.json()['refresh_token'],
            'h': {'Authorization': f"Bearer {r.json()['access_token']}"}}


async def world(cli):
    org = f'Audit Hospital {uuid.uuid4().hex[:8]}'
    await server.db.organizations.insert_one({'id': str(uuid.uuid4()), 'name': org, 'type': 'site', 'status': 'active',
                                              'name_key': server.organization_name_key(org)})
    w = {'org': org, 'pi': await person(cli, 'pi', org), 'crc': await person(cli, 'crc', org),
         'boss': await person(cli, 'site', org, org_admin=True), 'pt': await person(cli, 'patient', org)}
    w['trial'] = {'id': str(uuid.uuid4()), 'protocol_id': f'PA-{uuid.uuid4().hex[:6]}', 'title': 'A study', 'phase': 'Phase 3',
                  'created_by': w['pi']['id'], 'sponsor_name': 'Pharma', 'target_enrollment': 120, 'design': 'Double blind, 2 arms',
                  'created_at': server.now()}
    w['patient'] = {'id': str(uuid.uuid4()), 'user_id': w['pt']['id'], 'trial_id': w['trial']['id'], 'pi_id': w['pi']['id'],
                    'crc_id': w['crc']['id'], 'full_name': w['pt']['full_name'], 'email': w['pt']['email'],
                    'phone': w['pt']['phone'], 'subject_id': 'S-7', 'created_at': server.now()}
    await server.db.trials.insert_one(dict(w['trial']))
    await server.db.patients.insert_one(dict(w['patient']))
    return w


def test_signing_out_ends_the_session_at_once_and_is_recorded(codes):
    async def flow():
        async with client() as cli:
            w = await world(cli)
            pt = w['pt']
            other = (await cli.post('/api/auth/login', json={'email': pt['email'], 'password': PASSWORD})).json()
            again = (await cli.post('/api/auth/refresh', json={'refresh_token': other['refresh_token']})).json()
            second = {'Authorization': f"Bearer {again['access_token']}"}
            me = await cli.get('/api/auth/me', headers=pt['h'])
            assert me.status_code == 200 and 'ended_sessions' not in me.json()
            assert (await cli.post('/api/auth/logout', json={'refresh_token': pt['refresh']})).status_code == 200
            assert (await cli.get('/api/auth/me', headers=pt['h'])).status_code == 401
            r = await cli.get('/api/auth/me', headers=second)                        # the other phone stays signed in
            assert r.status_code == 200 and 'ended_sessions' not in r.json()
            row = await server.db.audit_logs.find_one({'user_id': pt['id'], 'action': 'auth.session_revoked'})
            assert row and server.audit_trail.title_of(row['action']) == 'Signed out'
            shown = (await cli.get('/api/audit/entries', headers=second)).json()['items']
            assert 'Signed out' in [i['title'] for i in shown]
    run(flow())


def test_a_stopped_account_cannot_set_a_new_password(codes):
    async def flow():
        async with client() as cli:
            pt = (await world(cli))['pt']
            await server.db.users.update_one({'id': pt['id']}, {'$set': {'status': 'Suspended', 'suspended_by_admin': True}})
            asked = await cli.post('/api/auth/forgot', json={'phone': pt['phone']})
            assert asked.status_code == 200                              # nothing tells a stranger about the account
            sent = {'recovery_id': asked.json()['recovery_id'], 'otp': codes['phone']}
            for path, extra in (('verify', {}), ('', {'new_password': 'Another_Pass2'})):
                r = await cli.post('/api/auth/forgot/verify' if path else '/api/auth/reset', json={**sent, **extra})
                assert r.status_code == 403 and 'suspended' in r.json()['detail'], r.text
            wrong = await cli.post('/api/auth/reset', json={**sent, 'otp': '000001', 'new_password': 'Another_Pass2'})
            assert wrong.status_code == 400 and 'suspended' not in wrong.text
    run(flow())


def test_new_contact_details_reach_the_study_record_and_the_team(codes):
    async def flow():
        async with client() as cli:
            w = await world(cli)
            for field, value in (('phone', '+9197' + str(uuid.uuid4().int)[:8]), ('email', f'new-{uuid.uuid4().hex[:8]}@example.com')):
                r = await cli.post('/api/auth/change-contact/start', headers=w['pt']['h'],
                                   json={'field': field, 'value': value, 'current_password': PASSWORD})
                assert r.status_code == 200, r.text
                r = await cli.post('/api/auth/change-contact/verify', headers=w['pt']['h'], json={'code': codes[field]})
                assert r.status_code == 200, r.text
                saved = await server.db.patients.find_one({'id': w['patient']['id']})
                assert saved[field] == value
            for staff in ('pi', 'crc'):
                rows = await server.db.notifications.find({'user_id': w[staff]['id'], 'code': 'S22'}).to_list(9)
                assert sorted(r['body'].rsplit(' their ', 1)[1] for r in rows) == ['email.', 'phone number.']
                assert not [r for r in rows if '+9197' in str(r) or 'new-' in str(r)]
            rows = await server.db.audit_logs.find({'patient_id': w['patient']['id'], 'action': 'patient.contact_change'}).to_list(9)
            assert len(rows) == 2 and all(r['diff'][0]['private'] for r in rows)
            text = (await cli.get('/api/audit/entries', headers=w['boss']['h'])).text
            assert '+9197' not in text and w['pt']['full_name'] not in text
    run(flow())


def test_a_patient_gets_only_what_their_screens_show(codes):
    async def flow():
        async with client() as cli:
            w = await world(cli)
            h = w['pt']['h']
            [trial] = (await cli.get('/api/trials', headers=h)).json()
            assert trial['id'] == w['trial']['id'] and trial['title'] and trial['sponsor_name']
            assert not {'target_enrollment', 'enrolled_count', 'created_by', 'created_by_name', 'design', 'site_names'} & set(trial)
            assert 'enrolled_count' in (await cli.get('/api/trials', headers=w['pi']['h'])).json()[0]
            shares = await cli.get('/api/trial-shares', headers=h)
            assert shares.json() == {'people': [], 'trials': []}
            assert (await cli.get('/api/organizations', headers=h)).json() == []
            found = (await cli.get('/api/organizations', headers=h, params={'search': w['org']})).json()
            assert [set(row) for row in found] == [{'id', 'name', 'type'}]
    run(flow())


def test_the_phone_gets_dates_not_protocol_rules():
    result = {'asOf': '2026-12-24', 'path': ['P2'], 'schedule': ['arm A'], 'notes': ['S4 hold the dose'], 'pending': [{'input': 'arm'}],
              'notAsked': ['x'], 'askedAt': {}, 'ended': {'date': '2026-12-24', 'why': 'positive drug test', 'rules': ['S9']},
              'visits': [{'visit': 'V1', 'n': 1, 'name': 'Visit 1', 'status': 'planned', 'date': '2026-12-30', 'earliest': None,
                          'latest': None, 'activities': ['vital signs'], 'because': 'dose: held', 'rules': ['S1'],
                          'conditions': [{'rule': 'S1', 'text': 'if arm A'}], 'waiting': None},
                         {'visit': 'B1', 'n': 1, 'name': 'Arm B visit', 'status': 'not_applicable', 'date': '2026-12-30'}]}
    assert brief_service.for_patient(result) == {
        'asOf': '2026-12-24', 'notes': [], 'ended': {'date': '2026-12-24'},
        'visits': [{'visit': 'V1', 'n': 1, 'name': 'Visit 1', 'status': 'planned', 'date': '2026-12-30', 'earliest': None,
                    'latest': None, 'activities': ['vital signs'], 'mode': None, 'plain': None, 'what': None}]}
    broken = brief_service.for_patient({'asOf': 'x', 'visits': [], 'error': 'KeyError: arm_a'})
    assert 'arm_a' not in str(broken) and broken['error']


def test_a_chat_names_only_a_trial_the_person_has(codes):
    async def flow():
        async with client() as cli:
            w, far = await world(cli), await world(cli)
            for trial, kept in ((far['trial'], None), (w['trial'], w['trial']['id'])):
                r = await cli.post('/api/conversations', headers=w['pi']['h'], json={
                    'participant_ids': [w['crc']['id']], 'is_group': True, 'title': 'Team', 'trial_id': trial['id']})
                assert r.status_code == 200 and r.json()['trial_id'] == kept
                shown = await cli.get(f"/api/conversations/{r.json()['id']}", headers=w['pi']['h'])
                assert (far['trial']['protocol_id'] in shown.text) is False
    run(flow())


def test_contacts_are_found_however_many_accounts_there_are(codes):
    async def flow():
        async with client() as cli:
            crowd = [{'id': f'crowd-{uuid.uuid4()}', 'email': f'crowd-{uuid.uuid4().hex}@example.com', 'full_name': f'Aaa {n}',
                      'role': 'pi', 'organization': 'Elsewhere', 'status': 'Active'} for n in range(520)]
            await server.db.users.insert_many([dict(row) for row in crowd])
            try:
                w, far = await world(cli), await world(cli)
                sponsor = await person(cli, 'sponsor', f"Pharma {uuid.uuid4().hex[:6]}")
                await server.db.trials.update_one({'id': w['trial']['id']}, {'$set': {'sponsor_name': sponsor['organization']}})

                async def ids(who):
                    return {row['id'] for row in (await cli.get('/api/messaging/recipients', headers=who['h'])).json()}
                assert await ids(w['pt']) == {w['pi']['id'], w['crc']['id']}
                assert await ids(w['pi']) == {w['crc']['id'], w['boss']['id'], w['pt']['id'], sponsor['id']}
                assert await ids(sponsor) >= {w['pi']['id'], w['crc']['id']}
                assert not await ids(sponsor) & {w['pt']['id'], far['pi']['id'], far['pt']['id']}
                # the same people as asking about every account one by one
                everyone = await server.db.users.find({'id': {'$nin': [row['id'] for row in crowd]}}, {'_id': 0}).to_list(5000)
                for who in (w['pt'], w['pi'], w['crc'], w['boss'], sponsor):
                    full = next(u for u in everyone if u['id'] == who['id'])
                    allowed = {u['id'] for u in everyone if u.get('organization') in (w['org'], far['org'], sponsor['organization'])
                               and await server._can_chat_with(full, u)}
                    assert await ids(who) >= allowed, who['role']
            finally:
                await server.db.users.delete_many({'id': {'$in': [row['id'] for row in crowd]}})
    run(flow())


def test_an_administrator_follows_staff_not_patients_on_the_old_addresses(codes):
    async def flow():
        async with client() as cli:
            w = await world(cli)
            name, secret = w['pt']['full_name'], 'Pregnancy test positive'
            await cli.patch('/api/auth/me', headers=w['pt']['h'], json={'gender': 'female'})
            await server.write_audit(w['crc'], 'patient.brief_record', f'Saved {name}: {secret}', target_id=w['patient']['id'],
                                     patient_id=w['patient']['id'], trial_id=w['trial']['id'], private_title=secret,
                                     diff=[{'what': secret, 'from': '', 'to': 'Yes', 'private': True}])
            await server.write_audit(w['pi'], 'invitation.create', f'Invited {name}')
            await server.write_audit(w['pi'], 'trial.update', 'Changed the phase', trial_id=w['trial']['id'],
                                     diff=[{'what': 'Phase', 'from': '2', 'to': '3'}])
            org = await server.db.organizations.find_one({'name': w['org']})
            for path in (f"/api/org/{org['id']}/audit-trail",):
                r = await cli.get(path, headers=w['boss']['h'])
                assert r.status_code == 200, r.text
                assert name not in r.text and secret not in r.text and w['pt']['id'] not in r.text, path
                assert {'patient.brief_record', 'invitation.create', 'trial.update'} <= {row['action'] for row in r.json()}
                assert 'Changed the phase' in r.text
            # the people who treat the patient still read it
            assert secret in (await cli.get(f"/api/audit/patients/{w['patient']['id']}", headers=w['crc']['h'])).text
    run(flow())


def visit(day, status='planned'):
    return {'visits': [{'visit': 'V3', 'n': 1, 'status': status, 'date': day, 'earliest': None, 'latest': None}]}


def test_a_notice_for_a_day_the_visit_left_is_taken_back():
    rows = [{'id': 'today', 'code': 'P4', 'dedupe_key': 'P4:V3#1:2026-12-24'}, {'id': 'moved', 'code': 'P9', 'dedupe_key': 'P9:V3#1:2026-12-24'}]
    assert brief_notices.outdated(visit('2026-12-24'), rows) == []
    assert brief_notices.outdated(visit('2026-12-28'), rows) == ['today']
    assert brief_notices.outdated(visit('2026-12-24', 'cancelled'), rows) == ['today']
    assert brief_notices.outdated(visit('2026-12-25', 'done'), rows) == []
    assert brief_notices.outdated({'error': 'x'}, rows) == []


def test_the_pass_takes_back_visit_today_after_a_move(codes, monkeypatch):
    async def flow():
        async with client() as cli:
            w = await world(cli)
            await server.db.patients.update_one({'id': w['patient']['id']}, {'$set': {'brief': {'record': {}}, 'brief_version': 1}})
            at = server.now().replace(hour=9)
            today = at.date()
            shown = {'day': today.isoformat()}

            async def worked(_db, patients, _day, memo=None):
                brief = {'visits': [{'id': 'V3'}], 'inputs': [], 'events': [], 'decisions': []}
                return {p['id']: ({'brief': brief}, {'asOf': today.isoformat(), 'ended': None, 'pending': [], **visit(shown['day'])})
                        for p in patients}
            monkeypatch.setattr(server.brief_routes, 'schedules_for', worked)

            async def titles():
                return [n['title'] for n in (await cli.get('/api/notifications', headers=w['pt']['h'])).json()]
            await server.brief_notification_pass(at)
            assert 'Visit today' in await titles()
            shown['day'] = (today + timedelta(days=4)).isoformat()
            await server.brief_notification_pass(at)
            assert 'Visit today' not in await titles() and 'Visit date changed' in await titles()
            shown['day'] = today.isoformat()                                        # moved back: it is said again
            await server.brief_notification_pass(at)
            assert 'Visit today' in await titles()
    run(flow())


def test_each_study_sends_its_own_notice_and_names_itself(codes, monkeypatch):
    async def flow():
        async with client() as cli:
            w = await world(cli)
            second = {**w['patient'], 'id': str(uuid.uuid4()), 'trial_id': str(uuid.uuid4()),
                      'created_at': server.now() + timedelta(minutes=1)}
            await server.db.patients.insert_one(dict(second))
            both = [w['patient']['id'], second['id']]
            await server.db.patients.update_many({'id': {'$in': both}}, {'$set': {'brief': {'record': {}}, 'brief_version': 1}})
            at = server.now().replace(hour=9)
            today = at.date()
            shown = {'day': today.isoformat()}

            async def worked(_db, patients, _day, memo=None):
                brief = {'visits': [{'id': 'V3'}], 'inputs': [], 'events': [], 'decisions': []}
                return {p['id']: ({'brief': brief}, {'asOf': today.isoformat(), 'ended': None, 'pending': [],
                                                     **visit(shown['day'] if p['id'] == second['id'] else today.isoformat())})
                        for p in patients}
            monkeypatch.setattr(server.brief_routes, 'schedules_for', worked)

            async def visit_today():
                rows = (await cli.get('/api/notifications', headers=w['pt']['h'])).json()
                return [n['params'] for n in rows if n['title'] == 'Visit today']
            for _ in range(2):                                              # a second pass repeats nothing
                await server.brief_notification_pass(at)
                got = await visit_today()
                assert sorted(p['patient'] for p in got) == sorted(both) and {p['id'] for p in got} == {'V3#1'}
            shown['day'] = (today + timedelta(days=4)).isoformat()          # moved in the second study only
            await server.brief_notification_pass(at)
            assert [p['patient'] for p in await visit_today()] == [both[0]]
    run(flow())
