"""Screening a patient again after "not eligible" (2026-12-27, owner: an event the protocol has must act as the protocol
says). A schedule template reads one answer per question, so the old "not eligible" kept every visit cancelled also after
"Rescreening" was logged. Here the first screening is put aside (``record["again"]``) when the protocol's event for it is
logged: the template then reads only the new screening, the first one stays on the record, and removing the event brings it
back. Whether an event really restarts the screening visit, or only has a test repeated, is asked of the template itself."""

from __future__ import annotations

import re
from typing import Any, Callable

_SAYS_SO = re.compile(r"\bre-?screen", re.I)
_REPEATS = re.compile(r"\bre-?(test|check|assess|evaluat)|\brepeat|\bsecond (screening|test)|\bnew screening", re.I)
_SCREENING = re.compile(r"\bscreen|\beligib", re.I)
_AFTER_FAILING = re.compile(r"\bfail|not eligible|ineligible|not met|out[- ]of[- ]range|indeterminate|erroneous|\bonce\b|\bone (more|re)", re.I)
_NOT_THIS = re.compile(r"\breplacement\b|\bnew (participant|patient|subject)\b", re.I)
_TWICE = re.compile(r"\b(twice|two times)\b", re.I)


def _said(event: dict) -> str:
    """The event's own words, without the sentences that only say the protocol has no such rule."""
    parts = [event.get("name"), event.get("trigger"), *[x.get("effect") for x in event.get("effects") or []], event.get("note")]
    said = [s for p in parts for s in re.split(r"(?<=[.;])\s+", str(p or "").replace("_", " ")) if s]
    return ". ".join(s for s in said if not re.search(r"\b(no|not|without|never)\b[^.;]{0,60}(re-?screen|re-?test|repeat)", s, re.I))


def events(brief: dict) -> list[dict]:
    """The protocol's events that let a patient who did not pass be screened or tested again: {event, name, text, pages,
    dateInput, times, afterDays}. ``times`` and ``afterDays`` are None unless the protocol says them."""
    types = {i["id"]: i.get("type") for i in brief.get("inputs") or [] if i.get("id")}
    out = []
    for e in brief.get("events") or []:
        read = e.get("screen_again")                      # written by the protocol reading since 2026-12-27
        said = _said(e)
        if not isinstance(read, dict):
            read = {}
            if _NOT_THIS.search(said) or not (_SAYS_SO.search(said) or _REPEATS.search(said) and _SCREENING.search(said)
                                              and _AFTER_FAILING.search(said)):
                continue
        dated = [k for k in e.get("inputs") or [] if types.get(k) == "date"]
        own = [k for k in dated if k == f"{str(e['id']).lower()}_date" or re.search(r"re-?screen|re-?test|repeat", k, re.I)]
        effects = [str(x["effect"]) for x in e.get("effects") or [] if x.get("effect")]
        first = next((x for x in effects if _SAYS_SO.search(x) or _REPEATS.search(x)), effects[0] if effects else str(e.get("trigger") or ""))
        times = read["times"] if _stated(read.get("times")) else 2 if _TWICE.search(said) \
            else 1 if _SAYS_SO.search(said) and re.search(r"\b(once|one re-?screen\w*|a single re-?screen\w*|single re-?screen\w*)\b", said, re.I) \
            else 1 if re.search(r"\b(repeated|retested|re-tested) (only )?once\b", said, re.I) else None
        out.append({"event": e["id"], "name": e.get("name") or e["id"], "text": plain(first), "pages": (e.get("src") or {}).get("pages") or [],
                    "dateInput": (own or dated or [None])[0] if len(dated) == 1 or own else None,
                    "times": times, "afterDays": read["after_days"] if _stated(read.get("after_days")) and _in_words(read["after_days"], said) else None})
    return out


def _stated(n) -> bool:
    return isinstance(n, int) and not isinstance(n, bool) and n > 0


_WORDS = "one two three four five six seven eight nine ten eleven twelve thirteen fourteen".split()


def _in_words(days: int, said: str) -> bool:
    """The number of days is in the event's own text (as days or as whole weeks): the day filled in for the new screening
    is never one the reading worked out by itself."""
    for n, unit in ((days, "day"), (days // 7 if days % 7 == 0 else 0, "week")):
        if n and re.search(rf"\b({n}{'|' + _WORDS[n - 1] if n <= len(_WORDS) else ''})[ -]+(\w+ )?{unit}", said, re.I):
            return True
    return False


def plain(text: str) -> str:
    """Without the reading's own codes ("LE9: E6: one rescreening" -> "One rescreening")."""
    text = re.sub(r"^\s*(?:[A-Z]{1,3}\d+[a-z]?\s*:\s*)+", "", text).strip().rstrip(";,: ")
    return text[:1].upper() + text[1:]


def answers(brief: dict) -> list[dict]:
    """The other answers of the eligibility question that keep the patient in screening ("retest lab"): {input, value, text,
    pages}. One that says the same as an event of the protocol ("rescreen") names that ``event``: giving this answer asks
    for the day of the new screening, which only the event carries."""
    can = {x["event"] for x in events(brief)}
    by_event = next((e["id"] for e in brief.get("events") or [] if e["id"] in can and _SAYS_SO.search(_said(e))), None)
    first = screening_visits(brief)
    out = []
    for d in brief.get("decisions") or []:
        asked = next((i for i in brief.get("inputs") or [] if d["id"] in (i.get("triggers") or []) and i.get("choices")), None)
        if not asked or d.get("at") not in first:
            continue
        for value in asked["choices"]:
            words = str(value).replace("_", " ")
            if not (_SAYS_SO.search(words) or _REPEATS.search(words)
                    or re.search(r"\bprolong|\btemporar", words, re.I)):
                continue
            said = next((c for c in re.split(r"(?<=[.;])\s+", str(d.get("effect") or "")) if words.lower() in c.lower()), "")
            text = re.sub(r"^.*?" + re.escape(words) + r"\s*(->|:|=)?\s*", "", said, flags=re.I)
            out.append({"input": asked["id"], "value": value, "text": plain(text), "pages": (d.get("src") or {}).get("pages") or [],
                        "event": by_event if _SAYS_SO.search(words) else None})
    return out


def _day(entry: dict) -> str:
    return str(entry.get("date") or "")[:10]


def _own(brief: dict, event: str) -> list[str]:
    return next((list(e.get("inputs") or []) for e in brief.get("events") or [] if e.get("id") == event), [])


def _restore(record: dict, item: dict) -> dict:
    """The record with an earlier screening put back. What was entered for the new screening of the same visit or question
    goes: it belonged to an event that did not happen."""
    inputs = {**record.get("inputs", {}), **(item.get("inputs") or {})}
    visits = {**record.get("visits", {}), **(item.get("visits") or {})}
    return {**record, "inputs": inputs, "visits": visits} | ({"left": item["left"]} if item.get("left") else {})


def undo_problem(brief: dict, record: dict) -> str | None:
    """Why the event of an earlier screening cannot be removed yet: its new screening already has entries of its own, and
    putting the first one back would lose them."""
    names = {x["id"]: x.get("name") or x["id"] for k in ("visits", "events") for x in brief.get(k) or [] if x.get("id")}
    for item in record.get("again") or []:
        rows = (record.get("inputs") or {}).get(item["event"]) or []
        if any(str(e.get("value") or "")[:10] == item["date"] for e in rows) or len(rows) >= sum(
                i["event"] == item["event"] for i in record.get("again") or []):
            continue
        visit = next((v for v in item.get("visits") or {} if (record.get("visits") or {}).get(v)), None)
        answer = next((i for i in item.get("inputs") or {} if (record.get("inputs") or {}).get(i)), None)
        if visit or answer:
            what = f"{names.get(visit, visit)} is" if visit else f"{str(answer).replace('_', ' ').capitalize()} is"
            return (f"{what} already recorded again after {names.get(item['event'], item['event'])}. Remove that entry first, "
                    "then the first result can be put back.")
    return None


def _aside(brief: dict, record: dict, event: str, day: str, *, visits: bool, also: set[str]) -> tuple[dict, dict]:
    """(the record without the earlier screening, what was taken out). ``visits``: the screening visit itself takes place
    again, so its visits, its answers and the dates planned after it belong to the first one; ``also``: single questions
    or events that ended the study."""
    known = {v["id"] for v in brief.get("visits") or []}
    specs = {i["id"]: i for i in brief.get("inputs") or [] if i.get("id")}
    keep_with_event = {event, *_own(brief, event)}
    failed = max([_day(e) for k in also for e in (record.get("inputs") or {}).get(k) or [] if _day(e)]
                 + ([record["left"]["date"]] if record.get("left") else []), default="")
    inputs, out_inputs = {}, {}
    for iid, entries in (record.get("inputs") or {}).items():
        spec = specs.get(iid) or {}
        if iid in also:
            gone = [e for e in entries if _day(e) <= day]
        elif iid in keep_with_event or not visits:
            gone = []
        elif spec.get("type") == "date":                  # a day planned to follow the failed screening
            gone = [e for e in entries if failed and str(e.get("value") or "")[:10] > failed]
        else:
            gone = [e for e in entries if spec.get("stage") in known and _day(e) < day]
        kept = [e for e in entries if e not in gone]
        if gone:
            out_inputs[iid] = gone
        if kept:
            inputs[iid] = kept
    stay, out_visits = {}, {}
    for vid, rows in (record.get("visits") or {}).items():
        gone = [o for o in rows if visits and _day(o) < day]
        kept = [o for o in rows if o not in gone]
        if gone:
            out_visits[vid] = gone
        if kept:
            stay[vid] = kept
    item: dict[str, Any] = {"event": event, "date": day, "inputs": out_inputs, "visits": out_visits}
    if failed:
        item["failed"] = failed
    rest = {k: v for k, v in record.items() if k not in ("inputs", "visits", "left")}
    left = record.get("left")
    if left and left.get("how") == "screen_fail" and left["date"] <= day:
        item["left"] = left
    elif left:
        rest["left"] = left
    return {**rest, "inputs": inputs, "visits": stay}, item


def settle(brief: dict, record: dict, run: Callable[[dict], dict | None]) -> dict:
    """The record as the template should read it: every earlier screening put aside for each logged event that screens the
    patient again, and put back for one whose event was removed. ``run(record)`` is the template's answer or None. The
    same record always gives the same one, and a record already settled comes back as it is."""
    allowed = {e["event"] for e in events(brief)}
    logged = [(eid, str(e.get("value") or "")[:10]) for eid in allowed for e in (record.get("inputs") or {}).get(eid) or []]
    items = list(record.get("again") or [])
    if not logged and not items:
        return record
    logged = sorted(set(logged), key=lambda x: (x[1], x[0]))
    free = [x for x in logged if x not in [(i["event"], i["date"]) for i in items]]
    out = {k: v for k, v in record.items() if k != "again"}
    kept: list[dict] = []
    for item in items:
        if (item["event"], item["date"]) in logged:
            kept.append(item)
            continue
        moved = next((x for x in free if x[0] == item["event"]), None)
        if moved:                                         # the day of the new screening was changed
            free.remove(moved)
            kept.append({**item, "date": moved[1]})
        else:
            out = _restore(out, item)
    screening = screening_visits(brief)
    for event, day in free:
        found = _first_screening(brief, out, event, day, run, screening)
        if found:
            out, item = found
            kept.append(item)
    return {**out, "again": sorted(kept, key=lambda i: i["date"])} if kept else out


def screening_visits(brief: dict) -> set[str]:
    """The visits of the screening phase: the phase in which a schedule starts and whether the patient is eligible is
    decided. A protocol that names no such decision: the phase each schedule starts with."""
    first, visits = {}, {v["id"]: v for v in brief.get("visits") or [] if v.get("id")}
    for v in visits.values():
        first.setdefault(v.get("schedule"), v.get("period"))
    decided = {visits[d["at"]].get("period") for d in brief.get("decisions") or [] if d.get("at") in visits
               and _SCREENING.search(f"{d.get('what')} {' '.join(map(str, d.get('values') or []))}")
               and visits[d["at"]].get("period") == first.get(visits[d["at"]].get("schedule"))}
    return {k for k, v in visits.items() if (v.get("period") in decided if decided else v.get("period") == first.get(v.get("schedule")))}


def only_screened(brief: dict, record: dict) -> bool:
    """No visit after the screening phase took place."""
    first = screening_visits(brief)
    return not any(o.get("status") == "done" for vid, rows in (record.get("visits") or {}).items() if vid not in first for o in rows)


def _open_on(value: dict | None, day: str) -> bool:
    return any(isinstance(e, dict) and not e.get("actual") and str(e.get("target") or "")[:10] == day
               and str(e.get("status") or "planned") in ("planned", "undated", "waiting", "on_hold") for e in (value or {}).get("visits") or [])


def _over(value: dict | None) -> bool:
    return value is None or bool(value.get("ended"))


def _first_screening(brief: dict, record: dict, event: str, day: str, run: Callable[[dict], dict | None],
                     screening: set[str]) -> tuple[dict, dict] | None:
    left = (record.get("left") or {}).get("how") == "screen_fail" and record["left"]["date"] <= day
    if record.get("left") and not left:
        return None                                       # withdrew or dropped out: not a screening failure
    inputs = record.get("inputs") or {}
    types = {i["id"]: i.get("type") for i in brief.get("inputs") or [] if i.get("id")}
    logged = {e["id"] for e in brief.get("events") or [] if e.get("id")}
    could = [k for k, entries in inputs.items() if k != event and k not in _own(brief, event)
             and (k in logged or types.get(k) in ("bool", "choice")) and any(_day(e) <= day for e in entries)]
    was = {**record, "inputs": {k: v for k, v in inputs.items() if k != event and k not in _own(brief, event)}}
    ended = left or _over(run(was))
    # the answers or events that ended it: without them (and with the new screening logged) the patient is in the study
    also: set[str] = set()
    if ended:
        def without(ids: set[str]) -> bool:
            return not _over(run(_aside(brief, record, event, day, visits=False, also=ids)[0]))
        if not without(set()):
            also = next(({k} for k in could if without({k})), None) or (set(could) if could and without(set(could)) else set())
            if not also:
                return None
    elif any(o for vid, rows in (record.get("visits") or {}).items() if vid not in screening for o in rows):
        return None                                       # already past screening: the template alone decides
    else:                                                 # "rescreen" given as the answer: it belongs to the first screening
        same = {(a["input"], str(a["value"])) for a in answers(brief) if a["event"] == event}
        also = {k for k in could if any((k, str(e.get("value"))) in same for e in inputs[k])}
    again, item = _aside(brief, record, event, day, visits=True, also=also)
    value = run(again)
    if not _over(value) and _open_on(value, day):
        return again, item                                # the screening visit itself takes place again on that day
    if not ended and not also:
        return None
    once, item = _aside(brief, record, event, day, visits=False, also=also)
    return once, item                                     # a test is repeated: only the answer is asked again


def summary(brief: dict, record: dict, names: Callable[[str], str]) -> list[dict]:
    """The earlier screenings for the staff's page: [{event, name, date, failed, how, visits, answers}]."""
    title = {e["id"]: e.get("name") or e["id"] for e in brief.get("events") or [] if e.get("id")}
    visit = {v["id"]: v.get("name") or v["id"] for v in brief.get("visits") or []}
    return [{"event": i["event"], "name": title.get(i["event"], i["event"]), "date": i["date"], "failed": i.get("failed"),
             "how": (i.get("left") or {}).get("how"),
             "visits": [{"name": visit.get(vid, vid), "date": o["date"], "status": o["status"]}
                        for vid, rows in (i.get("visits") or {}).items() for o in rows],
             "answers": [{"name": names(iid), "value": e["value"], "date": e["date"]}
                         for iid, entries in (i.get("inputs") or {}).items() for e in entries]}
            for i in record.get("again") or []]


def offered(brief: dict, record: dict) -> list[dict]:
    """The protocol's ways to go on that are not used up for this patient; ``used`` says how often each was."""
    out = []
    for e in events(brief):
        used = sum(i["event"] == e["event"] for i in record.get("again") or [])
        out.append({**e, "used": used, "left": e["times"] is None or used < e["times"]})
    return out
