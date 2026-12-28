"""Who gets in, who is kept out, and who used to be stuck (sign-up and invitation test, 23 December 2026)."""
import asyncio
import sys
import uuid
from datetime import timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import server  # noqa: E402
from test_registration_fixes import PASSWORD, client, codes, run, start  # noqa: E402,F401


@pytest.fixture
def mail(monkeypatch):
    """Invitation emails are kept here instead of being sent."""
    sent = []
    monkeypatch.setattr(server.otp_service, 'send_invitation_email', lambda to, link, *rest: sent.append((to, link)))
    return sent


def address():
    return f'access-{uuid.uuid4().hex[:10]}@example.com'


def bearer(who):
    return {'Authorization': f'Bearer {who["access_token"]}'}


async def join(cli, codes, code=None, **extra):
    """A finished account through the real sign-up: ``code`` = joined with an invitation."""
    if code:
        extra = {'invite_token': code, 'profile': {'designation': 'Lead'}, **extra}
    r, body = await start(cli, **extra)
    assert r.status_code == 200, r.text
    rid = r.json()['registration_id']
    for channel in r.json()['channels']:
        v = await cli.post('/api/auth/register/verify', json={'registration_id': rid, f'{channel}_otp': codes[channel]})
        assert v.status_code == 200, v.text
    q = await cli.post('/api/auth/register/security-questions', json={
        'registration_id': rid,
        'security_questions': [{'question': f'Question {i}?', 'answer': f'answer {i}'} for i in range(3)]})
    assert q.status_code == 200, q.text
    done = await cli.post('/api/auth/register/complete', json={'registration_id': rid, 'password': PASSWORD})
    assert done.status_code == 200, done.text
    return done.json()


async def org_of(who):
    return await server.db.organizations.find_one({'name': who['user']['organization']})


async def hospital(cli, codes, role='Administrative'):
    """A hospital registered by a person with this role; they become its administrator."""
    return await join(cli, codes, role='site', profile={
        'designation': 'Lead', 'orgAddress': 'Hyderabad', 'hospitalType': 'Private', 'role': role,
        **({'department': 'Cardiology'} if role == 'PI' else {})})


async def invite(cli, admin, email, role='crc', **extra):
    org = await org_of(admin)
    return await cli.post(f"/api/org/{org['id']}/members/invite", headers=bearer(admin),
                          json={'email': email, 'role': role, 'full_name': 'Ravi Kumar', **extra})


async def trial_of(cli, who, sponsor=None):
    r = await cli.post('/api/trials', headers=bearer(who), json={
        'title': 'Access trial', 'protocol_id': f'ACC-{uuid.uuid4().hex[:8]}', 'phase': 'Phase II',
        'condition': 'Asthma', 'sponsor_name': sponsor or who['user']['organization']})
    assert r.status_code == 200, r.text
    return r.json()


def test_a_removed_member_is_signed_out_and_can_be_invited_back(codes, mail):
    async def flow():
        async with client() as cli:
            boss = await hospital(cli, codes)
            org = await org_of(boss)
            email = address()
            code = (await invite(cli, boss, email)).json()['token']
            member = await join(cli, codes, code, email=email)
            assert (await cli.get('/api/auth/me', headers=bearer(member))).status_code == 200
            r = await cli.delete(f"/api/org/{org['id']}/members/{member['user']['id']}", headers=bearer(boss))
            assert r.status_code == 200, r.text
            out = await cli.get('/api/auth/me', headers=bearer(member))
            assert out.status_code == 403 and out.headers.get('X-Account-Closed') == '1'
            back = await cli.post('/api/auth/login', json={'email': email, 'password': PASSWORD})
            assert back.status_code == 403
            again = await invite(cli, boss, email)
            assert again.status_code == 200, again.text
            # the sign-up form's own check lets them on with the invitation, and only with it
            old = await server.db.users.find_one({'id': member['user']['id']})

            async def free(**more):
                r = await cli.post('/api/auth/register/check-availability', json={'email': email, 'phone': old['phone'], **more})
                return [r.json()[k]['available'] for k in ('email', 'phone')]
            assert await free() == [False, False] == await free(invite_token='NOT-A-CODE')
            assert await free(invite_token=again.json()['token']) == [True, True]
            assert await free(invite_token=again.json()['token'], phone=boss['user']['phone']) == [True, False]
            returned = await join(cli, codes, again.json()['token'], email=email)
            assert returned['user']['organization'] == org['name']
            assert (await free(invite_token=again.json()['token']))[0] is False      # used
    run(flow())


def test_nobody_is_invited_into_another_organization_or_its_trial(codes, mail):
    async def flow():
        async with client() as cli:
            victim, other = await join(cli, codes), await join(cli, codes)
            trial = await trial_of(cli, victim)
            r = await cli.post('/api/invitations', headers=bearer(other), json={
                'email': address(), 'role': 'sponsor', 'organization': victim['user']['organization']})
            assert r.status_code == 403, r.text
            r = await cli.post('/api/invitations', headers=bearer(other), json={
                'email': address(), 'role': 'pi', 'trial_id': trial['id']})
            assert r.status_code == 403, r.text
            assert mail == []
    run(flow())


def test_only_the_administrator_sees_and_manages_invitation_codes(codes, mail):
    async def flow():
        async with client() as cli:
            boss = await hospital(cli, codes)
            email = address()
            member = await join(cli, codes, (await invite(cli, boss, email)).json()['token'], email=email)
            pending = (await invite(cli, boss, address(), role='pi')).json()
            seen = await cli.get('/api/invitations', headers=bearer(member))
            assert pending['token'] not in seen.text
            assert (await cli.post(f"/api/invitations/{pending['id']}/cancel", headers=bearer(member))).status_code == 403
            assert (await cli.post(f"/api/invitations/{pending['id']}/resend", headers=bearer(boss))).status_code == 200
            assert (await cli.post(f"/api/invitations/{pending['id']}/cancel", headers=bearer(boss))).status_code == 200
            roster = (await cli.get(f"/api/org/{(await org_of(boss))['id']}/members", headers=bearer(boss))).json()
            assert pending['id'] not in [m.get('invitation_id') for m in roster]
    run(flow())


def test_a_typed_sponsor_name_opens_nothing_for_whoever_registers_it(codes):
    async def flow():
        async with client() as cli:
            pi = await hospital(cli, codes, 'PI')
            name = f'Unregistered Pharma {uuid.uuid4().hex[:8]}'
            trial = await trial_of(cli, pi, sponsor=name)
            stranger = await join(cli, codes, organization=name)
            listed = await cli.get('/api/trials', headers=bearer(stranger))
            assert trial['id'] not in listed.text
            assert (await cli.patch(f"/api/trials/{trial['id']}", headers=bearer(stranger),
                                    json={'condition': 'Changed'})).status_code == 403
    run(flow())


def test_a_patient_signing_up_alone_joins_no_organization(codes):
    async def flow():
        async with client() as cli:
            boss = await hospital(cli, codes)
            patient = await join(cli, codes, role='patient', organization=boss['user']['organization'],
                                 profile={'dob': '1990-01-01', 'gender': 'Female'})
            assert not patient['user'].get('organization')
    run(flow())


def test_wrong_passwords_are_stopped(codes):
    async def flow():
        async with client() as cli:
            who = await join(cli, codes)
            email = who['user']['email']
            answers = [(await cli.post('/api/auth/login', json={'email': email, 'password': f'Wrong_Pass{i}'})).status_code
                       for i in range(server.LOGIN_TRIES + 1)]
            assert answers == [401] * server.LOGIN_TRIES + [429]
            assert (await cli.post('/api/auth/login', json={'email': email, 'password': PASSWORD})).status_code == 429
    run(flow())


def test_signing_in_twice_at_the_same_moment_is_not_a_wrong_password(codes):
    async def flow():
        async with client() as cli:
            who = await join(cli, codes)
            for _ in range(5):
                answers = await asyncio.gather(*(cli.post('/api/auth/login', json={
                    'email': who['user']['email'], 'password': PASSWORD}) for _ in range(6)))
                assert [r.status_code for r in answers] == [200] * 6, [r.text for r in answers if r.status_code != 200]
    run(flow())


def test_a_new_email_needs_the_password(codes):
    async def flow():
        async with client() as cli:
            who = await join(cli, codes)
            ask = {'field': 'email', 'value': address()}
            for password in ({}, {'current_password': 'Wrong_Pass1'}):
                r = await cli.post('/api/auth/change-contact/start', headers=bearer(who), json={**ask, **password})
                assert r.status_code == 400 and 'password' in r.json()['detail']
            r = await cli.post('/api/auth/change-contact/start', headers=bearer(who),
                               json={**ask, 'current_password': PASSWORD})
            assert r.status_code == 200, r.text
            taken = await join(cli, codes)
            r = await cli.post('/api/auth/change-contact/start', headers=bearer(who), json={
                'field': 'email', 'value': taken['user']['email'], 'current_password': PASSWORD})
            assert r.status_code == 409
    run(flow())


def test_an_invitation_that_ends_during_sign_up_makes_no_account(codes, mail):
    async def flow():
        async with client() as cli:
            boss = await hospital(cli, codes)
            email = address()
            sent = (await invite(cli, boss, email)).json()
            rid = (await start(cli, invite_token=sent['token'], email=email))[0].json()['registration_id']
            await server.db.invitations.update_one({'id': sent['id']},
                                                   {'$set': {'expires_at': server.now() - timedelta(minutes=1)}})
            await cli.post('/api/auth/register/verify', json={'registration_id': rid, 'phone_otp': codes['phone']})
            await cli.post('/api/auth/register/security-questions', json={
                'registration_id': rid,
                'security_questions': [{'question': f'Question {i}?', 'answer': f'answer {i}'} for i in range(3)]})
            r = await cli.post('/api/auth/register/complete', json={'registration_id': rid, 'password': PASSWORD})
            assert r.status_code in (400, 409, 410), r.text
            assert not await server.db.users.find_one({'email': email})
    run(flow())


def test_joining_one_organization_ends_the_other_invitations(codes, mail):
    async def flow():
        async with client() as cli:
            one, two = await hospital(cli, codes), await hospital(cli, codes)
            email = address()
            first, second = (await invite(cli, one, email)).json(), (await invite(cli, two, email)).json()
            await join(cli, codes, first['token'], email=email)
            assert (await server.db.invitations.find_one({'id': first['id']}))['status'] == 'accepted'
            assert (await server.db.invitations.find_one({'id': second['id']}))['status'] == 'cancelled'
            roster = await cli.get(f"/api/org/{(await org_of(two))['id']}/members", headers=bearer(two))
            assert email not in roster.text
    run(flow())


def test_add_site_shows_invited_until_the_pi_joins(codes, mail):
    async def flow():
        async with client() as cli:
            sponsor = await join(cli, codes)
            trial, email = await trial_of(cli, sponsor), address()
            name = f'New Hospital {uuid.uuid4().hex[:8]}'
            r = await cli.post(f"/api/sponsor/trials/{trial['id']}/sites", headers=bearer(sponsor), json={
                'name': name, 'pi_name': 'Dr Kiran Das', 'pi_email': email, 'address': 'Main Road', 'city': 'Hyderabad'})
            assert r.status_code == 200, r.text

            async def shown():
                sites = (await cli.get('/api/sponsor/dashboard', headers=bearer(sponsor))).json()['sites']
                return next(s['status'] for s in sites if s['name'] == name)
            assert await shown() == 'invited'
            code = (await server.db.invitations.find_one({'email': email}))['token']
            pi = await join(cli, codes, code, email=email)
            assert pi['user']['organization'] == name and pi['user']['org_admin'] is True
            assert await shown() == 'active'

            # A hospital that already uses the app lets people in itself.
            known = await hospital(cli, codes)
            r = await cli.post(f"/api/sponsor/trials/{trial['id']}/sites", headers=bearer(sponsor), json={
                'name': known['user']['organization'], 'pi_name': 'Dr Kiran Das', 'pi_email': address()})
            assert r.status_code == 409
    run(flow())


def test_two_spaces_in_a_name_do_not_lock_the_administrator_out(codes):
    async def flow():
        async with client() as cli:
            boss = await join(cli, codes, organization=f'Two  Spaces   {uuid.uuid4().hex[:8]}')
            assert '  ' not in boss['user']['organization']
            org = await org_of(boss)
            assert (await cli.get(f"/api/org/{org['id']}/members", headers=bearer(boss))).status_code == 200
    run(flow())


def test_long_texts_and_passwords_are_refused_in_words(codes):
    async def flow():
        async with client() as cli:
            assert (await start(cli, organization='A' * 201))[0].status_code == 400
            assert (await start(cli, profile={'designation': 'Lead', 'orgAddress': 'x' * 501}))[0].status_code == 400
            assert (await start(cli, password='Aa1!' * 19))[0].status_code == 400     # 76 bytes
            assert (await start(cli, password='Aa1!' * 18))[0].status_code == 200     # 72 bytes
            r = await cli.post('/api/auth/login', json={'email': address(), 'password': 'x' * 5000})
            assert r.status_code == 422
    run(flow())
