"""Twenty problems of the profile audit put right on 27 December 2026: sites, names after a rename, chats after a
handover, emergency access, messages to a trial, accepted terms, the protocol file and protocol IDs."""
import sys
import uuid
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import server  # noqa: E402  (first: admin_routes is loaded from inside it)
import admin_routes  # noqa: E402
import otp_service  # noqa: E402
import trial_access  # noqa: E402
from test_access_fixes import address, bearer, hospital, join, mail, org_of, trial_of  # noqa: E402,F401
from test_account_safety import platform_admin  # noqa: E402
from test_patient_audit_fixes import person, world  # noqa: E402
from test_patient_groups import patient  # noqa: E402
from test_registration_fixes import PASSWORD, client, codes, run  # noqa: E402,F401
from test_trials_and_pis import add_site, opens  # noqa: E402

db = server.db


def site_row(site):
    return db.org_sites.find_one({'id': site['id']}, {'_id': 0})


def test_a_site_is_saved_only_when_its_invitation_was_sent(codes, mail, monkeypatch):
    async def flow():
        async with client() as cli:
            sponsor, pi = await join(cli, codes), await hospital(cli, codes, role='PI')
            trial, name = await trial_of(cli, sponsor), 'Lake Hospital ' + uuid.uuid4().hex[:6]
            site = (await add_site(cli, sponsor, trial, pi['user']['email'], name))['site']

            def fails(*_a, **_k):
                raise otp_service.OTPDeliveryError('down')
            monkeypatch.setattr(server.otp_service, 'send_invitation_email', fails)
            path, before = f"/api/sponsor/trials/{trial['id']}/sites", await site_row(site)
            for hospital_name in (name, 'Nowhere ' + uuid.uuid4().hex[:6]):
                r = await cli.post(path, headers=bearer(sponsor), json={'name': hospital_name, 'pi_name': 'New', 'pi_email': address()})
                assert r.status_code == 502, r.text
            assert await site_row(site) == before and await opens(cli, pi, trial) == 200
            assert await db.org_sites.count_documents({'trial_ids': trial['id']}) == 1
            assert not await db.invitations.find_one({'trial_id': trial['id'], 'status': 'pending'})
    run(flow())


def test_adding_a_hospital_again_keeps_what_is_left_empty(codes, mail):
    async def flow():
        async with client() as cli:
            sponsor, email = await join(cli, codes), address()
            trial, second = await trial_of(cli, sponsor), await trial_of(cli, sponsor)
            name = 'Hill Hospital ' + uuid.uuid4().hex[:6]
            site = (await add_site(cli, sponsor, trial, email, name, state='Telangana', hospital_type='Government',
                                   department='Cardiology', pi_phone='+919812345670'))['site']
            for t in (trial, second):
                r = await cli.post(f"/api/sponsor/trials/{t['id']}/sites/bulk", headers=bearer(sponsor), json={
                    'sites': [{'name': name, 'pi_name': 'Dr Kiran Das', 'pi_email': email, 'hospital_type': '', 'city': ''}]})
                assert r.json()['imported'] == 1, r.text
            row = await site_row(site)
            assert [row[k] for k in ('address', 'city', 'state', 'hospital_type', 'department', 'pi_phone')] == \
                ['Main Road', 'Hyderabad', 'Telangana', 'Government', 'Cardiology', '+919812345670']
            await add_site(cli, sponsor, trial, email, name, city='Warangal', hospital_type='Private')
            row = await site_row(site)
            assert (row['city'], row['hospital_type'], row['state']) == ('Warangal', 'Private', 'Telangana')
            # another PI does not get the first one's department and phone
            await add_site(cli, sponsor, trial, address(), name)
            now_pi = trial_access.site_pi(await site_row(site), trial['id'])
            assert not now_pi['department'] and not now_pi['pi_phone']
    run(flow())


def test_a_renamed_hospital_has_its_new_name_everywhere(codes, mail):
    async def flow():
        async with client() as cli:
            mtb, sponsor, pi = await platform_admin(cli), await join(cli, codes), await hospital(cli, codes, role='PI')
            org, trial = await org_of(pi), await trial_of(cli, sponsor)
            old, new = org['name'], 'Renamed ' + uuid.uuid4().hex[:8]
            site = (await add_site(cli, sponsor, trial, pi['user']['email'], old))['site']
            smo, own = {'id': str(uuid.uuid4()), 'name': 'SMO ' + uuid.uuid4().hex[:6], 'type': 'smo'}, str(uuid.uuid4())
            await db.organizations.insert_one({**smo, 'name_key': smo['name'].lower(), 'status': 'active'})
            await db.org_sites.insert_one({'id': own, 'org_id': smo['id'], 'name': old, 'trial_ids': []})
            grant = str(uuid.uuid4())
            await db.org_trial_access.insert_one({'id': grant, 'org_id': grant, 'trial_id': grant, 'granted': True, 'owner_org_name': old})
            mine = await trial_of(cli, pi)
            await db.trials.update_one({'id': mine['id']}, {'$set': {'owning_organization_id': org['id'], 'owning_organization_name': old}})
            r = await cli.patch(f"/api/admin/organizations/{org['id']}", headers=bearer(mtb), json={'name': new})
            assert r.status_code == 200, r.text
            assert (await site_row(site))['name'] == new
            assert (await db.org_trial_access.find_one({'id': grant}))['owner_org_name'] == new
            assert (await db.trials.find_one({'id': mine['id']}))['owning_organization_name'] == new
            assert (await db.org_sites.find_one({'id': own}))['name'] == old       # an SMO's own list of its hospitals
            page = (await cli.get(f"/api/sponsor/trials/{trial['id']}", headers=bearer(sponsor))).json()
            assert [s['name'] for s in page['sites']] == [new]
    run(flow())


def test_two_rows_of_one_hospital_become_one():
    async def flow():
        org, a, b = str(uuid.uuid4()), str(uuid.uuid4()), str(uuid.uuid4())
        old, new = 'Old ' + a[:8], 'New ' + a[:8]
        pi = {'pi_name': 'A', 'pi_email': 'a@example.com', 'user_id': 'u-a'}
        await db.org_sites.insert_many([{'id': a, 'org_id': org, 'name': old, 'trial_ids': ['t1'], **pi},
                                        {'id': b, 'org_id': org, 'name': new, 'trial_ids': ['t2'], **pi, 'pi_email': 'b@example.com'}])
        await trial_access.rename_sites(db, old, new)
        rows = await db.org_sites.find({'org_id': org}, {'_id': 0}).to_list(5)
        assert [r['id'] for r in rows] == [b] and set(rows[0]['trial_ids']) == {'t1', 't2'}
        assert [trial_access.site_pi(rows[0], t)['pi_email'] for t in ('t1', 't2')] == ['a@example.com', 'b@example.com']
    run(flow())


def test_after_move_patients_the_colleague_takes_over_the_chats(codes):
    async def flow():
        async with client() as cli:
            w = await world(cli)
            pi, crc, boss, one = w['pi'], w['crc'], w['boss'], w['pt']
            two, new = await patient(cli, w), await person(cli, 'crc', w['org'])
            org = await db.organizations.find_one({'name': w['org']})
            group = (await cli.post('/api/conversations', headers=crc['h'], json={
                'participant_ids': [one['id'], two['id']], 'is_group': True, 'title': 'All', 'patients_ok': True})).json()
            staff_only = (await cli.post('/api/conversations', headers=crc['h'], json={
                'participant_ids': [pi['id']], 'is_group': True, 'title': 'Staff'})).json()
            private = (await cli.post('/api/conversations', headers=crc['h'], json={'participant_ids': [one['id']]})).json()
            send = lambda who, cid, text='Hello': cli.post(f'/api/conversations/{cid}/messages', headers=who['h'], json={'content': text})  # noqa: E731
            assert (await send(one, private['id'])).status_code == 200
            assert (await cli.get('/api/messaging/unread-count', headers=crc['h'])).json()['count'] == 1
            link = (await cli.get(f"/api/conversations/{group['id']}/invite-link", headers=crc['h'])).json()['token']

            r = await cli.post(f"/api/org/{org['id']}/members/{crc['id']}/handover", headers=boss['h'], json={'successor_id': new['id']})
            assert r.status_code == 200, r.text
            conv = await db.conversations.find_one({'id': group['id']})
            assert set(conv['participant_ids']) == {one['id'], two['id'], new['id']} and conv['created_by'] == new['id']
            assert (await cli.get(f"/api/conversations/{group['id']}/messages", headers=crc['h'])).status_code == 403
            assert (await cli.post(f'/api/conversations/join/{link}', headers=crc['h'])).status_code == 404
            # the private chat closes for the one who left the patient; the patient keeps it to read
            r = await cli.get(f"/api/conversations/{private['id']}/messages", headers=crc['h'])
            assert r.status_code == 403 and 'closed for you' in r.json()['detail']
            assert [c['id'] for c in (await cli.get('/api/conversations', headers=crc['h'])).json()] == [staff_only['id']]
            assert (await cli.get('/api/messaging/unread-count', headers=crc['h'])).json()['count'] == 0
            assert (await send(crc, private['id'])).status_code == 403
            r = await send(one, private['id'])
            assert r.status_code == 403 and crc['full_name'] in r.json()['detail']
            assert len((await cli.get(f"/api/conversations/{private['id']}/messages", headers=one['h'])).json()) == 1
            assert (await cli.post('/api/conversations', headers=new['h'], json={'participant_ids': [one['id']]})).status_code == 200
            assert (await send(new, group['id'])).status_code == 200
            assert (await send(crc, staff_only['id'])).status_code == 200

            # nobody takes over from a CRC: the PI steps into a group that would have no study staff
            await db.users.update_many({'id': {'$in': [crc['id']]}}, {'$set': {'status': 'Removed'}})
            r = await cli.delete(f"/api/org/{org['id']}/members/{new['id']}", headers=boss['h'])
            assert r.status_code == 200, r.text
            conv = await db.conversations.find_one({'id': group['id']})
            assert set(conv['participant_ids']) == {one['id'], two['id'], pi['id']} and conv['created_by'] == pi['id']
    run(flow())


def test_the_last_study_person_cannot_leave_patients_alone(codes):
    async def flow():
        async with client() as cli:
            w = await world(cli)
            pi, crc, one = w['pi'], w['crc'], w['pt']
            cid = (await cli.post('/api/conversations', headers=pi['h'], json={
                'participant_ids': [one['id'], crc['id']], 'is_group': True, 'title': 'Group'})).json()['id']
            out = lambda who, uid: cli.delete(f'/api/conversations/{cid}/members/{uid}', headers=who['h'])  # noqa: E731
            assert (await out(crc, crc['id'])).status_code == 200
            r = await out(pi, pi['id'])
            assert r.status_code == 409 and 'last person of the study team' in r.json()['detail']
            assert (await out(pi, one['id'])).status_code == 200      # a patient may always go
            assert (await out(pi, pi['id'])).status_code == 200
    run(flow())


def test_who_leaves_a_group_chooses_who_takes_over(codes):
    async def flow():
        async with client() as cli:
            w = await world(cli)
            pi, crc, one = w['pi'], w['crc'], w['pt']
            other = await person(cli, 'crc', w['org'])                 # same hospital, but treats none of these patients

            async def group(ids):
                r = await cli.post('/api/conversations', headers=pi['h'], json={'participant_ids': ids, 'is_group': True, 'title': 'G'})
                assert r.status_code == 200, r.text
                return r.json()['id']
            asked = lambda who, cid: cli.get(f'/api/conversations/{cid}/leaving', headers=who['h'])  # noqa: E731
            leave = lambda who, cid, to=None: cli.delete(  # noqa: E731
                f"/api/conversations/{cid}/members/{who['id']}", headers=who['h'], params={'successor_id': to} if to else {})
            row = lambda cid: db.conversations.find_one({'id': cid}, {'_id': 0})  # noqa: E731

            # alone with a patient: the patient's coordinator can be added, a colleague who does not treat them cannot
            cid = await group([one['id']])
            seen = (await asked(pi, cid)).json()
            assert seen['choose'] and seen['last'] and not seen['stuck']
            assert [(p['id'], p['in_group']) for p in seen['people']] == [(crc['id'], False)]
            assert (await asked(one, cid)).json() == {'choose': False, 'last': False, 'stuck': '', 'people': []}
            for nobody in (other['id'], one['id'], pi['id']):
                assert (await leave(pi, cid, nobody)).status_code == 422
            assert pi['id'] in (await row(cid))['participant_ids']
            await db.conversations.update_one({'id': cid}, {'$set': {'removed_ids': [crc['id']]}})
            assert (await leave(pi, cid, crc['id'])).status_code == 200
            after = await row(cid)
            assert set(after['participant_ids']) == {one['id'], crc['id']} and after['created_by'] == crc['id']
            assert after['removed_ids'] == []
            told = await db.notifications.find_one({'user_id': crc['id'], 'code': 'S22'})
            assert told['params'] == {'conversationId': cid} and pi['full_name'] in told['body']
            assert (await cli.patch(f'/api/conversations/{cid}/settings', headers=crc['h'], json={'title': 'New'})).status_code == 200

            # nobody else treats the patient
            await db.patients.update_many({'user_id': one['id']}, {'$set': {'pi_id': crc['id'], 'crc_id': crc['id']}})
            assert (await asked(crc, cid)).json()['stuck'] == server.NOBODY_TO_TAKE_OVER
            assert (await leave(crc, cid)).status_code == 409

            # the admin of a group of colleagues chooses one of them; an older app that names nobody still leaves an admin
            for to in (crc['id'], None):
                cid = await group([crc['id'], other['id']])
                seen = (await asked(pi, cid)).json()
                assert seen['choose'] and not seen['last'] and {p['id'] for p in seen['people']} == {crc['id'], other['id']}
                assert (await asked(crc, cid)).json()['choose'] is False
                assert (await leave(pi, cid, to)).status_code == 200
                assert (await row(cid))['created_by'] in ([to] if to else [crc['id'], other['id']])

            # a group whose admin left long ago is looked after by its staff, never by a patient
            await db.conversations.update_one({'id': cid}, {'$set': {'created_by': pi['id']}, '$addToSet': {'participant_ids': one['id']}})
            path = f'/api/conversations/{cid}'
            assert (await cli.patch(path + '/settings', headers=one['h'], json={'title': 'X'})).status_code == 403
            assert (await cli.get(path, headers=crc['h'])).json()['is_admin'] is True
            assert (await cli.get(path, headers=one['h'])).json()['is_admin'] is False
    run(flow())


def test_a_suspended_person_gets_no_more_notices(codes, monkeypatch):
    async def flow():
        async with client() as cli:
            w, mtb = await world(cli), await platform_admin(cli)

            async def sent(*_a, **_k):
                return {}
            monkeypatch.setattr(admin_routes, '_deliver_password_reset_link', sent)
            path = f"/api/admin/users/{w['pi']['id']}"
            # suspended last: a suspended person's password cannot be reset
            for ask in (lambda: cli.post(path + '/force-logout', headers=bearer(mtb)),
                        lambda: cli.post(path + '/reset-password', headers=bearer(mtb)),
                        lambda: cli.patch(path + '/status', headers=bearer(mtb), json={'status': 'Suspended'})):
                await db.push_tokens.insert_one({'user_id': w['pi']['id'], 'token': uuid.uuid4().hex})
                assert (await ask()).status_code == 200
                assert not await db.push_tokens.find_one({'user_id': w['pi']['id']})
            assert not await db.refresh_tokens.find_one({'user_id': w['pi']['id'], 'status': 'active'})
    run(flow())


def test_one_emergency_session_at_a_time(codes):
    async def flow():
        async with client() as cli:
            asks, answers = await platform_admin(cli), await platform_admin(cli)
            ask = lambda: cli.post('/api/admin/emergency/requests', headers=bearer(asks), json={  # noqa: E731
                'reason_category': 'other', 'reason_text': 'A patient needs help right now'})
            path, uid = '/api/admin/emergency', asks['user']['id']
            first = (await ask()).json()
            assert (await ask()).status_code == 409                    # one request at a time
            assert (await cli.post(f"{path}/requests/{first['id']}/approve", headers=bearer(answers))).status_code == 200
            assert (await ask()).status_code == 409                    # and none while a session runs
            # an older request, from before, cannot open a second session
            old = str(uuid.uuid4())
            await db.emergency_requests.insert_one({'id': old, 'requested_by': uid, 'requester_name': 'A', 'status': 'pending', 'created_at': server.now()})
            assert (await cli.post(f'{path}/requests/{old}/approve', headers=bearer(answers))).status_code == 409
            # two that are open already both end
            running = await db.emergency_sessions.find_one({'user_id': uid, 'status': 'active'}, {'_id': 0})
            await db.emergency_sessions.insert_one({**running, 'id': str(uuid.uuid4())})
            assert (await cli.post(f"{path}/sessions/{running['id']}/end", headers=bearer(asks))).status_code == 200
            assert not await db.emergency_sessions.find_one({'user_id': uid, 'status': 'active'})
    run(flow())


def test_a_message_to_a_trial_reaches_its_people_without_patients(codes, mail):
    async def flow():
        async with client() as cli:
            sponsor, pi = await join(cli, codes), await hospital(cli, codes, role='PI')
            trial, crc = await trial_of(cli, sponsor), await person(cli, 'crc', pi['user']['organization'])
            await add_site(cli, sponsor, trial, pi['user']['email'], pi['user']['organization'])
            await db.trial_shares.insert_one({'id': str(uuid.uuid4()), 'trial_id': trial['id'], 'user_id': crc['id'],
                                              'organization': crc['organization'], 'shared_by': pi['user']['id']})
            ids = await admin_routes._resolve_recipient_ids(f"trial:{trial['id']}")
            assert set(ids) == {sponsor['user']['id'], pi['user']['id'], crc['id']}
    run(flow())


def test_accepted_terms_are_counted_by_version(codes):
    async def flow():
        async with client() as cli:
            mtb, version, at = await platform_admin(cli), f'9.{uuid.uuid4().int % 100000}', server.now()
            rows = [{'id': str(uuid.uuid4()), 'type': kind, 'version': version, 'status': 'superseded',
                     'activatedAt': at, 'supersededAt': at + server.timedelta(seconds=1)} for kind in ('ToS', 'Privacy')]
            await db.terms_versions.insert_many([dict(r) for r in rows])
            people = [str(uuid.uuid4()) for _ in range(3)]
            await db.users.insert_many([
                {'id': people[0], 'email': address(), 'phone': people[0], 'terms_version': version, 'terms_accepted_at': at},
                {'id': people[1], 'email': address(), 'phone': people[1], 'terms_version': version,
                 'terms_accepted_at': at + server.timedelta(days=1)},
                {'id': people[2], 'email': address(), 'phone': people[2], 'terms_version': version}])
            try:
                shown = {r['id']: r['acceptedBy'] for r in (await cli.get('/api/admin/terms/versions', headers=bearer(mtb))).json()}
                assert [shown[r['id']] for r in rows] == [2, 1]
            finally:
                await db.users.delete_many({'id': {'$in': people}})
                await db.terms_versions.delete_many({'id': {'$in': [r['id'] for r in rows]}})
    run(flow())


def test_a_protocol_id_with_a_slash_and_one_that_is_missing(codes, mail):
    async def flow():
        async with client() as cli:
            pi, pid = await hospital(cli, codes, role='PI'), f'AB/{uuid.uuid4().hex[:6]}/01'
            body = {'title': 'T', 'protocol_id': pid, 'phase': 'Phase 2', 'condition': 'Asthma'}
            assert (await cli.post('/api/trials', headers=bearer(pi), json=body)).status_code == 200
            found = await cli.get('/api/protocols/lookup', headers=bearer(pi), params={'protocol_id': pid})
            assert found.status_code == 200 and found.json()['protocol_id'] == pid
            assert (await cli.post('/api/trials', headers=bearer(pi), json={**body, 'protocol_id': '  '})).status_code == 400
            await db.users.update_one({'id': pi['user']['id']}, {'$set': {'role': 'crc'}})      # a CRC who runs the hospital's account
            r = await cli.post('/api/auth/login', json={'email': pi['user']['email'], 'password': PASSWORD})
            assert (await cli.get('/api/protocols/lookup', headers=bearer(r.json()), params={'protocol_id': pid})).status_code == 200
    run(flow())


def test_everyone_who_treats_patients_is_on_the_trial_team(codes):
    async def flow():
        async with client() as cli:
            w = await world(cli)
            pi2, crc2 = await person(cli, 'pi', w['org']), await person(cli, 'crc', w['org'])
            await patient(cli, w, joined=False, pi_id=pi2['id'], crc_id=crc2['id'])
            page = (await cli.get(f"/api/trials/{w['trial']['id']}/team", headers=w['boss']['h'])).json()
            assert {w['pi']['id'], w['crc']['id'], pi2['id'], crc2['id']} <= {p['id'] for p in page}, page
    run(flow())


def test_an_old_session_token_still_names_this_phone_after_a_renewal(codes):
    """The app renews the sign-in and sends the password change again with the token it had before."""
    async def flow():
        async with client() as cli:
            w = await world(cli)
            old = w['pi']['refresh']
            new = (await cli.post('/api/auth/refresh', json={'refresh_token': old})).json()
            r = await cli.post('/api/auth/change-password', headers=bearer(new), json={
                'current_password': PASSWORD, 'new_password': 'Another-Pass-91!', 'sign_out_others': True, 'refresh_token': old})
            assert r.status_code == 200, r.text
            assert (await cli.get('/api/auth/me', headers=bearer(r.json()))).status_code == 200
            assert (await cli.post('/api/auth/refresh', json={'refresh_token': new['refresh_token']})).status_code == 200
    run(flow())


@pytest.fixture(autouse=True)
def quiet(monkeypatch):
    monkeypatch.setattr(server, '_spawn', lambda coro: coro.close())
