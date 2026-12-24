"""Smaller points of the sign-up and invitation test of 23 December 2026: who sees what, and invitations nobody can use."""
import io
import logging
import sys
import uuid
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import server  # noqa: E402
from app.observability.logs import LinkCodeFilter  # noqa: E402
from test_access_fixes import address, bearer, hospital, invite, join, mail, org_of, trial_of  # noqa: E402,F401
from test_account_safety import platform_admin  # noqa: E402
from test_registration_fixes import client, codes, run  # noqa: E402,F401


def mobile():
    return '+919' + str(uuid.uuid4().int)[:9]


async def patient_invited(cli, staff, trial, **extra):
    return await cli.post('/api/patients/invite', headers=bearer(staff), json={
        'full_name': 'Asha Rao', 'dob': '1990-04-02', 'phone': mobile(), 'trial_id': trial['id'], **extra})


def test_the_sponsor_never_gets_who_the_patient_is(codes, mail):
    async def flow():
        async with client() as cli:
            sponsor, site = await join(cli, codes), await hospital(cli, codes, role='PI')
            trial = await trial_of(cli, site, sponsor=sponsor['user']['organization'])
            phone, email, pid = mobile(), address(), str(uuid.uuid4())
            await server.db.patients.insert_one({
                'id': pid, 'trial_id': trial['id'], 'pi_id': site['user']['id'], 'full_name': 'Asha Rao', 'phone': phone,
                'email': email, 'dob': '1990-04-02', 'subject_id': 'S-001', 'status': 'active', 'created_at': server.now()})
            for path in (f'/api/patients/{pid}', '/api/patients'):
                r = await cli.get(path, headers=bearer(sponsor))
                assert r.status_code == 200, r.text
                assert 'S-001' in r.text
                for private in ('Asha', phone, email, '1990-04-02'):
                    assert private not in r.text, (path, private)
            own = await cli.get(f'/api/patients/{pid}', headers=bearer(site))
            assert own.json()['full_name'] == 'Asha Rao' and own.json()['phone'] == phone
    run(flow())


def test_a_typed_department_gets_an_answer(codes):
    async def flow():
        async with client() as cli:
            admin = await platform_admin(cli)
            for decision, body in (('approve', {}), ('reject', {'reason': 'Not a department'})):
                word = 'Dept ' + ''.join(chr(97 + int(c, 16)) for c in uuid.uuid4().hex[:8])
                pi = await join(cli, codes, role='site', profile={
                    'designation': 'Lead', 'orgAddress': 'Hyderabad', 'hospitalType': 'Private', 'role': 'PI',
                    'department': word, 'department_is_custom': True})
                sub = await server.db.master_data_submissions.find_one({'submittedById': pi['user']['id']})
                assert sub, 'the typed department is waiting for the admin'
                r = await cli.post(f"/api/admin/master-data/submissions/{sub['id']}/{decision}", headers=bearer(admin), json=body)
                assert r.status_code == 200, r.text
                told = await server.db.notifications.find_one({'user_id': pi['user']['id'], 'kind': 'master_data'})
                assert told and word in told['body']
    run(flow())


def test_a_coordinator_invited_by_a_pi_works_with_that_pi(codes, mail):
    async def flow():
        async with client() as cli:
            pi, email = await hospital(cli, codes, role='PI'), address()
            assert pi['user']['role'] == 'pi'
            code = (await invite(cli, pi, email)).json()['token']
            crc = await join(cli, codes, code, email=email)
            assert (await server.db.users.find_one({'id': crc['user']['id']}))['supervising_pi_id'] == pi['user']['id']
    run(flow())


def test_nobody_is_invited_who_could_never_join(codes, mail):
    async def flow():
        async with client() as cli:
            boss, other = await hospital(cli, codes), await join(cli, codes)
            assert (await invite(cli, boss, other['user']['email'])).status_code == 409
            assert (await invite(cli, boss, address(), phone=other['user']['phone'])).status_code == 409
            assert mail == []
            # A patient who already takes part, and staff, are not invited to the trial as a patient.
            pi = await hospital(cli, codes, role='PI')
            trial, phone = await trial_of(cli, pi), mobile()
            await server.db.patients.insert_one({
                'id': str(uuid.uuid4()), 'trial_id': trial['id'], 'pi_id': pi['user']['id'], 'full_name': 'Asha Rao',
                'phone': phone, 'subject_id': 'S-002', 'status': 'active', 'created_at': server.now()})
            r = await patient_invited(cli, pi, trial, phone=phone)
            assert r.status_code == 409 and 'already enrolled' in r.json()['detail']
            assert (await patient_invited(cli, pi, trial, phone=other['user']['phone'])).status_code == 409
            assert (await patient_invited(cli, pi, trial)).status_code == 200
            assert (await patient_invited(cli, pi, trial, dob='2090-01-01')).status_code == 400
    run(flow())


def test_invitations_of_a_removed_administrator_stop(codes, mail):
    async def flow():
        async with client() as cli:
            boss, email = await hospital(cli, codes), address()
            org = await org_of(boss)
            second = await join(cli, codes, (await invite(cli, boss, email)).json()['token'], email=email)
            await cli.post(f"/api/org/{org['id']}/members/{second['user']['id']}/make-admin", headers=bearer(boss))
            sent = await invite(cli, second, address())
            assert sent.status_code == 200, sent.text
            assert (await cli.get(f"/api/invitations/{sent.json()['token']}")).json()['status'] == 'pending'
            await cli.delete(f"/api/org/{org['id']}/members/{second['user']['id']}", headers=bearer(boss))
            after = await cli.get(f"/api/invitations/{sent.json()['token']}")
            assert after.status_code != 200 or after.json()['status'] == 'cancelled'
    run(flow())


def test_invitation_codes_stay_out_of_the_server_log(codes, mail, caplog):
    async def flow():
        async with client() as cli:
            boss = await hospital(cli, codes)
            caplog.clear()
            with caplog.at_level(logging.INFO):
                sent = (await invite(cli, boss, address())).json()
                await cli.post(f"/api/invitations/{sent['id']}/resend", headers=bearer(boss))
            assert sent['token'] not in ' '.join(r.getMessage() for r in caplog.records if r.name != 'httpx')
    run(flow())
    # The web server's own list of requests.
    out, access = io.StringIO(), logging.getLogger('uvicorn.access')
    handler = logging.StreamHandler(out)
    assert any(isinstance(f, LinkCodeFilter) for f in access.filters)
    access.addHandler(handler)
    try:
        for path in ('/api/invitations/ABCD-EFGH-JKLM', '/api/conversations/join/secretcode?x=1', '/api/trials/abc'):
            access.warning('%s - "%s %s HTTP/%s" %d', '1.2.3.4:5', 'GET', path, '1.1', 200)
    finally:
        access.removeHandler(handler)
    assert 'ABCD' not in out.getvalue() and 'secretcode' not in out.getvalue()
    assert '/api/invitations/***' in out.getvalue() and '/api/trials/abc' in out.getvalue()


def test_the_answer_to_a_locked_out_person_goes_to_their_mailbox(codes, monkeypatch):
    sent = []

    async def capture(to, title, body):
        sent.append((to, body))
        return {'sent': True}
    import notify_service
    monkeypatch.setattr(notify_service, 'send_email', capture)

    async def flow():
        async with client() as cli:
            admin, who = await platform_admin(cli), await join(cli, codes)
            ticket = {'id': str(uuid.uuid4()), 'ticket_id': '#TKT-1', 'user_id': who['user']['id'], 'status': 'Open',
                      'registered_email': who['user']['email'], 'source': 'Pre-login', 'created_at': server.now()}
            await server.db.support_tickets.insert_one(dict(ticket))
            r = await cli.post(f"/api/admin/tickets/{ticket['id']}/notes", headers=bearer(admin), json={'text': 'Your account is open again'})
            assert r.status_code == 200, r.text
            assert (who['user']['email'], 'Your account is open again') in sent
    run(flow())


def test_one_organization_however_its_name_is_typed(codes):
    async def flow():
        async with client() as cli:
            name = f'Asha Care {uuid.uuid4().hex[:6]}'
            await join(cli, codes, organization=name)
            for typed in (f'{name}.', name.replace('Asha', 'As\u200bha'), f'  {name.upper()} ', name.replace(' ', '\u00a0')):
                assert (await server.find_organization_by_name(typed) or {}).get('name') == name, repr(typed)
    run(flow())


def test_the_admin_invites_only_what_can_work_and_members_are_staff(codes, mail):
    async def flow():
        async with client() as cli:
            admin, boss = await platform_admin(cli), await hospital(cli, codes)
            org = boss['user']['organization']
            ask = lambda **body: cli.post('/api/admin/invitations', headers=bearer(admin),  # noqa: E731
                                          json={'email': address(), 'organization': org, 'role': 'crc', **body})
            assert (await ask(role='admin')).status_code == 400
            assert (await ask(phone='12')).status_code == 400
            assert (await ask(role='sponsor')).status_code == 400    # a hospital has no sponsor staff
            assert (await ask()).status_code == 200
            await server.db.users.insert_one({'id': str(uuid.uuid4()), 'email': address(), 'role': 'patient', 'phone': '',
                                              'full_name': 'Asha Rao', 'organization': org, 'created_at': server.now()})
            members = (await cli.get(f"/api/org/{(await org_of(boss))['id']}/members", headers=bearer(boss))).json()
            assert {m['role'] for m in members} <= {'site', 'pi', 'crc'}, members
    run(flow())


def test_the_patients_form_opens_filled_in_only_while_the_code_works(codes, mail):
    async def flow():
        async with client() as cli:
            pi = await hospital(cli, codes, role='PI')
            sent = await patient_invited(cli, pi, await trial_of(cli, pi), gender='Female')
            assert sent.status_code == 200, sent.text
            seen = (await cli.get(f"/api/invitations/{sent.json()['token']}")).json()
            assert (seen['full_name'], seen['phone'], seen['dob'], seen['gender']) == (
                'Asha Rao', sent.json()['phone'], '1990-04-02', 'Female')
            await server.db.invitations.update_one({'id': sent.json()['id']}, {'$set': {'status': 'cancelled'}})
            after = await cli.get(f"/api/invitations/{sent.json()['token']}")
            assert after.json()['full_name'] == '' and '1990-04-02' not in after.text and sent.json()['phone'] not in after.text
    run(flow())


def test_a_patient_with_an_account_is_told_to_sign_in_for_another_trial(codes, mail):
    async def flow():
        async with client() as cli:
            pi = await hospital(cli, codes, role='PI')
            trial, phone = await trial_of(cli, pi), mobile()
            new = (await patient_invited(cli, pi, trial, phone=phone)).json()
            assert (await cli.get(f"/api/invitations/{new['token']}")).json()['has_account'] is False
            await server.db.invitations.update_one({'id': new['id']}, {'$set': {'status': 'cancelled'}})
            me = {'id': str(uuid.uuid4()), 'role': 'patient', 'phone': phone, 'full_name': 'Asha Rao', 'status': 'Active'}
            await server.db.users.insert_one(dict(me))
            again = await patient_invited(cli, pi, trial, phone=phone)
            assert again.status_code == 200, again.text
            link = f"/api/invitations/{again.json()['token']}"
            assert (await cli.get(link)).json()['has_account'] is True
            told = await server.db.notifications.find({'user_id': me['id']}).to_list(5)
            assert [n['title'] for n in told] == ['Invited to another study']
            await server.db.invitations.update_one({'id': again.json()['id']}, {'$set': {'status': 'cancelled'}})
            assert (await cli.get(link)).json()['has_account'] is False
    run(flow())


def test_a_patient_gets_the_code_by_sms(codes, mail, monkeypatch):
    texts, fail = [], []

    def text(phone, code, organization=''):
        if fail:
            raise server.otp_service.OTPDeliveryError('down')
        texts.append((phone, code, organization))
    monkeypatch.setattr(server.otp_service, 'send_invitation_sms', text)

    async def flow():
        async with client() as cli:
            pi = await hospital(cli, codes, role='PI')
            trial, ask = await trial_of(cli, pi), '/api/patients/invite/check-availability'
            # Not set up: nothing is sent and the person who invites is told so.
            first = (await patient_invited(cli, pi, trial)).json()
            assert first['sms_sent'] is False and not texts and first['token']
            assert (await cli.get(ask, headers=bearer(pi), params={'trial_id': trial['id']})).json()['sms'] is False
            monkeypatch.setenv('MSG91_AUTHKEY', 'x')
            monkeypatch.setenv('MSG91_INVITE_TEMPLATE_ID', 'x')
            assert (await cli.get(ask, headers=bearer(pi), params={'trial_id': trial['id']})).json()['sms'] is True
            phone = mobile()
            sent = (await patient_invited(cli, pi, trial, phone=phone)).json()
            assert sent['sms_sent'] is True
            assert texts == [(phone, sent['token'], pi['user']['organization'])]
            # Sent again on request, but never more than 3 a day to one phone.
            again = [(await cli.post(f"/api/invitations/{sent['id']}/resend", headers=bearer(pi))).json()['sms_sent'] for _ in range(3)]
            assert again == [True, True, False] and len(texts) == 3
            # The provider is down: the invitation stays, with its code.
            fail.append(1)
            kept = await patient_invited(cli, pi, trial)
            assert kept.status_code == 200 and kept.json()['sms_sent'] is False
            assert await server.db.invitations.find_one({'id': kept.json()['id'], 'status': 'pending'})
    run(flow())


def test_staff_get_the_code_by_email_never_by_sms(codes, mail, monkeypatch):
    texts = []
    monkeypatch.setattr(server.otp_service, 'send_invitation_sms', lambda *a, **k: texts.append(a))
    monkeypatch.setenv('MSG91_AUTHKEY', 'x')
    monkeypatch.setenv('MSG91_INVITE_TEMPLATE_ID', 'x')

    async def flow():
        async with client() as cli:
            admin, boss = await platform_admin(cli), await hospital(cli, codes)
            org, email = boss['user']['organization'], address()
            ask = lambda **body: cli.post('/api/admin/invitations', headers=bearer(admin),  # noqa: E731
                                          json={'organization': org, 'role': 'crc', **body})
            refused = await ask(phone=mobile())
            assert refused.status_code == 400 and 'Email is required' in refused.json()['detail'], refused.text
            member = await cli.post('/api/invitations', headers=bearer(boss), json={'phone': mobile(), 'role': 'crc'})
            assert member.status_code in (400, 403), member.text
            sent = await ask(email=email, phone=mobile())
            assert sent.status_code == 200, sent.text
            again = await cli.post(f"/api/admin/invitations/{sent.json()['id']}/resend", headers=bearer(admin))
            assert again.status_code == 200 and not texts
    run(flow())


def test_the_invitation_link_opens_a_page_that_opens_the_app(monkeypatch):
    for name in ('PUBLIC_APP_URL', 'RENDER_EXTERNAL_URL'):
        monkeypatch.delenv(name, raising=False)
    assert server._invite_link('MTB-1234-ABCD') == 'mytrialboard://invite/MTB-1234-ABCD'
    monkeypatch.setenv('RENDER_EXTERNAL_URL', 'https://api.example.com/')
    link = server._invite_link('MTB-1234-ABCD')
    assert link == 'https://api.example.com/api/open/invite#MTB-1234-ABCD'
    # The email shows the code alone, whatever the address looks like.
    text = server.otp_service.build_invitation_email(link)[1]
    assert '\nMTB-1234-ABCD\n' in text and 'invite#' not in text

    async def flow():
        async with client() as cli:
            page = await cli.get('/api/open/invite')
            assert page.status_code == 200 and page.headers['content-type'].startswith('text/html')
            assert 'mytrialboard://invite/' in page.text and 'no-store' in page.headers['cache-control']
    run(flow())


def test_what_the_invitation_sms_sends(monkeypatch):
    calls = []

    class Reply:
        status_code, kind = 200, 'success'

        def json(self):
            return {'type': self.kind, 'message': 'id'}
    monkeypatch.setenv('MSG91_AUTHKEY', 'key')
    monkeypatch.setenv('MSG91_INVITE_TEMPLATE_ID', 'invite')
    monkeypatch.setattr(server.otp_service.requests, 'post', lambda url, **kw: calls.append((url, kw)) or Reply())
    server.otp_service.send_invitation_sms('+919876543210', 'MTB-1234-ABCD', 'Apollo Hospitals and Research Centre Hyderabad')
    url, kw = calls[0]
    assert url == 'https://control.msg91.com/api/v5/flow' and kw['json']['template_id'] == 'invite'
    assert kw['json']['recipients'] == [{'mobiles': '919876543210', 'org': 'Apollo Hospitals and Research', 'code': 'MTB-1234-ABCD'}]
    monkeypatch.setattr(Reply, 'kind', 'error')
    try:
        server.otp_service.send_invitation_sms('+919876543210', 'MTB-1234-ABCD')
        raise AssertionError('a refusal must be reported')
    except server.otp_service.OTPDeliveryError:
        pass


def test_the_medicine_reminder_question_is_gone():
    async def flow():
        async with client() as cli:
            await server.db.faq.update_one({'q': 'How are medication reminders set?'}, {'$set': {'a': 'old', 'order': 5}}, upsert=True)
            assert not [x for x in (await cli.get('/api/faq')).json() if 'medication' in x['q']]
    run(flow())


def test_smo_staff_work_at_several_hospitals_or_at_the_office(codes, mail):
    async def flow():
        async with client() as cli:
            boss = await hospital(cli, codes)
            org = await org_of(boss)
            oid = org['id']
            await server.db.organizations.update_one({'id': oid}, {'$set': {'type': 'smo'}})
            for name in ('Apollo', 'Yashoda', 'Care'):
                assert (await cli.post(f'/api/org/{oid}/sites', headers=bearer(boss), json={'name': name})).status_code == 200
            for wrong in ([], ['Elsewhere'], ['Apollo', 'SMO office']):
                assert (await invite(cli, boss, address(), sites=wrong)).status_code == 400, wrong
            email = address()
            sent = await invite(cli, boss, email, sites=['Apollo', 'Yashoda', 'Apollo'])
            assert sent.status_code == 200 and sent.json()['site'] == 'Apollo, Yashoda'
            crc = await join(cli, codes, sent.json()['token'], email=email)
            pi_mail = address()
            pi = await join(cli, codes, (await invite(cli, boss, pi_mail, role='pi', sites=['Apollo'])).json()['token'], email=pi_mail)

            async def row(who):
                rows = (await cli.get(f'/api/org/{oid}/members', headers=bearer(boss))).json()
                return next(m for m in rows if m['id'] == who['user']['id'])
            assert (await row(crc))['sites'] == ['Apollo', 'Yashoda']

            # the coordinator covers two hospitals; this patient is seen where the PI works
            trial = await trial_of(cli, pi)
            await server.db.patients.insert_one({'id': str(uuid.uuid4()), 'trial_id': trial['id'], 'pi_id': pi['user']['id'],
                                                 'crc_id': crc['user']['id'], 'full_name': 'Asha Rao', 'status': 'active'})
            listed = (await cli.get(f'/api/org/{oid}/trials', headers=bearer(boss))).json()
            assert next(t for t in listed if t['id'] == trial['id'])['sites'] == ['Apollo']

            change = f"/api/org/{oid}/members/{crc['user']['id']}/assign-site"
            assert (await cli.post(change, headers=bearer(boss), json={'sites': ['SMO office']})).status_code == 200
            assert (await row(crc))['site'] == 'SMO office'
            assert (await cli.post(change, headers=bearer(boss), json={'sites': []})).status_code == 400
            assert (await cli.post(change, headers=bearer(boss), json={'site': 'Care'})).status_code == 200    # an older app
            assert (await row(crc))['site'] == 'Care' and (await row(crc))['sites'] == []
    run(flow())
