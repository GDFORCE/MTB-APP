"""What to tell patients, PIs and CRCs about one protocol-brief patient (2026-12-21, docs/notifications-plan-2026-12-21.md).

Pure functions, no database: the caller (server.py's notification pass and brief_routes' save hook) works out each
patient's schedule, calls these, and delivers what they return with ``notify_service``.

A notice is a dict:
    to          "patient" | "pi" | "crc" (a CRC notice goes to the PI when the patient has no CRC)
    kind        what it is (P2, S10 ...: the row in the plan) - stored on the notification as ``code``
    key         dedupe key: the same key is never delivered twice to the same person
    title/body  the in-app wording (may name the visit, the patient and what happens)
    push_title/push_body  the lock-screen wording: never the trial, condition, drug or (for staff) the patient's
                name; staff pushes use the study ID
    push        whether to send a phone push as well as the in-app row
    urgent      high priority, ignores quiet hours (safety events)
    route/params  the app screen a tap opens

Times (the plan's proposals, overridable): ``VISIT_WEEK_DAYS`` 7 days before, the day before from
``EVENING_HOUR`` 18:00, the morning of the visit from ``MORNING_HOUR`` 07:00, all in the person's own time zone.
"""

from __future__ import annotations

import hashlib
import os
from datetime import date, timedelta
from typing import Any, Iterable, Optional

from brief_service import attention, id_words, specs

VISIT_WEEK_DAYS = int(os.getenv("NOTIFY_VISIT_WEEK_DAYS", "7"))
EVENING_HOUR = int(os.getenv("NOTIFY_EVENING_HOUR", "18"))
MORNING_HOUR = int(os.getenv("NOTIFY_MORNING_HOUR", "7"))
#: a missed / overdue visit is announced only while it is this recent (no flood of old history at the first pass)
RECENT_DAYS = int(os.getenv("NOTIFY_RECENT_DAYS", "7"))
#: P16: no outcome this many days after a visit's window closed
FOLLOW_UP_DAYS = 2
#: S9: an invitation still not accepted after this many days
INVITE_REMIND_DAYS = 3

CALL_MODES = {"telephone", "remote"}
LIVE = ("planned", "waiting")


# ------------------------------------------------------------------------------------------------
# Wording helpers

def day_label(value: str | date) -> str:
    d = value if isinstance(value, date) else date.fromisoformat(str(value)[:10])
    return d.strftime("%a %d %b").replace(" 0", " ")


def _d(value: Any) -> Optional[date]:
    try:
        return date.fromisoformat(str(value)[:10]) if value else None
    except ValueError:
        return None


def visit_key(v: dict) -> str:
    return f"{v['visit']}#{v.get('n') or 1}"


def visit_label(v: dict) -> str:
    name = str(v.get("name") or v["visit"])
    n = v.get("n") or 1
    return f"{name} (#{n})" if n > 1 and f"#{n}" not in name else name


def patient_label(v: dict) -> str:
    """The visit's simple name when the trial has one (``visit_words.py``), else the protocol's."""
    return visit_label({**v, "name": v["plain"]}) if v.get("plain") else visit_label(v)


def subject(patient: dict) -> str:
    sid = str(patient.get("subject_id") or "").strip()
    return f"Subject {sid}" if sid else "A patient"


def staff_name(patient: dict) -> str:
    """In-app staff wording: the study ID, then the name (details are visible only inside the app)."""
    name = str(patient.get("full_name") or "").strip()
    return f"{subject(patient)}{f' ({name})' if name else ''}"


def _modes(brief: dict) -> dict[str, str]:
    return {str(v.get("id")): str(v.get("mode") or "").lower() for v in brief.get("visits") or []}


def _notes(brief: dict) -> dict[str, str]:
    return {str(v.get("id")): str(v.get("note") or "").strip() for v in brief.get("visits") or []}


def _visit_route(v: dict) -> tuple[str, dict]:
    return "/(app)/patient/visit-detail", {"id": visit_key(v)}


def _staff_route(patient: dict) -> tuple[str, dict]:
    return "/(app)/clinical/brief-patient", {"id": patient["id"]}


def notice(to: str, kind: str, key: str, title: str, body: str, *, push_title: Optional[str] = None,
           push_body: Optional[str] = None, push: bool = True, urgent: bool = False,
           route: Optional[str] = None, params: Optional[dict] = None, visit: str = "", day: Any = "") -> dict:
    """``visit`` and ``day``: what a visit reminder is about and its last useful day (``notice_tries.py``)."""
    return {"to": to, "kind": kind, "key": key, "title": title, "body": body,
            "push_title": push_title or title, "push_body": push_body or body, "push": push, "urgent": urgent,
            "route": route, "params": params or {}, "visit": visit, "day": str(day)}


# ------------------------------------------------------------------------------------------------
# One patient's scheduled notices (the worker pass)

def plan_patient(brief: dict, result: dict, patient: dict, *, today: date, patient_hour: int,
                 state: Optional[dict], remind_days: Optional[int] = None) -> tuple[list[dict], dict, dict]:
    """(notices, new state, counts) for one patient on ``today`` (the patient's local date).

    ``state`` is what the previous pass saw ({"visits": {key: {date, status}}, "ended": bool}); None on the first
    pass, which only records the state (no "moved"/"cancelled" notice from an unknown past). ``counts`` feed the staff
    digests: today, overdue, questions, tomorrow, week, enrolled. ``remind_days`` is the patient's "Remind me before
    visit" setting (Profile -> Notifications): the early reminder (P2) comes that many days before the visit instead
    of ``VISIT_WEEK_DAYS``."""
    out: list[dict] = []
    counts = {"today": 0, "overdue": 0, "questions": 0, "tomorrow": 0, "week": 0}
    visits = [v for v in result.get("visits") or [] if v.get("status") != "not_applicable"]
    new_state = {"visits": {visit_key(v): {"date": str(v.get("date") or "")[:10] or None, "status": v.get("status")}
                            for v in visits}, "ended": bool(result.get("ended"))}
    if result.get("error"):
        return [], state or new_state, counts
    modes, notes = _modes(brief), _notes(brief)
    who, staff_route = subject(patient), _staff_route(patient)
    ended = result.get("ended")

    # ---- what changed since the last pass (P9 moved, P10 cancelled, P14 ended)
    if state is not None:
        before = state.get("visits") or {}
        for v in visits:
            key, now_day = visit_key(v), _d(v.get("date"))
            prev = before.get(key)
            if not prev:
                continue
            was = _d(prev.get("date"))
            label = patient_label(v)
            route, params = _visit_route(v)
            if (prev.get("status") == "planned" and v.get("status") == "planned" and was and now_day
                    and was != now_day and now_day >= today):
                out.append(notice(
                    "patient", "P9", f"P9:{key}:{now_day}", "Visit date changed",
                    f"{label} moved from {day_label(was)} to {day_label(now_day)}.",
                    push_body=f"A study visit moved from {day_label(was)} to {day_label(now_day)}. Open the app for details.",
                    route=route, params=params))
            elif (prev.get("status") in LIVE and v.get("status") == "cancelled" and was and was >= today
                  and not (ended and not state.get("ended"))):
                out.append(notice(
                    "patient", "P10", f"P10:{key}:{was}", "Visit cancelled",
                    f"Your {label} on {day_label(was)} is no longer needed."
                    + (f" {v['because']}." if v.get("because") else ""),
                    push_body=f"Your study visit on {day_label(was)} is no longer needed.", route=route, params=params))
        if ended and not state.get("ended"):
            follow = sorted((_d(v.get("date")), v) for v in visits if v.get("status") == "planned" and _d(v.get("date"))
                            and _d(v.get("date")) >= today)
            extra = f" Your {patient_label(follow[0][1])} is on {day_label(follow[0][0])}." if follow else ""
            out.append(notice("patient", "P14", f"P14:{(ended or {}).get('date') or 'ended'}", "Study participation ended",
                              f"Thank you for taking part.{extra}", route="/(app)/patient/my-trial"))
        elif state.get("ended") and not ended:
            # The end was undone (2026-12-27): sent only to somebody who was told of it (the server's pass checks).
            coming = sorted((_d(v.get("date")), patient_label(v)) for v in visits
                            if v.get("status") == "planned" and _d(v.get("date")) and _d(v.get("date")) >= today)
            extra = f" Your {coming[0][1]} is on {day_label(coming[0][0])}." if coming else ""
            out.append(notice("patient", "P14", f"P14:back:r{int(patient.get('brief_revision') or 0)}", "You are still in the study",
                              "An earlier message said that your participation had ended. This has been corrected: "
                              f"your study visits continue.{extra}",
                              push_body="An earlier message has been corrected: your study visits continue.",
                              route="/(app)/patient/my-trial"))

    early = remind_days if isinstance(remind_days, int) and 2 <= remind_days <= 14 else VISIT_WEEK_DAYS
    # ---- every live visit
    recorded = []   # (date, status) of visits whose time has passed, for S12
    for v in visits:
        status, day = v.get("status"), _d(v.get("date"))
        first, last = _d(v.get("earliest")), _d(v.get("latest"))
        close = last or day
        key, label, staff_label = visit_key(v), patient_label(v), visit_label(v)
        mode = modes.get(v["visit"], "")
        call = mode in CALL_MODES
        route, params = _visit_route(v)
        if status in ("done", "missed") and close:
            recorded.append((close, status, v))
        if status != "planned" or not day:
            continue
        # counts for the staff digests
        if day == today or (first and close and first <= today <= close):
            counts["today"] += 1
        if day == today + timedelta(days=1):
            counts["tomorrow"] += 1
        if today <= day <= today + timedelta(days=6):
            counts["week"] += 1
        if close and close < today:
            counts["overdue"] += 1
            recorded.append((close, "overdue", v))

        what = ", ".join(str(a) for a in v.get("activities") or []) if v.get("activities") else ""
        prep = "; ".join(x for x in (notes.get(v["visit"], ""), f"What happens: {what}" if what else "") if x)
        days_to = (day - today).days
        # P2: about a week before (once; a later enrolment gets it as soon as the visit is within the week)
        if 1 < days_to <= early:
            title = ("Study call next week" if call else "Visit next week") if days_to >= 5 else \
                    ("Study call coming up" if call else "Visit coming up")
            body = (f"Your study team will contact you on {day_label(day)} ({label})." if call
                    else f"Study visit on {day_label(day)} ({label}). Open the app for details.")
            out.append(notice("patient", "P2", f"P2:{key}:{day}", title, body,
                              push_body=(f"Your study team will contact you on {day_label(day)}." if call
                                         else f"Study visit on {day_label(day)}. Open the app for details."),
                              route=route, params=params, visit=label, day=day))
        # P3 / P5 (+ P11 preparation): the day before, from the evening
        if days_to == 1 and patient_hour >= EVENING_HOUR:
            title = "Study call tomorrow" if call else "Visit tomorrow"
            body = ("Your study team will contact you tomorrow." if call else f"Study visit tomorrow: {label}.")
            out.append(notice("patient", "P5" if call else "P3", f"P3:{key}:{day}", title,
                              body + (f" {prep}." if prep else ""),
                              push_body=body.split(":")[0] + "." + (" Open the app to see how to prepare." if prep else ""),
                              route=route, params=params, visit=label, day=day))
            if prep:
                out.append(notice("patient", "P11", f"P11:{key}:{day}", "Prepare for your visit", prep + ".",
                                  push=False, route=route, params=params))
        # P4: the morning of the visit
        if days_to == 0 and patient_hour >= MORNING_HOUR:
            out.append(notice("patient", "P4", f"P4:{key}:{day}", "Study call today" if call else "Visit today",
                              "Your study team will contact you today." if call else f"Study visit today: {label}.",
                              push_body="Your study team will contact you today." if call else "Study visit today.",
                              route=route, params=params, visit=label, day=day))
        # P6: a window that opens before the target day
        if first and close and first < close and first == today and first != day:
            out.append(notice("patient", "P6", f"P6:{key}:{first}", "Visit window open",
                              f"Your {label} can take place from {day_label(first)} to {day_label(close)}.",
                              push_body=f"Your study visit can take place from {day_label(first)} to {day_label(close)}.",
                              push=False, route=route, params=params))
        # P7 + S3: the window's last day (when it is not the visit day itself)
        if close and close == today and close != day:
            out.append(notice("patient", "P7", f"P7:{key}:{close}", "Last day for your visit",
                              f"Today is the last day for your {label}. Contact your study team.",
                              push_body="Today is the last day for a study visit. Contact your study team.",
                              route=route, params=params, visit=label, day=close))
        if close and close == today:
            out.append(notice("crc", "S3", f"S3:{patient['id']}:{key}:{close}", "Window closes today",
                              f"{staff_name(patient)}: last day for {staff_label}.",
                              push_body=f"{who}: last day for a visit window.", route=staff_route[0], params=staff_route[1]))
        # S4: the visit day has passed, its window is still open, nothing recorded
        if day < today and close and close >= today:
            out.append(notice("crc", "S4", f"S4:{patient['id']}:{key}:{day}", "Record visit outcome",
                              f"{staff_name(patient)}: record {staff_label} ({day_label(day)}): completed, missed, or left the study.",
                              push=False, route=staff_route[0], params=staff_route[1]))
        # P8 + S2 (+ P16 two days later): the window closed with nothing recorded
        if close and close < today and (today - close).days <= RECENT_DAYS:
            out.append(notice("patient", "P8", f"P8:{key}:{close}", "Missed visit",
                              f"It looks like your {label} ({day_label(day)}) was missed. Your study team will contact you.",
                              push=False, route=route, params=params))
            for to in ("pi", "crc"):
                out.append(notice(to, "S2", f"S2:{patient['id']}:{key}:{close}", "Visit overdue",
                                  f"{staff_name(patient)}: {staff_label} window ended {day_label(close)}.",
                                  push_body=f"{who}: a visit window ended {day_label(close)}.",
                                  route=staff_route[0], params=staff_route[1]))
            if (today - close).days >= FOLLOW_UP_DAYS:
                out.append(notice("patient", "P16", f"P16:{key}:{close}", "We'd like to hear from you",
                                  "Please contact your study team about your visit.", route=route, params=params))

    # ---- S12: the two latest visits whose time has passed were both missed or are overdue (PI only)
    recorded.sort(key=lambda x: x[0])
    if len(recorded) >= 2 and all(s in ("missed", "overdue") for _, s, _ in recorded[-2:]) and not ended:
        (_, _, a), (close_b, _, b) = recorded[-2], recorded[-1]
        if (today - close_b).days <= RECENT_DAYS * 2:
            out.append(notice("pi", "S12", f"S12:{patient['id']}:{visit_key(a)}:{visit_key(b)}",
                              "Patient may be lost to follow-up",
                              f"{staff_name(patient)} missed {visit_label(a)} and {visit_label(b)}.",
                              push_body=f"{who} missed two visits in a row.", route=staff_route[0], params=staff_route[1]))

    # ---- S6 answer needed / S7 date to enter
    if not ended:
        for q in attention(brief, result).get("decisions") or []:
            counts["questions"] += 1
            where = f" at {q['askedAt']}" if q.get("askedAt") else ""
            for to in ("pi", "crc"):
                out.append(notice(to, "S6", f"S6:{patient['id']}:{q['input']}:{q.get('due') or 'any'}", "Answer needed",
                                  f"{staff_name(patient)}: answer needed{where}: {q['name']}.",
                                  push_body=f"{who}: an answer is needed{where}.", route=staff_route[0], params=staff_route[1]))
        record = (patient.get("brief") or {}).get("record") or {}
        for p in pending_event_dates(brief, record.get("inputs") or {}):
            counts["questions"] += 1
            out.append(notice("crc", "S7", f"S7:{patient['id']}:{p['input']}:{p['eventDate']}", "Date to enter",
                              f"{staff_name(patient)}: enter the {p['name']} ({p['eventName']}, {day_label(p['eventDate'])}).",
                              push=False, route=staff_route[0], params=staff_route[1]))
    return out, new_state, counts


#: Patient notices about one day of a visit; the day is the last part of their dedupe key.
DATED = ("P2", "P3", "P4", "P5", "P6", "P7", "P8", "P11", "P16")


def is_back(n: dict) -> bool:
    """The notice that a patient is still in the study: a stored row (``dedupe_key``) or a new notice (``key``)."""
    return str(n.get("dedupe_key") or n.get("key") or "").partition(":")[2].startswith("back:")


def outdated(result: dict, notices: Iterable[dict]) -> list[str]:
    """Ids of a patient's notices whose day is no longer the visit's: "Visit today" after the visit was moved, or for a
    visit that was cancelled (2026-12-24). ``notices``: stored rows with id, code and dedupe_key."""
    if result.get("error"):
        return []
    days = {visit_key(v): {str(v.get(k) or "")[:10] for k in ("date", "earliest", "latest")} - {""}
            if v.get("status") not in ("cancelled", "not_applicable") else set() for v in result.get("visits") or []}
    out = []
    for n in notices:
        if n.get("code") == "P14":      # "ended" after the end was undone, or "still in the study" after a new end
            if bool(result.get("ended")) == is_back(n):
                out.append(n["id"])
            continue
        key, _, day = str(n.get("dedupe_key") or "").partition(":")[2].rpartition(":")
        # A visit recorded as done or missed keeps the day it was recorded on, so its earlier notice stays history.
        done = next((v for v in result.get("visits") or [] if visit_key(v) == key and v.get("status") in ("done", "missed")), None)
        if n.get("code") in DATED and day and done is None and day not in days.get(key, set()):
            out.append(n["id"])
    return out


#: Staff notices that ask for something: a visit to record, a question to answer, a date to enter.
WORK = ("S2", "S3", "S4", "S6", "S7")


def settled(brief: dict, result: dict, patient: dict, notices: Iterable[dict], *, today: date) -> list[str]:
    """Ids of staff notices whose work is done (2026-12-28): the visit is recorded, the question answered. "Window closes
    today" goes the next day, when "Visit overdue" takes its place. ``notices``: stored rows with id, code and dedupe_key."""
    if result.get("error"):
        return []
    still = {n["key"] for n in plan_patient(brief, result, patient, today=today, patient_hour=12, state=None)[0]}
    # An overdue visit is planned as a notice only for some days, but it stays open until it is recorded.
    late = {f"S2:{patient['id']}:{visit_key(v)}:{str(v.get('latest') or v.get('date'))[:10]}"
            for v in result.get("visits") or [] if v.get("status") == "planned"}
    return [n["id"] for n in notices if n.get("code") in WORK and n.get("dedupe_key") not in still | late]


def _is_event_day(brief: dict, event: dict, input_id: str, types: dict[str, str]) -> bool:
    if input_id == f"{str(event['id']).lower()}_date":
        return True
    dates = [k for k in event.get("inputs") or [] if types.get(k) == "date"]
    return len(dates) == 1 and dates[0] == input_id


def pending_event_dates(brief: dict, inputs: dict) -> list[dict]:
    """The same list as the patient screen's "Still to enter" (frontend timeline.pendingEventDates): for the latest
    logged occurrence of each event, every date question that is not the event's own day and has no answer dated on
    or after that occurrence."""
    types = {str(i.get("id")): str(i.get("type") or "").lower() for i in brief.get("inputs") or []}
    out = []
    for ev in brief.get("events") or []:
        logged = sorted(str(e.get("value"))[:10] for e in inputs.get(ev["id"]) or [] if e.get("value"))
        if not logged:
            continue
        last = logged[-1]
        for k in ev.get("inputs") or []:
            if types.get(k) != "date" or _is_event_day(brief, ev, k, types):
                continue
            if any(str(e.get("date") or "") >= last for e in inputs.get(k) or []):
                continue
            out.append({"input": k, "name": id_words(k), "event": ev["id"],
                        "eventName": ev.get("name") or ev["id"], "eventDate": last})
    return out


# ------------------------------------------------------------------------------------------------
# A record saved by staff (S10 event logged, S11 schedule changed)

def logged_events(brief: dict, old: dict, new: dict) -> list[dict]:
    """Events whose entries are new in ``new`` (an event entry's value is the day it happened)."""
    out = []
    for ev in brief.get("events") or []:
        before = {(str(e.get("value"))[:10], str(e.get("date") or "")) for e in (old.get("inputs") or {}).get(ev["id"]) or []}
        for e in (new.get("inputs") or {}).get(ev["id"]) or []:
            if (str(e.get("value"))[:10], str(e.get("date") or "")) not in before:
                out.append({"id": ev["id"], "name": ev.get("name") or ev["id"], "day": str(e.get("value"))[:10]})
    return out


def new_answers(brief: dict, old: dict, new: dict) -> list[str]:
    """'"Eligible" answered "No"' for every question whose answer this save changed; events and dates left out."""
    last = lambda rec, i: ((rec.get("inputs") or {}).get(i) or [{}])[-1].get("value")  # noqa: E731
    out = []
    for i, spec in specs(brief)["inputs"].items():
        value = last(new, i)
        if spec.get("event") or spec["type"] == "date" or value is None or value == last(old, i):
            continue
        said = {"yes": "Yes", "no": "No", "true": "Yes", "false": "No"}.get(str(value).lower(), str(value))
        out.append(f'"{spec["name"]}" answered "{said}"')
    return out


def schedule_changes(before: dict, after: dict, today: date) -> dict:
    """Upcoming visits added, cancelled or moved between two worked-out schedules (today on, not other arms')."""
    def live(result):
        return {visit_key(v): v for v in result.get("visits") or [] if v.get("status") != "not_applicable"}
    b, a = live(before), live(after)
    added, cancelled, moved = [], [], []
    for key, v in a.items():
        day = _d(v.get("date"))
        old = b.get(key)
        if v.get("status") == "planned" and day and day >= today and (not old or old.get("status") not in LIVE):
            added.append(v)
        elif old and old.get("status") in LIVE and v.get("status") == "cancelled":
            if (_d(old.get("date")) or today) >= today:
                cancelled.append(v)
        elif old and v.get("status") == "planned" and old.get("status") == "planned" and day and day >= today \
                and _d(old.get("date")) and _d(old.get("date")) != day:
            moved.append(v)
    for key, old in b.items():
        if key not in a and old.get("status") in LIVE and (_d(old.get("date")) or today) >= today:
            cancelled.append(old)
    return {"added": added, "cancelled": cancelled, "moved": moved}


def record_saved_notices(brief: dict, patient: dict, old: dict, new: dict, before: dict, after: dict, *,
                         today: date, actor: dict) -> list[dict]:
    out = []
    who, route = subject(patient), _staff_route(patient)
    again = {(x["event"], x["date"]) for x in after.get("again") or []} - {(x["event"], x["date"]) for x in before.get("again") or []}
    by = str(actor.get("full_name") or actor.get("role") or "staff").strip()
    events = logged_events(brief, old, new)
    names = {"screen_fail": "Screen failure", "withdrawn": "Withdrawal", "dropout": "Dropout"}
    said = lambda x: x and (x["how"], x["date"], x.get("event"))  # noqa: E731 - not what the undo needs (``before``)
    was, left = old.get("left"), new.get("left")
    if left and said(left) != said(was) and not any(ev["id"] == left.get("event") for ev in events):
        # Screen failure, Withdrawn or Dropout in a protocol that has no event for it: the PI hears of it as of any event.
        events.append({"id": "left", "name": names[left["how"]], "day": left["date"]})
    # The record's revision keeps two saves apart: the same day marked, undone and marked again is news each time
    # (2026-12-27; before this the PI was told only the first time), while a retry of one save is still told once.
    save = f"r{int(patient.get('brief_revision') or 0)}"
    if was and not left and not again:
        out.append(notice("pi", "S10", f"S10:{patient['id']}:back:{save}", "Patient is back in the study",
                          f"{names[was['how']]} on {day_label(was['date'])} was undone for {staff_name(patient)} by {by}.",
                          push_body=f"{who} is back in the study.", urgent=True, route=route[0], params=route[1]))
    for ev in events:
        out.append(notice("pi", "S10", f"S10:{patient['id']}:{ev['id']}:{ev['day']}:{save}", "Event to review",
                          f"{ev['name']} on {day_label(ev['day'])} logged for {staff_name(patient)} by {by}.",
                          push_body=f"{who}: an event was logged that needs your review.", urgent=True,
                          route=route[0], params=route[1]))
    if not before.get("error") and not after.get("error"):
        # An answer alone can end the study ("Eligible: No"), with no event and no choice of how the patient left: before
        # 2026-12-27 the PI read only that visits were cancelled.
        ended, answers = after.get("ended"), new_answers(brief, old, new)
        if ended and not before.get("ended") and not after.get("finished") and answers and not events:
            day = f" on {day_label(_d(ended['date']))}" if isinstance(ended, dict) and _d(ended.get("date")) else ""
            out.append(notice("pi", "S10", f"S10:{patient['id']}:ended:{save}", "Patient's participation ended",
                              f"{staff_name(patient)}: participation ended{day}, after {' and '.join(answers[:2])}. Saved by {by}.",
                              push_body=f"{who}: participation in the study ended.", urgent=True, route=route[0], params=route[1]))
        elif before.get("ended") and not before.get("finished") and not ended and (again or not was and not left):
            out.append(notice("pi", "S10", f"S10:{patient['id']}:back:{save}", "Patient is back in the study",
                              f"{staff_name(patient)}: " + (f"screened again on {day_label(_d(max(d for _, d in again)))}. Saved by {by}." if again
                                                            else f"participation had ended, and {by} corrected the record."),
                              push_body=f"{who} is back in the study.", urgent=True, route=route[0], params=route[1]))
        ch = schedule_changes(before, after, today)
        parts = [f"{len(ch[k])} visit{'s' if len(ch[k]) != 1 else ''} {k}" for k in ("added", "cancelled", "moved") if ch[k]]
        if parts:
            cause = f" after {events[-1]['name']}" if events else f" after {names[was['how']]} was undone" if was and not left else ""
            # "3 visits cancelled after Dropout: Week 8, Week 12."; with several kinds each list says which it is.
            lists = [(k, ", ".join(visit_label(v) for v in ch[k][:6])) for k in ("added", "cancelled", "moved") if ch[k]]
            detail = f": {lists[0][1]}" if len(lists) == 1 else ". " + "; ".join(f"{k.capitalize()}: {names_}" for k, names_ in lists)
            stamp = "|".join(sorted(visit_key(v) + str(v.get("date")) for k in ch for v in ch[k]))
            for to in ("pi", "crc"):
                out.append(notice(to, "S11", f"S11:{patient['id']}:{save}:{hashlib.sha1(stamp.encode()).hexdigest()[:16]}", "Schedule changed",
                                  f"{staff_name(patient)}: {', '.join(parts)}{cause}{detail}.",
                                  push=False, route=route[0], params=route[1]))
    return out


# ------------------------------------------------------------------------------------------------
# Digests for one staff member (S1 daily, S5 tomorrow, S21 weekly)

def _plural(n: int, word: str) -> str:
    return f"{n} {word}{'' if n == 1 else 's'}"


def daily_summary(user_id: str, totals: dict, day: date) -> Optional[dict]:
    """S1, from 07:00: only when something is due."""
    if not (totals.get("today") or totals.get("overdue") or totals.get("questions")):
        return None
    text = f"{_plural(totals.get('today', 0), 'visit')} today, {totals.get('overdue', 0)} overdue, " \
           f"{_plural(totals.get('questions', 0), 'question')} to answer."
    return notice("self", "S1", f"S1:{user_id}:{day}", "Today at your site", text, route="/(app)/clinical/action-board")


def tomorrow_summary(user_id: str, totals: dict, day: date) -> Optional[dict]:
    """S5, from 16:00: tomorrow's visits to confirm with the patients (there is no booking feature yet)."""
    n = totals.get("tomorrow", 0)
    if not n:
        return None
    return notice("self", "S5", f"S5:{user_id}:{day}", "Confirm tomorrow's visits",
                  f"{_plural(n, 'visit')} tomorrow to confirm with the patients.", push=False,
                  route="/(app)/clinical/team-calendar")


def weekly_summary(user_id: str, totals: dict, day: date) -> Optional[dict]:
    """S21, Monday from 08:00 (PI)."""
    if not (totals.get("week") or totals.get("overdue") or totals.get("enrolled")):
        return None
    return notice("self", "S21", f"S21:{user_id}:{day}", "This week",
                  f"{_plural(totals.get('week', 0), 'visit')} due, {totals.get('overdue', 0)} overdue, "
                  f"{totals.get('enrolled', 0)} enrolled in the last 7 days.", push=False,
                  route="/(app)/clinical/action-board")


def add_counts(into: dict, counts: dict) -> None:
    for k, v in counts.items():
        into[k] = into.get(k, 0) + v


def recipients(patient: dict, to: str) -> list[str]:
    """User ids for a notice's ``to`` on this patient (a CRC notice falls back to the PI when there is no CRC)."""
    if to == "pi":
        return [patient["pi_id"]] if patient.get("pi_id") else []
    if to == "crc":
        return [patient["crc_id"]] if patient.get("crc_id") else ([patient["pi_id"]] if patient.get("pi_id") else [])
    if to == "patient":
        return [patient["user_id"]] if patient.get("user_id") else []
    return []


def unique(ids: Iterable[str]) -> list[str]:
    return list(dict.fromkeys(i for i in ids if i))
