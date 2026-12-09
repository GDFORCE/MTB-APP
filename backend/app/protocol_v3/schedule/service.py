"""The protocol as code in the app: what the review screen shows, when a trial may be approved, what may be stored for
a participant, their dates, and the summary the patient lists show. No AI and no web framework here
(``program_routes.py`` calls it).

A trial's saved bundle holds everything needed with no work folder: the rule book (step 2), the program and its
declared settings (step 3), the answers a person gave, the tests and the step-3 report. Answering a setting reruns the
saved tests here, with no AI: the same program reads the answer.
"""

from __future__ import annotations

from datetime import date
import json
from pathlib import Path
import re
from typing import Any

from . import checks
from . import contract as ct
from . import program as prog

DAY = re.compile(r"^\d{4}-\d{2}-\d{2}$")
CLOCK = re.compile(r"^\d{1,2}:\d{2}$")
YES = {"yes", "y", "true"}
NO = {"no", "n", "false"}
DATE_TYPES = {"date", "date_time", "datetime"}
CHOICE_TYPES = {"choice", "choices", "select", "option", "options", "category", "categorical"}
YES_NO_TYPES = {"yes_no", "yesno", "boolean", "bool"}
NUMBER_TYPES = {"number", "numeric", "integer", "quantity", "value"}
LIMITS = {"entries": 500, "occurrences": 200, "text": 2000}


class RecordError(ValueError):
    """A participant record that cannot be stored; the message is safe to show to staff."""


# ------------------------------------------------------------------------------------------------
# The saved bundle

def load_folder(step1: Path) -> dict[str, Any] | None:
    """A trial's bundle from a work folder after steps 2 and 3, or None when step 2 is missing."""
    step1 = Path(step1)
    visits = step1 / "visits" / "visits.json"
    if not visits.is_file():
        return None
    folder = step1 / "schedule"

    def read(name: str) -> Any:
        path = folder / name
        return json.loads(path.read_text(encoding="utf-8")) if path.is_file() else None
    settings = read("settings.json") or {}
    tests = read("tests.json") or {}
    return {
        "ruleBook": json.loads(visits.read_text(encoding="utf-8")),
        "code": (folder / "schedule.py").read_text(encoding="utf-8") if (folder / "schedule.py").is_file() else None,
        "declared": settings.get("declared") or [], "answers": settings.get("answers") or {},
        "tests": [{k: v for k, v in t.items() if k != "outcome"} for t in tests.get("tests") or []],
        "testEvidence": tests.get("evidence") or {}, "report": read("report.json") or {},
    }


def ids(vmap: dict[str, Any], kind: str) -> set[str]:
    return {k for k, v in (vmap.get(kind) or {}).items() if not v.get("removed")}


def names(vmap: dict[str, Any]) -> dict[str, str]:
    return {vid: v.get("name") or vid for vid, v in (vmap.get("visits") or {}).items()}


def clean_answers(declared: list[dict[str, Any]], raw: dict[str, Any]) -> dict[str, Any]:
    """Answers to the program's settings: only declared ones; a value from the choices when it has choices."""
    known = {s.get("name"): s for s in declared}
    out: dict[str, Any] = {}
    for name, value in (raw or {}).items():
        if name not in known:
            raise RecordError(f"Unknown setting {name!r}")
        if value in (None, ""):
            continue
        choices = known[name].get("choices")
        if isinstance(choices, list) and choices:
            match = next((c for c in choices if str(c).strip().lower() == str(value).strip().lower()), None)
            if match is None:
                raise RecordError(f"{name}: choose one of {', '.join(str(c) for c in choices)}")
            value = match
        elif isinstance(value, str) and len(value) > LIMITS["text"]:
            raise RecordError(f"{name}: at most {LIMITS['text']} characters")
        out[name] = value
    return out


def state(bundle: dict[str, Any], answers: dict[str, Any] | None = None) -> dict[str, Any]:
    """The step-3 state with these answers, worked out again (no AI): what the review screen shows and what approval
    needs."""
    vmap, code = bundle["ruleBook"], bundle.get("code")
    answers = bundle.get("answers") if answers is None else answers
    tests = bundle.get("tests") or []
    report = bundle.get("report") or {}
    visit_ids, rule_ids = ids(vmap, "visits"), ids(vmap, "rules")
    result = checks.check_all(code, answers or {}, tests, names(vmap), visit_ids, rule_ids)
    declared = bundle.get("declared") or []
    unanswered = [s for s in declared if s.get("name") not in (answers or {})]
    uncited = sorted(rule_ids - result["cited"]) if result["of"] else sorted(rule_ids)
    on_hold = [t for t in tests if t.get("onHold")]
    book_wrong = report.get("ruleBookWrong") or []
    complete = bool(report.get("callsComplete", True) and code and result["of"] and not result["failures"]
                    and not uncited)
    blockers = []
    if not code:
        blockers.append("The schedule program was not written (step 3 did not finish).")
    if not report.get("callsComplete", True):
        blockers.append("Some AI calls of step 3 failed; the program may be missing parts.")
    if code and not result["of"]:
        blockers.append("No usable test checked the program.")
    if result["failures"]:
        blockers.append(f"{len(result['failures'])} test result(s) do not match the protocol.")
    if uncited:
        blockers.append(f"No test exercises rule(s) {', '.join(uncited)}.")
    if unanswered:
        blockers.append(f"{len(unanswered)} setting(s) the protocol does not state need an answer.")
    if on_hold:
        blockers.append(f"{len(on_hold)} test(s) are on hold: the protocol does not settle them.")
    if book_wrong:
        blockers.append(f"The judge found the rule book misreading the protocol in {len(book_wrong)} place(s).")
    counts = vmap.get("counts") or {}
    warnings = []
    if counts.get("blocking"):
        warnings.append(f"Step 2 left {counts['blocking']} blocking problem(s) open in the rule book (listed below).")
    if (vmap.get("document") or {}).get("partial"):
        warnings.append("The PDF is only part of the protocol: " + str((vmap.get("document") or {}).get("note") or ""))
    by_test = {t["id"]: t for t in tests}
    typical = [{"id": tid, "about": by_test[tid].get("about"), "result": r.get("result")}
               for tid, r in result["results"].items() if by_test.get(tid, {}).get("typical") and r.get("result")]
    return {
        "complete": complete, "readyForUse": complete and not blockers, "blockers": blockers, "warnings": warnings,
        "tests": {"passed": result["passed"], "of": result["of"], "hidden": result["hidden"],
                  "written": len(tests), "rejected": sum(bool(t.get("rejected")) for t in tests),
                  "unusable": sum(bool(t.get("unusable")) for t in tests), "onHold": len(on_hold)},
        "failuresLeft": [f["message"] for f in result["failures"]][:100], "rulesNotExercised": uncited,
        "settings": {"declared": declared, "answers": answers or {},
                     "unanswered": [s.get("name") for s in unanswered]},
        "onHold": [{"test": t["id"], "about": t.get("about"), "question": (t.get("onHold") or {}).get("question")}
                   for t in on_hold],
        "verdicts": report.get("verdicts") or [], "ruleBookWrong": book_wrong,
        "missingFromRuleBook": report.get("missingFromRuleBook") or [], "typical": typical,
    }


def _text(field: Any) -> str:
    if isinstance(field, dict):
        return str(field.get("v") or "") if field.get("s") == "stated" else ""
    return str(field or "")


def rule_book_summary(vmap: dict[str, Any]) -> dict[str, Any]:
    """The rule book as a person reads it on the review screen: visits with their timing in the protocol's words,
    what the site enters, the rules with their pages, the questions and the open problems."""
    evidence = vmap.get("evidence") or {}

    def page(item: dict[str, Any]) -> Any:
        ev = item.get("ev") or {}
        primary = ev.get("primary") if isinstance(ev, dict) else None
        return (evidence.get(primary) or {}).get("page") if primary else None

    def active(kind: str) -> list[tuple[str, dict[str, Any]]]:
        return [(k, v) for k, v in (vmap.get(kind) or {}).items() if not v.get("removed")]

    def seq(v: dict[str, Any]) -> float:
        try:
            return float(v.get("seq"))
        except (TypeError, ValueError):
            return float("inf")

    ordered_visits = sorted(active("visits"), key=lambda kv: (seq(kv[1]), kv[0]))
    visit_names = {vid: v.get("name") or vid for vid, v in ordered_visits}
    visits = []
    for vid, v in ordered_visits:
        t = v.get("timing") or {}
        anchor = _text(t.get("from"))
        when = "; ".join(x for x in (
            (f"from {visit_names.get(anchor, anchor)}" if anchor else ""), _text(t.get("offset")),
            (f"window {_text(t.get('window'))}" if _text(t.get("window")) else ""),
            (f"repeats {_text(t.get('repeat'))}" if _text(t.get("repeat")) else ""),
            (f"until {_text(t.get('until'))}" if _text(t.get("until")) else "")) if x)
        visits.append({"id": vid, "name": v.get("name"), "when": when, "forEveryone": v.get("forEveryone") is not False,
                       "activities": [a.get("name") for a in v.get("activities") or []], "page": page(v)})
    inputs = [{"id": iid, "name": i.get("name"), "type": i.get("type"), "choices": i.get("choices"),
               "unit": i.get("unit"), "when": i.get("when"), "by": i.get("by")} for iid, i in sorted(active("inputs"))]
    rules = [{"id": rid, "name": r.get("name"), "text": r.get("text"), "page": page(r)} for rid, r in sorted(active("rules"))]
    problems = [p for p in vmap.get("problems") or [] if p.get("level") in ("blocking", "review")]
    paths = []
    for path in vmap.get("paths") or []:
        end = path.get("end") or {}
        ending = next((c.get("label") for c in path.get("choices") or [] if c.get("option") == end.get("option")), None)
        if not ending and end.get("how") in ("ended_by_option", "end_visit"):
            ending = "Participation ends"
        paths.append({"id": path["id"], "visits": [v for v in path.get("visits") or [] if v in visit_names],
                      "ending": ending})

    overlays = {o["option"]: o for o in vmap.get("overlays") or []}

    def option(oid: str, label: str, condition: str | None, then: dict[str, Any]) -> dict[str, Any]:
        more = then.get("more")
        effects = [e.get("text") for e in then.get("effects") or []
                   if isinstance(e, dict) and isinstance(e.get("text"), str)]
        if isinstance(more, dict):
            effects.extend(v["v"] for v in more.values() if isinstance(v, dict) and isinstance(v.get("v"), str))
        return {"id": oid, "label": label, "condition": condition, "ends": bool(then.get("ends")),
                "adds": then.get("adds") or [], "removes": then.get("removes") or [],
                "keeps": then.get("keeps") or [], "effects": effects}

    decisions = []
    for bid, branch in active("branches"):
        decided = branch.get("decided") if isinstance(branch.get("decided"), dict) else {}
        options = list(branch.get("options") or [])
        if isinstance(branch.get("otherwise"), dict):
            options.append({**branch["otherwise"], "id": "otherwise"})
        decisions.append({"id": bid, "name": branch.get("name") or bid, "at": decided.get("at") or decided.get("from"),
                          "options": [option(f"{bid}.{o['id']}", o.get("label") or "Otherwise", o.get("if"),
                                             (overlays.get(f"{bid}.{o['id']}") or o).get("then") or {})
                                      for o in options]})
    for oid, overlay in overlays.items():
        if overlay.get("rule"):
            span = overlay.get("span") or {}
            decisions.append({"id": oid, "name": overlay.get("name") or oid, "at": span.get("at") or span.get("from"),
                              "options": [option(oid, overlay.get("label") or "When this happens",
                                                 overlay.get("if"), overlay.get("then") or {})]})
    return {"visits": visits, "inputs": inputs, "rules": rules, "questions": vmap.get("questions") or [],
            "excluded": vmap.get("excluded") or [], "problems": problems[:200], "counts": vmap.get("counts") or {},
            "document": vmap.get("document") or {}, "paths": paths, "decisions": decisions}


def review(bundle: dict[str, Any], answers: dict[str, Any] | None = None) -> dict[str, Any]:
    return {"state": state(bundle, answers), "ruleBook": rule_book_summary(bundle["ruleBook"])}


# ------------------------------------------------------------------------------------------------
# Participants

def _day(value: Any, what: str) -> str:
    if not isinstance(value, str) or not DAY.match(value):
        raise RecordError(f"{what}: use YYYY-MM-DD")
    try:
        return date.fromisoformat(value).isoformat()
    except ValueError as error:
        raise RecordError(f"{what}: {value} is not a real date") from error


def _value(value: Any, spec: dict[str, Any], what: str) -> Any:
    kind = str(spec.get("type") or "").strip().lower()
    if kind in DATE_TYPES:
        return _day(str(value or "")[:10], what)
    if kind in CHOICE_TYPES or spec.get("choices"):
        choices = spec.get("choices") or []
        match = next((c for c in choices if str(c).strip().lower() == str(value).strip().lower()), None)
        if match is None:
            raise RecordError(f"{what}: choose one of {', '.join(str(c) for c in choices)}")
        return match
    if kind in YES_NO_TYPES:
        text = str(value).strip().lower()
        if text in YES:
            return "yes"
        if text in NO:
            return "no"
        raise RecordError(f"{what}: yes or no")
    if kind in NUMBER_TYPES:
        try:
            number = float(value)
        except (TypeError, ValueError) as error:
            raise RecordError(f"{what}: a number") from error
        return int(number) if number.is_integer() else number
    if value in (None, ""):
        raise RecordError(f"{what}: a value is needed")
    text = str(value)
    if len(text) > LIMITS["text"]:
        raise RecordError(f"{what}: at most {LIMITS['text']} characters")
    return text


def clean_record(vmap: dict[str, Any], raw: Any) -> dict[str, Any]:
    """What may be stored for a participant: only the rule book's inputs and visits, real dates, values of the input's
    type (a choice from its choices), nothing filled in. The day the schedule is worked out for ("asOf") is never
    stored: it is the day of each read."""
    if not isinstance(raw, dict):
        raise RecordError("The record must be an object")
    inputs = {k: v for k, v in (vmap.get("inputs") or {}).items() if not v.get("removed")}
    visit_ids = ids(vmap, "visits")
    out: dict[str, Any] = {"inputs": {}, "visits": {}}
    for iid, entries in (raw.get("inputs") or {}).items():
        if iid not in inputs:
            raise RecordError(f"{iid} is not something this protocol records")
        if not isinstance(entries, list) or len(entries) > LIMITS["entries"]:
            raise RecordError(f"{iid}: a list of at most {LIMITS['entries']} entries")
        name = inputs[iid].get("name") or iid
        clean = []
        for n, entry in enumerate(entries, 1):
            if not isinstance(entry, dict):
                raise RecordError(f"{name} #{n}: an entry is {{value, date}}")
            value = _value(entry.get("value"), inputs[iid], f"{name} #{n}")
            when = value if str(inputs[iid].get("type") or "").lower() in DATE_TYPES and not entry.get("date") \
                else _day(entry.get("date"), f"{name} #{n}: the day it happened or was decided")
            item = {"value": value, "date": when}
            if entry.get("time"):
                if not CLOCK.match(str(entry["time"])):
                    raise RecordError(f"{name} #{n}: time as HH:MM")
                item["time"] = str(entry["time"])
            clean.append(item)
        if clean:
            out["inputs"][iid] = clean
    for vid, occurrences in (raw.get("visits") or {}).items():
        if vid not in visit_ids:
            raise RecordError(f"{vid} is not a visit of this protocol")
        if not isinstance(occurrences, list) or len(occurrences) > LIMITS["occurrences"]:
            raise RecordError(f"{vid}: a list of at most {LIMITS['occurrences']} occurrences")
        seen: set[int] = set()
        clean = []
        for i, occ in enumerate(occurrences, 1):
            if not isinstance(occ, dict):
                raise RecordError(f"{vid} #{i}: an occurrence is {{n, date, status}}")
            try:
                n = int(occ.get("n") or i)
            except (TypeError, ValueError) as error:
                raise RecordError(f"{vid} #{i}: n is a whole number") from error
            if n < 1 or n in seen:
                raise RecordError(f"{vid}: occurrence {n} is given twice or is not positive")
            seen.add(n)
            status = occ.get("status") or "done"
            if status not in ("done", "missed"):
                raise RecordError(f"{vid} #{n}: status is done or missed")
            item = {"n": n, "date": _day(occ.get("date"), f"{vid} #{n}"), "status": status}
            if occ.get("time"):
                if not CLOCK.match(str(occ["time"])):
                    raise RecordError(f"{vid} #{n}: time as HH:MM")
                item["time"] = str(occ["time"])
            clean.append(item)
        if clean:
            out["visits"][vid] = sorted(clean, key=lambda o: o["n"])
    return out


def enrolment(vmap: dict[str, Any]) -> dict[str, Any]:
    """What Add Patient asks: the entry visit's date and the inputs known at the start (decided at "start" or at the
    entry visit). Everything else is recorded on the patient's schedule when it happens."""
    visits = {k: v for k, v in (vmap.get("visits") or {}).items() if not v.get("removed")}
    entry = [vid for vid, v in visits.items() if v.get("entry")]
    starts = {"start", *entry}
    inputs = rule_book_summary(vmap)["inputs"]
    at_start = [i for i in inputs if isinstance(i.get("when"), dict) and i["when"].get("at") in starts]
    return {"entryVisits": [{"id": vid, "name": visits[vid].get("name")} for vid in entry],
            "startInputs": at_start, "inputs": inputs,
            "visits": [{"id": v["id"], "name": v["name"]} for v in rule_book_summary(vmap)["visits"]]}


def dates(code: str | None, answers: dict[str, Any], vmap: dict[str, Any], record: dict[str, Any],
          as_of: str) -> dict[str, Any]:
    """One participant's schedule on ``as_of``: the saved program run on their record, in the sandbox."""
    if not code:
        return {"asOf": as_of, "error": "The trial has no schedule program", "visits": [], "ended": None, "notes": []}
    ran = prog.run(code, {**(record or {}), "asOf": as_of}, answers or {})
    if not ran.get("ok"):
        return {"asOf": as_of, "error": f"The schedule could not be worked out: {ran.get('error')}", "visits": [],
                "ended": None, "notes": []}
    value = ran["value"] if isinstance(ran.get("value"), dict) else {}
    problems = ct.result_problems(value, ids(vmap, "visits"), ids(vmap, "rules"))
    names_of = names(vmap)
    visits = [{**e, "name": names_of.get(e.get("visit"), e.get("visit"))} for e in value.get("visits") or []
              if isinstance(e, dict)]
    out = {"asOf": as_of, "visits": visits, "ended": value.get("ended"), "notes": value.get("notes") or []}
    if problems:
        out["problems"] = problems
    return out


def summary(result: dict[str, Any]) -> dict[str, Any]:
    """Status and next visit in the shape every patient list shows."""
    if result.get("error"):
        return {"status": "no_visits", "next_visit": None, "error": result["error"]}
    as_of = result.get("asOf") or date.today().isoformat()
    entries = [e for e in result.get("visits") or [] if e.get("status") in ct.LIVE]

    def last_day(e: dict[str, Any]) -> str:
        return str(e.get("latest") or e.get("date") or "")

    planned = sorted((e for e in entries if e.get("status") == "planned" and (e.get("date") or e.get("earliest"))),
                     key=lambda e: str(e.get("date") or e.get("earliest")))
    overdue = [e for e in planned if last_day(e) and last_day(e) < as_of]
    upcoming = [e for e in planned if not (last_day(e) and last_day(e) < as_of)]
    if result.get("ended"):
        status = "ended"
    elif overdue:
        status = "overdue"
    elif not entries:
        status = "no_visits"
    elif not any(e.get("status") in ("planned", "waiting") for e in entries):
        status = "completed"
    else:
        status = "active"
    nxt = (upcoming or overdue or [None])[0]
    order = [e for e in result.get("visits") or [] if e.get("status") in ct.LIVE]
    return {"status": status, "next_visit": {
        "id": f"{nxt['visit']}#{nxt.get('n') or 1}", "name": nxt.get("name") or nxt["visit"],
        "seq": order.index(nxt) + 1 if nxt in order else 1,
        "scheduled_date": nxt.get("date") or nxt.get("earliest") or "", "status": "scheduled",
        "window_start": nxt.get("earliest"), "window_end": nxt.get("latest"),
    } if nxt else None}
