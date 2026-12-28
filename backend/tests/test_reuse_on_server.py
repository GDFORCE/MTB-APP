"""Case 2 on the real server and database: two hospitals and one sponsor, made-up files, no AI (the pipeline is the stand-in
of test_reuse_saved_schedule.py)."""

import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import brief_service  # noqa: E402
import server  # noqa: E402
from test_access_fixes import bearer, hospital, join, mail, trial_of  # noqa: E402,F401
from test_registration_fixes import client, codes, run  # noqa: E402,F401
from test_reuse_saved_schedule import FILE, engine_for  # noqa: E402


def test_two_hospitals_and_a_sponsor(codes, mail, monkeypatch, tmp_path):  # noqa: F811
    monkeypatch.setenv('BRIEF_WORK_DIR', str(tmp_path))
    monkeypatch.setenv('OPENAI_API_KEY', 'made-up')
    engine, real = engine_for(), brief_service.cli
    monkeypatch.setattr(brief_service, 'cli', lambda cmd, folder, stdin=None, timeout=None: engine(cmd, folder, stdin)
                        if cmd != 'view' else real(cmd, folder))

    async def flow():
        async with client() as cli:
            sponsor = await join(cli, codes)
            one, two = await hospital(cli, codes, role='PI'), await hospital(cli, codes, role='PI')
            name = sponsor['user']['organization']
            one['user']['full_name'] = 'Dr First Reader'                                  # everybody else signs up as Asha Rao
            await server.db.users.update_one({'id': one['user']['id']}, {'$set': {'full_name': 'Dr First Reader'}})
            heard = []

            async def ask(who, method, path, **kw):
                r = await getattr(cli, method)('/api' + path, headers=bearer(who), **kw)
                heard.append((who, r.text))
                return r

            async def settled(who, r):
                assert r.status_code == 200, r.text
                job = r.json()
                for _ in range(200):
                    job = (await ask(who, 'get', f"/brief/jobs/{job['job_id']}")).json()
                    if job['status'] != 'running':
                        return job
                    await asyncio.sleep(0.05)
                raise AssertionError('still running')

            async def upload(who, **file):
                pdf = b'%PDF-1.4\n' + json.dumps({'file': {**FILE, 'sponsor': name, **file}, 'asks': True}).encode()
                return await settled(who, await ask(who, 'post', '/brief/analyze', files={'file': ('one.pdf', pdf, 'application/pdf')}))

            async def say(who, job, what, body):
                return await settled(who, await ask(who, 'post', f"/brief/jobs/{job['job_id']}/{what}", json=body))

            async def save(who, job, trial, version=0):
                return await ask(who, 'put', f"/trials/{trial['id']}/brief", json={'approved': True, 'fileSha256': job['fileSha256'], 'expectedVersion': version})

            first = await say(one, await upload(one), 'answers', {'answers': {'C1': {'option': 1}}})
            own = await trial_of(cli, one, sponsor=name)
            assert (await save(one, first, own)).json()['status'] == 'ready'
            kept = await server.db.trial_briefs.find_one({'trial_id': own['id']}, {'_id': 0})

            job = await upload(two)                                                      # the very same file
            assert job['status'] == 'match' and job['fileSha256'] != first['fileSha256']
            job = await say(two, job, 'choice', {'choice': 'saved'})
            assert job['status'] == 'done' and 'questions' not in job                    # the same copy at once
            assert job['result']['template'] == first['result']['template']
            theirs = await trial_of(cli, two, sponsor=name)
            assert (await save(two, job, theirs)).json()['status'] == 'ready'
            saved = (await ask(two, 'get', f"/trials/{theirs['id']}/brief")).json()
            assert saved['canEdit'] is True and 'onlyChangedBy' not in saved
            assert await server.db.trial_briefs.find_one({'trial_id': own['id']}, {'_id': 0}) == kept
            for who, trial in ((one, theirs), (two, own), (sponsor, own), (sponsor, theirs)):
                assert (await cli.get(f"/api/trials/{trial['id']}/brief", headers=bearer(who))).status_code == 403

            assert (await upload(two, version='Amendment 3'))['status'] == 'different'
            assert (await upload(two, version=None))['status'] == 'confirm'
            assert (await upload(two, sponsor='Another sponsor'))['status'] == 'questions'
            assert (await upload(sponsor, title='Sent by the sponsor'))['status'] == 'questions'
            # Case 1 still holds: the hospitals cannot put a schedule of their own on the sponsor's trial.
            shared = await trial_of(cli, sponsor)
            for who, job_ in ((one, first), (two, job)):
                assert (await save(who, job_, shared)).status_code == 403
            assert await server.db.protocol_originals.count_documents({'sponsor': name}) == 1

            secrets = [one['user'][k] for k in ('id', 'organization', 'full_name', 'email')] + [own['id'], own['title'], first['fileSha256']]
            for who, text in heard:
                if who is two:
                    assert not [x for x in secrets if x and x in text], text[:300]
    run(flow())
