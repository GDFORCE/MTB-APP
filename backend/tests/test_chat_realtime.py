import asyncio
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))

from chat_realtime import ChatRealtime


def test_fanout_across_ten_thousand_conversations_and_multiple_devices():
    async def exercise():
        relay = ChatRealtime()
        users = [f'user-{index}' for index in range(10_000)]
        devices = [relay.connect(user) for user in users]
        second_device = relay.connect(users[0])
        await asyncio.gather(*[
            relay.broadcast([user], {'type': 'message', 'conversation_id': f'chat-{index}'})
            for index, user in enumerate(users)
        ])
        for index, queue in enumerate(devices):
            assert json.loads(queue.get_nowait())['conversation_id'] == f'chat-{index}'
            assert queue.empty()
        assert json.loads(second_device.get_nowait())['conversation_id'] == 'chat-0'

        assert not relay.disconnect(users[0], second_device)
        await relay.send(users[0], {'type': 'read'})
        assert json.loads(devices[0].get_nowait())['type'] == 'read'
        for index, user in enumerate(users):
            assert relay.disconnect(user, devices[index])
        assert not relay.connections

    asyncio.run(exercise())


def test_slow_connection_asks_to_resync_without_blocking_other_devices():
    async def exercise():
        relay = ChatRealtime()
        slow = relay.connect('user')
        normal = relay.connect('user')
        for index in range(100):
            await relay.send('user', {'type': 'message', 'index': index})
            assert json.loads(normal.get_nowait())['index'] == index
        assert json.loads(slow.get_nowait())['type'] == 'sync'
        assert slow.qsize() < slow.maxsize

    asyncio.run(exercise())
