"""Me > Notification Preferences (staff): each switch saved through the app's own request decides what the server sends."""
import sys
import uuid
from datetime import datetime, timezone
from pathlib import Path

import pytest

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import notify_service  # noqa: E402
import otp_service  # noqa: E402
import push_service  # noqa: E402
import server  # noqa: E402
from test_archived_and_site_numbers import get, org, someone  # noqa: E402
from test_registration_fixes import run  # noqa: E402
from test_twenty_screen_changes import call  # noqa: E402

db = server.db
NOON = datetime(2026, 12, 28, 6, 30, tzinfo=timezone.utc)      # 12:00 in India: no quiet hours
NOTICES = {"S2": "overdue visit", "S16": "message", "S8": "patient enrolled", "S1": "summary", "S6": "answer needed", "S10": "safety"}
ALL = set(NOTICES)


@pytest.mark.parametrize("off,on_phone,by_email", [
    (None, ALL, {"S1", "S10"}),
    ("notifications_push", set(), {"S1", "S10"}),
    ("notifications_email", ALL, set()),
    ("visit_push", ALL - {"S2"}, {"S1", "S10"}),
    ("pi_messages", ALL - {"S16"}, {"S1", "S10"}),
    ("trial_updates", ALL - {"S8"}, {"S1", "S10"}),
    ("system_notifs", ALL - {"S1", "S6"}, {"S10"}),           # a safety event goes out whatever kind is off
])
def test_each_switch_does_what_it_says(monkeypatch, off, on_phone, by_email):
    pushed, mailed = [], []
    monkeypatch.setenv("PUSH_SEND", "1")
    monkeypatch.setenv("NOTIFY_EMAIL", "1")
    monkeypatch.setenv("BREVO_API_KEY", "made-up")
    monkeypatch.setenv("BREVO_FROM_EMAIL", "noreply@example.org")
    monkeypatch.setattr(push_service, "_post", lambda msgs, timeout: pushed.extend(msgs) or [{"status": "ok"} for _ in msgs])
    monkeypatch.setattr(otp_service, "_send_brevo_email", lambda **kw: mailed.append(kw["subject"]) or "id")

    async def flow():
        crc = await someone("crc", await org("Care", "site"), "Crc")
        await db.users.update_one({"id": crc["id"]}, {"$set": {"timezone": "Asia/Kolkata"}})
        await db.push_tokens.insert_one({"user_id": crc["id"], "token": f"ExponentPushToken[{uuid.uuid4().hex}]"})
        if off:
            assert (await get(crc, "/preferences"))[off] is True
            assert (await call(crc, "PATCH", "/preferences", json={off: False})).status_code == 200
            assert (await get(crc, "/preferences"))[off] is False           # still off when the page is opened again

        async def send():
            pushed.clear(), mailed.clear()
            for code in NOTICES:
                await notify_service.deliver(db, crc["id"], code=code, title=code, body="b", at=NOON, urgent=code == "S10")
            return {m["data"]["code"] for m in pushed}, set(mailed)
        assert await send() == (on_phone, by_email)
        assert await db.notifications.count_documents({"user_id": crc["id"]}) == len(NOTICES)   # the bell keeps them all
        if off:
            await call(crc, "PATCH", "/preferences", json={off: True})
            assert await send() == (ALL, {"S1", "S10"})
    run(flow())
