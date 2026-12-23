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


async def finish(cli, rid, codes, password=PASSWORD):
    for channel in ('phone', 'email'):
        assert (await verify(cli, rid, channel, codes[channel])).status_code == 200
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


def test_password_name_terms_and_hidden_answers(codes):
    async def flow():
        async with client() as cli:
            for name in ('   ', '...'):
                assert (await start(cli, full_name=name))[0].status_code == 400
            r, body = await start(cli, full_name='ఆశా రావు', terms_version='2.1')
            rid = r.json()['registration_id']
            weak = await finish(cli, rid, codes, password='1')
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
