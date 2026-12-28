"""A guardian for a child, the signed consent, the last check and correcting a patient's details (2026-12-28, nos. 256, 257,
258 and 270). Needs the local Mongo (MONGO_URL); never a shared database."""
import sys
from datetime import date, timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import minors  # noqa: E402
import patient_details as pd  # noqa: E402
import server  # noqa: E402
from test_access_fixes import bearer, hospital, join, mail, trial_of  # noqa: E402,F401
from test_invitation_details import mobile, patient_invited  # noqa: E402
from test_registration_fixes import client, codes, run  # noqa: E402,F401

db = server.db
CHILD = (date.today() - timedelta(days=14 * 366)).isoformat()
MOTHER = {'name': 'Lakshmi Reddy', 'relation': 'Mother'}


def test_the_age_counts_on_the_day_of_joining():
    assert pd.age_on('2008-12-29', date(2026, 12, 28)) == 17 and pd.age_on('2008-12-28', date(2026, 12, 28)) == 18
    assert pd.same_person({'full_name': 'Asha Rao'}, 'A. Rao', None)                                   # one phone, one adult
    assert not pd.same_person({'full_name': 'Kavya', 'guardian': MOTHER}, 'Ravi', MOTHER)            # two children
    assert pd.same_person({'full_name': 'Kavya', 'guardian': MOTHER}, ' kavya', MOTHER)


def test_a_mother_uses_the_app_for_two_children(codes, mail):
    async def flow():
        async with client() as cli:
            pi = await hospital(cli, codes, role='PI')
            trial, phone = await trial_of(cli, pi), mobile()

            async def add(name, **extra):
                return await patient_invited(cli, pi, trial, full_name=name, dob=CHILD, phone=phone, **extra)
            r = await add('Kavya Reddy')
            assert r.status_code == 400 and 'parent or guardian' in r.json()['detail']
            first = await add('Kavya Reddy', guardian=MOTHER, subject_id='S-1')
            assert first.status_code == 200, first.text
            assert (await add('Kavya Reddy', guardian=MOTHER)).status_code == 409                        # the same child twice
            second = await add('Ravi Reddy', guardian=MOTHER, subject_id='S-2')
            assert second.status_code == 200, second.text

            code = first.json()['token']
            form = (await cli.get(f'/api/invitations/{code}')).json()
            assert (form['full_name'], form['for_name'], form['dob']) == ('Lakshmi Reddy', 'Kavya Reddy', '')
            mother = await join(cli, codes, code, role='patient', phone=phone, full_name='Lakshmi Reddy', profile={'language': 'English'})
            assert mother['user']['full_name'] == 'Lakshmi Reddy' and 'dob' not in mother['user']['profile']
            row = await db.patients.find_one({'trial_id': trial['id'], 'subject_id': 'S-1'})
            assert (row['full_name'], row['dob'], row['guardian']['name']) == ('Kavya Reddy', CHILD, 'Lakshmi Reddy')

            mine = (await cli.get('/api/me/trials', headers=bearer(mother))).json()
            assert [t['for_name'] for t in mine['trials']] == ['Kavya Reddy'] and mine['invitations'][0]['for_name'] == 'Ravi Reddy'
            r = await cli.post(f"/api/me/trials/invitations/{mine['invitations'][0]['id']}/accept", headers=bearer(mother))
            assert r.status_code == 200, r.text
            assert await db.patients.count_documents({'user_id': mother['user']['id'], 'trial_id': trial['id']}) == 2
            told = await db.notifications.find({'user_id': mother['user']['id'], 'code': 'P1'}).to_list(9)
            assert not told or any('Kavya Reddy' in n['body'] or 'Ravi Reddy' in n['body'] for n in told)
            people = [{'id': mother['user']['id'], 'role': 'patient', 'full_name': 'Lakshmi Reddy'}]
            await pd.name_guardians(db, people, pi['user'])
            assert people[0]['full_name'].startswith('Lakshmi Reddy (for ') and 'Ravi Reddy' in people[0]['full_name']
    run(flow())


def test_a_child_never_signs_up_alone(codes, mail):
    async def flow():
        async with client() as cli:
            pi = await hospital(cli, codes, role='PI')
            phone = mobile()
            inv = (await patient_invited(cli, pi, await trial_of(cli, pi), phone=phone)).json()
            r = await cli.post('/api/auth/register/start', json={
                'role': 'patient', 'full_name': 'Asha Rao', 'phone': phone, 'invite_token': inv['token'], 'profile': {'dob': CHILD}})
            assert r.status_code == 400 and 'parent or guardian' in r.json()['detail']
    run(flow())


def test_the_consent_and_the_last_check(codes, mail):
    async def flow():
        async with client() as cli:
            pi = await hospital(cli, codes, role='PI')
            trial, h = await trial_of(cli, pi), bearer(pi)
            tomorrow = (date.today() + timedelta(days=2)).isoformat()
            r = await patient_invited(cli, pi, trial, consent={'date': tomorrow, 'time': '10:00', 'version': '2.0'})
            assert r.status_code == 422 and 'future' in r.json()['detail']
            phone = mobile()
            made = await patient_invited(cli, pi, trial, phone=phone, checked_with_patient=True, subject_id='S-5',
                                         consent={'date': '2026-01-18', 'time': '10:40', 'version': '2.0', 'video': True})
            assert made.status_code == 200, made.text
            inv = await db.invitations.find_one({'id': made.json()['id']})
            assert inv['patient_data']['consent']['by_name'] and inv['patient_data']['checked']['by'] == pi['user']['id']

            # corrected while it waits: a new phone gets a new code
            path = f"/api/invitations/{inv['id']}/details"
            new = mobile()
            body = {'full_name': 'Asha Rao', 'dob': '1990-04-02', 'phone': new, 'reason': ''}
            assert (await cli.put(path, headers=h, json=body)).status_code == 422                              # why?
            r = await cli.put(path, headers=h, json={**body, 'reason': 'One digit was wrong'})
            assert r.status_code == 200 and r.json()['new_code'] not in (None, inv['token']), r.text
            assert (await cli.get(f"/api/invitations/{inv['token']}")).status_code == 404
            me = await join(cli, codes, r.json()['new_code'], role='patient', phone=new, full_name='Asha Rao',
                            profile={'dob': '1990-04-02', 'gender': 'Female'})
            row = await db.patients.find_one({'user_id': me['user']['id']})
            assert row['consent']['date'] == '2026-01-18' and row['checked']

            # a visit of an older trial before the consent is refused, on the day it is allowed
            vid = f"v-{row['id']}"
            await db.visit_instances.insert_one({'id': vid, 'patient_id': row['id'], 'trial_id': trial['id'], 'name': 'Visit 1', 'status': 'planned',
                                                 'scheduled_date': server.now()})
            for day, status in (('2026-01-17', 422), ('2026-01-18', 200)):
                r = await cli.patch(f'/api/visit-instances/{vid}', headers=h, json={
                    'status': 'completed', 'scheduled_date': day, 'actual_visit_at': day, 'reason': 'As it was'})
                assert r.status_code == status, r.text
            path = f"/api/patients/{row['id']}"
            later = {'date': '2026-02-01', 'time': '09:00', 'version': '3', 'reason': 'Typed wrong'}
            r = await cli.put(path + '/consent', headers=h, json=later)
            assert r.status_code == 409 and '18 Jan' in r.json()['detail']['message']
            assert (await cli.put(path + '/consent', headers=h, json={**later, 'anyway': True})).status_code == 200

            # corrected after joining: the old phone works until the patient confirms the new one
            other = mobile()
            r = await cli.put(path + '/details', headers=h, json={'full_name': 'Asha R Rao', 'dob': '1991-04-02', 'phone': other, 'reason': 'Typed wrong'})
            assert r.status_code == 200 and r.json()['asked_phone'] == other and r.json()['phone'] == new, r.text
            assert {c['type'] for c in r.json()['consents']} <= {'ToS', 'Privacy'}
            account = await db.users.find_one({'id': me['user']['id']})
            assert (account['phone'], account['full_name'], account['profile']['dob']) == (new, 'Asha R Rao', '1991-04-02')
            note = await db.notifications.find_one({'user_id': me['user']['id'], 'code': 'P17'})
            assert note and other[-4:] not in str(note)
            assert (await cli.get('/api/me/trials', headers=bearer(me))).json()['new_phone'] == other
            assert (await cli.post('/api/auth/change-contact/start', headers=bearer(me), json={'field': 'phone', 'value': mobile()})).status_code == 400
            assert (await cli.post('/api/auth/change-contact/start', headers=bearer(me), json={'field': 'phone', 'value': other})).status_code == 200
            assert (await cli.post('/api/auth/change-contact/verify', headers=bearer(me), json={'code': codes['phone']})).status_code == 200
            row = await db.patients.find_one({'id': row['id']})
            assert row['phone'] == other and 'asked_phone' not in row

            r = await cli.put(path + '/details', headers=h, json={'full_name': 'Asha R Rao', 'dob': CHILD, 'phone': other, 'reason': 'Typed wrong'})
            assert r.status_code == 400 and 'parent or guardian' in r.json()['detail']
            log = await db.audit_logs.find_one({'action': 'patient.details', 'patient_id': row['id']})
            assert 'Asha' not in log['detail'] and all(d['private'] for d in log['diff'])
    run(flow())


def test_children_with_an_own_sign_in_are_only_listed():
    async def flow():
        for name, guardian in (("alone", None), ("with", MOTHER)):
            await db.patients.insert_one({'id': f'minor-{name}', 'user_id': f'u-{name}', 'subject_id': f'M-{name}', 'dob': CHILD, 'guardian': guardian})
        found = [r['patient'] for r in await minors.with_own_sign_in(db, date.today())]
        assert 'M-alone' in found and 'M-with' not in found
    run(flow())
