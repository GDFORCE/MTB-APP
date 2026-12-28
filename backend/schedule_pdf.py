"""A trial's visit schedule as a PDF (2026-12-28, owner; screen 245): the trial, the version, every visit with its day, its
window and its tests, and who approved it when. The words are those of the schedule page (``timeline.ts`` in the app)."""
from __future__ import annotations

import re
from datetime import datetime, timezone
from typing import List

import brief_service as bs
import local_day
import role_report_files

HEADERS, WIDTHS = ["Part", "Visit", "Day", "Window", "Tests"], [1.6, 2.8, 1.3, 1.6, 6]


def _range(v: dict) -> str:
    a, b = v.get("day_from"), v.get("day_to")
    if a is not None and b is not None:
        return f"Day {a}" if a == b else f"Day {a} to {b}"
    return f"from Day {a}" if a is not None else f"up to Day {b}" if b is not None else ""


def day_of(v: dict) -> str:
    week = str(v.get("week") if v.get("week") is not None else "").strip()
    if re.fullmatch(r"-?\d+(\.\d+)?", week):
        return f"Week {week}"
    return f"Day {v['day']}" if v.get("day") is not None else _range(v) or "No fixed day"


def window_of(v: dict) -> str:
    before, after = v.get("window_before") or 0, v.get("window_after") or 0
    days = lambda n: f"{n} day{'' if n == 1 else 's'}"  # noqa: E731
    if before or after:
        return f"±{days(before)}" if before == after else f"{days(before)} before to {days(after)} after"
    return "Exact day" if v.get("day") is not None else ""


def rows_of(brief: dict) -> List[list]:
    out = bs.outline(brief)
    periods = {p["id"]: re.sub(r"\s*\(.*$", "", p.get("name") or "").strip() for p in out["periods"]}
    rows: List[list] = []
    for v in out["visits"]:
        tests = list(dict.fromkeys(bs._label_of(a) + (f", {a['condition']}" if a.get("condition") else "")
                                   for a in out["activities"] if v["id"] in a["visits"]))
        more = " (by phone)" if re.search(r"tele|phone|call", v.get("mode") or "", re.I) else ""
        more += " (repeats)" if re.search(r"\bevery\b|\brepeats?\b|\bannual|\byearly\b|\bcycles?\b", v.get("note") or "", re.I) else ""
        rows.append([periods.get(v.get("period")) or "", f"{v['id']} · {v.get('name') or ''}{more}", day_of(v), window_of(v), "; ".join(tests)])
    return rows


def build(trial: dict, doc: dict, who: dict, foot: str) -> bytes:
    """``who``: schedule_approval.shown (who approved it, or who saved an older one)."""
    named = who.get("approved") or who.get("saved") or {}
    line = f"{'Approved' if who.get('approved') else 'Saved'}{' by ' + named['name'] if named.get('name') else ''}" if named else ""
    at = named.get("at")
    if isinstance(at, datetime):
        at = (at if at.tzinfo else at.replace(tzinfo=timezone.utc)).astimezone(local_day.now().tzinfo)
        line += f" on {at.day} {at:%b %Y, %H:%M}"
    title = trial.get("title") or ""
    line = " ".join(x for x in (line + "." if line else "", "Made by AI from the protocol. Compare it with the protocol before you use it.") if x)
    return role_report_files.build("pdf", f"Visit schedule · {trial.get('protocol_id') or title}",
                                   [x for x in (title, f"Version {doc['version']}", line) if x], HEADERS, rows_of(doc["brief"]), WIDTHS, foot)[0]
