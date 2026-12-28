"""Group chats and patients (owner, 24 December 2026): staff may put several patients of one trial in a group after
confirming it; patients make no groups and join none by link; one message can go privately to all patients of a trial."""
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import server  # noqa: E402
from test_patient_audit_fixes import person, world  # noqa: E402
from test_registration_fixes import client, codes, run  # noqa: E402,F401


async def patient(cli, w, trial=None, joined=True, **extra):
    pt = await person(cli, 'patient', w['org']) if joined else None
    await server.db.patients.insert_one({
        'id': str(uuid.uuid4()), 'user_id': pt and pt['id'], 'trial_id': trial or w['trial']['id'], 'pi_id': w['pi']['id'],
        'crc_id': w['crc']['id'], 'full_name': 'P', 'email': pt['email'] if pt else f'{uuid.uuid4().hex}@example.com',
        'subject_id': 'S-9', 'created_at': server.now(), **extra})
    return pt


def test_a_group_with_several_patients(codes):
    async def flow():
        async with client() as cli:
            w = await world(cli)
            one, pi = w['pt'], w['pi']
            two, far = await patient(cli, w), await patient(cli, w, trial=str(uuid.uuid4()))

            async def group(ids, who=pi, **more):
                return await cli.post('/api/conversations', headers=who['h'],
                                      json={'participant_ids': ids, 'is_group': True, 'title': 'All', **more})
            assert (await group([one['id'], w['crc']['id']])).status_code == 200      # one patient: nothing to confirm
            assert (await group([one['id'], two['id']])).status_code == 409           # an old app, or not confirmed
            r = await group([one['id'], far['id']], patients_ok=True)
            assert r.status_code == 422 and 'same trial' in r.json()['detail']
            made = await group([one['id'], two['id']], patients_ok=True)
            assert made.status_code == 200, made.text
            cid = made.json()['id']
            row = await server.db.audit_logs.find_one({'target_id': cid, 'action': 'conversation.patient_group'})
            assert '2 patients' in row['detail'] and one['full_name'] not in str(row)

            # a patient makes no group, adds nobody, gets no link and joins none; a private chat still works
            assert (await group([pi['id'], w['crc']['id']], who=one)).status_code == 403
            three = await patient(cli, w)
            path = f'/api/conversations/{cid}'
            assert (await cli.post(path + '/members', headers=one['h'], json={'user_ids': [w['crc']['id']]})).status_code == 403
            assert (await cli.get(path + '/invite-link', headers=one['h'])).status_code == 403
            link = (await cli.get(path + '/invite-link', headers=pi['h'])).json()['token']
            assert (await cli.post(f'/api/conversations/join/{link}', headers=three['h'])).status_code == 403
            assert (await cli.get(path + '/messages', headers=three['h'])).status_code == 403
            assert (await cli.post(f'/api/conversations/join/{link}', headers=one['h'])).status_code == 200   # already in it
            assert (await cli.post(f'/api/conversations/join/{link}', headers=w['crc']['h'])).status_code == 200
            assert (await cli.post('/api/conversations', headers=three['h'],
                                   json={'participant_ids': [pi['id']]})).status_code == 200

            # adding later follows the same rules
            add = lambda who, **more: cli.post(path + '/members', headers=pi['h'], json={'user_ids': [who['id']], **more})  # noqa: E731
            assert (await add(three)).status_code == 409
            assert (await add(far, patients_ok=True)).status_code == 422
            assert (await add(three, patients_ok=True)).status_code == 200
    run(flow())


def test_one_message_to_all_patients_of_a_trial_stays_private(codes):
    async def flow():
        async with client() as cli:
            w = await world(cli)
            pi, one, tid = w['pi'], w['pt'], w['trial']['id']
            two = await patient(cli, w)
            gone = await patient(cli, w, status='withdrawn')
            await patient(cli, w, joined=False)
            await server.db.invitations.insert_one({'id': str(uuid.uuid4()), 'token': uuid.uuid4().hex, 'role': 'patient', 'trial_id': tid,
                                                    'status': 'pending', 'patient_data': {'pi_id': pi['id'], 'crc_id': w['crc']['id']}})
            other_pi = await person(cli, 'pi', w['org'])
            theirs = await patient(cli, w)
            await server.db.patients.update_one({'user_id': theirs['id']}, {'$set': {'pi_id': other_pi['id']}})

            rows = (await cli.get('/api/messaging/patient-trials', headers=pi['h'])).json()
            assert [(r['trial_id'], r['patients'], r['no_app'], r['left']) for r in rows] == [(tid, 2, 2, 1)]
            assert (await cli.get('/api/messaging/patient-trials', headers=one['h'])).json() == []

            body = {'trial_id': tid, 'content': 'Closed on Friday', 'client_id': uuid.uuid4().hex}
            for _ in range(2):                                                         # a second tap sends nothing new
                r = await cli.post('/api/messaging/patients', headers=pi['h'], json=body)
                assert r.status_code == 200 and r.json() == {'sent': 2, 'failed': 0}, r.text
            for pt in (one, two):
                chats = (await cli.get('/api/conversations', headers=pt['h'])).json()
                assert len(chats) == 1 and not chats[0]['is_group'] and len(chats[0]['participant_ids']) == 2
                texts = (await cli.get(f"/api/conversations/{chats[0]['id']}/messages", headers=pt['h'])).json()
                assert [m['content'] for m in texts] == ['Closed on Friday']
            for pt in (gone, theirs):
                assert (await cli.get('/api/conversations', headers=pt['h'])).json() == []

            send = lambda who, **b: cli.post('/api/messaging/patients', headers=who['h'],  # noqa: E731
                                             json={'content': 'Hi', 'client_id': uuid.uuid4().hex, **b})
            assert (await send(pi, patient_user_ids=[one['id'], two['id']])).json()['sent'] == 2
            assert (await send(pi, patient_user_ids=[one['id'], theirs['id']])).status_code == 403
            assert (await send(pi, patient_user_ids=[w['crc']['id']])).status_code == 403
            assert (await send(one, trial_id=tid)).status_code == 403
            assert (await send(w['boss'], trial_id=tid)).status_code == 403
            assert (await send(pi, trial_id=str(uuid.uuid4()))).status_code == 404
            assert (await send(pi)).status_code == 422
            assert (await send(pi, trial_id=tid, content='  ')).status_code == 422
    run(flow())


def test_only_the_pi_and_crc_of_the_patients_are_in_a_group_with_them(codes):
    async def flow():
        async with client() as cli:
            w = await world(cli)
            one, pi, crc = w['pt'], w['pi'], w['crc']
            two = await patient(cli, w)
            colleague = await person(cli, 'crc', w['org'])               # same hospital, treats neither patient
            outsider = await person(cli, 'crc', f'Other Hospital {uuid.uuid4().hex[:6]}')
            sponsor = await person(cli, 'sponsor', 'Pharma')

            async def group(who, ids, **more):
                return await cli.post('/api/conversations', headers=who['h'],
                                      json={'participant_ids': ids, 'is_group': True, 'title': 'Visits', **more})
            r = await group(pi, [one['id'], w['boss']['id']])                                 # one patient is enough
            assert r.status_code == 403 and 'PI and coordinator' in r.json()['detail'], r.text
            assert (await group(pi, [one['id'], colleague['id']])).status_code == 403
            made = await group(pi, [one['id'], two['id'], crc['id']], patients_ok=True)
            assert made.status_code == 200, made.text
            path = f"/api/conversations/{made.json()['id']}"
            add = lambda at, who: cli.post(at + '/members', headers=pi['h'], json={'user_ids': [who['id']]})  # noqa: E731
            assert (await add(path, colleague)).status_code == 403

            # the link lets in nobody else either, and says so in the audit trail when it lets someone in
            link = (await cli.get(path + '/invite-link', headers=pi['h'])).json()['token']
            for who in (colleague, outsider, sponsor, w['boss']):
                r = await cli.post(f'/api/conversations/join/{link}', headers=who['h'])
                assert r.status_code == 403, (who['role'], r.text)
                assert (await cli.get(path + '/messages', headers=who['h'])).status_code == 403

            # a staff group takes anyone who may chat, but no patient while an outsider is in it
            staff = await group(pi, [crc['id'], colleague['id']])
            assert staff.status_code == 200, staff.text
            spath = f"/api/conversations/{staff.json()['id']}"
            assert (await add(spath, one)).status_code == 403
            link = (await cli.get(spath + '/invite-link', headers=pi['h'])).json()['token']
            # opening the link only asks (2026-12-28, no. 298): nobody is in the group before "Join", and only who may join sees it
            asked = await cli.get(f'/api/conversations/join/{link}', headers=w['boss']['h'])
            assert asked.json() == {'member': False, 'title': staff.json()['title'], 'people': 3, 'organization': asked.json()['organization'],
                                    'invited_by': pi['full_name']}
            stored = await server.db.conversations.find_one({'id': staff.json()['id']})
            assert w['boss']['id'] not in stored['participant_ids'] and link not in str(stored)
            no = await cli.get(f'/api/conversations/join/{link}', headers=one['h'])
            assert no.status_code == 403 and staff.json()['title'] not in no.text
            own = (await cli.get(spath + '/invite-link', headers=crc['h'])).json()['token']
            assert own != link and (await cli.get(f'/api/conversations/join/{own}', headers=crc['h'])).json() == {'member': True, 'id': staff.json()['id']}
            await server.db.conversations.update_one({'id': staff.json()['id']}, {'$set': {'invite_token': 'sent-before'}})
            assert (await cli.get('/api/conversations/join/sent-before', headers=w['boss']['h'])).json()['invited_by'] == ''
            assert (await cli.post(f'/api/conversations/join/{link}', headers=w['boss']['h'])).status_code == 200
            assert await server.db.audit_logs.find_one({'target_id': staff.json()['id'], 'action': 'conversation.join_link'})
    run(flow())
