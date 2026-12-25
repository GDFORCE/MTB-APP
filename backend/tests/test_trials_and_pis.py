"""Trials and PIs (whole-app check of 24 December 2026, nos. 6, 9, 10, 18, 23): what adding a PI to a trial gives them,
what removing the site ends, and which organizations may add trials."""
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import brief_routes  # noqa: E402
import otp_service  # noqa: E402
import server  # noqa: E402
from test_access_fixes import address, bearer, hospital, join, mail, org_of, trial_of  # noqa: E402,F401
from test_registration_fixes import client, codes, run  # noqa: E402,F401


async def add_site(cli, sponsor, trial, email, name=None, **extra):
    r = await cli.post(f"/api/sponsor/trials/{trial['id']}/sites", headers=bearer(sponsor), json={
        'name': name or f'New Hospital {uuid.uuid4().hex[:8]}', 'pi_name': 'Dr Kiran Das', 'pi_email': email,
        'address': 'Main Road', 'city': 'Hyderabad', **extra})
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
            assert not await server.db.trial_shares.find_one({'user_id': colleague})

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
                return [(await cli.get('/api/protocols/lookup/NOPE-1', headers=h)).status_code,
                        (await cli.post('/api/brief/analyze', headers=h, files={'file': ('p.txt', b'not a pdf', 'text/plain')})).status_code,
                        (await cli.post('/api/trials', headers=h, json=new)).status_code]
            assert await answers(site) == [403] * 3                       # MTB has not allowed it
            assert await answers(smo_pi) == [403] * 3                     # also when the administrator is a PI
            r = await cli.get('/api/protocols/lookup/NOPE-1', headers=bearer(smo_pi))
            assert 'MTB has not allowed' in r.json()['detail']
            for who in (site_pi, sponsor):                                # as before
                assert await answers(who) == [200, 400, 200]
            await server.db.organizations.update_many({'id': {'$in': [smo['id'], (await org_of(site))['id']]}},
                                                      {'$set': {'trial_creation_delegated': True}})
            for who in (site, smo_pi):
                assert await answers(who) == [200, 400, 200]
                assert (await cli.get('/api/brief/drafts', headers=bearer(who))).status_code == 200

            # the hospital's administrator saves a protocol to their own trial only, not to a sponsor's they have patients in
            own = await server.db.trials.find_one({'owning_organization_id': (await org_of(site))['id']})
            theirs = await trial_of(cli, sponsor)
            await server.db.patients.insert_one({'id': str(uuid.uuid4()), 'trial_id': theirs['id'], 'pi_id': site['user']['id'],
                                                 'full_name': 'P', 'subject_id': 'S-2', 'created_at': server.now()})
            save = lambda t: cli.put(f"/api/trials/{t['id']}/brief", headers=bearer(site),  # noqa: E731
                                     json={'fileSha256': 'a' * 64, 'expectedVersion': 0})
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
                return await cli.put(path(trial) + '/pi', headers=bearer(who), json={'pi_email': email, **more})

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

            async def remove(trial, who=sponsor):
                return await cli.delete(f"/api/sponsor/trials/{trial['id']}/sites/{site['id']}", headers=bearer(who))
            stored = await server.db.org_sites.find_one({'id': site['id']})
            assert server.trial_access.site_pi(stored, asthma['id'])['pi_email'] == email
            assert server.trial_access.site_pi(stored, diabetes['id'])['pi_email'] == new
            patient = {'id': str(uuid.uuid4()), 'trial_id': asthma['id'], 'pi_id': pi['user']['id'], 'full_name': 'P',
                       'subject_id': 'S-1', 'created_at': server.now()}
            await server.db.patients.insert_one(dict(patient))
            assert (await remove(asthma, who=pi)).status_code == 403
            r = await remove(asthma)
            assert r.status_code == 409 and 'has patients' in r.json()['detail']
            await server.db.patients.delete_one({'id': patient['id']})
            r = await remove(asthma)
            assert r.status_code == 200 and r.json()['site_removed'] is False, r.text
            assert await opens(cli, pi, asthma) == 403
            stored = await server.db.org_sites.find_one({'id': site['id']})
            assert stored['trial_ids'] == [diabetes['id']] and stored['pi_email'] == new and not stored['trial_targets']
            assert (await remove(asthma)).status_code == 404
            code = (await invitation(email=new))['token']
            assert (await remove(diabetes)).json()['site_removed'] is True     # its last trial: the hospital leaves the list
            assert (await invitation(token=code))['status'] == 'cancelled'
            assert not await server.db.org_sites.find_one({'id': site['id']})
    run(flow())
