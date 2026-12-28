"""Every visit of a list of patients in one shape, with the same numbers as on the patient's own page: for the reports
"Visit list" and "Next 30 days" (screen 272) and the list of visits that did not go as the protocol asks (screen 262).

A visit gets into the deviations by itself: it was done outside its days, or missed. Its text is the reason that was typed
when it was saved (``visit_reasons``); only the patient's PI and CRC read it, everybody else sees that one was given. Only
the patient's PI says whether it is minor, major or none; who and when stays with it, and earlier decisions are kept."""
from __future__ import annotations

from datetime import date, datetime, timedelta, timezone
from typing import Any, Callable, Dict, List, Optional

import local_day
import visit_reasons

GIVEN = "Reason given"
DECISIONS = {"minor": "Minor", "major": "Major", "none": "None"}
AHEAD_DAYS = 30


def _iso(value: Any, zone: Any = None) -> str:
    if isinstance(value, datetime):
        value = (value if value.tzinfo else value.replace(tzinfo=timezone.utc)).astimezone(zone) if zone else value
        return value.date().isoformat()
    return str(value or "")[:10]


def _days(iso: str) -> Optional[date]:
    try:
        return date.fromisoformat(iso)
    except ValueError:
        return None


def _of_brief(p: dict, result: dict) -> List[dict]:
    out = []
    for v in result.get("visits") or []:
        if v.get("status") not in ("planned", "waiting", "done", "missed"):
            continue
        done = v["status"] == "done"
        planned, first, last = _iso(v.get("planned") or (None if done else v.get("date"))), _iso(v.get("earliest")), _iso(v.get("latest"))
        closes = last or planned
        state = "Done" if done else "Missed" if v["status"] == "missed" else \
            "Overdue" if v["status"] == "planned" and closes and closes < str(result["asOf"])[:10] else "Planned"
        n = int(v.get("n") or 1)
        out.append({"patient_id": p["id"], "trial_id": p["trial_id"], "key": f"{v['visit']}#{n}", "ref": {"visit": v["visit"], "n": n},
                    "name": f"{v['name']}{f' ({n})' if n > 1 and not v['name'].rstrip().endswith(f'({n})') else ''}", "planned": planned, "first": first, "last": last,
                    "real": _iso(v.get("date")) if done else "", "state": state})
    return out


DONE = ("completed", "screen_pass", "screen_fail")


def _of_rows(p: dict, rows: List[dict], status: Callable[[dict], str], zone: Any) -> List[dict]:
    out = []
    for r in rows:
        now = status(r).lower()
        if now in ("cancelled", "not_applicable", "withdrawn", "dropout"):
            continue
        done = now in DONE
        out.append({"patient_id": p["id"], "trial_id": p["trial_id"], "key": f"row:{r['id']}", "ref": {"row": r["id"]}, "name": r.get("name") or "Visit",
                    "planned": _iso(r.get("scheduled_date")), "first": _iso(r.get("window_start")), "last": _iso(r.get("window_end")),
                    "real": _iso(r.get("actual_visit_at") or r.get("scheduled_date"), zone) if done else "",
                    "state": "Done" if done else {"missed": "Missed", "overdue": "Overdue"}.get(now, "Planned")})
    return out


async def visits(db: Any, patients: List[dict], today: str, schedules_for: Callable, status: Callable[[dict], str], zone: Any) -> List[dict]:
    """The visits of these patients. ``late``: days outside the allowed days, below 0 when early; for a visit that is not
    recorded and whose days are over, how long ago they ended."""
    worked = await schedules_for(db, patients, today)
    older = [p["id"] for p in patients if p.get("brief") is None]
    rows: Dict[str, List[dict]] = {}
    for r in await db.visit_instances.find({"patient_id": {"$in": older}}, {"_id": 0}).to_list(None) if older else []:
        rows.setdefault(r["patient_id"], []).append(r)
    out = []
    read_today = today == local_day.today().isoformat()
    for p in patients:
        # Their hospital's day (no. 275); the late ones below count from it.
        day = str(worked[p["id"]][1]["asOf"])[:10] if p["id"] in worked else local_day.start_for(p["id"]).date().isoformat() if read_today else today
        found = _of_brief(p, worked[p["id"]][1]) if p["id"] in worked else _of_rows(p, rows.get(p["id"], []), status, zone)
        for v in found:
            v["late"] = visit_reasons.gap(v["first"], v["last"], v["planned"], v["real"]) if v["real"] else 0
            if v["state"] == "Overdue":
                v["late"] = visit_reasons.gap("", v["last"] or v["planned"], "", day)
        out += found
    return out


async def with_reasons(db: Any, rows: List[dict], reads: set) -> None:
    """``reason`` and ``reason_by`` on every visit: the words for the patients in ``reads``, else that one was given."""
    ids = list({r["patient_id"] for r in rows})
    kept: Dict[tuple, List[dict]] = {}
    for x in sorted(await db.visit_reasons.find({"patient_id": {"$in": ids}}).to_list(None), key=lambda x: str(x["at"])):
        for a in x.get("about") or []:
            ref = f"row:{a['row']}" if a.get("row") else f"{a['visit']}#{a.get('n') or 1}" if a.get("visit") else None
            if ref:
                kept.setdefault((x["patient_id"], ref), []).append(x)
    for r in rows:
        said = kept.get((r["patient_id"], r["key"])) or []
        # The one about its days comes first: a later correction of a typing mistake says nothing about them.
        best = [x for x in said if x["kind"] == "missed" or x.get("days")] or said
        r["reason"] = "" if not best else best[-1]["text"] if r["patient_id"] in reads else GIVEN
        r["reason_by"] = best[-1].get("by_name") or "" if best and r["patient_id"] in reads else ""


def window(r: dict) -> str:
    a, b = _days(r["first"]), _days(r["last"])
    return visit_reasons.span(a, b) if a and b else f"from {visit_reasons.words(a)}" if a else f"until {visit_reasons.words(b)}" if b else ""


def late_words(days: int) -> str:
    return "" if not days else f"{abs(days)} day{'' if abs(days) == 1 else 's'} {'late' if days > 0 else 'early'}"


def coming(rows: List[dict], today: str) -> List[dict]:
    """Every visit that can still take place in the next 30 days, by its day."""
    end = (date.fromisoformat(today) + timedelta(days=AHEAD_DAYS)).isoformat()
    soon = [r for r in rows if r["state"] == "Planned" and (r["planned"] or r["first"]) and
            (today <= (r["planned"] or r["first"]) <= end or (r["first"] and r["first"] <= end and (r["last"] or r["planned"]) >= today))]
    return sorted(soon, key=lambda r: r["planned"] or r["first"])


def deviating(rows: List[dict]) -> List[dict]:
    return [r for r in rows if r["state"] == "Missed" or (r["state"] == "Done" and r["late"])]


def what_happened(r: dict) -> str:
    days = window(r) or (visit_reasons.words(r["planned"]) if r["planned"] else "")
    if r["state"] == "Missed":
        return f"Missed{f' ({days})' if days else ''}"
    return f"Done on {visit_reasons.words(r['real'])}, {late_words(r['late'])}{f' ({days})' if days else ''}"


def _same(r: dict) -> str:
    return f"{r['state']}:{r['real']}:{r['late']}"


async def with_decisions(db: Any, rows: List[dict]) -> None:
    """``decision`` {what, by, at}. One about the visit as it was before it was changed no longer counts: the PI looks again."""
    kept = {(d["patient_id"], d["key"]): d for d in await db.visit_deviations.find(
        {"patient_id": {"$in": list({r["patient_id"] for r in rows})}}).to_list(None)}
    for r in rows:
        d = kept.get((r["patient_id"], r["key"]))
        r["decision"] = {"what": d["decision"], "by": d["by_name"], "at": d["at"].isoformat() + ("" if d["at"].tzinfo else "+00:00")} if d and d["about"] == _same(r) else None


async def decide(db: Any, user: dict, r: dict, decision: str) -> None:
    now = datetime.now(timezone.utc)
    key = f"{r['patient_id']}:{r['key']}"
    old = await db.visit_deviations.find_one({"_id": key})
    row = {"patient_id": r["patient_id"], "trial_id": r["trial_id"], "key": r["key"], "about": _same(r), "decision": decision,
           "by": user["id"], "by_name": user.get("full_name") or "", "at": now}
    await db.visit_deviations.update_one({"_id": key}, {
        "$set": row, **({"$push": {"before": {k: old.get(k) for k in ("about", "decision", "by", "by_name", "at")}}} if old else {})}, upsert=True)
