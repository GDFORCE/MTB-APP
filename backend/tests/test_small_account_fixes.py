"""Fixes of 2026-12-27 to lists, reports and accounts: five tries for the current password, demo accounts, ownership
transfers, a failed invitation, one patient number everywhere, and the numbers on reports and the Organization page.

Needs the local Mongo (MONGO_URL); never run it against a shared database.
"""
import asyncio
import io
import sys
import uuid
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import server  # noqa: E402  (first: admin_routes is loaded from inside it)
import audit_trail  # noqa: E402
from test_access_fixes import address, bearer, hospital, mail, org_of, trial_of  # noqa: E402,F401
from test_account_safety import platform_admin  # noqa: E402
from test_mtb_admin_section import WHY, team, told, user  # noqa: E402
from test_registration_fixes import PASSWORD, client, codes, run  # noqa: E402,F401

db = server.db
NEW = 'Changed2@'


async def locked(cli, who):
    return (await cli.get('/api/auth/change-password', headers=bearer(who))).json()['locked']


@pytest.mark.parametrize('way', ['code', 'link'])
def test_five_wrong_current_passwords_then_only_forgot_password(codes, mail, way, monkeypatch):
    async def flow():
        async with client() as cli:
            pi = await hospital(cli, codes)
            change = lambda current: cli.post('/api/auth/change-password', headers=bearer(pi), json={  # noqa: E731
                'current_password': current, 'new_password': NEW})
            contact = lambda current: cli.post('/api/auth/change-contact/start', headers=bearer(pi), json={  # noqa: E731
                'field': 'email', 'value': address(), 'current_password': current})
            # The right password starts the count again, wherever it is typed; asking without one is not a try.
            for ask in (change, contact, change, contact):
                assert (await ask('Wrong1!aa')).status_code == 400
            assert (await contact('')).status_code == 400
            assert (await contact(PASSWORD)).status_code == 200
            answers = [await ask('Wrong1!aa') for ask in (change, contact, change, change)]
            assert [a.status_code for a in answers] == [400] * 4
            assert [a.json()['detail'].split('. ')[1] for a in answers] == [
                '4 tries left.', '3 tries left.', '2 tries left.', '1 try left.']
            assert await locked(cli, pi) is False
            last = await change('Wrong1!aa')
            assert last.status_code == 423 and 'Forgot password' in last.json()['detail']
            assert await locked(cli, pi) is True
            assert (await change(PASSWORD)).status_code == 423 and (await contact(PASSWORD)).status_code == 423
            assert 'current_password_tries' not in (await cli.get('/api/auth/me', headers=bearer(pi))).json()
            assert await db.audit_logs.count_documents({'user_id': pi['user']['id'], 'action': 'account.password_locked'}) == 1
            # The person's own sign-in is not touched, and a new password opens it again.
            email = pi['user']['email']
            sign_in = lambda password: cli.post('/api/auth/login', json={'email': email, 'password': password})  # noqa: E731
            assert (await sign_in(PASSWORD)).status_code == 200
            if way == 'code':
                monkeypatch.setattr(server, '_new_otp', lambda *a, **k: '246810')
                asked = (await cli.post('/api/auth/forgot', json={'email': email})).json()
                done = await cli.post('/api/auth/reset', json={
                    'recovery_id': asked['recovery_id'], 'otp': '246810', 'new_password': NEW})
            else:
                links = []
                monkeypatch.setattr(server.otp_service, 'send_password_reset_email',
                                    lambda *a, **k: links.append(next(x for x in (*a, *k.values()) if 'token=' in str(x))))
                mtb = await platform_admin(cli)
                await cli.post(f"/api/admin/users/{pi['user']['id']}/reset-password", headers=bearer(mtb), json={'reason': WHY})
                done = await cli.post('/api/auth/password-reset-link', json={
                    'token': links[0].split('token=')[1], 'new_password': NEW})
            assert done.status_code == 200, done.text
            again = (await sign_in(NEW)).json()
            assert await locked(cli, again) is False
    run(flow())


def test_guesses_sent_at_the_same_moment_are_all_counted(codes, mail):
    async def flow():
        async with client() as cli:
            pi = await hospital(cli, codes)
            answers = await asyncio.gather(*(cli.post('/api/auth/change-password', headers=bearer(pi), json={
                'current_password': f'Wrong{i}!aa', 'new_password': NEW}) for i in range(9)))
            assert sorted(a.status_code for a in answers) == [400] * 4 + [423] * 5
    run(flow())


def test_demo_accounts_are_made_only_where_it_is_allowed(monkeypatch):
    async def flow():
        async with client() as cli:
            monkeypatch.delenv('ALLOW_DEMO_SEED', raising=False)
            assert (await cli.post('/api/seed')).status_code == 404                  # off unless somebody turns it on
            monkeypatch.setenv('ALLOW_DEMO_SEED', 'true')
            monkeypatch.setattr(server, 'MONGO_URL', 'mongodb+srv://name:word@cluster0.example.net/app')
            assert (await cli.post('/api/seed')).status_code == 404                  # never into a shared database
    run(flow())


def test_a_cancelled_request_opens_nothing(codes, mail):
    async def flow():
        async with client() as cli:
            _, ravi, meera, path = await team(cli, codes)
            sent = await cli.post(path, headers=bearer(ravi), json={'successor_id': meera['user']['id'], 'reason': WHY})
            shown = lambda: cli.get('/api/notifications', headers=bearer(meera))  # noqa: E731
            assert [n['title'].split(' · ')[0] for n in (await shown()).json() if n['kind'] == 'ownership_transfer'] == ['Ownership transfer']
            assert (await cli.post(f"{path}/{sent.json()['id']}/cancel", headers=bearer(ravi))).status_code == 200
            left = [n for n in (await shown()).json() if n['kind'] == 'ownership_transfer']
            assert [n['title'].split(' · ')[0] for n in left] == ['Ownership transfer cancelled']
            assert left[0]['route'] is None and 'the request for you to take over' in left[0]['body']
            assert await told(ravi, 'cancelled') is None                             # Ravi did it
    run(flow())


def test_a_request_stays_until_it_is_answered(codes, mail):
    async def flow():
        async with client() as cli:
            _, ravi, meera, path = await team(cli, codes)
            me = bearer(meera)
            waits = lambda: cli.get('/api/trial-access/attention', headers=me)  # noqa: E731
            assert (await waits()).json() == []
            sent = (await cli.post(path, headers=bearer(ravi), json={'successor_id': meera['user']['id'], 'reason': WHY})).json()
            (row,) = (await waits()).json()                                             # Actions -> Other
            assert row['type'] == 'ownership_transfer' and 'asks you to become the administrator of' in row['subtitle']
            assert [r for r in (await cli.get('/api/trial-access/attention', headers=bearer(ravi))).json() if r['type'] == row['type']] == []

            async def bell():
                return [n for n in (await cli.get('/api/notifications?unread=true', headers=me)).json() if n['kind'] == 'ownership_transfer']
            (notice,) = await bell()
            await cli.post(f"/api/notifications/{notice['id']}/read", headers=me)
            await cli.post('/api/notifications/read-all', headers=me)
            assert [n['id'] for n in await bell()] == [notice['id']]                    # opened, and still to be answered
            done = await cli.post(f"{path}/{sent['id']}/decline", headers=me, json={'reason': 'Not now please'})
            assert done.status_code == 200 and await bell() == [] and (await waits()).json() == []
    run(flow())


def test_only_one_request_can_wait(codes, mail):
    async def flow():
        await server._ensure_indexes()
        async with client() as cli:
            _, ravi, meera, path = await team(cli, codes)
            ask = lambda: cli.post(path, headers=bearer(ravi), json={'successor_id': meera['user']['id'], 'reason': WHY})  # noqa: E731
            answers = await asyncio.gather(*(ask() for _ in range(5)))
            assert sorted(a.status_code for a in answers) == [200] + [400] * 4
            org = await org_of(ravi)
            assert await db.ownership_transfers.count_documents({'org_id': org['id'], 'status': 'pending'}) == 1
            # Answered: another one can start.
            mine = next(a.json()['id'] for a in answers if a.status_code == 200)
            assert (await cli.post(f'{path}/{mine}/decline', headers=bearer(meera), json={'reason': ''})).status_code == 200
            assert (await ask()).status_code == 200
    run(flow())


def test_two_requests_from_before_accepting_one_ends_the_other(codes, mail):
    async def flow():
        async with client() as cli:
            _, ravi, meera, path = await team(cli, codes)
            first = (await cli.post(path, headers=bearer(ravi), json={
                'successor_id': meera['user']['id'], 'reason': WHY, 'handover': 'keep'})).json()
            await db.ownership_transfers.drop_indexes()
            try:
                row = await db.ownership_transfers.find_one({'id': first['id']}, {'_id': 0})
                await db.ownership_transfers.insert_one({**row, 'id': str(uuid.uuid4())})
                assert (await cli.post(f"{path}/{first['id']}/accept", headers=bearer(meera))).status_code == 200
                assert await db.ownership_transfers.count_documents({'org_id': row['org_id'], 'status': 'pending'}) == 0
            finally:
                await server._ensure_indexes()
    run(flow())


def test_a_merge_cancels_a_waiting_change_of_administrator_and_tells_both(codes, mail):
    async def flow():
        async with client() as cli:
            mtb, ravi, meera, path = await team(cli, codes)
            source, target = await org_of(ravi), await org_of(await hospital(cli, codes))
            sent = await cli.post(path, headers=bearer(ravi), json={'successor_id': meera['user']['id'], 'reason': WHY})
            assert sent.status_code == 200, sent.text
            done = await cli.post(f"/api/admin/organizations/{source['id']}/merge", headers=bearer(mtb), json={
                'target_org_id': target['id'], 'justification': 'Registered twice by mistake', 'administrator': 'both'})
            assert done.status_code == 200, done.text
            row = await db.ownership_transfers.find_one({'id': sent.json()['id']})
            assert row['status'] == 'cancelled' and target['name'] in row['cancel_reason']
            words = f"{source['name']} was merged into {target['name']}, so the request for "
            assert (await told(meera, 'cancelled'))['body'].startswith(words + 'you to take over')
            assert (await told(ravi, 'cancelled'))['body'].startswith(words + meera['user']['full_name'])
            assert (await told(ravi, 'cancelled'))['route'] == '/(app)/clinical/team'
            # The organization they are in now can start its own.
            again = await cli.post(f"/api/org/{target['id']}/ownership-transfer", headers=bearer(ravi),
                                   json={'successor_id': meera['user']['id'], 'reason': WHY})
            assert again.status_code == 200, again.text
    run(flow())


def test_an_invitation_that_cannot_be_sent_leaves_no_new_organization(codes, mail, monkeypatch):
    def fails(*_a, **_k):
        raise server.otp_service.OTPDeliveryError('no answer')

    async def flow():
        async with client() as cli:
            mtb, known = await platform_admin(cli), await hospital(cli, codes)
            name = f'New Hospital {uuid.uuid4().hex[:8]}'
            send = lambda org: cli.post('/api/admin/invitations', headers=bearer(mtb), json={  # noqa: E731
                'email': address(), 'full_name': 'Ravi Kumar', 'role': 'site', 'organization': org})
            add = lambda org: cli.post('/api/admin/users', headers=bearer(mtb), json={  # noqa: E731
                'email': address(), 'full_name': 'Ravi Kumar', 'role': 'site', 'organization': org})
            with monkeypatch.context() as broken:
                broken.setattr(server.otp_service, 'send_invitation_email', fails)
                broken.setattr(server.otp_service, 'send_password_reset_email', fails)
                for ask in (send, add):
                    assert (await ask(name)).status_code >= 500
                    assert await db.organizations.find_one({'name': name}) is None
                    # An organization that was there before stays.
                    assert (await ask(known['user']['organization'])).status_code >= 500
                    assert await org_of(known)
            assert (await send(name)).status_code == 200
            made = await db.organizations.find_one({'name': name})
            assert made
            # Somebody else waits for it now: a second failed invitation does not take it away.
            await server.remove_new_organization(made, mtb['user'])
            assert await db.organizations.find_one({'name': name})
    run(flow())


def test_a_patient_has_one_number_on_every_admin_page():
    with_number, without = {'id': 'abc-12f', 'subject_id': 'SUBJ-014'}, {'id': 'abc-12f'}
    import admin_routes
    import org_routes
    for page in (admin_routes, org_routes):
        assert page._masked_subject(with_number)['subject'] == 'SUBJ-014'
        assert page._masked_subject(without)['subject'] == 'SUBJ-12F'
    assert audit_trail.patient_label(with_number, 'abc-12f') == 'Patient SUBJ-014'
    assert audit_trail.patient_label(None, 'abc-12f') == 'Patient SUBJ-12F'


def test_reports_say_archived_and_the_readers_own_time_and_documents_are_counted(codes, mail):
    async def flow():
        async with client() as cli:
            boss = await hospital(cli, codes, role='PI')
            trial, org = await trial_of(cli, boss), await org_of(boss)
            await db.files.insert_many([
                {'id': str(uuid.uuid4()), 'owner_id': trial['created_by'], 'scope': {'type': 'trial', 'id': trial['id']}, 'name': n} for n in ('a.pdf', 'b.pdf')])
            rows = (await cli.get(f"/api/org/{org['id']}/trials", headers=bearer(boss))).json()
            assert [t['documentCount'] for t in rows if t['id'] == trial['id']] == [2]
            await db.trials.update_one({'id': trial['id']}, {'$set': {'archived': True, 'status': 'active'}})
            zone = ZoneInfo('Asia/Kolkata')
            before = datetime.now(zone).replace(microsecond=0, tzinfo=None)
            made = await cli.post('/api/reports/generate', headers={**bearer(boss), 'X-MTB-Timezone': 'Asia/Kolkata'},
                                  json={'type': 'enrolment-summary', 'format': 'xlsx'})
            assert made.status_code == 200, made.text
            named = datetime.strptime(made.json()['name'], 'enrolment-summary-%Y%m%d-%H%M%S.xlsx')
            assert before <= named <= datetime.now(zone).replace(tzinfo=None)
            from openpyxl import load_workbook
            file = await cli.get(made.json()['download_url'], headers=bearer(boss))
            book = load_workbook(io.BytesIO(file.content))
            cells = [str(c) for sheet in book for row in sheet.iter_rows(values_only=True) for c in row if c]
            assert 'Archived' in cells and 'Active' not in cells
            assert any(c.startswith('Made by') and c.endswith(f'{named:%H:%M} IST') for c in cells), cells[:6]
    run(flow())
