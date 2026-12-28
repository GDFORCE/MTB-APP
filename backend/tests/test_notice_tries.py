"""A visit reminder that does not reach the phone (2026-12-28, screens 274 and 309): tried again while it is of use, never sent
twice when it may have arrived, one alert for MTB with a number only, closed by itself. The PI and CRC are not told."""
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import requests

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
sys.path.insert(0, str(Path(__file__).resolve().parent))

import notice_tries as nt  # noqa: E402
import notify_service as ns  # noqa: E402
import push_service as ps  # noqa: E402
import server  # noqa: E402
from test_archived_and_site_numbers import org, patient, someone, trial  # noqa: E402
from test_registration_fixes import run  # noqa: E402
from test_twenty_screen_changes import call  # noqa: E402

db = server.db
NOON = datetime.now(timezone.utc).replace(hour=12, minute=0, second=0, microsecond=0)
DOWN = requests.ConnectionError("no route")


async def world(phone=True, **prefs):
    care = await org("Care", "site")
    await db.organizations.update_one({"id": care["id"]}, {"$set": {"contact": "040 1234"}})
    pi, crc, him = await someone("pi", care, "Pi"), await someone("crc", care, "Crc"), await someone("patient", care, "Him")
    p = await patient(await trial(pi), pi, crc=crc, subject_id="1001", user_id=him["id"])
    if phone:
        await db.push_tokens.insert_one({"user_id": him["id"], "token": f"ExponentPushToken[{him['id']}]"})
    if prefs:
        await db.preferences.insert_one({"user_id": him["id"], **prefs})
    return pi, crc, him, p


async def remind(him, p, key, at=NOON, day=None):
    return await ns.deliver_notice(db, {"kind": "P4", "key": f"{p['id']}:{key}", "title": "Visit today", "body": "x", "visit": "Visit 4",
                                        "day": (day or at.date()).isoformat()}, him["id"], at=at, extra={"patient_id": p["id"], "trial_id": p["trial_id"]})


async def alert(p):
    return await db.system_alerts.find_one({"key": f"reminder:{p['id']}", "status": "open"})


def push(monkeypatch, answer):
    sent = []

    def post(messages, _timeout):
        sent.extend(messages)
        if isinstance(answer[0], Exception):
            raise answer[0]
        return [{"id": f"T{len(sent)}-{messages[0]['to']}", **answer[0]} for _ in messages]
    monkeypatch.setenv("PUSH_SEND", "1")
    monkeypatch.setattr(ps, "_post", post)
    return sent


def test_a_reminder_that_does_not_arrive(monkeypatch):
    now = [DOWN]
    sent = push(monkeypatch, now)

    async def flow():
        pi, crc, him, p = await world()
        n = await remind(him, p, "a")
        row = lambda: db.notifications.find_one({"id": n["id"]})  # noqa: E731
        assert (await row())["push_pending"] and await alert(p) is None                # a passing trouble: tried again, nobody is told yet
        await ns.flush_pending(db, NOON + timedelta(minutes=5))
        assert len(sent) == 1
        await ns.flush_pending(db, NOON + timedelta(minutes=11))
        assert len(sent) == 2 and await alert(p) is None
        await ns.flush_pending(db, NOON + timedelta(hours=1))
        assert len(sent) == 3 and not (await row())["push_pending"]
        [shown] = [a for a in (await call(await someone("admin", {"name": ""}, "Mtb"), "GET", "/admin/alerts")).json() if a.get("subject") == "1001" and a["status"] == "open"]
        assert shown["description"] == "The reminder for Visit 4 did not reach the phone." and shown["why"] == nt.NO_ANSWER and shown["tries"] == 3
        assert shown["hospital_phone"] == "040 1234" and shown["trial"] and not shown["can_tell"] and "Made Up" not in str(shown)
        assert not await db.notifications.find_one({"user_id": {"$in": [pi["id"], crc["id"]]}})

        # Expo takes the next one: only its receipt says that it arrived, and then the alert closes by itself.
        now[0] = {"status": "ok"}
        m = await remind(him, p, "b")
        ticket = (await db.notifications.find_one({"id": m["id"]}))["push_tickets"][0]["id"]
        assert await nt.check_receipts(db, NOON + timedelta(minutes=5), lambda ids: {}) == 0
        await nt.check_receipts(db, NOON + timedelta(minutes=16), lambda ids: {})
        assert await alert(p)
        await nt.check_receipts(db, NOON + timedelta(minutes=16), lambda ids: {i: {"status": "ok"} for i in ids if i == ticket})
        assert await alert(p) is None

        # Taken, but refused by the phone's own service later: the phone is forgotten and MTB hears why.
        await remind(him, p, "c")
        await nt.check_receipts(db, NOON + timedelta(minutes=16), lambda ids: {i: {"status": "error", "details": {"error": "DeviceNotRegistered"}} for i in ids})
        assert (await alert(p))["why"] == nt.OFF and not await db.push_tokens.find_one({"user_id": him["id"]})
        await remind(him, p, "d")
        assert (await alert(p))["why"] == nt.NO_PHONE and (await alert(p))["count"] == 2      # one alert for the patient
        await db.preferences.insert_one({"user_id": him["id"], "notifications_push": False})
        await remind(him, p, "e")
        assert await alert(p) is None                                                       # the patient wants none: no failure
    run(flow())


def test_not_sent_twice_and_not_after_the_visit(monkeypatch):
    now = [requests.ReadTimeout("slow")]
    sent = push(monkeypatch, now)

    async def flow():
        _, _, him, p = await world()
        await remind(him, p, "a")                    # no answer in time: it may be on the phone
        await ns.flush_pending(db, NOON + timedelta(hours=2))
        assert len(sent) == 1 and await alert(p) is None
        now[0] = DOWN
        await remind(him, p, "b", day=(NOON - timedelta(days=1)).date())
        await ns.flush_pending(db, NOON + timedelta(hours=2))
        assert len(sent) == 2 and (await alert(p))["why"] == nt.NO_ANSWER      # its visit is over: not tried again

        # MTB presses "Try again": only while the visit is still to come, and not twice.
        mtb = await someone("admin", {"name": ""}, "Mtb")
        a = await alert(p)
        r = await call(mtb, "POST", f"/admin/alerts/{a['id']}/again")
        assert r.status_code == 409 and "over" in r.json()["detail"]
        monkeypatch.setattr(ns, "in_quiet_hours", lambda local: False)
        now[0] = {"status": "error", "message": "bad", "details": {"error": "MessageTooBig"}}
        await remind(him, p, "c", at=datetime.now(timezone.utc))
        now[0] = {"status": "ok"}
        a = await alert(p)
        assert a["why"] == nt.REFUSED
        r = await call(mtb, "POST", f"/admin/alerts/{a['id']}/again")
        assert r.status_code == 200, r.text
        assert "on its way" in (await call(mtb, "POST", f"/admin/alerts/{a['id']}/again")).json()["detail"]
    run(flow())


def test_a_mistake_in_our_own_set_up_is_one_alert(monkeypatch):
    push(monkeypatch, [{"status": "error", "details": {"error": "InvalidCredentials"}}])

    async def flow():
        for _ in range(2):
            _, _, him, p = await world()
            await remind(him, p, "a")
            assert await alert(p) is None
        assert (await db.system_alerts.find_one({"key": nt.PUSHES, "status": "open"}))["count"] >= 2
        await db.system_alerts.delete_many({"key": nt.PUSHES})
    run(flow())


def test_an_email_is_tried_again(monkeypatch):
    import otp_service
    now, sent = [DOWN], []

    def send(**more):
        sent.append(more["to_email"])
        if now[0]:
            raise otp_service.OTPDeliveryError("x", whole=True) from now[0]
    monkeypatch.setattr(otp_service, "_send_brevo_email", send)
    monkeypatch.setattr(ns, "email_enabled", lambda: True)

    async def flow():
        pi, *_ = await world()
        await ns.deliver(db, pi["id"], code="S14", title="Protocol read", body="x", at=NOON)
        await ns.try_again(db, NOON + timedelta(minutes=5))
        assert len(sent) == 1
        now[0] = requests.ReadTimeout("slow")
        await ns.try_again(db, NOON + timedelta(minutes=11))
        await ns.try_again(db, NOON + timedelta(hours=3))
        assert len(sent) == 2                        # the second one may have arrived
    run(flow())
