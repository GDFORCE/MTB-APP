"""MTB admin (whole-app check, nos. 14, 20, 39, 42, 45, 68): handing over an organization's admin work, locked accounts,
the audit download, one waiting invitation per person, and the trial list."""
import io
import sys
import time
import uuid
from datetime import timedelta, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import server  # noqa: E402  (first: admin_routes is loaded from inside it)
import admin_routes  # noqa: E402
import audit_trail  # noqa: E402
from test_access_fixes import address, bearer, hospital, invite, join, mail, org_of, trial_of  # noqa: E402,F401
from test_account_safety import platform_admin  # noqa: E402
from test_registration_fixes import PASSWORD, client, codes, run  # noqa: E402,F401

db = server.db
WHY = 'Ravi left the hospital last week'


async def user(who):
    return await db.users.find_one({'id': who['user']['id']})


async def team(cli, codes):
    """MTB's admin, a hospital with its admin, and an ordinary member of it."""
    mtb, ravi, email = await platform_admin(cli), await hospital(cli, codes), address()
    meera = await join(cli, codes, (await invite(cli, ravi, email)).json()['token'], email=email)
    return mtb, ravi, meera, f"/api/org/{(await org_of(ravi))['id']}/ownership-transfer"


async def told(who, words):
    return await db.notifications.find_one({'user_id': who['user']['id'], 'kind': 'ownership_transfer',
                                            'title': {'$regex': words}}, sort=[('created_at', -1)])


def test_mtb_moves_the_admin_work_and_keeps_its_own_account(codes, mail):
    async def flow():
        async with client() as cli:
            mtb, ravi, meera, path = await team(cli, codes)
            ask = lambda **b: cli.post(path, headers=bearer(mtb), json={  # noqa: E731
                'successor_id': meera['user']['id'], 'reason': WHY, 'handover': 'keep', **b})
            assert (await ask(successor_id=ravi['user']['id'])).status_code == 400    # already the admin
            assert (await ask(from_id=meera['user']['id'])).status_code == 400        # not an admin
            sent = await ask()
            assert sent.status_code == 200, sent.text
            assert (sent.json()['from_user'], sent.json()['by_mtb']) == (ravi['user']['id'], True)
            assert (await ask()).status_code == 400                                   # one at a time
            assert 'from Asha Rao' in (await told(meera, 'Ownership transfer'))['body']
            assert 'You stay the admin' in (await told(ravi, 'Admin change'))['body']
            # Ravi sees it but cannot stop his own replacement.
            seen = (await cli.get(f'{path}/waiting', headers=bearer(ravi))).json()
            assert seen['id'] == sent.json()['id'] and seen['can_cancel'] is False
            assert (await cli.post(f"{path}/{seen['id']}/cancel", headers=bearer(ravi))).status_code == 403
            assert (await cli.get(f'{path}/waiting', headers=bearer(meera))).status_code == 403
            assert (await user(ravi))['org_admin'] is True
            done = await cli.post(f"{path}/{seen['id']}/accept", headers=bearer(meera))
            assert done.status_code == 200, done.text
            assert (await user(meera))['org_admin'] is True
            old = await user(ravi)
            assert old['org_admin'] is False and not server._account_closed(old)
            assert (await cli.get('/api/auth/me', headers=bearer(ravi))).status_code == 200
            assert (await cli.get('/api/admin/users', headers=bearer(mtb))).status_code == 200
            assert (await user(mtb))['role'] == 'admin' and not server._account_closed(await user(mtb))
            assert (await told(mtb, 'accepted'))['params'] == {'focus': (await org_of(meera))['id']}
    run(flow())


def test_an_admin_who_left_is_closed_and_an_organization_without_an_admin_gets_one(codes, mail):
    async def flow():
        async with client() as cli:
            mtb, ravi, meera, path = await team(cli, codes)
            t = (await cli.post(path, headers=bearer(mtb), json={
                'successor_id': meera['user']['id'], 'reason': WHY, 'handover': 'deactivate'})).json()
            assert (await cli.post(f"{path}/{t['id']}/accept", headers=bearer(meera))).status_code == 200
            assert (await user(ravi))['status'] == 'Deactivated'
            # Two admins: MTB must say who hands over. None: the chosen person simply becomes the admin.
            boss, email = await hospital(cli, codes), address()
            other = await join(cli, codes, (await invite(cli, boss, email)).json()['token'], email=email)
            org, email = await org_of(boss), address()
            third = await join(cli, codes, (await invite(cli, boss, email)).json()['token'], email=email)
            path = f"/api/org/{org['id']}/ownership-transfer"
            await db.users.update_one({'id': other['user']['id']}, {'$set': {'org_admin': True}})
            ask = {'successor_id': third['user']['id'], 'reason': WHY, 'handover': 'keep'}
            assert (await cli.post(path, headers=bearer(mtb), json=ask)).status_code == 400
            await db.users.update_many({'organization': org['name']}, {'$set': {'org_admin': False}})
            t = await cli.post(path, headers=bearer(mtb), json=ask)
            assert t.status_code == 200 and t.json()['from_user'] is None, t.text
            assert (await cli.post(f"{path}/{t.json()['id']}/accept", headers=bearer(third))).status_code == 200
            assert (await user(third))['org_admin'] is True
            assert not server._account_closed(await user(boss))
    run(flow())


def test_an_old_request_started_by_mtb_never_closes_the_mtb_account(codes, mail):
    async def flow():
        async with client() as cli:
            mtb, _, meera, path = await team(cli, codes)
            org = await org_of(meera)
            await db.ownership_transfers.insert_one({
                'id': 'old-' + org['id'], 'org_id': org['id'], 'org_name': org['name'], 'from_user': mtb['user']['id'],
                'from_name': 'MTB', 'to_user': meera['user']['id'], 'to_name': 'Meera', 'reason': WHY,
                'handover': 'deactivate', 'status': 'pending', 'created_at': server.now()})
            assert (await cli.post(f"{path}/old-{org['id']}/accept", headers=bearer(meera))).status_code == 200
            assert not server._account_closed(await user(mtb))
            assert (await cli.get('/api/admin/trials/count', headers=bearer(mtb))).status_code == 200
    run(flow())


def test_a_request_can_be_taken_back_and_never_blocks_the_next_one(codes, mail):
    async def flow():
        async with client() as cli:
            _, ravi, meera, path = await team(cli, codes)
            ask = {'successor_id': meera['user']['id'], 'reason': WHY}
            t = (await cli.post(path, headers=bearer(ravi), json=ask)).json()
            assert (await cli.get(f'{path}/waiting', headers=bearer(ravi))).json()['can_cancel'] is True
            assert (await cli.post(f"{path}/{t['id']}/cancel", headers=bearer(ravi))).status_code == 200
            assert (await cli.get(f'{path}/waiting', headers=bearer(ravi))).json() is None
            assert (await cli.post(f"{path}/{t['id']}/accept", headers=bearer(meera))).status_code == 400
            assert (await cli.post(f"{path}/{t['id']}/cancel", headers=bearer(ravi))).status_code == 409
            assert await told(meera, 'cancelled')
            assert await db.audit_logs.find_one({'action': 'org.ownership_transfer_cancel', 'target_id': t['id']})
            # The chosen person is deactivated: the organization can still choose another.
            assert (await cli.post(path, headers=bearer(ravi), json=ask)).status_code == 200
            org, email = await org_of(ravi), address()
            other = await join(cli, codes, (await invite(cli, ravi, email)).json()['token'], email=email)
            assert (await cli.delete(f"/api/org/{org['id']}/members/{meera['user']['id']}", headers=bearer(ravi))).status_code == 200
            assert (await cli.get(f'{path}/waiting', headers=bearer(ravi))).json() is None
            again = await cli.post(path, headers=bearer(ravi), json={**ask, 'successor_id': other['user']['id']})
            assert again.status_code == 200, again.text
    run(flow())


def test_ten_wrong_passwords_show_as_locked_and_unlock_lets_the_person_in(codes, mail, monkeypatch):
    links = []
    monkeypatch.setattr(server.otp_service, 'send_password_reset_email', lambda to, link, *a, **k: links.append(to))

    async def flow():
        async with client() as cli:
            mtb, asha = await platform_admin(cli), await join(cli, codes)
            uid, email = asha['user']['id'], asha['user']['email']
            login = lambda pw=PASSWORD: cli.post('/api/auth/login', json={'email': email, 'password': pw})  # noqa: E731
            shown = lambda: cli.get(f'/api/admin/users/{uid}', headers=bearer(mtb))  # noqa: E731
            unlock = lambda **b: cli.post(f'/api/admin/users/{uid}/unlock', headers=bearer(mtb), json={  # noqa: E731
                'identity_checks': ['email', 'ticket'], 'reason': 'She called from her own phone', **b})
            for _ in range(server.LOGIN_TRIES - 1):
                assert (await login('Wrong_1234')).status_code == 401
            assert (await shown()).json()['status'].lower() == 'active'
            assert (await login('Wrong_1234')).status_code == 401
            assert (await login()).status_code == 429
            row = (await shown()).json()
            assert row['status'] == 'Locked' and row['lock_info']['failed_attempts'] == server.LOGIN_TRIES
            assert row['lock_info']['locked_until'] > server.now().isoformat()[:16]
            # Also when many people joined after her, and in the "Locked" filter.
            for q in ({'limit': 1}, {'status': 'Locked'}):
                rows = (await cli.get('/api/admin/users', headers=bearer(mtb), params=q)).json()
                assert uid in [u['id'] for u in rows], q
            assert (await unlock(identity_checks=['email', ' '])).status_code == 400
            assert (await unlock()).status_code == 200
            assert (await shown()).json()['status'].lower() == 'active' and links == []
            assert (await login()).status_code == 200
            # With a new password: the link is emailed, so the person is never left without a way in.
            for _ in range(server.LOGIN_TRIES):
                await login('Wrong_1234')
            assert (await unlock(force_password_reset=True)).status_code == 200
            assert links == [email] and (await login()).status_code == 403
            # A suspended account is not "unlocked" back to work.
            await db.users.update_one({'id': uid}, {'$set': {'status': 'Suspended'}})
            assert (await unlock()).status_code == 400 and (await shown()).json()['status'] == 'Suspended'
    run(flow())


def test_a_second_invitation_sends_the_same_code(codes, mail):
    async def flow():
        async with client() as cli:
            mtb, boss = await platform_admin(cli), await hospital(cli, codes)
            org, email = await org_of(boss), address()
            ask = lambda **b: cli.post('/api/admin/invitations', headers=bearer(mtb), json={  # noqa: E731
                'email': email, 'organization': org['name'], 'role': 'crc', 'full_name': 'Meera', **b})
            first, second = (await ask()).json(), (await ask(role='pi', full_name='Dr. Meera')).json()
            assert (first['sent_again'], second['sent_again']) == (False, True)
            assert (first['id'], first['token']) == (second['id'], second['token'])
            assert len(mail) == 2 and mail[0] == mail[1]
            rows = await db.invitations.find({'email': email}).to_list(None)
            assert [(r['role'], r['full_name'], r['resend_count']) for r in rows] == [('pi', 'Dr. Meera', 1)]
            joined = await join(cli, codes, second['token'], email=email)
            assert joined['user']['role'] == 'pi'
            # Two codes from before this check: one stays.
            email = address()
            one = (await ask(email=email)).json()
            await db.invitations.insert_one({**{k: v for k, v in (await db.invitations.find_one({'id': one['id']})).items() if k != '_id'},
                                             'id': str(uuid.uuid4()), 'token': 'OLD' + uuid.uuid4().hex[:7],
                                             'created_at': server.now() - timedelta(days=1)})
            assert (await ask(email=email)).json()['token'] == one['token']
            assert await db.invitations.count_documents({'email': email, 'status': 'pending'}) == 1
            # The hospital's own invitation is not written over, and no second code is made.
            email = address()
            assert (await invite(cli, boss, email)).status_code == 200
            assert (await ask(email=email)).status_code == 409
            assert await db.invitations.count_documents({'email': email}) == 1

            def down(*_):
                raise server.otp_service.OTPDeliveryError('down')
            email = address()
            one = (await ask(email=email)).json()
            mail_works, server.otp_service.send_invitation_email = server.otp_service.send_invitation_email, down
            try:
                assert (await ask(email=email, role='pi')).status_code == 502
            finally:
                server.otp_service.send_invitation_email = mail_works
            assert (await db.invitations.find_one({'id': one['id']}))['role'] == 'crc'
    run(flow())


def test_the_audit_download_is_quick_and_complete():
    from openpyxl import load_workbook
    row = {'at': server.now(), 'who': '=1+1', 'role': 'pi', 'org': 'Care', 'title': 'Signed in', 'failed': False, 'trial': '',
           'patient': '', 'changes': [], 'reason': '', 'device': 'Phone', 'ip': ''}
    at = time.perf_counter()
    data = audit_trail.workbook([{**row, 'org': f'Care {i}'} for i in range(3000)], timezone.utc, 'UTC')
    assert time.perf_counter() - at < 15       # 63 seconds for 4,511 rows before
    sheet = load_workbook(io.BytesIO(data)).active
    assert (sheet.max_row, sheet['D2'].value, sheet['D3001'].value) == (3001, 'Care 0', 'Care 2999')
    assert (sheet['B2'].value, sheet['B2'].data_type) == ('=1+1', 's')


def test_the_trial_list_counts_every_trial_in_a_few_questions(codes):
    async def flow():
        async with client() as cli:
            mtb, pi = await platform_admin(cli), await hospital(cli, codes, 'PI')
            trials = [await trial_of(cli, pi) for _ in range(3)]
            for n, t in enumerate(trials):
                await db.patients.insert_many([{'id': str(uuid.uuid4()), 'trial_id': t['id'], 'full_name': 'P'} for _ in range(n + 1)])
                await db.visit_instances.insert_many([
                    {'id': str(uuid.uuid4()), 'trial_id': t['id'], 'patient_id': 'x', 'status': s}
                    for s in ['completed'] * n + ['upcoming', 'missed', 'cancelled']])
            listed = {t['id']: t for t in (await cli.get('/api/admin/trials', headers=bearer(mtb))).json()}
            for n, t in enumerate(trials):
                row = listed[t['id']]
                assert (row['patients'], row['visits']) == (n + 1, {'completed': n, 'upcoming': 1, 'missed': 1})
                assert row['modifiedBy'] == 'Asha Rao' and row['changeSummary'] == 'Trial created'
                assert (await cli.get(f"/api/admin/trials/{t['id']}", headers=bearer(mtb))).json()['visits'] == row['visits']
            total = (await cli.get('/api/admin/trials/count', headers=bearer(mtb))).json()['total']
            assert total == await db.trials.count_documents({})
    run(flow())


def test_a_schedule_is_worked_out_once_until_something_changes(tmp_path, monkeypatch):
    import brief_service as bs
    started = []
    real = bs._run_template
    monkeypatch.setattr(bs, '_run_template', lambda *a: started.append(a) or real(*a))
    code = f'# {uuid.uuid4().hex}\ndef generate_schedule(i, t):\n    return {{"day": t, "n": i["n"], "visits": []}}\n'
    first = bs.run_template(code, {'n': 1}, '2026-12-25', tmp_path)
    first['value']['visits'].append('changed by a caller')
    assert bs.run_template(code, {'n': 1}, '2026-12-25', tmp_path) == {
        'ok': True, 'value': {'day': '2026-12-25', 'n': 1, 'visits': []}} and len(started) == 1
    assert bs.run_template(code, {'n': 2}, '2026-12-25', tmp_path)['value']['n'] == 2        # a new entry
    assert bs.run_template(code, {'n': 1}, '2026-12-26', tmp_path)['value']['day'] == '2026-12-26'  # the next day
    assert len(started) == 3
    for _ in range(2):
        assert bs.run_template(code + '\nbad', {}, '2026-12-25', tmp_path)['ok'] is False
    assert len(started) == 5                                                                 # a failure is tried again


def test_the_user_list_and_its_numbers_have_no_limit(codes, mail):
    """No. 72: the pages loaded the newest 500 people and showed 500 as the total."""
    tag = uuid.uuid4().hex[:8]

    async def flow():
        async with client() as cli:
            mtb = await platform_admin(cli)
            get = lambda path, **q: cli.get(f'/api/admin/users{path}', headers=bearer(mtb), params=q)  # noqa: E731
            before = (await get('/count')).json()
            await db.users.insert_many([{
                'id': f'{tag}-{i}', 'email': f'{tag}-{i}@example.com', 'full_name': f'Person {i}', 'role': 'crc',
                'organization': f'Big {tag}', 'status': 'Suspended' if i % 4 == 0 else 'Active',
                'created_at': server.now()} for i in range(2100)])
            try:
                seen = (await get('/count')).json()
                assert seen['total'] - before['total'] == 2100
                assert seen['roles']['crc'] - before['roles'].get('crc', 0) == 2100
                assert seen['statuses']['Suspended'] - before['statuses'].get('Suspended', 0) == 525
                everyone = (await get('')).json()
                assert len(everyone) == seen['total'] == await db.users.count_documents({})
                listed = {}
                for u in everyone:
                    listed[u['status']] = listed.get(u['status'], 0) + 1
                assert listed == {k: n for k, n in seen['statuses'].items() if n}
                assert len((await get('', search=tag, limit=8)).json()) == 8
                assert (await get('/export')).text.count(tag + '-') >= 2100
            finally:
                await db.users.delete_many({'organization': f'Big {tag}'})
    run(flow())


def test_a_locked_person_is_counted_as_locked_not_active(codes, mail):
    async def flow():
        async with client() as cli:
            mtb, asha = await platform_admin(cli), await join(cli, codes)
            count = lambda: cli.get('/api/admin/users/count', headers=bearer(mtb))  # noqa: E731
            before = (await count()).json()['statuses']
            for _ in range(server.LOGIN_TRIES):
                await cli.post('/api/auth/login', json={'email': asha['user']['email'], 'password': 'Wrong_1234'})
            after = (await count()).json()['statuses']
            assert after['Locked'] - before.get('Locked', 0) == 1 and before['Active'] - after['Active'] == 1
            assert (await cli.get('/api/admin/users/count', headers=bearer(asha))).status_code == 403
    run(flow())


def test_an_mtb_admin_adds_another_after_typing_their_own_password(codes, mail):
    async def flow():
        async with client() as cli:
            mtb, third = await platform_admin(cli), await platform_admin(cli)
            email = address()
            new = {'full_name': 'Divya Menon', 'email': email, 'current_password': PASSWORD}
            add = lambda who=mtb, **b: cli.post('/api/admin/admins', headers=bearer(who), json={**new, **b})  # noqa: E731
            wrong = await add(current_password='Nope12345!')
            assert wrong.status_code == 400 and 'password is incorrect' in wrong.json()['detail']
            assert not await db.users.find_one({'email': email})
            boss = await hospital(cli, codes)
            assert (await add(boss)).status_code == 403                          # MTB admins only
            other_way = await cli.post('/api/admin/users', headers=bearer(mtb), json={
                'full_name': 'Divya Menon', 'email': email, 'role': 'admin'})
            assert other_way.status_code == 400 and not await db.users.find_one({'email': email})
            made = await add()
            assert made.status_code == 200, made.text
            assert 'hashed_password' not in made.text and made.json()['password_setup']['reset_sent'] is True
            row = await db.users.find_one({'email': email})
            assert (row['role'], row['status'], row['organization'], row['org_admin']) == ('admin', 'Pending Verification', '', False)
            assert (await add()).status_code == 400                              # already has an account
            notice = await db.notifications.find_one({'user_id': third['user']['id'], 'title': 'New MTB admin'})
            assert 'Divya Menon' in notice['body']
            assert not await db.notifications.find_one({'user_id': mtb['user']['id'], 'title': 'New MTB admin'})
            assert await db.audit_logs.find_one({'action': 'admin.admin_create', 'target_id': row['id']})
            assert (await cli.patch(f"/api/admin/users/{mtb['user']['id']}/status", headers=bearer(mtb),
                                    json={'status': 'Suspended'})).status_code == 400    # nobody locks themselves out
            # Ten wrong passwords, then a wait, also for the right one.
            tries = [(await add(third, email=address(), current_password='Nope12345!')).status_code for _ in range(11)]
            assert tries == [400] * 10 + [429]
            assert (await add(third, email=address())).status_code == 429
    run(flow())
