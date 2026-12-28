"""Passwords, suspended organizations, and sign-ups that end badly (sign-up and invitation test, 23 December 2026)."""
import sys
import uuid
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import server  # noqa: E402
from test_access_fixes import address, bearer, hospital, invite, join, mail, org_of  # noqa: E402,F401
from test_registration_fixes import PASSWORD, client, codes, run, start  # noqa: E402,F401

NEW = 'Another_Pass2'


async def platform_admin(cli):
    email = address()
    await server.db.users.insert_one({
        'id': str(uuid.uuid4()), 'email': email, 'full_name': 'Platform Admin', 'role': 'admin', 'phone': '',
        'hashed_password': server.pwd_ctx.hash(PASSWORD), 'status': 'Active', 'created_at': server.now(),
        'avatar_initials': 'PA', 'organization': ''})
    r = await cli.post('/api/auth/login', json={'email': email, 'password': PASSWORD})
    assert r.status_code == 200, r.text
    return r.json()


async def ready_for_password(cli, codes, **extra):
    """A sign-up with only the password left; returns (registration id, email)."""
    r, body = await start(cli, **extra)
    assert r.status_code == 200, r.text
    rid = r.json()['registration_id']
    for channel in r.json()['channels']:
        await cli.post('/api/auth/register/verify', json={'registration_id': rid, f'{channel}_otp': codes[channel]})
    await cli.post('/api/auth/register/security-questions', json={
        'registration_id': rid,
        'security_questions': [{'question': f'Question {i}?', 'answer': f'answer {i}'} for i in range(3)]})
    return rid, body['email']


def set_password(cli, rid):
    return cli.post('/api/auth/register/complete', json={'registration_id': rid, 'password': PASSWORD})


def test_a_password_reset_ends_every_session_and_wants_a_new_password(codes):
    async def flow():
        async with client() as cli:
            who = await join(cli, codes)
            email = who['user']['email']
            asked = await cli.post('/api/auth/forgot', json={'email': email})
            unknown = await cli.post('/api/auth/forgot', json={'email': address()})
            assert asked.status_code == unknown.status_code == 200
            assert set(asked.json()) == set(unknown.json())      # nothing tells whether the account exists
            sent = {'recovery_id': asked.json()['recovery_id'], 'otp': codes['email']}
            same = await cli.post('/api/auth/reset', json={**sent, 'new_password': PASSWORD})
            assert same.status_code == 400 and 'before' in same.json()['detail']     # one of the last ten
            assert (await cli.post('/api/auth/reset', json={**sent, 'new_password': NEW})).status_code == 200
            assert (await cli.get('/api/auth/me', headers=bearer(who))).status_code == 401
            assert (await cli.post('/api/auth/login', json={'email': email, 'password': NEW})).status_code == 200
    run(flow())


def test_an_admin_cannot_take_a_members_account_over(codes, mail):
    async def flow():
        async with client() as cli:
            boss, email = await hospital(cli, codes, 'PI'), address()
            member = await join(cli, codes, (await invite(cli, boss, email)).json()['token'], email=email)
            path, phone = f"/api/team/{member['user']['id']}", '+919812345678'
            await server.db.users.update_many({'phone': phone}, {'$set': {'phone': ''}})
            assert (await cli.patch(path, headers=bearer(boss), json={'phone': phone})).status_code == 200
            codes.clear()
            asked = await cli.post('/api/auth/forgot', json={'phone': phone})
            assert asked.status_code == 200 and 'phone' not in codes   # the number is not proved to be the member's
            assert (await cli.patch(path, headers=bearer(boss), json={'role': 'sponsor'})).status_code == 400
    run(flow())


def test_a_suspended_organization_keeps_its_people_out(codes, mail):
    async def flow():
        async with client() as cli:
            admin, boss = await platform_admin(cli), await hospital(cli, codes)
            org = await org_of(boss)
            login = {'email': boss['user']['email'], 'password': PASSWORD}
            for status, answer in (('suspended', 403), ('active', 200)):
                r = await cli.patch(f"/api/admin/organizations/{org['id']}", headers=bearer(admin), json={'status': status})
                assert r.status_code == 200, r.text
                assert (await cli.get('/api/auth/me', headers=bearer(boss))).status_code in (401, 403)   # signed out
                assert (await cli.post('/api/auth/login', json=login)).status_code == answer
    run(flow())


def test_the_platform_admins_new_user_owns_the_new_organization(codes, mail, monkeypatch):
    async def flow():
        async with client() as cli:
            admin, name, email = await platform_admin(cli), f'Admin Made {uuid.uuid4().hex[:8]}', address()

            async def link(*_args, **_kwargs):
                return {'email': email}
            monkeypatch.setattr(sys.modules['admin_routes'], '_deliver_password_reset_link', link)
            r = await cli.post('/api/admin/users', headers=bearer(admin), json={
                'email': email, 'full_name': 'Asha Rao', 'role': 'sponsor', 'phone': '98' + str(uuid.uuid4().int)[:8],
                'organization': name})
            assert r.status_code == 200, r.text
            saved = await server.db.users.find_one({'email': email})
            assert saved['org_admin'] is True and saved['phone'].startswith('+91')
            assert mail == []                                                # one email only: the password link
            taken = (await start(cli, organization=name))[0]
            assert taken.status_code == 409
            email = address()
            r = await cli.post('/api/admin/invitations', headers=bearer(admin), json={
                'email': email, 'role': 'site', 'organization': f'Admin Site {uuid.uuid4().hex[:8]}'})
            joined = await join(cli, codes, r.json()['token'], email=email)
            assert joined['user']['org_admin'] is True and await org_of(joined)
    run(flow())


def test_a_renamed_organization_keeps_its_invitations(codes, mail):
    async def flow():
        async with client() as cli:
            admin, boss, email = await platform_admin(cli), await hospital(cli, codes), address()
            org, code = await org_of(boss), (await invite(cli, boss, email)).json()['token']
            r = await cli.patch(f"/api/admin/organizations/{org['id']}", headers=bearer(admin), json={'name': org['name'] + ' New'})
            assert r.status_code == 200, r.text
            assert (await join(cli, codes, code, email=email))['user']['organization'] == org['name'] + ' New'
    run(flow())


def test_two_people_registering_one_name_and_a_cancelled_invitation(codes, mail):
    async def flow():
        async with client() as cli:
            name = f'Same Name {uuid.uuid4().hex[:8]}'
            slow, _ = await ready_for_password(cli, codes, organization=name)
            fast, _ = await ready_for_password(cli, codes, organization=name.upper())
            assert (await set_password(cli, fast)).status_code == 200
            r = await set_password(cli, slow)
            assert r.status_code == 409 and r.json()['detail']           # the app offers "Change my details"
            again = await set_password(cli, fast)                         # the first answer was lost on the way
            assert again.status_code == 200 and again.json()['access_token']

            boss, email = await hospital(cli, codes), address()
            sent = (await invite(cli, boss, email)).json()
            rid, _ = await ready_for_password(cli, codes, invite_token=sent['token'], email=email)
            assert (await cli.post(f"/api/invitations/{sent['id']}/cancel", headers=bearer(boss))).status_code == 200
            assert (await set_password(cli, rid)).status_code == 409
            assert not await server.db.users.find_one({'email': email})
    run(flow())


def test_invitation_codes_cannot_be_guessed_without_limit():
    async def flow():
        await server.db.public_api_throttle.delete_many({})
        async with client() as cli:
            answers = [(await cli.get(f'/api/invitations/MTB-{i:04X}-0000')).status_code
                       for i in range(server.INVITE_CODE_TRIES + 1)]
        assert answers[0] == 404 and answers[-1] == 429
    run(flow())


def test_a_stopped_sign_up_can_ask_for_an_invitation(codes, mail):
    """The slower of two people registering one name, and a person whose invitation was cancelled, ask instead of being stuck."""
    async def flow():
        async with client() as cli:
            name = f'Asha Pharma {uuid.uuid4().hex[:6]}'
            slow, slow_email = await ready_for_password(cli, codes, organization=name)
            ask = lambda rid: cli.post('/api/auth/register/ask-administrator', json={'registration_id': rid})  # noqa: E731
            assert (await ask(slow)).status_code == 409        # nothing is wrong yet
            boss = await join(cli, codes, organization=name)
            assert (await set_password(cli, slow)).status_code == 409
            r = await ask(slow)
            assert r.status_code == 200 and boss['user']['email'] not in r.text, r.text
            await ask(slow)
            told = await server.db.notifications.find({'user_id': boss['user']['id'], 'kind': 'join_request'}).to_list(9)
            assert len(told) == 1 and slow_email in told[0]['body']

            email = address()
            sent = (await invite(cli, boss, email)).json()
            rid, _ = await ready_for_password(cli, codes, email=email, invite_token=sent['token'], profile={'designation': 'Lead'})
            assert (await ask(rid)).status_code == 409
            await cli.post(f"/api/invitations/{sent['id']}/cancel", headers=bearer(boss))
            assert (await ask(rid)).status_code == 200
            assert await server.db.notifications.find_one({'user_id': boss['user']['id'], 'dedupe_key': f'ask:{rid}'})
    run(flow())
