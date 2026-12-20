"""Bounded per-device delivery with optional Redis fanout between API processes."""
import asyncio
import json
import logging
from uuid import uuid4


class ChatRealtime:
    def __init__(self):
        self.connections = {}
        self.source = uuid4().hex
        self.redis = None
        self.listener = None
        self.channel = None

    def start(self, url, channel):
        if url:
            from redis.asyncio import Redis

            self.channel = channel
            self.redis = Redis.from_url(url, socket_connect_timeout=2, socket_timeout=3)
            self.listener = asyncio.create_task(self._listen())

    async def stop(self):
        if self.listener:
            self.listener.cancel()
            await asyncio.gather(self.listener, return_exceptions=True)
            await self.redis.aclose()
            self.listener = self.redis = None

    def connect(self, user_id):
        queue = asyncio.Queue(maxsize=64)
        self.connections.setdefault(user_id, set()).add(queue)
        return queue

    def disconnect(self, user_id, queue):
        devices = self.connections[user_id]
        devices.discard(queue)
        if not devices:
            del self.connections[user_id]
            return True
        return False

    def _deliver(self, recipients, wire):
        for user_id in recipients:
            for queue in self.connections.get(user_id, ()):
                if queue.full():
                    while not queue.empty():
                        queue.get_nowait()
                    queue.put_nowait('{"type":"sync"}')
                queue.put_nowait(wire)

    async def send(self, user_id, payload):
        await self.broadcast([user_id], payload)

    async def broadcast(self, recipients, payload):
        recipients = list(recipients)
        wire = json.dumps(payload, default=str)
        self._deliver(recipients, wire)
        if self.redis and recipients:
            try:
                await asyncio.wait_for(
                    self.redis.publish(self.channel, json.dumps([self.source, recipients, wire])), timeout=2)
            except Exception:
                logging.warning('Chat relay publish failed. Messages remain available through HTTP.')

    async def _listen(self):
        while True:
            try:
                async with self.redis.pubsub() as subscription:
                    await subscription.subscribe(self.channel)
                    while True:
                        event = await subscription.get_message(timeout=1)
                        if event is None:
                            continue
                        if event['type'] == 'subscribe':
                            self._deliver(self.connections, '{"type":"sync"}')
                        elif event['type'] == 'message':
                            source, recipients, wire = json.loads(event['data'])
                            if source != self.source:
                                self._deliver(recipients, wire)
            except Exception:
                logging.warning('Chat relay disconnected. Retrying subscription.')
                await asyncio.sleep(2)

    async def write_socket(self, websocket, queue):
        while True:
            wire = await queue.get()
            try:
                await asyncio.wait_for(websocket.send_text(wire), timeout=5)
            except Exception:
                try:
                    await asyncio.wait_for(websocket.close(code=1013), timeout=2)
                except Exception:
                    pass
                return
