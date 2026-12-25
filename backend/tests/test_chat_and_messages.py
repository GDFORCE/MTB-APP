"""Chat and messages (whole-app check, nos. 12, 32, 38, 48): shared files, message alerts, admin messages on phones, the
group link."""
import sys
import uuid
from datetime import timedelta
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import server  # noqa: E402  (first: admin_routes is loaded from inside it)
import admin_routes  # noqa: E402
import notify_service  # noqa: E402
import push_service  # noqa: E402
from test_access_fixes import bearer, hospital, invite, join, mail, trial_of  # noqa: E402,F401
from test_registration_fixes import client, codes, run  # noqa: E402,F401

db = server.db


@pytest.fixture
def phones(monkeypatch):
    """Expo's side: what was sent, and the tokens it refuses."""
    class Phones:
        sent, dead, down = [], set(), set()
    Phones.sent, Phones.dead, Phones.down = [], set(), set()

    def post(messages, timeout):
        Phones.sent += messages
        return [{'status': 'error', 'details': {'error': 'DeviceNotRegistered'}} if m['to'] in Phones.dead else
                {'status': 'error', 'message': 'busy'} if m['to'] in Phones.down else {'status': 'ok'} for m in messages]
    monkeypatch.setenv('PUSH_SEND', '1')
    monkeypatch.setattr(push_service, '_post', post)
    return Phones


async def phone(user_id, zone='Asia/Kolkata'):
    token = f'ExponentPushToken[{uuid.uuid4().hex}]'
    await db.push_tokens.insert_one({'user_id': user_id, 'token': token, 'platform': 'android'})
    await db.users.update_one({'id': user_id}, {'$set': {'timezone': zone}})
    return token


async def people(n):
    ids = [str(uuid.uuid4()) for _ in range(n)]
    org = f'Broadcast {uuid.uuid4().hex[:8]}'
    await db.users.insert_many([{'id': i, 'full_name': 'P', 'email': f'{i}@example.com', 'role': 'crc', 'organization': org,
                                 'status': 'Active'} for i in ids])
    return ids


async def send(monkeypatch, ids, **extra):
    async def who(target):
        return ids
    monkeypatch.setattr(admin_routes, '_resolve_recipient_ids', who)
    admin = {'id': 'admin-x', 'full_name': 'MTB admin', 'role': 'admin'}
    doc = await admin_routes.create_broadcast(admin_routes.BroadcastIn(
        **{'subject': 'App closed tonight', 'body': 'From 10 to 11 pm.', **extra}), admin=admin)
    while admin_routes._ringing:
        await server.asyncio.sleep(0.02)
    return doc


async def log(doc):
    rows = await db.notification_deliveries.find({'broadcast_id': doc['id']}, {'_id': 0}).to_list(None)
    return {r['recipient']: r for r in rows}


@pytest.mark.parametrize('kind', ['general', 'urgent'])
def test_an_admin_message_rings_at_night_and_the_list_says_what_happened(phones, monkeypatch, kind):
    async def flow():
        ok, two, off, none, gone, busy = ids = await people(6)
        # every zone: somewhere it is night now, and nobody waits for the morning
        tokens = {i: await phone(i, z) for i, z in zip((ok, two, off, gone, busy), ('Asia/Kolkata', 'America/New_York',
                                                                                 'Asia/Kolkata', 'Asia/Tokyo', 'UTC'))}
        second = await phone(two, 'Pacific/Auckland')
        monkeypatch.setattr(notify_service, 'in_quiet_hours', lambda local: True)
        await db.preferences.insert_one({'user_id': off, 'notifications_push': False})
        phones.dead.add(tokens[gone]); phones.down.add(tokens[busy])
        doc = await send(monkeypatch, ids, type=kind)
        rows = await log(doc)
        assert {i: (rows[i]['channel'], rows[i]['status']) for i in ids} == {
            ok: ('Push', 'Delivered'), two: ('Push', 'Delivered'), off: ('In-app', 'Delivered'),
            none: ('In-app', 'Delivered'), gone: ('Push', 'Failed'), busy: ('Push', 'Failed')}
        assert rows[busy]['error'] == 'busy' and 'no longer on this phone' in rows[gone]['error']
        assert sorted(m['to'] for m in phones.sent) == sorted([tokens[ok], tokens[two], second, tokens[gone], tokens[busy]])
        first = phones.sent[0]
        assert (first['title'], first['body'], first['channelId']) == (
            'App closed tonight', 'Open the app to read it.', 'urgent' if kind == 'urgent' else 'default')
        assert first['data']['route'] == '/(app)/notifications'
        assert await db.notifications.count_documents({'broadcast_id': doc['id']}) == 6
        assert not await db.push_tokens.find_one({'token': tokens[gone]})

        # nobody rings twice; Retry rings only the phone that failed
        phones.sent.clear()
        assert await admin_routes.ring_broadcasts(doc['id']) == 0 and not phones.sent
        phones.down.clear()
        await admin_routes.admin_retry_notification(rows[busy]['id'], admin={'id': 'a', 'full_name': 'A', 'role': 'admin'})
        while admin_routes._ringing:
            await server.asyncio.sleep(0.02)
        assert [m['to'] for m in phones.sent] == [tokens[busy]] and (await log(doc))[busy]['status'] == 'Delivered'
    run(flow())


def test_the_system_switch_stops_a_normal_message_but_not_an_urgent_one(phones, monkeypatch):
    async def flow():
        ids = await people(1)
        await phone(ids[0])
        await db.preferences.insert_one({'user_id': ids[0], 'system_notifs': False})
        assert (await log(await send(monkeypatch, ids)))[ids[0]]['channel'] == 'In-app' and not phones.sent
        assert (await log(await send(monkeypatch, ids, type='urgent')))[ids[0]]['channel'] == 'Push' and len(phones.sent) == 1
    run(flow())


def test_a_scheduled_message_and_one_a_restart_interrupted_ring_too(phones, monkeypatch):
    async def flow():
        ids = await people(130)
        for i in ids:
            await phone(i)
        soon = server.now() + timedelta(hours=1)
        doc = await send(monkeypatch, ids, scheduleAt=soon.isoformat())
        assert doc['status'] == 'scheduled' and not phones.sent
        await db.broadcast_messages.update_one({'id': doc['id']}, {'$set': {'scheduleAt': server.now()}})
        monkeypatch.setattr(admin_routes, '_ring_soon', lambda _id: None)           # the server stops here
        assert await admin_routes.deliver_due_broadcasts(only_id=doc['id']) == 1 and not phones.sent
        assert {r['status'] for r in (await log(doc)).values()} == {'Pending'}
        assert sorted(await server.asyncio.gather(*[admin_routes.ring_broadcasts(doc['id']) for _ in range(3)])) == [0, 0, 130]
        assert len({m['to'] for m in phones.sent}) == len(phones.sent) == 130
        assert {r['status'] for r in (await log(doc)).values()} == {'Delivered'}
    run(flow())


def test_shared_files_open_and_the_alert_leads_to_the_chat(codes, mail, monkeypatch):
    async def flow():
        told = []

        async def deliver(_db, uid, **notice):
            told.append((uid, notice['route'], notice['params']))
        monkeypatch.setattr(notify_service, 'deliver', deliver)
        monkeypatch.setenv('RENDER_EXTERNAL_URL', 'https://api.example.com')
        monkeypatch.delenv('PUBLIC_APP_URL', raising=False)
        async with client() as cli:
            pi = await hospital(cli, codes, role='PI')
            email = f'{uuid.uuid4().hex[:8]}@example.com'
            assert (await invite(cli, pi, email)).status_code == 200
            crc = await join(cli, codes, (await db.invitations.find_one({'email': email}))['token'], email=email)
            uid = crc['user']['id']
            cid = str(uuid.uuid4())
            await db.conversations.insert_one({
                'id': cid, 'is_group': True, 'title': 'Ward team', 'participant_ids': [pi['user']['id'], uid],
                'admin_ids': [pi['user']['id']], 'created_by': pi['user']['id'], 'created_at': server.now(), 'updated_at': server.now()})
            conv = await db.conversations.find_one({'id': cid}, {'_id': 0})
            msg = {'id': str(uuid.uuid4()), 'conversation_id': cid, 'sender_id': pi['user']['id'], 'content': '', 'type': 'file',
                   'created_at': server.now(), 'attachment': {'file_id': 'f1', 'name': 'lab.pdf', 'size': 9, 'content_type': 'application/pdf'}}
            await db.messages.insert_one(dict(msg))
            r = await cli.get(f'/api/conversations/{cid}/files', headers=bearer(crc))
            assert r.status_code == 200 and [f['name'] for f in r.json()] == ['lab.pdf'], r.text
            await db.files.insert_one({'id': 'f1' + cid, 'owner_id': uid, 'name': 'lab.pdf', 'key': 'secret-key',
                                       'scope': {'type': 'conversation', 'id': cid}, 'created_at': server.now()})
            r = await cli.get('/api/files', headers=bearer(crc), params={'scope_type': 'conversation', 'scope_id': cid})
            assert r.status_code in (200, 400) and 'secret-key' not in r.text, r.text

            await server.push_chat_message(conv, msg)
            assert told == [(uid, '/(app)/chat', {'conversationId': cid})]

            link = (await cli.get(f'/api/conversations/{cid}/invite-link', headers=bearer(pi))).json()
            assert link['link'] == f"https://api.example.com/api/open/chat#{link['token']}"
            page = await cli.get('/api/open/chat')
            assert page.status_code == 200 and 'mytrialboard://conversations/join/' in page.text and 'no-store' in page.headers['cache-control']
            assert server._invite_link('ABCD-1234').startswith('https://api.example.com/api/open/invite#')

            # removed: the app tells 403 (no longer in the group) from no internet
            r = await cli.delete(f'/api/conversations/{cid}/members/{uid}', headers=bearer(pi))
            assert r.status_code == 200, r.text
            assert (await cli.get(f'/api/conversations/{cid}', headers=bearer(crc))).status_code == 403
    run(flow())
