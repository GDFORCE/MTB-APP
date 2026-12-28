"""Sign-up: codes, sessions and what the public sign-up routes give away."""
import asyncio
import sys
import uuid
from datetime import timedelta
from pathlib import Path

import httpx
import pytest
from fastapi import HTTPException

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

import server  # noqa: E402

LOOP = asyncio.new_event_loop()
PASSWORD = 'Strong_Pass1'


def run(coro):
    return LOOP.run_until_complete(coro)


def client():
    return httpx.AsyncClient(transport=httpx.ASGITransport(app=server.app), base_url='http://testserver')


@pytest.fixture
def codes(monkeypatch):
    """Codes instead of real messages; a channel in `codes.fail` cannot be sent to."""
    class Codes(dict):
        fail: set = set()
        order: list = []
    sent = Codes()
    sent.fail, sent.order = set(), []

    async def deliver(channel, target, code, **_):
        sent.order.append(channel)
        if channel in sent.fail:
            raise HTTPException(502, f'{channel} is down')
        sent[channel] = code

    async def no_limit(*_args, **_kwargs):
        return None
    monkeypatch.setattr(server, '_deliver_otp', deliver)
    monkeypatch.setattr(server, '_enforce_rate_limit', no_limit)
    monkeypatch.setattr(server, '_enforce_client_rate', no_limit)
    return sent


async def start(cli, **extra):
    n = uuid.uuid4().hex[:8]
    body = {'full_name': 'Asha Rao', 'role': 'sponsor', 'email': f'signup-{n}@example.com',
            'phone': f'+9197{int(n, 16) % 100_000_000:08d}', 'organization': f'Signup Org {n}',
            'profile': {'designation': 'Manager', 'orgAddress': 'Hyderabad'}, **extra}
    return await cli.post('/api/auth/register/start', json=body), body


async def verify(cli, rid, channel, code):
    return await cli.post('/api/auth/register/verify', json={'registration_id': rid, f'{channel}_otp': code})


async def resend(cli, rid, channel):
    await server.db.pending_registrations.update_one({'id': rid}, {'$unset': {'last_sent_at': ''}})
    return await cli.post('/api/auth/register/resend', json={'registration_id': rid, 'channel': channel})


def wrong(code):
    return '111111' if code != '111111' else '222222'


async def finish(cli, rid, codes, password=PASSWORD, questions=False):
    for channel in ('phone', 'email'):
        assert (await verify(cli, rid, channel, codes[channel])).status_code == 200
    if questions:      # only older apps
        r = await cli.post('/api/auth/register/security-questions', json={
            'registration_id': rid,
            'security_questions': [{'question': f'Question {i}?', 'answer': f'answer {i}'} for i in range(3)]})
        assert r.status_code == 200, r.text
    return await cli.post('/api/auth/register/complete', json={'registration_id': rid, 'password': password})


def test_wrong_tries_do_not_count_against_a_new_code(codes):
    async def flow():
        async with client() as cli:
            r, _ = await start(cli)
            assert r.status_code == 200, r.text
            rid = r.json()['registration_id']
            first = codes['phone']
            for _i in range(server.OTP_MAX_VERIFY_ATTEMPTS):
                assert (await verify(cli, rid, 'phone', wrong(first))).status_code == 400
            locked = await verify(cli, rid, 'phone', first)
            assert locked.status_code == 429 and 'new code' in locked.json()['detail']
            assert (await resend(cli, rid, 'phone')).status_code == 200
            assert (await verify(cli, rid, 'phone', codes['phone'])).status_code == 200
            # The email code has its own tries.
            assert (await verify(cli, rid, 'email', wrong(codes['email']))).status_code == 400
            assert (await verify(cli, rid, 'email', codes['email'])).json()['verified'] is True
    run(flow())


def test_guesses_sent_together_are_all_counted(codes):
    async def flow():
        async with client() as cli:
            rid = (await start(cli))[0].json()['registration_id']
            bad = wrong(codes['phone'])
            answers = await asyncio.gather(*[verify(cli, rid, 'phone', bad) for _ in range(30)])
        statuses = [a.status_code for a in answers]
        assert statuses.count(400) == server.OTP_MAX_VERIFY_ATTEMPTS
        assert statuses.count(429) == 30 - server.OTP_MAX_VERIFY_ATTEMPTS
    run(flow())


def test_an_old_code_can_be_replaced_without_starting_again(codes):
    async def flow():
        async with client() as cli:
            rid = (await start(cli))[0].json()['registration_id']
            await server.db.pending_registrations.update_one(
                {'id': rid}, {'$set': {'phone_code_expires_at': server.now() - timedelta(seconds=1)}})
            late = await verify(cli, rid, 'phone', codes['phone'])
            assert late.status_code == 400 and 'Request a new code' in late.json()['detail']
            assert (await resend(cli, rid, 'phone')).status_code == 200
            assert (await verify(cli, rid, 'phone', codes['phone'])).status_code == 200
            pending = await server.db.pending_registrations.find_one({'id': rid})
            left = pending['expires_at'] - server.now()
            assert left > timedelta(minutes=server.REGISTER_SESSION_TTL_MIN - 2)
    run(flow())


def test_sms_goes_first_and_a_failed_email_can_be_sent_again(codes):
    async def flow():
        async with client() as cli:
            codes.fail = {'phone'}
            r, body = await start(cli)
            assert r.status_code == 502 and codes.order == ['phone']
            assert not await server.db.pending_registrations.find_one({'email': body['email']})
            codes.fail = {'email'}
            r, _ = await start(cli)
            assert r.status_code == 200 and r.json()['undelivered'] == ['email']
            rid = r.json()['registration_id']
            assert (await verify(cli, rid, 'phone', codes['phone'])).status_code == 200
            assert (await verify(cli, rid, 'email', '123456')).status_code == 400
            codes.fail = set()
            assert (await resend(cli, rid, 'email')).status_code == 200
            assert (await verify(cli, rid, 'email', codes['email'])).json()['verified'] is True
    run(flow())


def test_sign_up_accepts_the_newest_terms_and_is_not_asked_again(codes):
    """28 December 2026: no security questions, and the published terms and privacy policy are accepted on the form."""
    async def flow():
        ids, kept = [], {}
        async with client() as cli:
            try:
                for kind, key in (('ToS', 'terms'), ('Privacy', 'privacy')):
                    kept[key] = await server.db.app_content.find_one({'key': key})
                    ids.append(str(uuid.uuid4()))
                    await server.db.terms_versions.update_many({'type': kind, 'status': 'active'}, {'$set': {'status': 'superseded', 'by_test': ids[0]}})
                    await server.db.terms_versions.insert_one({'id': ids[-1], 'type': kind, 'version': '99.1', 'status': 'active',
                                                               'content': 'New text', 'asksEveryone': True})
                    await server.db.app_content.update_one({'key': key}, {'$set': {'version': '99.1', 'effective_date': '2026-12-27', 'blocks': [
                        {'heading': f'{kind} v99.1', 'body': 'New text'}]}}, upsert=True)
                read = [(await cli.get(f'/api/legal/{key}')).json() for key in ('terms', 'privacy')]
                assert [r['version_id'] for r in read] == ids and read[0]['blocks'][0]['body'] == 'New text'
                for told, asked in ((ids, 0), ([], 2)):      # an older app names no version: it is asked in the app
                    rid = (await start(cli, terms_version='99.1', privacy_version='99.1', accepted_versions=told))[0].json()['registration_id']
                    done = await finish(cli, rid, codes)
                    assert done.status_code == 200, done.text
                    head = {'Authorization': f"Bearer {done.json()['access_token']}"}
                    assert len((await cli.get('/api/auth/new-terms', headers=head)).json()) == asked
                    me = await server.db.users.find_one({'id': done.json()['user']['id']})
                    assert (me['terms_version'], me['privacy_version'], me['security_questions']) == ('99.1', '99.1', [])
            finally:
                await server.db.terms_versions.delete_many({'id': {'$in': ids}})
                await server.db.terms_acceptances.delete_many({'version_id': {'$in': ids}})
                await server.db.terms_versions.update_many({'by_test': ids[0]}, {'$set': {'status': 'active'}, '$unset': {'by_test': ''}})
                for key, doc in kept.items():
                    await server.db.app_content.delete_one({'key': key})
                    if doc:
                        await server.db.app_content.insert_one(doc)
    run(flow())


def test_password_name_terms_and_hidden_answers(codes):
    async def flow():
        async with client() as cli:
            for name in ('   ', '...'):
                assert (await start(cli, full_name=name))[0].status_code == 400
            r, body = await start(cli, full_name='ఆశా రావు', terms_version='2.1')
            rid = r.json()['registration_id']
            weak = await finish(cli, rid, codes, password='1', questions=True)
            assert weak.status_code == 400
            done = await cli.post('/api/auth/register/complete', json={'registration_id': rid, 'password': PASSWORD})
            assert done.status_code == 200, done.text
            user = await server.db.users.find_one({'email': body['email']})
            assert user['full_name'] == 'ఆశా రావు'
            assert user['terms_version'] == '2.1' and user['terms_accepted_at']
            assert len(user['security_questions']) == 3
            token = done.json()['access_token']
            me = await cli.get('/api/auth/me', headers={'Authorization': f'Bearer {token}'})
            login = await cli.post('/api/auth/login', json={'email': body['email'], 'password': PASSWORD})
            assert login.status_code == 200, login.text
            for reply in (done, me, login):
                assert reply.status_code == 200
                for secret in ('security_questions"', 'answer_hash', 'reset_otp', 'reset_recovery_id', 'hashed_password'):
                    assert secret not in reply.text, secret
    run(flow())


def test_the_organization_list_needs_a_sign_in(codes):
    async def flow():
        org = {'id': str(uuid.uuid4()), 'name': f'Private Org {uuid.uuid4().hex[:6]}', 'type': 'sponsor',
               'status': 'active', 'email': 'someone@example.com', 'address': 'Hyderabad'}
        await server.db.organizations.insert_one(dict(org))
        try:
            async with client() as cli:
                assert (await cli.get('/api/organizations')).json() == []
                assert (await cli.get('/api/organizations', params={'search': 'P'})).json() == []
                found = (await cli.get('/api/organizations', params={'search': org['name']})).json()
                assert found == [{'id': org['id'], 'name': org['name'], 'type': 'sponsor'}]
        finally:
            await server.db.organizations.delete_one({'id': org['id']})
    run(flow())


def test_account_lookups_are_limited():
    async def flow():
        await server.db.public_api_throttle.delete_many({})
        async with client() as cli:
            statuses = [(await cli.post('/api/auth/register/check-availability',
                                        json={'email': f'n{i}@example.com'})).status_code for i in range(61)]
        await server.db.public_api_throttle.delete_many({})
        assert statuses[:60] == [200] * 60 and statuses[60] == 429
    run(flow())


def test_smo_role_and_department_per_hospital(codes):
    async def flow():
        typed = f'Space Medicine {uuid.uuid4().hex[:8]}'

        def hospital(name, role, **more):
            return {'name': name, 'address': 'Hyderabad', 'type': 'Private', 'role': role, **more}
        async with client() as cli:
            for roles, account in ((['Administrative', 'PI'], 'pi'), (['Administrative', 'Research Team'], 'crc'),
                                   (['Administrative'], 'smo')):
                r, _ = await start(cli, role='smo', profile={'hospitals': [hospital(f'H{i}', x) for i, x in enumerate(roles)]})
                assert r.status_code == 200, r.text
                pending = await server.db.pending_registrations.find_one({'id': r.json()['registration_id']})
                assert pending['role'] == account
                assert [h['role'] for h in pending['profile']['hospitals']] == roles
            assert (await start(cli, role='smo', profile={'hospitals': [hospital('H', '')]}))[0].status_code == 400
            blank = hospital('H', 'PI', department='', department_is_custom=True)
            assert (await start(cli, role='smo', profile={'hospitals': [blank]}))[0].status_code == 400

            r, body = await start(cli, role='smo', profile={'designation': 'Lead', 'hospitals': [
                hospital('One', 'Research Team', department='Cardiology'),
                hospital('Two', 'PI', department='cardio-logy', department_is_custom=True),
                hospital('Three', 'PI', department=typed, department_is_custom=True),
                hospital('Four', 'PI', department=typed.upper(), department_is_custom=True)]})
            done = await finish(cli, r.json()['registration_id'], codes)
            assert done.status_code == 200, done.text
            user = done.json()['user']
            assert user['role'] == 'pi' and user['profile']['department'] == 'Cardiology'
            one, two, three, four = user['profile']['hospitals']
            assert 'department' not in one  # only a PI has one
            assert two['department'] == 'Cardiology' and 'department_review_status' not in two
            assert three['department_review_status'] == four['department_review_status'] == 'pending'
            waiting = await server.db.master_data_submissions.find({'submittedById': user['id']}).to_list(10)
            assert len(waiting) == 1  # the same new department is reviewed once

            admin = {'id': str(uuid.uuid4()), 'full_name': 'Admin', 'role': 'admin', 'email': f'{uuid.uuid4().hex}@example.com'}
            await server.db.users.insert_one(dict(admin))
            token = server.make_token(admin['id'], 'admin', 'access')
            ok = await cli.post(f"/api/admin/master-data/submissions/{waiting[0]['id']}/approve",
                                json={'value': f'{typed} Unit'}, headers={'Authorization': f'Bearer {token}'})
            assert ok.status_code == 200, ok.text
            saved = (await server.db.users.find_one({'id': user['id']}))['profile']
            assert [h.get('department') for h in saved['hospitals']] == [None, 'Cardiology', f'{typed} Unit', f'{typed} Unit']
            assert saved['department'] == 'Cardiology' and saved['hospitals'][2]['department_is_custom'] is False
    run(flow())


@pytest.mark.parametrize('email', [
    '.rahul@gmail.com', 'rahul.@gmail.com', 'rahul..sharma@gmail.com', 'rahul@gmail.com.',
    *(f'ra{c}hul@gmail.com' for c in ' ,<>()[]":;\\@'),
    'rahul@gmail.123', 'rahul@gmail.c', '<rahul@gmail.com>', 'Rahul <rahul@gmail.com>', 'ra\u200bhul@gmail.com', 'rahul😀@gmail.com', 'ra’hul@gmail.com', 'a' * 65 + '@gmail.com'])
def test_an_email_that_cannot_exist_is_refused(codes, email):
    async def flow():
        user = {'id': str(uuid.uuid4()), 'full_name': 'Asha Rao', 'role': 'pi', 'email': f'{uuid.uuid4().hex}@example.com'}
        await server.db.users.insert_one(dict(user))
        token = server.make_token(user['id'], 'pi', 'access')
        async with client() as cli:
            assert (await start(cli, email=email))[0].status_code in (400, 422)
            r = await cli.post('/api/auth/change-contact/start', json={'field': 'email', 'value': email},
                               headers={'Authorization': f'Bearer {token}'})
            assert r.status_code == 400 and 'valid email' in r.json()['detail']
        await server.db.users.delete_one({'id': user['id']})
    run(flow())


def test_invites_new_users_and_organizations_refuse_an_impossible_email():
    async def flow():
        n = uuid.uuid4().hex[:8]
        admin = {'id': str(uuid.uuid4()), 'full_name': 'Platform Admin', 'role': 'admin', 'email': f'admin-{n}@example.com'}
        pi = {'id': str(uuid.uuid4()), 'full_name': 'Dr Rao', 'role': 'pi', 'email': f'pi-{n}@example.com', 'org_admin': True}
        org = {'id': str(uuid.uuid4()), 'name': f'Email Org {n}', 'type': 'sponsor', 'email': 'old address', 'status': 'active'}
        await server.db.users.insert_many([dict(admin), dict(pi)])
        await server.db.organizations.insert_one(dict(org))
        sponsor = {'id': str(uuid.uuid4()), 'full_name': 'Sponsor', 'role': 'sponsor', 'email': f'sponsor-{n}@example.com',
                   'org_admin': True, 'organization': org['name']}
        await server.db.users.insert_one(dict(sponsor))
        await server.db.trials.insert_one({'id': f'trial-{n}', 'title': 'T', 'sponsor_name': org['name'], 'created_by': sponsor['id']})

        def auth(user):
            return {'Authorization': f"Bearer {server.make_token(user['id'], user['role'], 'access')}"}
        async with client() as cli:
            for email in ('ra😀hul@gmail.com', 'ra’hul@gmail.com', 'a' * 65 + '@gmail.com'):
                for user, method, path, body in (
                        (admin, 'POST', '/api/admin/users', {'full_name': 'New User', 'role': 'crc'}),
                        (admin, 'POST', '/api/admin/invitations', {'role': 'crc'}),
                        (admin, 'POST', '/api/admin/organizations', {'name': f'Another {n}', 'type': 'site'}),
                        (admin, 'PATCH', f"/api/admin/organizations/{org['id']}", {}),
                        (admin, 'POST', f"/api/org/{org['id']}/members/invite", {'role': 'crc'}),
                        (sponsor, 'POST', f'/api/sponsor/trials/trial-{n}/sites', {'name': 'Site', 'pi_name': 'Dr Rao', 'pi_email': email}),
                        (pi, 'POST', '/api/patients/invite', {'full_name': 'Asha', 'phone': '+919876543210', 'trial_id': 't'})):
                    r = await cli.request(method, path, json={**body, 'email': email}, headers=auth(user))
                    assert r.status_code == 400 and 'valid email' in str(r.json()['detail']), (path, email, r.text)
            path = f"/api/admin/organizations/{org['id']}"
            # An older email that was never checked does not block other changes; a good one is saved, and it can be cleared.
            for sent, saved in (('old address', 'old address'), ('Office@Hospital.in', 'office@hospital.in'), ('', '')):
                r = await cli.patch(path, json={'address': 'Hyderabad', 'email': sent}, headers=auth(admin))
                assert r.status_code == 200 and r.json()['email'] == saved, r.text
            assert not await server.db.invitations.find_one({'invited_by': {'$in': [admin['id'], pi['id']]}})
    run(flow())


def test_the_app_is_told_how_long_each_code_still_works(codes):
    async def flow():
        async with client() as cli:
            r, _ = await start(cli)
            rid, full = r.json()['registration_id'], server.otp_service.OTP_TTL_MIN * 60
            assert r.json()['expires_in'] == full
            # The email code went out with the phone code: its time runs while the phone is being verified.
            await server.db.pending_registrations.update_one({'id': rid}, {'$set': {
                'email_code_expires_at': server.now() + timedelta(seconds=100)}})
            left = (await verify(cli, rid, 'phone', codes['phone'])).json()['code_expires_in']
            assert list(left) == ['email'] and 90 <= left['email'] <= 100
            assert (await resend(cli, rid, 'email')).json()['expires_in'] == full
            assert (await verify(cli, rid, 'email', codes['email'])).status_code == 200
    run(flow())


def test_after_the_last_resend_there_is_a_wait_and_then_new_resends(codes):
    async def flow():
        async with client() as cli:
            r, body = await start(cli)
            rid, key = r.json()['registration_id'], {'_id': f"resend-wait:{body['phone']}"}
            waits = [(await resend(cli, rid, 'phone')).json()['resend_wait'] for _ in range(3)]
            assert waits == [0, 0, server.OTP_RESEND_WAIT_SEC]
            blocked = await resend(cli, rid, 'phone')
            assert blocked.status_code == 429 and 'Please try again in 15 minute' in blocked.json()['detail']
            assert 0 < int(blocked.headers['Retry-After']) <= server.OTP_RESEND_WAIT_SEC
            # Starting again with the same phone does not skip the wait; the email can still be sent.
            assert (await start(cli, phone=body['phone'], email='other-' + body['email']))[0].status_code == 429
            assert (await resend(cli, rid, 'email')).status_code == 200
            await server.db.otp_throttle.update_one(key, {'$set': {'expires_at': server.now() - timedelta(seconds=1)}})
            again = await resend(cli, rid, 'phone')
            assert again.status_code == 200 and again.json()['resend_count'] == 1 and again.json()['resend_wait'] == 0
            # The last code works during the wait, and using it ends the wait.
            for _ in range(2):
                assert (await resend(cli, rid, 'phone')).status_code == 200
            assert await server.db.otp_throttle.find_one(key)
            assert (await verify(cli, rid, 'phone', codes['phone'])).status_code == 200
            assert not await server.db.otp_throttle.find_one(key)
    run(flow())


def test_a_verified_phone_gets_no_more_codes_and_no_wait(codes):
    async def flow():
        async with client() as cli:
            r, body = await start(cli)
            rid = r.json()['registration_id']
            for _ in range(3):
                await resend(cli, rid, 'email')
            r = await verify(cli, rid, 'phone', codes['phone'])
            # The email screen, opened again, shows how it stands.
            assert r.json()['resend_counts']['email'] == 3 and 0 < r.json()['resend_wait']['email'] <= server.OTP_RESEND_WAIT_SEC
            r = await resend(cli, rid, 'phone')
            assert r.status_code == 400 and 'already verified' in r.json()['detail']
            assert not await server.db.otp_throttle.find_one({'_id': f"resend-wait:{body['phone']}"})
    run(flow())


def test_a_code_that_was_never_sent_can_be_sent_at_once(codes):
    async def flow():
        async with client() as cli:
            codes.fail = {'email'}
            rid = (await start(cli))[0].json()['registration_id']
            codes.fail = set()
            ask = {'registration_id': rid, 'channel': 'email'}
            assert (await cli.post('/api/auth/register/resend', json=ask)).status_code == 200
            assert (await cli.post('/api/auth/register/resend', json=ask)).status_code == 429
    run(flow())


@pytest.mark.parametrize('role, kept', [('PI', True), ('Administrative', False), ('Research Team', False)])
def test_a_site_department_is_saved_only_for_a_pi(codes, role, kept):
    async def flow():
        async with client() as cli:
            r, body = await start(cli, role='site', profile={'designation': 'Lead', 'orgAddress': 'Hyderabad',
                                                             'hospitalType': 'Private', 'role': role, 'department': 'Cardiology'})
            assert r.status_code == 200, r.text
            saved = await server.db.pending_registrations.find_one({'id': r.json()['registration_id']})
            assert ('department' in saved['profile']) is kept
    run(flow())


def test_a_code_ended_by_wrong_tries_has_no_time_left(codes):
    async def flow():
        async with client() as cli:
            rid = (await start(cli))[0].json()['registration_id']
            for _ in range(server.OTP_MAX_VERIFY_ATTEMPTS):
                await verify(cli, rid, 'email', wrong(codes['email']))
            assert (await verify(cli, rid, 'phone', codes['phone'])).json()['code_expires_in'] == {'email': 0}
            await resend(cli, rid, 'email')
            assert (await verify(cli, rid, 'phone', '123456')).json()['code_expires_in']['email'] > 0
    run(flow())


def test_going_back_to_the_form_does_not_give_new_resends(codes):
    async def flow():
        async with client() as cli:
            r, body = await start(cli)
            assert r.json()['resend_counts'] == {'email': 0, 'phone': 0}
            for _ in range(2):
                await resend(cli, r.json()['registration_id'], 'phone')
            again, _ = await start(cli, phone=body['phone'], email=body['email'])
            assert again.json()['resend_counts'] == {'email': 0, 'phone': 2}
            # Another email with the same phone: only the phone's resends are used.
            other, _ = await start(cli, phone=body['phone'])
            assert other.json()['resend_counts'] == {'email': 0, 'phone': 2}
            third = await resend(cli, other.json()['registration_id'], 'phone')
            assert third.json()['resend_count'] == 3 and third.json()['resend_wait'] == server.OTP_RESEND_WAIT_SEC
            assert (await start(cli, phone=body['phone']))[0].status_code == 429
            # Another person, and the same phone after the wait, start with none used.
            assert (await start(cli))[0].json()['resend_counts']['phone'] == 0
            await server.db.otp_throttle.update_one({'_id': f"resend-wait:{body['phone']}"},
                                                    {'$set': {'expires_at': server.now() - timedelta(seconds=1)}})
            assert (await start(cli, phone=body['phone']))[0].json()['resend_counts']['phone'] == 0
    run(flow())
