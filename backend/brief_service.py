"""The brief engine's pure helpers (no database, no HTTP): what Add Patient asks, how an entered record becomes the
template's inputs, running the saved template safely, and turning its answer into the schedule shape every screen
already reads (the program engine's: {asOf, visits: [{visit, n, name, status, date, earliest, latest, ...}], ended,
notes, problems}). Records use the program engine's shape too ({inputs: {id: [{value, date}]}, visits: {V: [{n, date,
status}]}}), so the same forms, schedule list and patient-app rows work for both engines.

The pipeline itself (backend/brief_engine/) always runs as its own process through ``cli``.
"""
from __future__ import annotations

from collections import OrderedDict
from itertools import zip_longest
import hashlib
import json
import datetime
import logging
import os
import re
import subprocess
import sys
import zlib
from pathlib import Path
from threading import Lock
from typing import Any

import brief_records
import screening_again

ENGINE = Path(__file__).resolve().parent / "brief_engine"
RUN_TIMEOUT_S = int(os.getenv("BRIEF_TEMPLATE_RUN_TIMEOUT", "20"))
# How far past today an open-ended series is shown; later occurrences appear as time passes (each read uses today).
HORIZON_DAYS = int(os.getenv("BRIEF_HORIZON_DAYS", "182"))
RecordError = brief_records.RecordError
STATUS = {"planned": "planned", "done": "done", "missed": "missed", "cancelled": "cancelled",
          "on_hold": "waiting", "undated": "waiting", "waiting": "waiting",
          # another arm's or path's visit: the screens leave it out. Before this it fell through to "waiting", so an
          # MDMA participant still saw every Stage 2 (placebo-only) visit (NCT00090064, 2026-12-09).
          "not_applicable": "not_applicable"}


def cli(cmd: str, run: Path, stdin: dict | None = None, timeout: float | None = None) -> dict:
    """Run one engine_cli command on a run folder; its JSON answer (raises RuntimeError with the tail of stderr)."""
    done = subprocess.run([sys.executable, str(ENGINE / "engine_cli.py"), cmd, str(run)], cwd=str(ENGINE),
                          input=json.dumps(stdin) if stdin is not None else None, capture_output=True, text=True,
                          encoding="utf-8", timeout=timeout, env={**os.environ, "PYTHONUTF8": "1"})
    lines = [x for x in (done.stdout or "").splitlines() if x.strip().startswith("{")]
    if done.returncode not in (0, 1) or not lines:
        tail = (done.stderr or done.stdout or "").strip().splitlines()[-6:]
        raise RuntimeError(" ".join(tail)[-900:] or f"engine {cmd} failed")
    return json.loads(lines[-1])


# ------------------------------------------------------------------------------------------------
# What is entered for a patient

def _type(t: str | None) -> str:
    t = (t or "text").lower()
    return {"bool": "yes_no", "map": "text"}.get(t, t)


def _label(identifier: str) -> str:
    return id_words(identifier).capitalize()


def id_words(identifier: str) -> str:
    """A question's id in plain words: "day1_date" -> "day 1 date"."""
    return re.sub(r"\b(day|week|month|visit|cycle)(\d)", r"\1 \2", re.sub(r"[_\s]+", " ", identifier).strip(), flags=re.I)


def _plain(name: str) -> str:
    """An assessment in readable words, its first letter a capital: "vital_signs" -> "Vital signs"."""
    text = re.sub(r"[_\s]+", " ", name).strip()
    return text[:1].upper() + text[1:]


def _label_of(a: dict) -> str:
    return _plain(a["activity"]) + (f" ({a['variant'].replace('_', ' ')})" if a.get("variant") else "")


def condition_words(a: dict) -> str:
    """For whom a test is, as the protocol states it: "only women who can become pregnant (p. 1)"; "" when it says nothing
    (2026-12-28, owner, no. 246). The page is the one the condition itself was read from, else the activity's only page."""
    text = str(a.get("condition") or "")
    pages = [int(n) for n in re.findall(r"\[p(\d+)_b\d+\]", text)] or [n for n in (a.get("src") or {}).get("pages") or [] if isinstance(n, int)]
    text = " ".join(re.sub(r"\s*\[p\d+(?:_b\d+)?\]", "", text).replace("_", " ").split()).strip(" .;")
    if not text or text.lower() in ("none", "always", "n/a", "all", "all patients"):
        return ""
    text = text[0].lower() + text[1:] if len(text) > 1 and text[1].islower() else text
    pages = sorted(set(pages))
    where = ", ".join(x for x in ("footnote" if re.search(r"\bfootnote", f"{a.get('note') or ''}", re.I) and "footnote" not in text.lower() else "",
                                  f"p. {pages[0]}" if len(pages) == 1 else "") if x)
    return f"{text} ({where})" if where else text


#: What the app itself tells a template about a patient (``to_inputs``). A protocol's brief may list one of them as an
#: input ("Missed visits"); nobody enters it, because a visit is marked done or missed on the visit itself (2026-12-27).
KEPT_BY_APP = frozenset({"actual_visit_dates", "missed_visits"})


def specs(brief: dict) -> dict:
    """{inputs: {id: spec}, visits: {id: {name}}}: the rule-book-like map brief_records.clean_record checks against.
    Inputs = the brief's inputs (not ``KEPT_BY_APP``: visits are entered as visits) + one date per event."""
    inputs = {}
    for i in brief.get("inputs") or []:
        if i["id"] in KEPT_BY_APP:
            continue
        inputs[i["id"]] = {"id": i["id"], "name": _label(i["id"]), "type": _type(i.get("type")),
                           "choices": i.get("choices") or None, "stage": i.get("stage"), "note": i.get("note")}
    for e in brief.get("events") or []:
        inputs.setdefault(e["id"], {"id": e["id"], "name": f"{e['name']} ({e['id']}): the day it happened",
                                    "type": "date", "choices": None, "stage": "any", "event": True})
    visits = {v["id"]: {"name": v.get("name") or v["id"]} for v in brief.get("visits") or []}
    return {"inputs": inputs, "visits": visits}


def clean_record(brief: dict, raw: Any, old: dict | None = None) -> dict:
    """``old``: the record stored now. Something entered before in place of what the app keeps is dropped with the next
    save; a new one is refused."""
    given = raw.get("inputs") if isinstance(raw, dict) else None
    for iid in KEPT_BY_APP & set(given) if isinstance(given, dict) else ():
        if given[iid] and given[iid] != ((old or {}).get("inputs") or {}).get(iid):
            raise RecordError(f"{_label(iid)} cannot be typed in. Open the visit and mark it there as done or missed.")
        raw = {**raw, "inputs": {k: v for k, v in raw["inputs"].items() if k != iid}}
    out = brief_records.clean_record(specs(brief), raw)
    # The screenings put aside are the server's own (``settle``): a save keeps the stored ones, whatever the phone sends.
    again = (old if old is not None else raw if isinstance(raw, dict) else {}).get("again")
    if again:
        out["again"] = [_clean_again(brief, item) for item in again if isinstance(item, dict)]
    return out


def _clean_again(brief: dict, item: dict) -> dict:
    kept = brief_records.clean_record(specs(brief), {k: item.get(k) or {} for k in ("inputs", "visits")} | {"left": item.get("left")})
    day = brief_records.day(item.get("date"), "The day of the new screening")
    if item.get("event") not in {e["id"] for e in brief.get("events") or []}:
        raise RecordError(f"{item.get('event')} is not something this protocol records")
    out = {"event": item["event"], "date": day, "inputs": kept["inputs"], "visits": kept["visits"]}
    if item.get("failed"):
        out["failed"] = brief_records.day(item["failed"], "The day the patient did not pass")
    left = item.get("left")
    return out | ({"left": kept.get("left") or left} if left else {})


def settle(doc: dict, record: dict, as_of: str, root: Path) -> dict:
    """The record with every earlier screening put aside, when the protocol's event that screens the patient again was
    logged (``screening_again``). Without such an event nothing is run."""
    code = (doc.get("template") or {}).get("code")

    def run(rec: dict) -> dict | None:
        ran = run_template(code, to_inputs(doc["brief"], rec), as_of, root)
        return ran.get("value") if ran.get("ok") and isinstance(ran.get("value"), dict) else None

    return screening_again.settle(doc["brief"], record or {}, run) if code else record


#: The ways of leaving a study the PI and CRC choose from. "Study completed" is never chosen: it follows the last visit.
LEFT_WORDS = {"screen_fail": "Screen failure", "withdrawn": "Withdrawn", "dropout": "Dropout"}
LEFT_WHY = {"screen_fail": "The patient did not pass screening.",
            "withdrawn": "The patient withdrew from the study.", "dropout": "The patient dropped out: they stopped coming."}


def newly_recorded_ahead(old: dict, new: dict, today: str) -> str | None:
    """The first day still to come ("24 Dec 2027") this save records a visit on, or None. A visit saved with such a
    day before 2026-12-27 does not block the other changes to its record."""
    for vid, rows in (new.get("visits") or {}).items():
        was = {(int(row.get("n") or 1), row.get("date"), row.get("status")) for row in (old.get("visits") or {}).get(vid) or []}
        for row in rows:
            day = str(row.get("date") or "")
            if day > today and (int(row.get("n") or 1), day, row.get("status")) not in was:
                return f"{int(day[8:10])} {datetime.date.fromisoformat(day).strftime('%b %Y')}"
    return None


def open_items(brief: dict, result: dict) -> list[str]:
    """The tasks of a patient's schedule today, as keys: late visits, visits on their last day ("V3#1") and questions.
    Other visits of today are not tasks: Home lists them under Today's visits only (owner, 2026-12-28)."""
    found = attention(brief, result or {})
    day = str((result or {}).get("asOf") or "")[:10]
    last_day = [v for v in found["today"] if str(v.get("latest") or "")[:10] == day]
    return sorted({f"{v['visit']}#{v.get('n') or 1}" for v in found["overdue"] + last_day}
                  | {d["input"] for d in found["decisions"]})


def done_today(earlier: dict | None, before: list[str], after: list[str], today: str) -> dict:
    """What was done today for one patient: kept with the day, so tomorrow it counts from nothing. Something undone is
    asked for again, so it is taken out."""
    kept = (earlier or {}).get("items") or [] if (earlier or {}).get("day") == today else []
    return {"day": today, "items": sorted((set(kept) | (set(before) - set(after))) - set(after))}


def record_changes(brief: dict, old: dict, new: dict, planned: dict | None = None) -> dict:
    """What one save changed, for the audit row: ``title``, ``private_title`` (names an answer or an event: care team
    only) and ``diff`` [{what, from, to, private?}]. ``planned`` {(visit, n): date} is the schedule before the save."""
    sp, diff, titles, visits = specs(brief), [], [], 0
    before, after = old.get("visits") or {}, new.get("visits") or {}
    words = {"done": "Done", "missed": "Missed", None: "Planned"}
    for vid in [v for v in sp["visits"] if v in before or v in after]:
        was, now = ({int(o.get("n") or 1): o for o in side.get(vid) or []} for side in (before, after))
        for n in sorted(set(was) | set(now)):
            a, b = was.get(n) or {}, now.get(n) or {}
            if a == b:
                continue
            visits += 1
            name = sp["visits"][vid]["name"] + (f" (#{n})" if n > 1 else "")
            if a.get("status") != b.get("status"):
                diff.append({"what": f"{name}: status", "from": words[a.get("status")], "to": words[b.get("status")]})
            if a.get("date") != b.get("date"):
                day, new_day = (o.get("date") or (planned or {}).get((vid, n)) or "" for o in (a, b))
                if day != new_day:
                    diff.append({"what": f"{name}: date", "from": day, "to": new_day})
            if a.get("time") != b.get("time"):
                diff.append({"what": f"{name}: time", "from": a.get("time") or "", "to": b.get("time") or ""})
            titles.append(f"{name} marked as {b['status']}" if b and a.get("status") != b.get("status")
                          else f"{name} date changed" if b else f"{name} record removed")
    private, answers = [], 0
    was, now = old.get("left"), new.get("left")
    if was != now:
        words = lambda x: f"{LEFT_WORDS[x['how']]} on {x['date']}" if x else "In the study"  # noqa: E731
        diff.append({"what": "Taking part in the study", "from": words(was), "to": words(now), "private": True})
        private.append(f"Patient marked as {LEFT_WORDS[now['how']].lower()}" if now else "Patient is back in the study")
    before, after = old.get("inputs") or {}, new.get("inputs") or {}
    show = lambda e: "" if e is None else str(e.get("value")).capitalize() if e.get("value") in ("yes", "no") else str(e.get("value"))
    for iid in [i for i in sp["inputs"] if (before.get(i) or []) != (after.get(i) or [])]:
        event = bool(sp["inputs"][iid].get("event"))
        name = str(sp["inputs"][iid]["name"])
        name = name.rsplit(" (", 1)[0] if event else name
        gone = [e for e in before.get(iid) or [] if e not in (after.get(iid) or [])]
        come = [e for e in after.get(iid) or [] if e not in (before.get(iid) or [])]
        answers += 1
        for a, b in zip_longest(gone, come):
            # An answer added later replaces the one before it on the schedule.
            a = a or (None if event or not before.get(iid) else before[iid][-1])
            diff.append({"what": name, "from": show(a), "to": show(b), "private": True})
        private.append((f"{name} recorded" if come else f"{name} removed") if event else f"{name} answered" if come else f"{name} cleared")
    if visits and not answers and was == now:
        return {"title": titles[0] if visits == 1 else f"{visits} visits updated", "diff": diff}
    title = "Patient record updated"
    if visits == 1:
        title = f"{titles[0]}, and more"
    return {"title": title, "diff": diff} | ({"private_title": private[0]} if (answers == 1 or was != now) and not visits else {})


def outline(brief: dict) -> dict:
    """What the timeline screens draw from the brief: phases, each visit's phase, kind and nominal timing, the
    decisions and events, and where each input is asked (its stage: a visit id, "initial", "any" or "ongoing")."""
    known = {i["id"]: i.get("type") for i in brief.get("inputs") or [] if i.get("id") not in KEPT_BY_APP}
    plain = _plain_names(brief)
    return {
        "periods": [{k: p.get(k) for k in ("id", "name", "from_visit", "to_visit")} for p in brief.get("periods") or []],
        "visits": [{k: v.get(k) for k in ("id", "name", "period", "mode", "week", "day", "day_from", "day_to",
                                          "window_before", "window_after", "note")} for v in brief.get("visits") or []],
        "decisions": [{k: d.get(k) for k in ("id", "what", "at", "values", "changes_dates", "effect")}
                      for d in brief.get("decisions") or []],
        # Each event's own answers (the template reads them with the event: a withdrawal needs its exit reason),
        # so "+ Event" can ask them in the same step. Visit-date maps are entered as visits, not here.
        "events": [{"id": e["id"], "name": e.get("name"), "trigger": e.get("trigger"), "changes_dates": e.get("changes_dates"),
                    "effects": e.get("effects") or [],
                    "inputs": [k for k in e.get("inputs") or [] if k in known and known[k] != "map"]}
                   for e in brief.get("events") or []],
        "inputs": [{k: i.get(k) for k in ("id", "type", "stage", "choices", "triggers", "note")}
                   for i in brief.get("inputs") or [] if i.get("id") not in KEPT_BY_APP],
        "activities": [{"activity": a.get("activity"), "variant": a.get("variant"), "condition": condition_words(a) or None, "visits": a.get("visits") or []}
                       for a in brief.get("activities") or []],
        # What the protocol allows a patient who did not pass screening: its events and the answers that keep them in.
        "screeningAgain": {k: [{**x, "text": plain(x["text"])} for x in found] for k, found in
                           (("events", screening_again.events(brief)), ("answers", screening_again.answers(brief)))},
    }


def enrolment(brief: dict) -> dict:
    """What Add Patient asks (the program engine's ProgramEnrolment shape): the first visit's date if it took place and
    the inputs known at the start; everything else is recorded on the patient's schedule when it happens."""
    sp = specs(brief)
    visits = [{"id": vid, "name": v["name"]} for vid, v in sp["visits"].items()]
    drives = {i["id"] for i in brief.get("inputs") or [] if i.get("triggers")}
    as_spec = [{k: s.get(k) for k in ("id", "name", "type", "choices")} | {"by": "PI / CRC"}
               | ({"drives": True} if s["id"] in drives else {}) for s in sp["inputs"].values()]
    start = [x for x, s in zip(as_spec, sp["inputs"].values()) if s.get("stage") == "initial"]
    # entryVisits is only the fallback: the screen takes the patient's first visit from the template's answer once the
    # start questions that decide the schedule are answered (2026-12-09: brief.json's first visit is one schedule's -
    # ARENA's SSA-P2 Screening - and was offered to, and recorded for, every patient whatever their substudy).
    return {"entryVisits": visits[:1], "entryFromSchedule": True, "startInputs": start, "inputs": as_spec, "visits": visits}


def to_inputs(brief: dict, record: dict) -> dict:
    """An entered record -> the template's ``inputs`` (the contract in brief_engine/prompts/template_writer.md)."""
    sp = specs(brief)["inputs"]
    events = {e["id"]: e for e in brief.get("events") or []}
    out: dict[str, Any] = {"events": [], "actual_visit_dates": {}, "missed_visits": {}, "horizon_days": HORIZON_DAYS}
    latest: dict[str, Any] = {}
    history: dict[str, list[dict]] = {}
    for iid, entries in (record.get("inputs") or {}).items():
        if iid in out:                  # an entry never replaces what the app itself tells the template
            continue
        ordered = sorted(entries, key=lambda e: e.get("date") or "")
        if not ordered:
            continue
        if iid in events and sp.get(iid, {}).get("event"):
            for e in ordered:
                out["events"].append({"id": iid, "date": str(e["value"])[:10]})
            continue
        typ = sp.get(iid, {}).get("type")
        conv = (lambda v: str(v).lower() == "yes") if typ == "yes_no" else (lambda v: v)
        # Every entry, oldest first: a question asked at every cycle (a response, a lab check) has one answer per
        # occurrence, and the latest alone cannot say what was answered at an earlier one (2026-12-16).
        history[iid] = [{"value": conv(e["value"]), "date": str(e.get("date") or "")[:10]}
                        | ({"time": e["time"]} if e.get("time") else {}) for e in ordered]
        latest[iid] = history[iid][-1]["value"]
    out.update(latest)
    out["history"] = history
    out["events"].sort(key=lambda e: e["date"])
    # The event's own inputs, per occurrence (2026-12-16): before this every occurrence got the latest answer, so a
    # second dose hold gave the first one its resume date too. An answer belongs to the occurrence it was entered
    # with: the latest occurrence of that event on or before its date (answers before the first occurrence go to the
    # first). An occurrence with no answer of its own keeps the last answer given before it ("Entered before: leave
    # it"), never one given for a later occurrence. A date is never carried over: the first hold's resume date is not
    # the second hold's, so an occurrence without its own date has none (the template waits for it).
    for eid in {ev["id"] for ev in out["events"]}:
        occ = [ev for ev in out["events"] if ev["id"] == eid]
        for k in events[eid].get("inputs") or []:
            if k not in history:
                continue
            carry = sp.get(k, {}).get("type") != "date"
            own: dict[int, Any] = {}
            for h in history[k]:
                at = max([i for i, ev in enumerate(occ) if ev["date"] <= h["date"]], default=0)
                own[at] = h["value"]                # date order: the last entered for that occurrence wins
            for i, ev in enumerate(occ):
                if i in own:
                    ev[k] = own[i]
                elif carry:
                    before = [h["value"] for h in history[k] if h["date"] <= ev["date"]]
                    if before:
                        ev[k] = before[-1]
    for vid, occ in (record.get("visits") or {}).items():
        for o in occ:
            key = vid if int(o.get("n") or 1) == 1 else f"{vid}#{o['n']}"
            out["actual_visit_dates" if o.get("status") == "done" else "missed_visits"][key] = o["date"]
    return out


# ------------------------------------------------------------------------------------------------
# Running the saved template

def _code_file(code: str, root: Path) -> Path:
    path = root / "brief_templates" / f"{hashlib.sha256(code.encode('utf-8')).hexdigest()}.py"
    if not path.is_file():
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(code, encoding="utf-8")
    return path


# Answers already worked out, newest last. Each one starts a process (about 0.1-0.3 s), and the same template with the same
# entries on the same day always gives the same answer, so a list of many patients does it once. Any new entry, answer,
# template or day is another key. Kept packed, in this process only.
_ANSWERS: OrderedDict[str, bytes] = OrderedDict()
_ANSWERS_MAX = 3000
_ANSWERS_LOCK = Lock()


def run_template(code: str, inputs: dict, today: str, root: Path) -> dict:
    """generate_schedule(inputs, today): remembered, or worked out in its own process. A failure is never remembered."""
    key = hashlib.sha256(json.dumps([code, inputs, today]).encode("utf-8")).hexdigest()
    with _ANSWERS_LOCK:
        kept = _ANSWERS.get(key)
        if kept is not None:
            _ANSWERS.move_to_end(key)
    if kept is not None:
        return json.loads(zlib.decompress(kept))
    answer = _run_template(code, inputs, today, root)
    if answer.get("ok"):
        with _ANSWERS_LOCK:
            _ANSWERS[key] = zlib.compress(json.dumps(answer).encode("utf-8"))
            while len(_ANSWERS) > _ANSWERS_MAX:
                _ANSWERS.popitem(last=False)
    return answer


def _run_template(code: str, inputs: dict, today: str, root: Path) -> dict:
    """generate_schedule(inputs, today) in its own isolated process, with a time limit."""
    try:
        done = subprocess.run([sys.executable, "-I", str(ENGINE / "template_runner.py"), "run", str(_code_file(code, root))],
                              input=json.dumps({"inputs": inputs, "today": today}), capture_output=True, text=True,
                              encoding="utf-8", timeout=RUN_TIMEOUT_S)
        return json.loads(done.stdout.strip().splitlines()[-1])
    except subprocess.TimeoutExpired:
        return {"ok": False, "error": f"the template did not finish within {RUN_TIMEOUT_S} s"}
    except (ValueError, IndexError):
        return {"ok": False, "error": "the template's runner failed"}


def check_template(code_path: Path, handoff: Path, timeout: int = 180) -> dict:
    """The template's check (every S-rule, every path runs, nominal dates) in its own process: {passed, report}."""
    try:
        pages = handoff / "protocol_pages.json"          # for the quotes in BRIEF_DISAGREEMENTS, when the run has them
        done = subprocess.run([sys.executable, "-I", str(ENGINE / "template_runner.py"), "check", str(code_path),
                               str(handoff / "brief.md"), str(handoff / "brief.json"),
                               *([str(pages)] if pages.exists() else [])],
                              capture_output=True, text=True, encoding="utf-8", timeout=timeout)
        return json.loads(done.stdout.strip().splitlines()[-1])
    except subprocess.TimeoutExpired:
        return {"passed": False, "report": [f"TIMEOUT: the checks did not finish within {timeout} s"]}
    except (ValueError, IndexError):
        return {"passed": False, "report": ["The check crashed"]}


_RULES_MODULE = None


def _rules_module():
    """brief_engine/template_runner.py's pure rule helpers (stdlib only), loaded under its own name."""
    global _RULES_MODULE
    if _RULES_MODULE is None:
        import importlib.util
        spec = importlib.util.spec_from_file_location("brief_template_rules", ENGINE / "template_runner.py")
        module = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(module)
        _RULES_MODULE = module
    return _RULES_MODULE


def visit_rules(brief: dict, brief_md: str | None) -> tuple[dict[str, dict], dict[str, list[str]]]:
    """({S-id: {ids, text}}, {visit id: [S-ids that concern it]}) from the saved brief.md."""
    if not brief_md:
        return {}, {}
    tr = _rules_module()
    rules = tr.parse_rules(brief_md)
    at: dict[str, list[str]] = {}
    for sid, visits in tr.rule_visits(rules, brief).items():
        for v in visits:
            at.setdefault(v, []).append(sid)
    return rules, at


def visit_conditions(entry: dict, visit: str, rules: dict[str, dict], at: dict[str, list[str]],
                     event_ids: set[str] | frozenset[str] = frozenset()) -> list[dict]:
    """Every rule that concerns this visit, with the state the template reported for this patient (met / not_met /
    waiting / always), or "not_shown" when the template left it out, so no condition at a visit is ever hidden.
    ``events``: the protocol events the rule names, which staff can log from this visit."""
    reported: dict[str, dict] = {}
    for c in entry.get("conditions") or []:
        if isinstance(c, dict):
            m = re.fullmatch(r"S?(\d+)", str(c.get("rule") or "").strip())
            if m:
                reported[f"S{m.group(1)}"] = c
    applied = {f"S{m.group(1)}" for r in entry.get("rules") or [] if (m := re.fullmatch(r"S?(\d+)", str(r).strip()))}
    out = []
    for sid in list(dict.fromkeys(at.get(visit, []) + list(reported))):
        c = reported.get(sid) or {}
        state = str(c.get("state") or ("met" if sid in applied else "not_shown"))
        out.append({"rule": sid, "text": (rules.get(sid) or {}).get("text") or "", "state": state,
                    "note": str(c.get("note") or ""),
                    "events": [t for t in (rules.get(sid) or {}).get("ids") or [] if t in event_ids]})
    return out


def _visit_n(e: dict) -> tuple[str, int]:
    raw_id = str(e.get("id") or e.get("visit") or "?")
    n = e.get("n") or (int(raw_id.split("#")[1]) if "#" in raw_id and raw_id.split("#")[1].isdigit() else 1)
    return str(e.get("visit") or raw_id.split("#")[0]), n


def _open_rows(value: dict) -> dict[tuple[str, int], str]:
    """{(visit, n): date or ""} of the rows still to happen in a template's answer."""
    return {_visit_n(e): str(e.get("target") or "")[:10] for e in value.get("visits") or [] if isinstance(e, dict)
            and STATUS.get(str(e.get("status") or "planned"), "waiting") in ("planned", "waiting") and not e.get("actual")}


def visits_after_end(value: dict, before: dict | None) -> set[tuple[str, int]]:
    """The visits the protocol still wants once participation has ended (2026-12-24): an early-termination visit on the
    day of the stop, the follow-up after the last dose. They are the rows the template leaves open on or after the end,
    or with no date yet. ``before`` is the template's answer without what ended participation: a row it shows the same
    way was not touched by the end, so it counts only when the template did cancel other visits and none after it
    (a 30-day call that keeps its date, not a routine visit the template forgot). None = not known: the template's
    answer stands."""
    end = str((value.get("ended") or {}).get("date") or "")[:10]
    left = {k: d for k, d in _open_rows(value).items() if not d or d >= end}
    if before is None:
        return set(left)
    was, now = _open_rows(before), _open_rows(value)
    stopped = [d for k, d in was.items() if k not in now and (not d or d >= end)]
    return {k for k, d in left.items()
            if was.get(k) != d or (stopped and not (d and any(x > d for x in stopped)))}


def _record_before(brief: dict, record: dict, end: str) -> dict:
    """The record without what was entered for the day participation ended or later (visits and start dates stay)."""
    sp = specs(brief)["inputs"]
    inputs = {}
    for iid, entries in (record.get("inputs") or {}).items():
        spec = sp.get(iid) or {}
        if spec.get("type") == "date" and spec.get("stage") == "initial":
            inputs[iid] = entries
            continue
        day = (lambda e: str(e.get("value") or "")[:10]) if spec.get("event") else (lambda e: str(e.get("date") or "")[:10])
        inputs[iid] = [e for e in entries if day(e) < end]
    return {**record, "inputs": inputs}


def last_done(value: dict) -> str:
    """The day of the last visit that took place in a template's answer, or ""."""
    return max((str(e["actual"])[:10] for e in value.get("visits") or [] if isinstance(e, dict) and e.get("actual")
                and STATUS.get(str(e.get("status") or "planned"), "waiting") == "done"), default="")


def finished(value: dict, before: dict | None) -> bool:
    """True when participation ended because the patient completed the study, not because they left it (2026-12-25).
    ``before`` is the template's answer for the record as it stood before the last visit that took place: every visit
    still open then has taken place since. A withdrawal, screening failure or early termination leaves such visits
    out; when it cannot be told, the patient has only "ended"."""
    if not isinstance(value.get("ended"), dict) or _open_rows(value) or not before or before.get("ended"):
        return False
    done = {_visit_n(e) for e in value.get("visits") or [] if isinstance(e, dict) and e.get("actual")
            and STATUS.get(str(e.get("status") or "planned"), "waiting") == "done"}
    was = set(_open_rows(before))
    return bool(was) and was <= done


def _plain_names(brief: dict):
    """A function that puts the question's own words in place of its code name (``baseline_date``) in a sentence."""
    names = {i: spec["name"] for i, spec in specs(brief)["inputs"].items() if "_" in i}
    if not names:
        return lambda text: text
    found = re.compile(r"(?<![\w.])(" + "|".join(map(re.escape, sorted(names, key=len, reverse=True))) + r")(?!\w)")
    return lambda text: found.sub(lambda m: names[m.group(1)], text)


def normalize(brief: dict, value: dict, as_of: str, brief_md: str | None = None,
              after_end: set[tuple[str, int]] | frozenset = frozenset()) -> dict:
    """The template's answer in the schedule shape the screens read. With the brief's text, every visit also carries
    ``conditions``: all the protocol rules that concern it and their state for this patient. ``after_end``: the visits
    that still take place after participation ended (``visits_after_end``); any other open one is closed by the end."""
    rules, at = visit_rules(brief, brief_md)
    words = _plain_names(brief)
    event_ids = {str(x.get("id")) for x in brief.get("events") or [] if x.get("id")}
    names = {v["id"]: v.get("name") or v["id"] for v in brief.get("visits") or []}
    modes = {v["id"]: v.get("mode") for v in brief.get("visits") or []}
    acts: dict[str, list[str]] = {}
    only_for: dict[tuple[str, str], str] = {}               # (visit, test) -> for whom it is
    for a in brief.get("activities") or []:
        label, condition = _label_of(a), condition_words(a)
        for vid in a.get("visits") or []:
            acts.setdefault(vid, []).append(label)
            if condition:
                only_for[vid, label.casefold()] = condition
                only_for.setdefault((vid, _plain(a["activity"]).casefold()), condition)
    visits = []
    for e in value.get("visits") or []:
        if not isinstance(e, dict):
            continue
        raw_id = str(e.get("id") or e.get("visit") or "?")
        visit, n = _visit_n(e)
        status = STATUS.get(str(e.get("status") or "planned"), "waiting")
        note = words(str(e.get("note") or ""))
        dose = e.get("dose_status")
        visits.append({
            "visit": visit, "n": n, "name": str(e.get("name") or names.get(visit) or raw_id), "status": status, "mode": modes.get(visit),
            "date": e.get("actual") or e.get("target"), "planned": e.get("target"), "earliest": e.get("window_start"), "latest": e.get("window_end"),
            "waiting": (note or "an entry") if status == "waiting" and not (e.get("target") or e.get("actual")) else None,
            "because": "; ".join(x for x in (note, f"dose: {dose}" if dose else "") if x), "rules": e.get("rules") or [],
            # the template's own list for this patient when it gives one (another arm's tests left out), else the brief's
            "activities": ([_plain(str(x)) for x in e["activities"]] if isinstance(e.get("activities"), list)
                           else acts.get(visit, [])),
            "conditions": visit_conditions(e, visit, rules, at, event_ids),
        })
        # For the staff: the same list, each test with whom it is for when the protocol says so.
        visits[-1]["tests"] = [f"{x}, {only_for[visit, x.casefold()]}" if (visit, x.casefold()) in only_for else x for x in visits[-1]["activities"]]
    notes = [words(f"{f.get('rule') or ''} {f.get('msg') or ''}".strip()) for f in value.get("flags") or [] if isinstance(f, dict)]
    notes += [f"Needed: {words(str(p.get('input')))} for {', '.join(p.get('needed_for') or [])}" for p in value.get("pending_inputs") or []
              if isinstance(p, dict) and p.get("input")]
    ended = value.get("ended") if isinstance(value.get("ended"), dict) else None
    end_day = str((ended or {}).get("date") or "")[:10]
    if end_day:
        # Once participation has ended only the visits the protocol wants afterwards can still be planned: another visit
        # whose window closed before the end was missed; any other is cancelled by the end.
        for v in visits:
            if v["status"] in ("planned", "waiting") and (v["visit"], v["n"]) not in after_end:
                if end_day > as_of and v["date"] and v["date"] < end_day:
                    continue                    # the end is still ahead: a visit before it takes place as planned
                # its window's last day, else its own date: a visit due before the end and not recorded was missed,
                # not cancelled (a withdrawal on 20 Jan does not cancel the unrecorded visit of 16 Jan, 2026-12-09)
                closed = str(v.get("latest") or v.get("date") or "")[:10]
                v["status"] = "missed" if closed and closed < end_day else "cancelled"
                v["because"] = "; ".join(x for x in (v["because"], f"participation ended {end_day}") if x)
                v["waiting"] = None
    not_asked = {str(x) for x in value.get("inputs_not_needed") or [] if isinstance(x, str)}
    pending = [{"input": str(p["input"]), "neededFor": [str(n) for n in p.get("needed_for") or []]}
               for p in value.get("pending_inputs") or []
               if isinstance(p, dict) and p.get("input") and str(p["input"]) not in not_asked]
    out = {"asOf": as_of, "visits": visits, "ended": ended, "notes": notes, "path": value.get("path"),
           # what the schedule is still waiting for an answer to (the template's pending_inputs, structured)
           "pending": pending,
           "schedule": value.get("schedule"),
           # inputs this patient is not asked (another arm's or path's questions); optional in the template contract
           "notAsked": [str(x) for x in value.get("inputs_not_needed") or [] if isinstance(x, str)],
           # where this patient is asked an input staged at another schedule's visit (optional in the contract)
           "askedAt": {str(k): str(v) for k, v in (value.get("inputs_at") or {}).items()}
           if isinstance(value.get("inputs_at"), dict) else {}}
    return out


NOT_WORKED_OUT = "Check that every date is entered in full, as DD/MM/YYYY. If they are all right, contact Help & Support."


def dates(doc: dict, record: dict, as_of: str, root: Path) -> dict:
    """One patient's schedule on ``as_of`` from the trial's saved brief + template."""
    tpl = doc.get("template") or {}
    if not tpl.get("code"):
        return {"asOf": as_of, "error": "This schedule is not ready yet.", "visits": [],
                "ended": None, "notes": []}
    record = settle(doc, record or {}, as_of, root)
    ran = run_template(tpl["code"], to_inputs(doc["brief"], record or {}), as_of, root)
    if not ran.get("ok"):
        # The program's own words (KeyError ...) are for the server's log; people get what they can do about it.
        logging.getLogger(__name__).warning("A schedule could not be worked out: %s", ran.get("error"))
        return {"asOf": as_of, "error": NOT_WORKED_OUT, "visits": [],
                "ended": None, "notes": []}
    value, after_end = ran["value"], frozenset()
    left = (record or {}).get("left")
    ends = (value.get("ended") or {}).get("date") if isinstance(value.get("ended"), dict) else None
    by_app = bool(left) and not left.get("event") and not (ends and str(ends)[:10] <= left["date"])
    # The protocol's event that was chosen does not end the study (a stop of the treatment only), but the patient did
    # leave: the app ends it here, and only what that event itself adds or moves still takes place (2026-12-27).
    by_event = bool(left) and bool(left.get("event")) and not ends
    if by_app or by_event:
        # The protocol has no event for a patient who leaves: taking part simply stops on that day, and nothing after
        # it takes place. With one, the protocol's own rules say which visits stay (2026-12-25).
        value = {**value, "ended": {"date": left["date"], "why": LEFT_WHY[left["how"]]}}
    end = str((value.get("ended") or {}).get("date") or "")[:10] if isinstance(value.get("ended"), dict) else ""
    if end and not by_app and any(not d or d >= end for d in _open_rows(value).values()):
        earlier = run_template(tpl["code"], to_inputs(doc["brief"], _record_before(doc["brief"], record or {}, end)), as_of, root)
        before = earlier.get("value") if earlier.get("ok") else None
        before = before if isinstance(before, dict) and not before.get("ended") else None
        after_end = visits_after_end(value, before)
        if by_event and before is not None:
            was = _open_rows(before)
            after_end = {k for k in after_end if was.get(k) != _open_rows(value)[k]}
    out = normalize(doc["brief"], value, as_of, doc.get("brief_md"), after_end)
    if left:
        out["left"] = {"how": left["how"], "date": left["date"]}
    if record.get("again"):
        names = {i: spec["name"] for i, spec in specs(doc["brief"])["inputs"].items()}
        out["again"] = screening_again.summary(doc["brief"], record, lambda i: names.get(i, _label(i)))
    # Taking part ended while the patient was still being screened: the app then asks what the protocol allows.
    out["endedAtScreening"] = bool(out["ended"]) and screening_again.only_screened(doc["brief"], record)
    if out["ended"] and not left and last_done(value) and not _open_rows(value):
        cut = min(x for x in (end, last_done(value)) if x)
        then = _record_before(doc["brief"], record or {}, cut)
        then["visits"] = {k: [e for e in rows if str(e.get("date") or "")[:10] < cut] for k, rows in (then.get("visits") or {}).items()}
        earlier = run_template(tpl["code"], to_inputs(doc["brief"], then), as_of, root)
        out["finished"] = finished(value, earlier.get("value") if earlier.get("ok") else None)
    if last_done(value) and study_status(out) == "completed":
        out["completedOn"] = last_done(value)           # set by itself once the last visit is done
    elif summary(out)["status"] == "last_missed":
        out["lastMissedOn"] = brief_records.last_missed(out)
    return out


def for_patient(result: dict) -> dict:
    """The schedule as sent to the patient's own phone: their visits and dates. The protocol's rules, the arm or path,
    other arms' visits and the notes written for staff stay on the server (2026-12-24)."""
    out: dict[str, Any] = {"asOf": result.get("asOf"), "notes": [], "visits": [
        {k: v.get(k) for k in ("visit", "n", "name", "status", "date", "earliest", "latest", "activities", "mode", "plain", "what")}
        for v in result.get("visits") or [] if v.get("status") != "not_applicable"]}
    ended = result.get("ended")
    out["ended"] = {"date": ended.get("date")} if isinstance(ended, dict) else None
    if result.get("error"):
        out["error"] = "Your visit dates cannot be shown right now. Contact your study team."
    return out


def for_sponsor(result: dict) -> dict:
    """The schedule as a sponsor or CRO may read it (2026-12-26, owner: a patient's record is for their own PI and CRC):
    the visits, their dates and states, and the day participation ended. Notes, reasons and rules can repeat an answer."""
    out = for_patient(result)
    for v in out["visits"]:                     # the simple names are for the patient
        v.pop("plain"), v.pop("what")
    if result.get("completedOn"):
        out["completedOn"] = result["completedOn"]
    if result.get("lastMissedOn"):
        out["lastMissedOn"] = result["lastMissedOn"]
    if result.get("error"):
        out["error"] = NOT_WORKED_OUT
    return out


def attention(brief: dict, result: dict) -> dict:
    """What staff must act on for one patient on ``result['asOf']`` (the "Needs attention" screen):

    - ``overdue``: planned visits whose window (else date) closed before today and that are not recorded;
    - ``today``: planned or waiting visits dated today, or whose window is open today;
    - ``decisions``: questions the schedule waits for whose visit has come. A question is dated by the visit it is
      asked at (the patient's ``askedAt``, else the brief input's ``stage``); one asked at a later visit is left out,
      one with no visit (initial / any / ongoing) is listed undated. Event days are not decisions and are left out.
    Once participation has ended only the visits that still take place are listed (``visits_after_end``), no questions.
    Nothing is listed when the schedule could not be worked out."""
    out: dict = {"overdue": [], "today": [], "decisions": []}
    if result.get("error"):
        return out
    as_of = str(result.get("asOf") or "")[:10]
    visits = result.get("visits") or []

    def row(v: dict) -> dict:
        return {"visit": v["visit"], "n": v.get("n") or 1, "name": v.get("name") or v["visit"],
                "date": v.get("date"), "earliest": v.get("earliest"), "latest": v.get("latest")}

    for v in visits:
        status = v.get("status")
        day = str(v.get("date") or "")[:10]
        first, last = str(v.get("earliest") or "")[:10], str(v.get("latest") or "")[:10]
        if status == "planned" and (last or day) and (last or day) < as_of:
            out["overdue"].append(row(v))
        elif status in ("planned", "waiting") and (day == as_of or (first and last and first <= as_of <= last)):
            out["today"].append(row(v))
    if result.get("ended"):
        return out

    sp = specs(brief)
    names = {v["visit"]: v.get("name") or v["visit"] for v in visits}
    asked_at = result.get("askedAt") or {}
    for p in result.get("pending") or []:
        spec = sp["inputs"].get(p["input"])
        if not spec or spec.get("event"):
            continue
        where = asked_at.get(p["input"]) or str(spec.get("stage") or "")
        dated = sorted(str(v["date"])[:10] for v in visits
                       if v.get("visit") == where and v.get("date") and v.get("status") not in ("cancelled", "not_applicable"))
        due = dated[0] if dated else None
        if due and due > as_of:
            continue
        out["decisions"].append({
            "input": p["input"], "name": spec["name"], "type": spec["type"], "choices": spec.get("choices"),
            "note": spec.get("note"), "due": due, "askedAt": names.get(where) if where in names else None,
            "neededFor": [names.get(n.split("#")[0], n) for n in p.get("neededFor") or []],
        })
    return out


def visit_counts(result: dict) -> dict:
    """One patient's visit totals for dashboards and reports, from the worked-out schedule on ``result['asOf']``:
    ``total`` (every visit this patient has: planned, waiting, done or missed; other arms' and cancelled visits left
    out), ``completed`` (done), ``missed`` (recorded missed), ``overdue`` (planned, window, else date, closed before
    today, not recorded) and ``upcoming`` (planned or waiting and not overdue). All zero when the schedule could not
    be worked out."""
    out = {"total": 0, "completed": 0, "upcoming": 0, "overdue": 0, "missed": 0}
    if result.get("error"):
        return out
    as_of = str(result.get("asOf") or "")[:10]
    for v in result.get("visits") or []:
        status = v.get("status")
        if status not in ("planned", "waiting", "done", "missed"):
            continue
        out["total"] += 1
        if status == "done":
            out["completed"] += 1
        elif status == "missed":
            out["missed"] += 1
        else:
            closes = str(v.get("latest") or v.get("date") or "")[:10]
            out["overdue" if status == "planned" and closes and closes < as_of else "upcoming"] += 1
    return out


def first_overdue(result: dict) -> dict | None:
    """The earliest planned visit whose window (else date) closed before today, in the ``next_visit`` shape."""
    rows = [] if result.get("error") else result.get("visits") or []
    closes = lambda v: str(v.get("latest") or v.get("date") or "")[:10]  # noqa: E731
    late = [(closes(v), i) for i, v in enumerate(rows)
            if v.get("status") == "planned" and closes(v) and closes(v) < str(result.get("asOf") or "")[:10]]
    if not late:
        return None
    i = min(late)[1]
    v = rows[i]
    return {"id": f"{v['visit']}#{v.get('n') or 1}", "name": v.get("name") or v["visit"], "seq": i + 1,
            "scheduled_date": v.get("date") or v.get("earliest") or "", "status": "overdue",
            "window_start": v.get("earliest"), "window_end": v.get("latest")}


def study_status(result: dict) -> str:
    """Where one patient stands, for trial pages and dashboards: ``screen_fail``, ``withdrawn`` or ``dropout`` as the PI or CRC chose it,
    ``completed``, ``ended`` (left the study another way: an answer or event without that choice; the
    schedule does not say which; also when the last visit of the study was missed) or ``active``."""
    if result.get("left"):          # read from the record, so it also counts when the schedule cannot be worked out
        return result["left"]["how"]
    status = summary(result)["status"]
    return "ended" if status == "last_missed" else status if status in ("completed", "ended") else "active"


def state_to_keep(old: dict, new: dict, before: dict | None, after: dict, revision: int) -> dict:
    """What is kept beside a saved record, for the day its schedule cannot be worked out (2026-12-28): where the study
    stood, with the record's revision. A record that fails right away keeps the state of the one before it, unless
    something entered earlier was changed or removed (that may be what brought the patient back)."""
    seen = after
    if after.get("error"):
        kept = all(e in (new.get("inputs") or {}).get(i, []) for i, rows in (old.get("inputs") or {}).items() for e in rows)
        seen = before if kept and before else {}
    status = seen.get("studyState") or (study_status(seen) if seen and not seen.get("error") else "active")
    return {"status": status if status in ("completed", "ended") else "active", "revision": revision}


def known_state(patient: dict) -> dict:
    """What the record itself says of a patient whose schedule cannot be worked out: ``left`` as the PI or CRC recorded
    it, else ``studyState`` (completed or ended) as it was when this same record was saved."""
    left = ((patient.get("brief") or {}).get("record") or {}).get("left")
    if left:
        return {"left": {"how": left["how"], "date": left["date"]}}
    kept = patient.get("brief_state") or {}
    if kept.get("status") in ("completed", "ended") and int(kept.get("revision") or 0) == int(patient.get("brief_revision") or 0):
        return {"studyState": kept["status"]}
    return {}


#: brief.json visit ``mode`` -> the reminder wording's visit mode (app.domain.schedule.models.VISIT_MODE_WORDING).
#: "other" and anything unknown get no mode, so the reminder is the neutral "study activity" wording and never asks
#: the patient to travel.
REMINDER_MODES = {"onsite": "CLINIC", "telephone": "TELEPHONE", "home": "HOME", "remote": "REMOTE"}


def reminder_visits(brief: dict, result: dict, *, back_days: int = 7, ahead_days: int = 14) -> list[dict]:
    """The visits a brief patient is reminded about on ``result['asOf']``: planned visits with a date (a visit still
    waiting for an entry has no confirmed date, so it is never reminded about) whose reminder day (the window's first
    day, else the date) is at most ``ahead_days`` ahead and whose last day (window end, else date) is at most
    ``back_days`` behind. Each: {key, visit, n, name, mode, date, earliest, latest}."""
    from datetime import date as _date, timedelta as _td
    if result.get("error"):
        return []
    try:
        today = _date.fromisoformat(str(result.get("asOf") or "")[:10])
    except ValueError:
        return []
    lo, hi = (today - _td(days=back_days)).isoformat(), (today + _td(days=ahead_days)).isoformat()
    modes = {str(v.get("id")): REMINDER_MODES.get(str(v.get("mode") or "").lower()) for v in brief.get("visits") or []}
    out = []
    for v in result.get("visits") or []:
        day = str(v.get("date") or "")[:10]
        if v.get("status") != "planned" or not day:
            continue
        first = str(v.get("earliest") or day)[:10]
        last = str(v.get("latest") or day)[:10]
        if first > hi or last < lo:
            continue
        out.append({"key": f"brief:{v['visit']}#{v.get('n') or 1}", "visit": v["visit"], "n": v.get("n") or 1,
                    "name": v.get("name") or v["visit"], "mode": modes.get(v["visit"]), "date": day,
                    "earliest": str(v["earliest"])[:10] if v.get("earliest") else None,
                    "latest": str(v["latest"])[:10] if v.get("latest") else None})
    return out


def summary(result: dict) -> dict:
    """The program engine's status + next visit; when nothing is plainly planned, the first dated visit that waits
    for an entry (a template holds later visits until a gate such as randomization is entered)."""
    out = brief_records.summary(result)
    nxt = out.get("next_visit")
    # An overdue visit stands here only while nothing else is coming, so a dated waiting visit goes before it too.
    if result.get("error") or nxt and str(nxt["window_end"] or nxt["scheduled_date"])[:10] >= str(result.get("asOf") or "")[:10]:
        return out
    waiting = sorted((e for e in result.get("visits") or [] if e.get("status") == "waiting" and e.get("date")
                      and e["date"] >= (result.get("asOf") or "")), key=lambda e: e["date"])
    if waiting:
        e = waiting[0]
        out["next_visit"] = {"id": f"{e['visit']}#{e.get('n') or 1}", "name": e.get("name") or e["visit"],
                             "seq": (result.get("visits") or []).index(e) + 1, "scheduled_date": e["date"],
                             "status": "scheduled", "window_start": e.get("earliest"), "window_end": e.get("latest")}
    return out
