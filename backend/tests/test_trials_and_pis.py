"""Trials and PIs (whole-app check of 24 December 2026, nos. 6, 9, 10, 18, 23): what adding a PI to a trial gives them,
what removing the site ends, and which organizations may add trials."""
import json
import sys
import uuid
from datetime import timedelta
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import brief_routes  # noqa: E402
import otp_service  # noqa: E402
import server  # noqa: E402
from test_brief_routes import BRIEF, BRIEF_MD, TEMPLATE  # noqa: E402
from test_access_fixes import address, bearer, hospital, join, mail, org_of, trial_of  # noqa: E402,F401
from test_registration_fixes import client, codes, run  # noqa: E402,F401


async def works_at(email):
    """The person says that a PI of another hospital is the right one (needed since 2026-12-28)."""
    return {'pi_confirmed': bool(await server.db.users.find_one({'email': email}))}


async def add_site(cli, sponsor, trial, email, name=None, **extra):
    r = await cli.post(f"/api/sponsor/trials/{trial['id']}/sites", headers=bearer(sponsor), json={
        'name': name or f'New Hospital {uuid.uuid4().hex[:8]}', 'pi_name': 'Dr Kiran Das', 'pi_email': email,
        'address': 'Main Road', 'city': 'Hyderabad', **(await works_at(email)), **extra})
    assert r.status_code == 200, r.text
    return r.json()


async def remove_site(cli, sponsor, site):
    r = await cli.delete(f"/api/org/{(await org_of(sponsor))['id']}/sites/{site['id']}", headers=bearer(sponsor))
    assert r.status_code == 200, r.text
    return r.json()['access']


async def opens(cli, who, trial):
    return (await cli.get(f"/api/trials/{trial['id']}", headers=bearer(who))).status_code


async def invitation(**query):
    return await server.db.invitations.find_one(query)


def test_removing_a_site_closes_the_trial_for_a_pi_added_by_mistake(codes, mail):
    async def flow():
        async with client() as cli:
            sponsor, pi = await join(cli, codes), await hospital(cli, codes, role='PI')
            trial, uid = await trial_of(cli, sponsor), pi['user']['id']
            email, name = pi['user']['email'], pi['user']['organization']
            site = (await add_site(cli, sponsor, trial, email, name))['site']
            assert await opens(cli, pi, trial) == 200
            colleague = str(uuid.uuid4())
            await server.db.trial_shares.insert_one({'id': str(uuid.uuid4()), 'trial_id': trial['id'], 'user_id': colleague,
                                                     'organization': name, 'shared_by': uid})
            assert (await remove_site(cli, sponsor, site))['closed'] == 1
            assert await opens(cli, pi, trial) == 403
            assert trial['id'] not in (await cli.get('/api/trials', headers=bearer(pi))).text
            r = await cli.post('/api/patients/invite', headers=bearer(pi), json={
                'full_name': 'Asha Rao', 'dob': '1990-04-02', 'phone': '+919812345678', 'trial_id': trial['id']})
            assert r.status_code == 403, r.text
            assert await server.db.trial_shares.find_one({'user_id': colleague})      # it counts again when the hospital is back

            # added again, it opens again
            site = (await add_site(cli, sponsor, trial, email, name))['site']
            assert await opens(cli, pi, trial) == 200
            # a PI who is also at another site of this sponsor, or has a patient there, keeps it
            other = (await add_site(cli, sponsor, trial, email, 'Second campus'))['site']
            assert (await remove_site(cli, sponsor, site))['kept'] == 1 and await opens(cli, pi, trial) == 200
            await server.db.patients.insert_one({'id': str(uuid.uuid4()), 'trial_id': trial['id'], 'pi_id': uid,
                                                 'full_name': 'P', 'subject_id': 'S-1', 'created_at': server.now()})
            assert (await remove_site(cli, sponsor, other))['kept'] == 1 and await opens(cli, pi, trial) == 200
    run(flow())


def test_a_new_pi_gets_every_trial_they_were_added_to(codes, mail):
    async def flow():
        async with client() as cli:
            one, two = await join(cli, codes), await join(cli, codes)
            email, name = address(), f'New Hospital {uuid.uuid4().hex[:8]}'
            trials = [await trial_of(cli, one), await trial_of(cli, one), await trial_of(cli, two)]
            for who, trial in zip((one, one, two), trials):
                await add_site(cli, who, trial, email, name)
            away = await trial_of(cli, two)                       # added, then removed before the PI joined
            gone = await add_site(cli, two, away, email, f'Other {uuid.uuid4().hex[:6]}')
            assert (await remove_site(cli, two, gone['site']))['cancelled'] == 1
            code = (await invitation(email=email, trial_id=trials[0]['id']))['token']
            pi = await join(cli, codes, code, email=email)
            for trial in trials:
                assert await opens(cli, pi, trial) == 200
                assert (await invitation(email=email, trial_id=trial['id']))['accepted_user_id'] == pi['user']['id']
            assert await opens(cli, pi, away) == 403
            await server.asyncio.sleep(0.3)                       # the notices are sent beside the answer
            told = await server.db.notifications.find({'user_id': pi['user']['id'], 'code': 'S17'}).to_list(20)
            assert sorted(t['protocol_id'] in ' '.join(n['body'] for n in told) for t in trials) == [True] * 3
            assert len(told) == 3
    run(flow())


async def s25(who):
    return await server.db.notifications.find({'user_id': who['user']['id'], 'code': 'S25'}).sort('created_at', 1).to_list(20)


def test_who_invited_a_hospitals_pi_hears_that_they_joined(codes, mail):
    async def flow():
        async with client() as cli:
            cro, other = await join(cli, codes, role='cro'), await join(cli, codes)
            email, name = address(), f'New Hospital {uuid.uuid4().hex[:8]}'
            trials = [await trial_of(cli, cro), await trial_of(cli, cro), await trial_of(cli, other), await trial_of(cli, cro)]
            for who, trial in zip((cro, cro, other, cro), trials):
                site = (await add_site(cli, who, trial, email, name))['site']
            await server.db.trials.update_one({'id': trials[3]['id']}, {'$set': {'archived': True}})
            assert not await s25(cro)
            pi = await join(cli, codes, (await invitation(email=email, trial_id=trials[0]['id']))['token'], email=email)
            await server.asyncio.sleep(0.5)
            told, elsewhere = await s25(cro), await s25(other)
            assert len(told) == len(elsewhere) == 1                    # one notice, both trials of the CRO in it
            body, theirs = told[0]['body'], elsewhere[0]['body']
            assert pi['user']['full_name'] in body and name in body and told[0]['params'] == {'siteId': site['id']}
            assert [t['protocol_id'] in body for t in trials] == [True, True, False, False]
            assert [t['protocol_id'] in theirs for t in trials] == [False, False, True, False]
            assert not await s25(pi)

            # a hospital that invites its own colleague hears nothing of this kind
            org = await org_of(pi)
            r = await cli.post(f"/api/org/{org['id']}/members/invite", headers=bearer(pi),
                               json={'email': address(), 'role': 'pi', 'full_name': 'Ravi Kumar'})
            await join(cli, codes, r.json()['token'], email=r.json()['email'])
            await server.asyncio.sleep(0.3)
            assert not await s25(pi)
    run(flow())


def test_an_invitation_of_a_pi_that_ends_is_said_once(codes, mail):
    async def flow():
        async with client() as cli:
            cro = await join(cli, codes, role='cro')
            trial, email = await trial_of(cli, cro), address()
            await add_site(cli, cro, trial, email, 'Lake Hospital')
            row = await invitation(email=email)
            start = row['created_at']
            await server._site_pi_expiring_pass(start + timedelta(hours=1))
            assert not await s25(cro)                                  # two days are left
            for hours in (50, 51):
                await server._site_pi_expiring_pass(start + timedelta(hours=hours))
            told = await s25(cro)
            assert len(told) == 1 and trial['protocol_id'] in told[0]['body'] and 'Dr Kiran Das' in told[0]['body']
            # sent again: it has a new last day, which is said once more; the one who sent it has left, the new administrator hears it
            await add_site(cli, cro, trial, email, 'Lake Hospital')
            boss = str(uuid.uuid4())
            await server.db.users.insert_one({'id': boss, 'role': 'cro', 'organization': cro['user']['organization'], 'org_admin': True,
                                              'status': 'Active', 'email': address()})
            await server.db.users.update_one({'id': cro['user']['id']}, {'$set': {'status': 'Deactivated', 'org_admin': False}})
            end = (await invitation(email=email))['expires_at']
            await server._site_pi_expiring_pass(end - timedelta(hours=20))
            assert len(await s25(cro)) == 1 and len(await s25({'user': {'id': boss}})) == 1
            # joined or cancelled: nothing more
            await server.db.invitations.update_one({'id': row['id']}, {'$set': {'status': 'cancelled'}, '$unset': {'expiry_told': ''}})
            await server._site_pi_expiring_pass(end - timedelta(hours=10))
            assert len(await s25({'user': {'id': boss}})) == 1
    run(flow())


def test_adding_the_site_again_sends_the_invitation_again(codes, monkeypatch):
    async def flow():
        sent = []
        monkeypatch.setattr(otp_service, 'send_invitation_email', lambda to, link, *a: sent.append((to, link)))
        async with client() as cli:
            sponsor = await join(cli, codes)
            trial, wrong, email = await trial_of(cli, sponsor), address(), address()
            first = await add_site(cli, sponsor, trial, wrong, 'Lake Hospital')
            old = await invitation(id=first['invitation']['id'])
            await server.db.invitations.update_one({'id': old['id']}, {'$set': {'expires_at': server.now() + server.timedelta(hours=1)}})
            again = await add_site(cli, sponsor, trial, wrong, 'Lake Hospital', city='Pune')
            row = await invitation(id=old['id'])
            assert again['invitation']['id'] == old['id'] and row['token'] == old['token'] and row['resend_count'] == 1
            assert row['expires_at'] > server.now() + server.timedelta(days=1) and 'Pune' in row['organization_details']['address']
            assert [to for to, _ in sent] == [wrong, wrong] and sent[0][1] == sent[1][1]

            # the email was mistyped: the right one gets a code, the wrong one stops working
            await add_site(cli, sponsor, trial, email, 'Lake Hospital')
            assert (await invitation(id=old['id']))['status'] == 'cancelled' and sent[-1][0] == email
            right = await invitation(email=email)
            assert (await remove_site(cli, sponsor, first['site']))['cancelled'] == 1
            r = await cli.post(f"/api/invitations/{right['token']}/accept")
            assert r.status_code == 400 and 'cancelled' in r.json()['detail']
    run(flow())


def test_who_may_add_trials_and_read_their_protocol(codes, monkeypatch, tmp_path):
    async def flow():
        monkeypatch.setenv('BRIEF_WORK_DIR', str(tmp_path))
        monkeypatch.setattr(brief_routes, 'run_in_threadpool', _no_ai(brief_routes.run_in_threadpool))
        async with client() as cli:
            site, smo_pi = await hospital(cli, codes), await hospital(cli, codes, role='PI')
            site_pi, sponsor = await hospital(cli, codes, role='PI'), await join(cli, codes)
            smo = await org_of(smo_pi)
            await server.db.organizations.update_one({'id': smo['id']}, {'$set': {'type': 'smo'}})

            async def answers(who):
                h = bearer(who)
                new = {'title': 'T', 'protocol_id': f'TP-{uuid.uuid4().hex[:8]}', 'phase': 'Phase II', 'condition': 'Asthma', 'sponsor_name': ''}
                if who['user']['role'] in ('site', 'smo'):        # an administrator says who works on it (2026-12-28)
                    mate = {'id': str(uuid.uuid4()), 'role': 'crc', 'organization': who['user']['organization'], 'status': 'Active', 'full_name': 'Mate',
                            'email': f'{uuid.uuid4().hex}@example.com'}
                    await server.db.users.insert_one({**mate})
                    new['team'] = [mate['id']]
                return [(await cli.get('/api/protocols/lookup/NOPE-1', headers=h)).status_code,
                        (await cli.post('/api/brief/analyze', headers=h, files={'file': ('p.txt', b'not a pdf', 'text/plain')})).status_code,
                        (await cli.post('/api/trials', headers=h, json=new)).status_code]
            # nobody asks MTB (owner, 2026-12-25): a PI, a sponsor and the administrator of a hospital or SMO, a CRC too
            crc = await hospital(cli, codes, role='Research Team')
            for who in (site_pi, sponsor, site, smo_pi, crc):
                assert await answers(who) == [200, 400, 200], who['user']['role']
                assert (await cli.get('/api/brief/drafts', headers=bearer(who))).status_code == 200
            # staff who are not the administrator do not add trials
            for who in (await hospital(cli, codes, role='Research Team'), await hospital(cli, codes)):
                await server.db.users.update_one({'id': who['user']['id']}, {'$set': {'org_admin': False}})
                assert await answers(who) == [403] * 3, who['user']['role']

            # the hospital's administrator saves a protocol to their own trial only, not to a sponsor's they have patients in
            own = await server.db.trials.find_one({'owning_organization_id': (await org_of(site))['id']})
            theirs = await trial_of(cli, sponsor)
            await server.db.patients.insert_one({'id': str(uuid.uuid4()), 'trial_id': theirs['id'], 'pi_id': site['user']['id'],
                                                 'full_name': 'P', 'subject_id': 'S-2', 'created_at': server.now()})
            save = lambda t: cli.put(f"/api/trials/{t['id']}/brief", headers=bearer(site),  # noqa: E731
                                     json={'approved': True, 'fileSha256': 'a' * 64, 'expectedVersion': 0})
            assert (await save(theirs)).status_code == 403
            assert (await save(own)).status_code in (404, 409)            # allowed; this file was never read
    run(flow())


def _no_ai(real):
    """The server's own check of keys and tools is answered "ready"; everything else runs."""
    async def ready(func, *args, **kwargs):
        return [] if getattr(func, '__name__', '') == 'readiness_checks' else await real(func, *args, **kwargs)
    return ready


def test_the_sponsor_changes_the_pi_of_one_trial(codes, mail):
    async def flow():
        apollo = f'Apollo {uuid.uuid4().hex[:8]}'
        async with client() as cli:
            sponsor, wrong, right = await join(cli, codes), await hospital(cli, codes, role='PI'), await hospital(cli, codes, role='PI')
            asthma, diabetes = await trial_of(cli, sponsor), await trial_of(cli, sponsor)
            for trial in (asthma, diabetes):
                site = (await add_site(cli, sponsor, trial, wrong['user']['email'], apollo))['site']
            path = lambda t: f"/api/sponsor/trials/{t['id']}/sites/{site['id']}"  # noqa: E731

            async def change(trial, email, who=sponsor, **more):
                return await cli.put(path(trial) + '/pi', headers=bearer(who), json={'pi_email': email, **(await works_at(email)), **more})

            async def shown():
                rows = (await cli.get('/api/sponsor/dashboard', headers=bearer(sponsor))).json()['sites']
                return {t['id']: t for s in rows if s['id'] == site['id'] for t in s['trials']}
            stranger = await join(cli, codes)
            assert (await change(asthma, right['user']['email'], who=stranger)).status_code == 403
            assert (await change(asthma, right['user']['email'], who=wrong)).status_code == 403
            assert (await change(asthma, wrong['user']['email'])).status_code == 409
            assert list(await shown()) == [asthma['id'], diabetes['id']]        # each card has a Remove button: no swapping
            r = await change(asthma, right['user']['email'])
            assert r.status_code == 200 and r.json() == {'ok': True, 'pi_name': right['user']['full_name'], 'invited': False, 'old_pi_kept': False}
            assert [await opens(cli, wrong, t) for t in (asthma, diabetes)] == [403, 200]
            assert [await opens(cli, right, t) for t in (asthma, diabetes)] == [200, 403]
            rows = await shown()
            assert rows[asthma['id']]['pi_name'] == right['user']['full_name'] and rows[asthma['id']]['can_change_site']
            assert rows[diabetes['id']]['pi_name'] == wrong['user']['full_name']
            page = (await cli.get(f"/api/sponsor/trials/{asthma['id']}", headers=bearer(sponsor))).json()
            assert next(s for s in page['sites'] if s['id'] == site['id'])['pi_name'] == right['user']['full_name']
            row = await server.db.audit_logs.find_one({'action': 'trial.site_pi_change', 'target_id': site['id']})
            assert right['user']['full_name'] in str(row)

            # a PI with a patient there keeps the trial for as long as they have that patient
            patient = str(uuid.uuid4())
            await server.db.patients.insert_one({'id': patient, 'trial_id': diabetes['id'], 'pi_id': wrong['user']['id'],
                                                 'full_name': 'P', 'subject_id': 'S-1', 'created_at': server.now()})
            assert (await shown())[diabetes['id']]['pi_patients'] == 1
            assert (await change(diabetes, right['user']['email'])).json()['old_pi_kept'] is True
            assert await opens(cli, wrong, diabetes) == 200 and await opens(cli, right, diabetes) == 200
            assert (await shown())[diabetes['id']]['pi_name'] == right['user']['full_name']
            await server.db.patients.update_one({'id': patient}, {'$set': {'pi_id': right['user']['id']}})
            assert await opens(cli, wrong, diabetes) == 403

            # someone who is not in the app is invited, and gets the trial on joining
            email = address()
            assert (await change(asthma, email)).status_code == 400                       # the name is needed
            r = await change(asthma, email, pi_name='Dr Kiran Das')
            assert r.status_code == 200 and r.json()['invited'] is True, r.text
            assert (await shown())[asthma['id']]['pi_invited'] and await opens(cli, right, asthma) == 403
            pi = await join(cli, codes, (await invitation(email=email))['token'], email=email)
            assert await opens(cli, pi, asthma) == 200 and not (await shown())[asthma['id']]['pi_invited']
    run(flow())


def test_the_sponsor_takes_a_hospital_out_of_one_trial(codes, mail):
    async def flow():
        apollo = f'Apollo {uuid.uuid4().hex[:8]}'
        async with client() as cli:
            sponsor, pi = await join(cli, codes), await hospital(cli, codes, role='PI')
            asthma, diabetes = await trial_of(cli, sponsor), await trial_of(cli, sponsor)
            email, new = pi['user']['email'], address()
            site = (await add_site(cli, sponsor, asthma, email, apollo, target_enrollment=5))['site']
            await add_site(cli, sponsor, diabetes, new, apollo)              # another PI there; the first keeps asthma

            async def remove(trial, who=sponsor, **told):
                return await cli.delete(f"/api/sponsor/trials/{trial['id']}/sites/{site['id']}", headers=bearer(who), params=told)
            stored = await server.db.org_sites.find_one({'id': site['id']})
            assert server.trial_access.site_pi(stored, asthma['id'])['pi_email'] == email
            assert server.trial_access.site_pi(stored, diabetes['id'])['pi_email'] == new
            patient = {'id': str(uuid.uuid4()), 'trial_id': asthma['id'], 'pi_id': pi['user']['id'], 'full_name': 'P',
                       'subject_id': 'S-1', 'created_at': server.now()}
            await server.db.patients.insert_one(dict(patient))
            assert (await remove(asthma, who=pi)).status_code == 403
            r = await remove(asthma)                                         # the person was told that nobody is treated there
            assert r.status_code == 409 and r.json()['detail']['numbers']['patients'] == 1, r.text
            await server.db.patients.delete_one({'id': patient['id']})
            r = await remove(asthma)
            assert r.status_code == 200 and r.json()['site_removed'] is False, r.text
            assert await opens(cli, pi, asthma) == 403
            stored = await server.db.org_sites.find_one({'id': site['id']})
            assert stored['trial_ids'] == [diabetes['id']] and stored['pi_email'] == new and not stored['trial_targets']
            assert (await remove(asthma)).json() == {'ok': True, 'site_removed': False}      # a second tap does nothing
            code = (await invitation(email=new))['token']
            assert (await remove(diabetes)).json()['site_removed'] is True     # its last trial: the hospital leaves the list
            assert (await invitation(token=code))['status'] == 'cancelled'
            dashboard = (await cli.get('/api/sponsor/dashboard', headers=bearer(sponsor))).json()
            assert site['id'] not in [s['id'] for s in dashboard['sites']]
    run(flow())


def test_a_replaced_pi_keeps_the_trial_only_while_a_patient_is_waiting(codes, mail):
    async def flow():
        async with client() as cli:
            sponsor, old, new = await join(cli, codes), await hospital(cli, codes, role='PI'), await hospital(cli, codes, role='PI')
            trial = await trial_of(cli, sponsor)
            site = (await add_site(cli, sponsor, trial, old['user']['email'], f'Apollo {uuid.uuid4().hex[:8]}'))['site']
            path = f"/api/sponsor/trials/{trial['id']}/sites/{site['id']}/pi"
            waiting = {'id': str(uuid.uuid4()), 'token': uuid.uuid4().hex, 'trial_id': trial['id'], 'role': 'patient',
                       'status': 'pending', 'expires_at': server.now() + timedelta(days=3), 'invited_by': old['user']['id'],
                       'patient_data': {'pi_id': old['user']['id']}}
            await server.db.invitations.insert_one(dict(waiting))
            r = await cli.put(path, headers=bearer(sponsor), json={'pi_email': new['user']['email'], **(await works_at(new['user']['email']))})
            assert r.status_code == 200 and r.json()['old_pi_kept'] is True, r.text
            assert await opens(cli, old, trial) == 200
            assert trial['id'] in [t['id'] for t in (await cli.get('/api/trials', headers=bearer(old))).json()]

            async def set_invitation(**values):
                await server.db.invitations.update_one({'id': waiting['id']}, {'$set': values})
            await set_invitation(expires_at=server.now() - timedelta(days=1))
            assert await opens(cli, old, trial) == 403                         # it ran out
            await set_invitation(expires_at=server.now() + timedelta(days=1))
            assert await opens(cli, old, trial) == 200
            await set_invitation(status='cancelled')
            assert await opens(cli, old, trial) == 403 and await opens(cli, new, trial) == 200
            # named again, it opens again
            assert (await cli.put(path, headers=bearer(sponsor), json={'pi_email': old['user']['email'], **(await works_at(old['user']['email']))})).status_code == 200
            assert [await opens(cli, who, trial) for who in (old, new)] == [200, 403]
    run(flow())


def test_member_details_name_only_trials_the_reader_may_open(codes, mail):
    async def flow():
        async with client() as cli:
            sponsor, rival, pi = await join(cli, codes), await join(cli, codes), await hospital(cli, codes, role='PI')
            mine, theirs, secret = await trial_of(cli, sponsor), await trial_of(cli, rival), await trial_of(cli, sponsor)
            for owner, trial in ((sponsor, mine), (rival, theirs)):
                await add_site(cli, owner, trial, pi['user']['email'], pi['user']['organization'])
                await server.db.patients.insert_one({'id': str(uuid.uuid4()), 'trial_id': trial['id'], 'pi_id': pi['user']['id'],
                                                     'full_name': 'P', 'subject_id': 'S-1', 'created_at': server.now()})

            async def trials_of(reader, person):
                rows = (await cli.get('/api/team', headers=bearer(reader))).json()
                return {t['id'] for m in rows if m['id'] == person['user']['id'] for t in m['trials']}
            assert await trials_of(sponsor, pi) == {mine['id']}
            assert await trials_of(rival, pi) == {theirs['id']}
            assert await trials_of(pi, sponsor) == {mine['id']} and secret['id'] != mine['id']
    run(flow())


def test_only_the_organization_that_added_the_trial_changes_its_schedule(codes, mail, monkeypatch, tmp_path):
    """One sponsor and two hospitals (owner, 2026-12-27; profile audit no. 116)."""
    monkeypatch.setenv('BRIEF_WORK_DIR', str(tmp_path))

    async def flow():
        async with client() as cli:
            sponsor = await join(cli, codes)
            one, two = await hospital(cli, codes, role='PI'), await hospital(cli, codes, role='PI')
            desk = await hospital(cli, codes)                                      # an administrator who is not a PI
            everyone = (sponsor, one, two, desk)
            sha = uuid.uuid4().hex * 2                                            # all four uploaded the same finished file
            run_dir = tmp_path / sha / 'brief'
            for name, text in (('handoff/brief.json', json.dumps(BRIEF)), ('handoff/brief.md', BRIEF_MD),
                               ('handoff/report.md', 'Open errors: 0   warnings: 0'), ('template/schedule.py', TEMPLATE)):
                (run_dir / name).parent.mkdir(parents=True, exist_ok=True)
                (run_dir / name).write_text(text, encoding='utf-8')
            (tmp_path / sha / 'uploaders.json').write_text(json.dumps([w['user']['id'] for w in everyone]))

            async def save(who, trial, version=0):
                r = await cli.put(f"/api/trials/{trial['id']}/brief", headers=bearer(who), json={'approved': True, 'fileSha256': sha, 'expectedVersion': version})
                return r.status_code

            async def reads(who, trial):
                r = await cli.get(f"/api/trials/{trial['id']}/brief", headers=bearer(who))
                return r.json()['canEdit'] if r.status_code == 200 else r.status_code

            async def treat(who, trial):
                pid = str(uuid.uuid4())
                await server.db.patients.insert_one({
                    'id': pid, 'trial_id': trial['id'], 'pi_id': who['user']['id'], 'full_name': 'P', 'subject_id': 'S-1', 'status': 'active',
                    'created_at': server.now(), 'brief': {'record': {'inputs': {}, 'visits': {}}}, 'brief_version': 1, 'brief_revision': 0})
                return pid

            async def record(who, pid, revision):
                r = await cli.put(f'/api/patients/{pid}/brief', headers=bearer(who), json={'revision': revision, 'record': {
                    'inputs': {}, 'visits': {'V2': [{'n': 1, 'date': '2026-01-05', 'status': 'done'}]}}})
                return r.status_code, r.json().get('version')

            # Case 1: the sponsor's trial, shared with the hospitals
            shared = await trial_of(cli, sponsor)
            for who in (one, two):
                await add_site(cli, sponsor, shared, who['user']['email'], who['user']['organization'])
            assert await save(sponsor, shared) == 200
            patients = {who['user']['id']: await treat(who, shared) for who in (one, two, desk)}
            assert await reads(sponsor, shared) is True
            for who in (one, two, desk):
                assert await reads(who, shared) is False and await save(who, shared, 1) == 403
                told = (await cli.get(f"/api/trials/{shared['id']}/brief", headers=bearer(who))).json()
                assert told['onlyChangedBy'] == sponsor['user']['organization']        # the line above the schedule
                assert (await cli.get(f"/api/trials/{shared['id']}/brief/enrolment", headers=bearer(who))).status_code == 200
            for path in ('extract-schedule', 'uctsm-schedule'):                    # the older engine's addresses too
                r = await cli.post(f"/api/trials/{shared['id']}/{path}", headers=bearer(one), files={'file': ('p.pdf', b'%PDF-1', 'application/pdf')})
                assert r.status_code == 403, (path, r.text)
            for who in (one, two):
                assert await record(who, patients[who['user']['id']], 0) == (200, 1)
            assert await save(sponsor, shared, 1) == 200                           # a newer version moves nobody
            assert await record(one, patients[one['user']['id']], 1) == (200, 1)

            # Case 2: a hospital's own trial that names this sponsor
            own = await trial_of(cli, one, sponsor=sponsor['user']['organization'])
            assert await save(one, own) == 200 and await reads(one, own) is True
            for who in (sponsor, two, desk):
                assert await reads(who, own) == 403 and await save(who, own, 1) == 403
    run(flow())
