"""What is different between two versions of a trial's visit schedule (2026-12-28, owner; no. 242). Visits are compared as
themselves, never by their place in the list: by their name in the same schedule, then by their id. Works on the saved
briefs, without AI."""
from __future__ import annotations

import re
from typing import Any, List

import brief_service as bs
import schedule_pdf

MOST_TESTS = 12


def _plain(text: Any) -> str:
    return re.sub(r"[^a-z0-9]+", " ", str(text or "").lower()).strip()


def pairs(old: List[dict], new: List[dict]) -> tuple[List[tuple[dict, dict]], List[dict], List[dict]]:
    """(the same visit in both, only new, only old)."""
    left, matched = list(old), []
    waiting = list(new)
    where = lambda v: v.get("schedule") or "main"  # noqa: E731
    without_day = lambda v: re.sub(r"\b(day|week|d|w)\s*(minus)?\s*\d+\b", "", _plain(re.sub(r"\(.*?\)", "", str(v.get("name") or "")))).strip()  # noqa: E731
    tests = [
        lambda a, b: a["id"] == b["id"] and _plain(a.get("name")) == _plain(b.get("name")) and where(a) == where(b),
        lambda a, b: _plain(a.get("name")) == _plain(b.get("name")) and where(a) == where(b),
        # "Visit 3 Interim (Day 8)" became "Visit 3 Interim (Day 10)"
        lambda a, b: bool(without_day(a)) and without_day(a) == without_day(b) and where(a) == where(b),
        lambda a, b: a["id"] == b["id"],
    ]
    for same in tests:
        for b in list(waiting):
            fits = [a for a in left if same(a, b)]
            if len(fits) == 1:                      # two that fit: only a surer rule may choose
                matched.append((fits[0], b))
                left.remove(fits[0])
                waiting.remove(b)
    return matched, waiting, left


def _tests(brief: dict, visit: str) -> dict[str, str]:
    out: dict[str, str] = {}
    for a in brief.get("activities") or []:
        if visit in (a.get("visits") or []):
            out[_plain(f"{a.get('activity')} {a.get('variant') or ''}")] = bs._label_of(a)
    return out


def _day(v: dict) -> str:
    """The day itself; the week only when the protocol names no day."""
    return f"Day {v['day']}" if v.get("day") is not None else schedule_pdf._range(v) or schedule_pdf.day_of(v)


def _when(v: dict) -> str:
    day, window = _day(v), schedule_pdf.window_of(v)
    return f"{day}, {window}" if window and window != "Exact day" else day


def _phone(v: dict) -> bool:
    return bool(re.search(r"tele|phone|call", v.get("mode") or "", re.I))


def compare(old: dict, new: dict) -> List[dict]:
    """Rows ``{kind: changed | added | removed, name, text}``, in the order of the new schedule; what is gone comes last."""
    matched, added, removed = pairs(old.get("visits") or [], new.get("visits") or [])
    of = {b["id"]: a for a, b in matched}
    rows: List[dict] = []
    for v in new.get("visits") or []:
        name, was = v.get("name") or v["id"], of.get(v["id"])
        if was is None:
            rows.append({"kind": "added", "name": name, "text": f"New, {_when(v)[:1].lower() + _when(v)[1:] if _day(v) == 'No fixed day' else 'on ' + _when(v)}"})
            continue
        if _day(was) != _day(v):
            rows.append({"kind": "changed", "name": name, "text": f"{_day(was)} \u2192 {_day(v)}"})
        if schedule_pdf.window_of(was) != schedule_pdf.window_of(v):
            say = lambda x: schedule_pdf.window_of(x) or "no window"  # noqa: E731
            rows.append({"kind": "changed", "name": name, "text": f"Window: {say(was)} \u2192 {say(v)}"})
        if _phone(was) != _phone(v):
            rows.append({"kind": "changed", "name": name, "text": "Now a phone call" if _phone(v) else "Now at the hospital, before by phone"})
        if _plain(was.get("name")) != _plain(name) and _plain(re.sub(r"\(.*?\)", "", was.get("name") or "")) != _plain(re.sub(r"\(.*?\)", "", name)):
            rows.append({"kind": "changed", "name": name, "text": f"Was called \u201c{was.get('name') or was['id']}\u201d"})
        before, now = _tests(old, was["id"]), _tests(new, v["id"])
        for kind, some, words in (("added", [now[k] for k in now if k not in before], "New test"), ("removed", [before[k] for k in before if k not in now], "Not done any more")):
            for label in some[:MOST_TESTS]:
                rows.append({"kind": kind, "name": f"{label} at {name}", "text": words})
            if len(some) > MOST_TESTS:
                rows.append({"kind": kind, "name": f"{len(some) - MOST_TESTS} more tests at {name}", "text": words})
    rows += [{"kind": "removed", "name": v.get("name") or v["id"], "text": "This visit is not in the new schedule"} for v in removed]
    for key, what in (("events", "name"), ("decisions", "what")):
        a = {_plain(e.get(what)): e.get(what) for e in old.get(key) or [] if e.get(what)}
        b = {_plain(e.get(what)): e.get(what) for e in new.get(key) or [] if e.get(what)}
        label = "If something happens" if key == "events" else "Question asked at a visit"
        rows += [{"kind": "added", "name": b[k], "text": label} for k in b if k not in a]
        rows += [{"kind": "removed", "name": a[k], "text": label} for k in a if k not in b]
    return rows


def stay_line(on: dict[int, int], newest: int) -> str:
    """``on``: {version: patients}. "4 patients are on version 1. They stay on version 1." """
    parts = [f"{n} patient{'' if n == 1 else 's'} {'is' if n == 1 else 'are'} on version {v}. {'This patient stays' if n == 1 else 'They stay'} on version {v}."
             for v, n in sorted(on.items()) if n and v != newest]
    return " ".join(parts) or "No patient is on an earlier version."
