"""Notifications for the protocol-brief setup (2026-12-21, docs/notifications-plan-2026-12-21.md): what is planned
for patients and staff (brief_notices), how it is delivered (notify_service: dedupe, quiet hours, push preferences,
held pushes) and the Expo push client (push_service). No database, no network."""

import asyncio
import sys
from datetime import date, datetime, timezone
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
import brief_notices as bn
import notify_service as ns
import push_service as ps

TODAY = date(2026, 12, 21)   # a Monday

BRIEF = {
    "inputs": [{"id": "response", "type": "choice", "stage": "V3", "choices": ["yes", "no"]},
               {"id": "resume_date", "type": "date", "stage": "any"},
               {"id": "e1_date", "type": "date", "stage": "any"}],
    "events": [{"id": "E1", "name": "Dose hold", "inputs": ["e1_date", "resume_date"]}],
    "visits": [{"id": "V1", "name": "Screening", "mode": "onsite"},
               {"id": "V2", "name": "Baseline", "mode": "onsite", "note": "Fast for 8 hours before the visit"},
               {"id": "V3", "name": "Week 4", "mode": "onsite"},
               {"id": "V4", "name": "Phone follow-up", "mode": "telephone"},
               {"id": "V5", "name": "Week 12", "mode": "onsite"}],
}
PATIENT = {"id": "p1", "subject_id": "1003", "full_name": "Asha Rao", "user_id": "u-pat", "pi_id": "u-pi",
           "crc_id": "u-crc", "trial_id": "t1", "brief": {"record": {"inputs": {}, "visits": {}}}}


def v(vid, status, day, earliest=None, latest=None, n=1, activities=None):
    return {"visit": vid, "n": n, "name": next(x["name"] for x in BRIEF["visits"] if x["id"] == vid), "status": status,
            "date": day, "earliest": earliest, "latest": latest, "activities": activities or []}


def result(*visits, pending=None, ended=None):
    return {"asOf": TODAY.isoformat(), "visits": list(visits), "ended": ended, "pending": pending or [], "askedAt": {}}


def plan(res, hour=10, state=None, patient=PATIENT):
    return bn.plan_patient(BRIEF, res, patient, today=TODAY, patient_hour=hour, state=state)


def codes(notices):
    return sorted((n["kind"], n["to"]) for n in notices)


# ------------------------------------------------------------------------------------------------
# Patient visit notices

def test_week_before_day_before_and_same_day():
    out, _, _ = plan(result(v("V2", "planned", "2026-12-28"), v("V3", "planned", "2026-12-22"),
                            v("V5", "planned", "2026-12-21")), hour=10)
    assert ("P2", "patient") in codes(out)                              # 7 days before
    assert not any(n["kind"] == "P3" for n in out)                      # day before only from 18:00
    assert ("P4", "patient") in codes(out)                              # morning of the visit
    evening, _, _ = plan(result(v("V3", "planned", "2026-12-22", activities=["blood test"])), hour=18)
    p3 = next(n for n in evening if n["kind"] == "P3")
    assert p3["title"] == "Visit tomorrow" and "blood test" in p3["body"]
    assert "blood test" not in p3["push_body"]                          # the lock screen never lists what happens
    assert any(n["kind"] == "P11" for n in evening)                     # preparation, in-app


def test_phone_visit_wording_never_asks_to_travel():
    out, _, _ = plan(result(v("V4", "planned", "2026-12-22")), hour=19)
    n = next(x for x in out if x["kind"] == "P5")
    assert n["title"] == "Study call tomorrow" and "contact you" in n["body"]


def test_window_open_last_day_and_record_outcome():
    out, _, _ = plan(result(v("V3", "planned", "2026-12-23", earliest="2026-12-21", latest="2026-12-25"),
                            v("V5", "planned", "2026-12-19", earliest="2026-12-17", latest="2026-12-21")))
    c = codes(out)
    assert ("P6", "patient") in c                     # V3 window opens today
    assert ("P7", "patient") in c and ("S3", "crc") in c   # V5's last day is today
    assert ("S4", "crc") in c                         # V5's day has passed, its window is still open


def test_missed_visit_tells_patient_and_staff_then_follows_up():
    out, _, counts = plan(result(v("V3", "planned", "2026-12-18", latest="2026-12-19")))
    c = codes(out)
    assert ("P8", "patient") in c and ("S2", "pi") in c and ("S2", "crc") in c
    assert ("P16", "patient") in c                    # closed 2 days ago
    assert counts["overdue"] == 1
    s2 = next(n for n in out if n["kind"] == "S2")
    assert "Asha" not in s2["push_body"] and "1003" in s2["push_body"]   # study ID only on the lock screen
    old, _, _ = plan(result(v("V3", "planned", "2026-11-01")))
    assert not any(n["kind"] in ("P8", "S2") for n in old)               # no flood of old history


def test_first_pass_records_state_then_moves_and_cancellations_are_told():
    first, state, _ = plan(result(v("V3", "planned", "2026-12-28"), v("V5", "planned", "2027-01-20")), state=None)
    assert not any(n["kind"] in ("P9", "P10") for n in first)
    later, _, _ = plan(result(v("V3", "planned", "2027-01-02"), v("V5", "cancelled", "2027-01-20")), state=state)
    moved = next(n for n in later if n["kind"] == "P9")
    assert "Mon 28 Dec" in moved["body"] and "Sat 2 Jan" in moved["body"]
    assert any(n["kind"] == "P10" for n in later)


def test_participation_ended_once_with_follow_up_visit():
    _, state, _ = plan(result(v("V5", "planned", "2027-01-20")))
    out, new_state, _ = plan(result(v("V4", "planned", "2027-01-10"), v("V5", "cancelled", "2027-01-20"),
                                    ended={"date": "2026-12-20"}), state=state)
    end = next(n for n in out if n["kind"] == "P14")
    assert "Phone follow-up" in end["body"]
    assert not any(n["kind"] == "P10" for n in out)   # the end, not a separate cancellation
    again, _, _ = plan(result(v("V4", "planned", "2027-01-10"), ended={"date": "2026-12-20"}), state=new_state)
    assert not any(n["kind"] == "P14" for n in again)


def test_other_arms_visits_are_ignored():
    out, state, _ = plan(result(v("V3", "not_applicable", "2026-12-22")), hour=19)
    assert out == [] and state["visits"] == {}


# ------------------------------------------------------------------------------------------------
# Staff notices from the schedule

def test_answer_needed_and_date_to_enter():
    patient = {**PATIENT, "brief": {"record": {"inputs": {"E1": [{"value": "2026-12-10", "date": "2026-12-10"}]},
                                               "visits": {}}}}
    out, _, counts = plan(result(v("V3", "planned", "2026-12-20"), pending=[{"input": "response", "neededFor": ["V5"]}]),
                          patient=patient)
    c = codes(out)
    assert ("S6", "pi") in c and ("S6", "crc") in c
    s7 = next(n for n in out if n["kind"] == "S7")
    assert "resume date" in s7["body"]                # the event's day itself (e1_date) is not asked
    assert counts["questions"] == 2


def test_work_that_is_done_leaves_the_bell():
    late = result(v("V3", "planned", "2026-12-15", latest="2026-12-17"), v("V4", "planned", TODAY.isoformat(), latest=TODAY.isoformat()),
                  pending=[{"input": "response", "neededFor": ["V5"]}])
    rows = [{"id": f"{n['kind']}-{n['to']}", "code": n["kind"], "dedupe_key": n["key"]} for n in plan(late)[0] if n["to"] in ("pi", "crc")]
    assert {"S2-pi", "S2-crc", "S3-crc", "S6-pi", "S6-crc"} <= {r["id"] for r in rows}
    left = lambda res, day=TODAY: sorted(set(bn.settled(BRIEF, res, PATIENT, rows, today=day)))  # noqa: E731
    assert left(late) == []                                                     # nothing done yet
    assert left(late, date(2027, 2, 15)) == ["S3-crc"]                          # overdue for weeks: still to be recorded
    done = result(v("V3", "done", "2026-12-16"), v("V4", "missed", TODAY.isoformat()))
    assert left(done) == ["S2-crc", "S2-pi", "S3-crc", "S6-crc", "S6-pi"]
    assert left({"error": "x"}) == []


def test_two_missed_in_a_row_goes_to_pi_only():
    out, _, _ = plan(result(v("V2", "missed", "2026-12-01"), v("V3", "planned", "2026-12-15", latest="2026-12-17")))
    s12 = [n for n in out if n["kind"] == "S12"]
    assert len(s12) == 1 and s12[0]["to"] == "pi"


def test_crc_notice_falls_back_to_pi_without_crc():
    assert bn.recipients({**PATIENT, "crc_id": None}, "crc") == ["u-pi"]
    assert bn.recipients(PATIENT, "crc") == ["u-crc"]


def test_record_saved_event_and_schedule_change():
    old = {"inputs": {}, "visits": {}}
    new = {"inputs": {"E1": [{"value": "2026-12-20", "date": "2026-12-20"}]}, "visits": {}}
    before = result(v("V3", "planned", "2026-12-28"), v("V5", "planned", "2027-01-20"))
    after = result(v("V3", "planned", "2027-01-04"), v("V5", "cancelled", "2027-01-20"))
    out = bn.record_saved_notices(BRIEF, PATIENT, old, new, before, after, today=TODAY,
                                  actor={"id": "u-crc", "full_name": "Ravi", "role": "crc"})
    s10 = next(n for n in out if n["kind"] == "S10")
    assert s10["to"] == "pi" and s10["urgent"] and "Dose hold" in s10["body"] and "Dose hold" not in s10["push_body"]
    s11 = [n for n in out if n["kind"] == "S11"]
    assert {n["to"] for n in s11} == {"pi", "crc"}
    assert ". Cancelled: " in s11[0]["body"] and "; Moved: " in s11[0]["body"]
    assert "1 visit cancelled" in s11[0]["body"] and "1 visit moved" in s11[0]["body"] and "after Dose hold" in s11[0]["body"]
    again = bn.record_saved_notices(BRIEF, PATIENT, old, new, before, after, today=TODAY, actor={"id": "x"})
    assert [n["key"] for n in again] == [n["key"] for n in out]    # stable keys: a retry is not told twice


def test_digests_only_when_something_is_due():
    assert bn.daily_summary("u", {"today": 0, "overdue": 0, "questions": 0}, TODAY) is None
    d = bn.daily_summary("u", {"today": 3, "overdue": 2, "questions": 1}, TODAY)
    assert d["body"] == "3 visits today, 2 overdue, 1 question to answer."
    assert bn.tomorrow_summary("u", {"tomorrow": 2}, TODAY)["title"] == "Confirm tomorrow's visits"
    assert "12 visits due" in bn.weekly_summary("u", {"week": 12, "overdue": 2, "enrolled": 1}, TODAY)["body"]


# ------------------------------------------------------------------------------------------------
# Delivery

class _Coll:
    def __init__(self):
        self.docs = []

    @staticmethod
    def _ok(doc, flt):
        for k, want in flt.items():
            if k == "$or":
                if not any(_Coll._ok(doc, w) for w in want):
                    return False
                continue
            have = doc.get(k)
            if isinstance(want, dict) and "$lte" in want and (have is None or have > want["$lte"]):
                return False
            if isinstance(want, dict):
                if "$ne" in want and have == want["$ne"]:
                    return False
                if "$in" in want and have not in want["$in"]:
                    return False
            elif have != want:
                return False
        return True

    async def find_one(self, flt, projection=None):
        return next((dict(d) for d in self.docs if self._ok(d, flt)), None)

    async def insert_one(self, doc):
        if doc.get("dedupe_key") and any(d.get("user_id") == doc["user_id"] and d.get("dedupe_key") == doc["dedupe_key"]
                                         for d in self.docs):
            raise Exception("E11000 duplicate key")
        self.docs.append(dict(doc))

    async def update_one(self, flt, update, upsert=False):
        for d in self.docs:
            if self._ok(d, flt):
                d.update(update.get("$set") or {})
                return

    async def delete_many(self, flt):
        self.docs = [d for d in self.docs if not self._ok(d, flt)]

    def find(self, flt, projection=None):
        hits = [dict(d) for d in self.docs if self._ok(d, flt)]

        class _C:
            async def to_list(self, n=None):
                return hits
        return _C()


class _DB:
    def __init__(self):
        for name in ("notifications", "users", "preferences", "push_tokens", "trial_archives", "organizations"):
            setattr(self, name, _Coll())


def _run(coro):
    return asyncio.run(coro)


def _db_with_phone(tz="Asia/Kolkata"):
    db = _DB()
    db.users.docs.append({"id": "u1", "timezone": tz})
    db.push_tokens.docs.append({"user_id": "u1", "token": "ExponentPushToken[abc]"})
    return db


def test_deliver_dedupes_and_pushes(monkeypatch):
    sent = []
    monkeypatch.setattr(ps, "_post", lambda msgs, timeout: sent.extend(msgs) or [{"status": "ok"} for _ in msgs])
    monkeypatch.setenv("PUSH_SEND", "1")
    db = _db_with_phone()
    noon_india = datetime(2026, 12, 21, 6, 30, tzinfo=timezone.utc)   # 12:00 in Kolkata
    first = _run(ns.deliver(db, "u1", code="P2", title="Visit next week", body="in-app", push_body="lock", key="k1",
                            at=noon_india))
    again = _run(ns.deliver(db, "u1", code="P2", title="Visit next week", body="in-app", key="k1", at=noon_india))
    assert first and again is None
    assert len(sent) == 1 and sent[0]["body"] == "lock" and sent[0]["data"]["notificationId"] == first["id"]
    assert db.notifications.docs[0]["push_pending"] is False


def test_quiet_hours_hold_the_push_until_morning(monkeypatch):
    sent = []
    monkeypatch.setattr(ps, "_post", lambda msgs, timeout: sent.extend(msgs) or [{"status": "ok"} for _ in msgs])
    monkeypatch.setenv("PUSH_SEND", "1")
    db = _db_with_phone()
    night = datetime(2026, 12, 21, 17, 30, tzinfo=timezone.utc)       # 23:00 in Kolkata
    _run(ns.deliver(db, "u1", code="P2", title="t", body="b", key="k", at=night))
    assert sent == [] and db.notifications.docs[0]["push_pending"] is True   # in-app row is there already
    _run(ns.flush_pending(db, datetime(2026, 12, 21, 20, 0, tzinfo=timezone.utc)))   # 01:30: still quiet
    assert sent == []
    _run(ns.flush_pending(db, datetime(2026, 12, 22, 2, 0, tzinfo=timezone.utc)))    # 07:30
    assert len(sent) == 1
    urgent = _run(ns.deliver(db, "u1", code="S10", title="t", body="b", key="u", urgent=True, at=night))
    assert urgent and len(sent) == 2                                    # a safety event is never held


def test_a_push_that_waits_for_the_morning_is_not_sent_once_it_is_switched_off(monkeypatch):
    sent = []
    monkeypatch.setattr(ps, "_post", lambda msgs, timeout: sent.extend(msgs) or [{"status": "ok"} for _ in msgs])
    monkeypatch.setenv("PUSH_SEND", "1")
    db = _db_with_phone()
    night, morning = datetime(2026, 12, 21, 17, 30, tzinfo=timezone.utc), datetime(2026, 12, 22, 2, 0, tzinfo=timezone.utc)
    _run(ns.deliver(db, "u1", code="S2", title="t", body="b", key="visit", at=night))
    _run(ns.deliver(db, "u1", code="S8", title="t", body="b", key="trial", at=night))
    db.preferences.docs.append({"user_id": "u1", "visit_push": False})
    _run(ns.flush_pending(db, morning))
    assert [m["data"]["code"] for m in sent] == ["S8"]
    assert not any(d["push_pending"] for d in db.notifications.docs) and len(db.notifications.docs) == 2


def test_push_turned_off_keeps_the_in_app_row(monkeypatch):
    sent = []
    monkeypatch.setattr(ps, "_post", lambda msgs, timeout: sent.extend(msgs) or [{"status": "ok"} for _ in msgs])
    monkeypatch.setenv("PUSH_SEND", "1")
    db = _db_with_phone()
    db.preferences.docs.append({"user_id": "u1", "visit_push": False})
    at = datetime(2026, 12, 21, 6, 30, tzinfo=timezone.utc)
    _run(ns.deliver(db, "u1", code="P3", title="t", body="b", key="a", at=at))
    _run(ns.deliver(db, "u1", code="S6", title="t", body="b", key="b", at=at))
    assert len(db.notifications.docs) == 2 and len(sent) == 1         # visit push off; other pushes still sent


def test_each_setting_switches_its_own_kind_of_notice(monkeypatch):
    sent = []
    monkeypatch.setattr(ps, "_post", lambda msgs, timeout: sent.extend(msgs) or [{"status": "ok"} for _ in msgs])
    monkeypatch.setenv("PUSH_SEND", "1")
    db = _db_with_phone()
    db.preferences.docs.append({"user_id": "u1", "visit_push": False, "pi_messages": False, "trial_updates": False,
                                "system_notifs": False})
    at = datetime(2026, 12, 21, 6, 30, tzinfo=timezone.utc)
    for i, code in enumerate(["P2", "S3", "P13", "S16", "P1", "S17", "S6", "S9"]):
        _run(ns.deliver(db, "u1", code=code, title="t", body="b", key=f"k{i}", at=at))
    assert sent == [] and len(db.notifications.docs) == 8              # every push off; every in-app row kept
    _run(ns.deliver(db, "u1", code="S10", title="t", body="b", key="urgent", urgent=True, at=at))
    assert len(sent) == 1                                               # a safety event ignores the per-kind switches


def test_email_only_for_notices_worth_one(monkeypatch):
    mails = []
    monkeypatch.delenv("NOTIFY_EMAIL", raising=False)
    monkeypatch.setenv("PUSH_SEND", "0")
    monkeypatch.setenv("BREVO_API_KEY", "k")
    monkeypatch.setenv("BREVO_FROM_EMAIL", "noreply@example.org")
    import otp_service
    monkeypatch.setattr(otp_service, "_send_brevo_email", lambda **kw: mails.append(kw) or "id")
    db = _DB()
    db.users.docs += [{"id": "pi", "role": "pi", "email": "pi@example.org"},
                      {"id": "pat", "role": "patient", "email": "pat@example.org"}]
    at = datetime(2026, 12, 21, 6, 30, tzinfo=timezone.utc)
    _run(ns.deliver(db, "pi", code="S1", title="Today at your site", body="3 visits today.", key="a", at=at))
    _run(ns.deliver(db, "pi", code="S3", title="t", body="b", key="b", at=at))            # not an email notice
    _run(ns.deliver(db, "pi", code="S10", title="Event to review", body="lock text", key="c", urgent=True, at=at))
    _run(ns.deliver(db, "pat", code="P2", title="Visit next week", body="b", key="d", at=at))   # visit_email is off
    assert [m["to_email"] for m in mails] == ["pi@example.org", "pi@example.org"]
    assert "lock text" in mails[1]["text_content"]
    db.preferences.docs.append({"user_id": "pat", "visit_email": True})
    db.preferences.docs.append({"user_id": "pi", "notifications_email": False})
    _run(ns.deliver(db, "pat", code="P2", title="Visit next week", body="b", key="e", at=at))
    _run(ns.deliver(db, "pi", code="S21", title="This week", body="b", key="f", at=at))
    assert [m["to_email"] for m in mails][2:] == ["pat@example.org"]
    monkeypatch.setenv("NOTIFY_EMAIL", "0")
    _run(ns.deliver(db, "pat", code="P3", title="t", body="b", key="g", at=at))
    assert len(mails) == 3


def test_patient_reminder_days_move_the_early_reminder():
    visits = result(v("V3", "planned", "2026-12-24"))                  # 3 days away
    assert not any(n["kind"] == "P2" for n in bn.plan_patient(BRIEF, visits, PATIENT, today=TODAY, patient_hour=10,
                                                              state=None, remind_days=2)[0])
    assert any(n["kind"] == "P2" for n in bn.plan_patient(BRIEF, visits, PATIENT, today=TODAY, patient_hour=10,
                                                          state=None, remind_days=3)[0])
    far = result(v("V3", "planned", "2026-12-28"))                      # 7 days away: only the default reaches it
    assert any(n["kind"] == "P2" for n in plan(far)[0])
    assert not any(n["kind"] == "P2" for n in bn.plan_patient(BRIEF, far, PATIENT, today=TODAY, patient_hour=10,
                                                              state=None, remind_days=3)[0])


def test_dead_token_is_removed(monkeypatch):
    monkeypatch.setattr(ps, "_post", lambda msgs, timeout: [
        {"status": "error", "message": "gone", "details": {"error": "DeviceNotRegistered"}}])
    monkeypatch.setenv("PUSH_SEND", "1")
    db = _db_with_phone()
    _run(ns.deliver(db, "u1", code="S2", title="t", body="b", at=datetime(2026, 12, 21, 6, 30, tzinfo=timezone.utc)))
    assert db.push_tokens.docs == []


def test_push_client_outcomes():
    msgs = [ps.message("ExponentPushToken[a]", "t", "b"), ps.message("ExponentPushToken[b]", "t", "b")]
    out = ps.send(msgs, post=lambda m, t: [{"status": "ok"},
                                          {"status": "error", "details": {"error": "DeviceNotRegistered"}}])
    assert [o["ok"] for o in out] == [True, False] and [o["dead"] for o in out] == [False, True]

    def boom(m, t):
        raise OSError("network down")
    out = ps.send(msgs, post=boom)
    assert not any(o["ok"] or o["dead"] for o in out)                 # a network failure never drops a token
    assert ps.valid_token("ExponentPushToken[xyz]") and not ps.valid_token("abc")
    assert not ps.enabled({"PUSH_SEND": "0"}) and ps.enabled({})


# ------------------------------------------------------------------------------------------------
# The worker pass in server.py, over a fake database and a fixed schedule

def test_server_pass_delivers_each_notice_once(monkeypatch):
    import server

    class Coll(_Coll):
        async def update_many(self, flt, update):
            for d in self.docs:
                if self._ok(d, flt):
                    d.update(update.get("$set") or {})

        async def distinct(self, key, flt):
            return [d[key] for d in self.docs if self._ok(d, flt)]

        async def update_one(self, flt, update, upsert=False):
            for d in self.docs:
                if self._ok(d, flt):
                    d.update(update.get("$set") or {})
                    return
            if upsert:
                self.docs.append({**flt, **(update.get("$set") or {})})

    db = _DB()
    for name in ("notifications", "users", "preferences", "push_tokens", "patients", "notify_state", "trials"):
        setattr(db, name, Coll())
    db.patients.docs.append({**PATIENT, "uctsm_patient_id": None})
    db.users.docs += [{"id": "u-pat", "timezone": "Asia/Kolkata", "role": "patient"},
                      {"id": "u-pi", "timezone": "Asia/Kolkata", "role": "pi"},
                      {"id": "u-crc", "timezone": "Asia/Kolkata", "role": "crc"}]
    fixed = result(v("V3", "planned", "2026-12-28"), v("V5", "planned", "2026-12-18", latest="2026-12-19"))

    async def schedules_for(_db, patients, day):
        return {p["id"]: ({"brief": BRIEF}, fixed) for p in patients}

    monkeypatch.setattr(server, "db", db)
    monkeypatch.setattr(server.brief_routes, "schedules_for", schedules_for)
    monkeypatch.setenv("PUSH_SEND", "0")
    at = datetime(2026, 12, 21, 5, 0, tzinfo=timezone.utc)        # 10:30 in Kolkata
    first = _run(server.brief_notification_pass(at))
    second = _run(server.brief_notification_pass(at))
    assert first["delivered"] > 0 and second["delivered"] == 0
    got = {(d["user_id"], d["code"]) for d in db.notifications.docs}
    assert ("u-pat", "P2") in got and ("u-pat", "P8") in got
    assert ("u-pi", "S2") in got and ("u-crc", "S2") in got
    assert ("u-pi", "S1") in got and ("u-crc", "S1") in got         # the 07:00 daily summary
    assert ("u-pi", "S21") in got                                    # Monday: the PI's week
    assert db.patients.docs[0]["brief_reminder_sync"]["status"] == "OK"
