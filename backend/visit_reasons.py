"""Why a saved visit was changed, why it took place outside its days, or why it was missed (2026-12-28, owner; screens
260 and 261). The server works out by itself whether a reason is needed: something already saved is changed or taken
away, the day lies outside the days the protocol allows, or the visit is marked missed. The person types it; there is no
list to pick from. A reason is kept with who and when in ``visit_reasons`` and is never changed later. People write
health details in it, so only the patient's PI and CRC read it; everybody else sees that a reason was given.

The app first saves with an empty reason. When one is needed the answer is 428 with what to show in the pop-up; the app
saves again with the words typed. An app from before this sends no reason at all and is asked to be updated."""

from __future__ import annotations

from datetime import date, datetime, timezone
from typing import Any, Optional
import uuid

from fastapi import HTTPException

UPDATE_THE_APP = "Please update the app to save this visit."
MIN_LETTERS = 3
MAX_LENGTH = 1000
#: What stands in an audit row for everybody who does not treat the patient.
GIVEN = "A reason was given"

WHY_CHANGED, WHY_THIS_DAY, WHY_MISSED = "Why is this changed?", "Why is it done on this day?", "Why was it missed?"


def _day(value: Any) -> Optional[date]:
    try:
        return date.fromisoformat(str(value or "")[:10])
    except ValueError:
        return None


def words(day: Any, year: bool = True) -> str:
    d = _day(day)
    return f"{d.day} {d.strftime('%b %Y' if year else '%b')}" if d else ""


def span(first: date, last: date) -> str:
    if first == last:
        return words(first, False)
    if (first.year, first.month) == (last.year, last.month):
        return f"{first.day} to {words(last, False)}"
    year = first.year != last.year
    return f"{words(first, year)} to {words(last, year)}"


def gap(earliest: Any, latest: Any, planned: Any, day: Any) -> int:
    """How many days a visit lies outside its allowed days: above 0 late, below 0 early, 0 inside or without a date. A
    visit with a fixed day and no window is outside on every other day."""
    first, last, took = _day(earliest), _day(latest), _day(day)
    if not first and not last:
        first = last = _day(planned)
    if took and last and took > last:
        return (took - last).days
    return (took - first).days if took and first and took < first else 0


def outside(name: str, earliest: Any, latest: Any, planned: Any, day: Any) -> str:
    """The line that says a day is outside the allowed days; "" when it is inside or the visit has no date. A visit with
    a fixed day and no window is outside on every other day."""
    first, last, plan, took = _day(earliest), _day(latest), _day(planned), _day(day)
    fixed = not first and not last
    if fixed:
        first = last = plan
    days = gap(earliest, latest, planned, day)
    if not days:
        return ""
    allowed = f"is planned for {words(first, False)}" if fixed else f"is allowed from {span(first, last)}" if first and last \
        else f"is allowed from {words(first, False)}" if first else f"is allowed until {words(last, False)}"
    return f"{name} {allowed}. You entered {words(took, took.year != (last or first).year)}, {abs(days)} day{'' if abs(days) == 1 else 's'} {'late' if days > 0 else 'early'}."


def ask_for(changes: list[dict], late: list[str], missed: list[str], about: Optional[list[dict]] = None) -> Optional[dict]:
    """What the pop-up shows, or None when no reason is needed. A change that also puts the visit outside its days asks
    once: the change is asked about, and the line about the days stands with it."""
    if not (changes or late or missed):
        return None
    if changes:
        kind, title, question = "changed", f"Change {changes[0]['what']}" if len(changes) == 1 else "Change what was saved", WHY_CHANGED
    elif late:
        kind, title, question = "outside", "This day is outside the window", WHY_THIS_DAY
    else:
        kind, title, question = "missed", f"{missed[0]} was missed", WHY_MISSED
    return {"kind": kind, "title": title, "text": " ".join(late), "question": question, "changes": changes, "about": about or []}


def check(given: Optional[str], ask: Optional[dict]) -> str:
    """The reason to keep, "" when none is needed. 426 for an app from before this, 428 while it is still to type."""
    if not ask:
        return ""
    if given is None:
        raise HTTPException(426, UPDATE_THE_APP)
    text = str(given).strip()
    if sum(c.isalpha() for c in text) < MIN_LETTERS:
        raise HTTPException(428, {"message": "Please write why. A few words are enough.", "reason_needed": ask})
    if len(text) > MAX_LENGTH:
        raise HTTPException(422, f"Please keep the reason under {MAX_LENGTH} letters.")
    return text


async def keep(db: Any, ask: Optional[dict], text: str, user: dict, **where: Any) -> Optional[str]:
    """Stores a reason; ``where`` says whose visit (patient_id, or invitation_id before the patient has joined)."""
    if not ask:
        return None
    rid = str(uuid.uuid4())
    await db.visit_reasons.insert_one({
        "_id": rid, "kind": ask["kind"], "about": ask["about"], "changes": ask["changes"], "days": ask["text"], "text": text,
        "at": datetime.now(timezone.utc), "by": user.get("id"), "by_name": user.get("full_name") or "", **where})
    return rid


async def drop(db: Any, rid: Optional[str]) -> None:
    """The save it belonged to was refused at the last moment: nothing was changed, so nothing needs a reason."""
    if rid:
        await db.visit_reasons.delete_one({"_id": rid})


async def of_patient(db: Any, patient_id: str) -> list[dict]:
    """The reasons kept for a patient, oldest first. Only for the patient's own PI and CRC."""
    rows = await db.visit_reasons.find({"patient_id": patient_id}).to_list(None)
    return [{"kind": r["kind"], "about": r.get("about") or [], "text": r["text"], "by": r.get("by_name") or "",
             "at": r["at"].isoformat() if hasattr(r["at"], "isoformat") else r["at"]}
            for r in sorted(rows, key=lambda r: str(r["at"]))]


# ── Protocol patients (the record of brief_service) ──────────────────────────
STATUS = {"done": "Done", "missed": "Missed"}
REMOVED = "Taken away"


def _occurrences(record: dict, visit: str) -> dict[int, dict]:
    return {int(o.get("n") or 1): o for o in (record.get("visits") or {}).get(visit) or []}


def of_record(sp: dict, old: dict, new: dict, left_words: dict, window: Any) -> Optional[dict]:
    """What one save of a protocol patient's record asks. ``sp``: brief_service.specs. ``window(visit, n)`` gives the
    row of that visit on the schedule as it is without its own entry (or None)."""
    changes: list[dict] = []
    late: list[str] = []
    missed: list[str] = []
    about: list[dict] = []
    for vid, spec in sp["visits"].items():
        was, now = _occurrences(old, vid), _occurrences(new, vid)
        for n in sorted(set(was) | set(now)):
            a, b = was.get(n), now.get(n)
            if a == b:
                continue
            row = window(vid, n) or {}
            name = str(row.get("name") or spec["name"]) + (f" ({n})" if n > 1 else "")
            here = [len(changes), len(late), len(missed)]
            show = lambda o: f"{STATUS[o['status']]} on {words(o['date'])}{' at ' + o['time'] if o.get('time') else ''}"  # noqa: E731
            if a:
                same = b and a.get("status") == b.get("status") and not a.get("time") and not b.get("time")
                changes.append({"what": name, "was": words(a["date"]) if same else show(a),
                                "now": REMOVED if not b else words(b["date"]) if same else show(b)})
            if b and b["status"] == "done" and (not a or a.get("date") != b["date"] or a.get("status") != "done"):
                line = outside(name, row.get("earliest"), row.get("latest"), row.get("date"), b["date"])
                if line:
                    late.append(line)
            elif b and b["status"] == "missed" and not a:
                missed.append(name)
            if here != [len(changes), len(late), len(missed)]:
                about.append({"visit": vid, "n": n, "name": name})
    was, now = old.get("left"), new.get("left")
    how = lambda x: f"{left_words[x['how']]} on {words(x['date'])}" if x else "In the study"  # noqa: E731
    covered = set()
    if was and (not now or any(was.get(k) != now.get(k) for k in ("how", "date", "event"))):
        changes.append({"what": "how the patient left", "was": how(was), "now": how(now)})
        covered = {was.get("event"), *(was.get("before") or {})}            # its own answers go with it
    before, after = old.get("inputs") or {}, new.get("inputs") or {}
    for iid, spec in sp["inputs"].items():
        if iid in covered:
            continue
        gone = [e for e in before.get(iid) or [] if e not in (after.get(iid) or [])]
        come = [e for e in after.get(iid) or [] if e not in (before.get(iid) or [])]
        if not gone:
            continue
        name = str(spec["name"])
        name = name.rsplit(" (", 1)[0] if spec.get("event") else name
        for i, a in enumerate(gone):
            b = come[i] if i < len(come) else None
            only_day = b is not None and a.get("value") == b.get("value")
            changes.append({"what": name, "was": _answer(a, only_day), "now": _answer(b, only_day) if b else REMOVED})
        about.append({"input": iid, "name": name})
    return ask_for(changes, late, missed, about)


def _answer(entry: dict, with_day: bool) -> str:
    value = entry.get("value")
    if _day(value) and len(str(value)) == 10:
        return words(value)
    text = str(value).replace("_", " ")
    text = text[:1].upper() + text[1:]
    return f"{text} ({words(entry.get('date'))})" if with_day else text


# ── Older trials (one stored row for each visit) ─────────────────────────────
RECORDED = {"completed": "Done", "screen_pass": "Done", "missed": "Missed", "screen_fail": "Screen failure",
            "withdrawn": "Withdrawn", "dropout": "Dropout"}


def of_row(inst: dict, status: Optional[str], day: Optional[str], today: str, zone: Any) -> Optional[dict]:
    """The same for one visit of an older trial: ``status`` and ``day`` are what the person sends (None: not sent)."""
    if status is None and not day:
        return None
    at = inst.get("actual_visit_at")
    at = at.replace(tzinfo=at.tzinfo or timezone.utc).astimezone(zone) if isinstance(at, datetime) else None
    was, new = inst.get("status"), status or inst.get("status")
    if day and status not in RECORDED:                  # moved to another day without saying what happened: planned again
        new = "planned"
    before = str((at if was in ("completed", "screen_pass") else None) or inst.get("scheduled_date") or "")[:10]
    after = day or (today if new != was and new in RECORDED else before)
    recorded = was in RECORDED
    if (recorded and was == new and before == after) or not (recorded or new in RECORDED):
        return None
    name = inst.get("name") or "This visit"
    changes, late, missed = [], [], []
    if recorded:
        same = was == new
        changes.append({"what": name, "was": words(before) if same else f"{RECORDED[was]} on {words(before)}",
                        "now": words(after) if same else f"{RECORDED[new]} on {words(after)}" if new in RECORDED else "Not done yet"})
    if new in ("completed", "screen_pass"):
        line = outside(name, inst.get("window_start"), inst.get("window_end"), None if recorded else inst.get("scheduled_date"), after)
        if line:
            late.append(line)
    elif new == "missed" and not recorded:
        missed.append(name)
    return ask_for(changes, late, missed, [{"row": inst.get("id"), "name": name}])
