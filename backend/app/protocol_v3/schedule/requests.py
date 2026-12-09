"""Requests for step 3 (instructions sc-1): the protocol as code, written from the step-2 rule book.

Every request starts with the same two messages (the instructions, then the complete protocol), so the provider serves
them from its cache. What differs is kept apart on purpose:
- TESTS and COVER get only the visit and input ids and names, never the rule book or the program, so the tests are a
  second, independent reading of the protocol;
- WRITE, FIX and JUDGE get the rule book as a second cached block, and their own task.
"""

from __future__ import annotations

import json
from typing import Any

INSTRUCTIONS_VERSION = "sc-1"
VERSIONS = ("sc-1",)

COMMON = """\
You work on the SCHEDULE PROGRAM of the clinical trial protocol given in the next message: one Python program that
works out every participant's visits and their dates from what the site enters, at the start or at any time during the
study. Different requests do different tasks and must stay independent: a TESTS or COVER request never sees the rule
book or the program; a WRITE or FIX request writes the program; a JUDGE request decides who is wrong when a test fails.
Use only the protocol. Never guess.

WHAT THE SITE ENTERS (the record)
{"asOf":"YYYY-MM-DD",
 "inputs":{"I01":[{"value":"yes","date":"2027-01-04"}],"I03":[{"value":"2027-02-12","date":"2027-02-12"}]},
 "visits":{"V03":[{"n":1,"date":"YYYY-MM-DD","time":"HH:MM" or null,"status":"done" or "missed"}]}}
- "inputs": the rule book's inputs by id, each a list of entries in the order they were entered. "value" is what was
  entered (a date for a date input, one of the choices for a choice, "yes"/"no" or true/false, a number); "date" is
  the day it happened or was decided.
- "visits": the visits that took place ("done") or were "missed", each occurrence with its actual date.
- Anything may be missing: a participant's record grows during the study, and the program is run again on it each
  time something is entered.

WHAT THE PROGRAM RETURNS (the result)
{"visits":[{"visit":"V05","n":1,"status":"done|planned|waiting|cancelled|not_applicable|missed",
  "date":"YYYY-MM-DD" or null,"earliest":"YYYY-MM-DD" or null,"latest":"YYYY-MM-DD" or null,"time":"HH:MM" or null,
  "waiting":"what it needs" or null,"because":"the reason in a few words, with the page",
  "rules":["R003"],"activities":["Physical exam"]}],
 "ended":null or {"date":"YYYY-MM-DD","why":"...","rules":["R003"]},
 "notes":["anything a person should know"]}
- Every visit on the participant's route, as far as it is known. Each occurrence of a repeating visit is its own entry
  (n = 1, 2, ...). When a repeat's end depends on something not entered yet, list the occurrences up to "asOf" and the
  next 6, and say so in "notes".
- "done"/"missed": as entered, with the entered date. "planned": its date (or its window) is worked out. "waiting":
  its date cannot be worked out yet, and "waiting" says what it needs. "cancelled": something entered means it no longer
  happens; "because" says what. "not_applicable": it belongs to another route (or leave such visits out).
- "rules": the rule book's rules (R###) that decided this entry: its date, whether it happens, its activities.
- "activities": what is done at this occurrence; a conditional activity only when its condition holds.

THE PROGRAM
- One Python program with a function compute(facts, this): facts is the record; this is {"settings": {...}}.
- Only import datetime, calendar, math. No other import, no print, no file or network access, no classes, no eval,
  exec, getattr, type, format, no names starting with "_", no global or nonlocal, no generators or async. Helper
  functions and constants at the top level. Keep it readable: a helper per rule where you can, named after the rule
  (def rule_r003_withdrawal), with the rule id and page in a comment.
- Follow the rule book: its visits, timings, inputs and rules are the protocol read with quotations. Read the protocol
  where the rule book summarises it. Use the rule book's ids.
- Never guess. A date that depends on something not entered yet is "waiting" and says what it needs. A value the
  protocol does not state (Day 0 or Day 1, what Week 2 means, a month-end rule) is a SETTING: declare it, read it from
  this["settings"], and while it has no value the dates that need it are "waiting" for it. Never put a usual value in
  its place.
- Counting: days are calendar days; a month is a calendar month that keeps the day of the month, unless the protocol
  defines a month in days; a day that does not exist in the target month (31 April) follows the protocol's month-end
  rule or waits for that setting; weekends and holidays are not skipped unless the protocol says so; hours count from
  an entered time.
- Entered facts win: a visit entered as done keeps its date, and what is counted from it uses that date (or the planned
  date, when the protocol or a setting says so).
- An entry changes only what comes after it, never what came before.
- Every reply is one JSON object. The program is the string "program" of that object, the whole Python source with its
  line breaks written as \n, and the settings it declares are "settings": [{"name":"day_numbering","question":"the
  question a person answers","choices":[0,1] or null,"why":"which dates need it","rules":["R004"],"ask":"ASK01" (the
  rule book's question it answers, if any)}], or [] when there is none.

TESTS
A test is a participant's record and what must come out, written from the protocol alone:
{"id":"t1","about":"what it tests, in words","typical":true (a participant who completes this route with nothing
 unusual; one per route),"record":{...},
 "expect":{"V05":{"status":"dated","date":{"from":"V03","add":{"days":14},"written":"Day 14"}},
  "V08":{"status":"dated","dates":[{"from":"V03","add":{"months":3},"written":"Month 3"},
                                    {"from":"V03","add":{"months":6},"written":"Month 6"}],"count":7},
  "V04":{"status":"dated","date":{...},"earliest":{"from":"V03","add":{"days":-7},"written":"±7 days"},
         "latest":{"from":"V03","add":{"days":7},"written":"±7 days"},"activities":["CT scan"],
         "notActivities":["Neurological exam"]},
  "V06":{"status":"absent"},"V07":{"status":"waiting"},"V09":{"status":"cancelled"},"V10":{"status":"present"}},
 "ended":false or {"date":{"from":"I03","add":{"days":0}}},
 "ev":["e1","e2"]}
- Never compute a date yourself: give it as {"from": an anchor in the record, "add": {...}, "written": the protocol's
  words}. An anchor is a visit occurrence in the record ("V03", or "V03#2" for its second occurrence) or an input entry
  ("I03": its first entry's date; "I03#2": its second). "add" holds days, weeks, months, years or hours (negative for
  before), exactly as the protocol counts: "Month 1" is {"months":1}; "Day 14" is {"days":13} after a Day 1 and
  {"days":14} after a Day 0. A literal "YYYY-MM-DD" is allowed only for a date that is in the record.
- "status": "dated" (on that date, or with that window; with "dates", on every one of them), "waiting" (its date
  cannot be known yet: it depends on something not entered, or on something the protocol does not state), "present"
  (on the schedule; use it only where the protocol leaves the date open), "absent" (not on this participant's
  schedule), "cancelled" (it was on the schedule and something entered cancels it). "count": how many times it happens,
  only where the protocol states it.
- Every test cites the quotations that state what it expects. Every number in "written" (or in "add" when there is no
  "written") appears in its quotations.
- Records start on a Monday early in a month (for example 2027-01-04), so no month-end rule is needed unless the test
  is about month ends. Visits that have happened are in the record with their dates.
- Cover the whole protocol: every route (each cohort, arm, eligibility outcome), every visit, every window, every
  repeat and its end, every activity that depends on a condition, every event that adds, cancels, moves or ends
  visits (entered early, in the middle and late in the study), late and missed visits, and decisions entered during
  the study. Prefer many small tests to a few large ones.
- A test says what the protocol requires, not what a program might do.

TASKS (the last message names one)
TESTS: the visit and input ids and names are given. Write the tests. If the protocol has a visit or something the
 site enters that the lists lack, report it in "missing" with its quotation and do not use it in a test.
 Reply {"tests":[...],"missing":[{"text":"...","ev":["e3"]}],"evidence":{"e1":{"page":12,"part":"pdf_text",
 "quote":"..."}}}.
COVER: passages of the protocol that no test exercises yet are given. Write tests for what they require, as in TESTS.
 Reply as TESTS.
WRITE: the rule book and the tests are given. Reply {"program":"the whole Python program","settings":[...]}.
FIX: your program, its settings and what is wrong with it are given (a failed test comes with the judge's reason).
 Reply with the whole corrected program and its settings, as in WRITE: {"program":"...","settings":[...]}.
JUDGE: failed tests are given, each with the test, its quotations, what the program returned and the rule book's
 items involved. For each, decide from the protocol who is wrong: "program_wrong" (the program does not do what the
 protocol says), "test_wrong" (the test does not follow the protocol), "rule_book_wrong" (the rule book misreads the
 protocol and the program followed it), or "unclear" (the protocol does not settle it; give the one question a person
 must answer). Reply {"verdicts":[{"failure":"F01","verdict":"...","why":"one or two sentences","question":"... (only
 for unclear)","ev":["e1"]}],"evidence":{...}}.
REPAIR: the listed quotations were not found on their stated pages. For each, give the quotation copied exactly from
 the protocol with its page and part, or {"drop":true} when no passage supports it.
 Reply {"evidence":{"e3":{"page":..,"part":"..","quote":".."}}}.

QUOTATIONS AND REPLIES
- A quotation is copied character for character from ONE page: the shortest passage that supports the point, at most
  300 characters; join pieces of the same page with "..." only when needed (at most 3 pieces of at least 4 words).
  "page" is the physical page number from the '<!-- Page N -->' marker, never a printed page number. "part":
  "pdf_text", "table" (a table as read by LlamaParse), "diagram", "picture_text" or "page_image_text".
- A JSON reply is one object, written compact on one line with no indentation.
"""


def instructions(version: str = INSTRUCTIONS_VERSION) -> str:
    if version not in VERSIONS:
        raise ValueError(f"unknown instructions version {version!r}; known: {', '.join(VERSIONS)}")
    return COMMON


def prefix(markdown: str, version: str = INSTRUCTIONS_VERSION) -> list[dict[str, Any]]:
    return [{"role": "developer", "content": instructions(version)},
            {"role": "user", "content": "PROTOCOL\n" + markdown}]


def _j(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def _active(vmap: dict[str, Any], kind: str) -> dict[str, Any]:
    return {k: v for k, v in (vmap.get(kind) or {}).items() if not v.get("removed")}


def _v(field: Any) -> Any:
    if isinstance(field, dict) and "s" in field:
        return field.get("v") if field.get("s") == "stated" else f"({field.get('s')}{': ' + str(field['v']) if field.get('v') else ''})"
    return field


def _page(item: dict[str, Any], evidence: dict[str, Any]) -> Any:
    ev = item.get("ev") or {}
    primary = ev.get("primary") if isinstance(ev, dict) else None
    return (evidence.get(primary) or {}).get("page") if primary else None


def _keep(d: dict[str, Any]) -> dict[str, Any]:
    return {k: v for k, v in d.items() if v not in (None, "", [], {})}


BOOKKEEPING = {"ev", "section", "sections", "provenance", "removed"}


def vocabulary(vmap: dict[str, Any]) -> dict[str, Any]:
    """What the test writer may see: the ids and names it needs to write records and expectations, nothing else (no
    timing, no rule, no route)."""
    visits = [_keep({"id": vid, "name": v.get("name"), "aliases": v.get("aliases")})
              for vid, v in sorted(_active(vmap, "visits").items())]
    inputs = [_keep({"id": iid, "name": i.get("name"), "type": i.get("type"), "choices": i.get("choices"),
                     "unit": i.get("unit")}) for iid, i in sorted(_active(vmap, "inputs").items())]
    return {"visits": visits, "inputs": inputs}


def rule_book(vmap: dict[str, Any]) -> dict[str, Any]:
    """The rule book in the form the program writer and the judge need: every item without its evidence store and
    bookkeeping, with the page of its main quotation."""
    evidence = vmap.get("evidence") or {}

    def clean(item: dict[str, Any]) -> dict[str, Any]:
        out = {k: v for k, v in item.items() if k not in BOOKKEEPING}
        if isinstance(out.get("timing"), dict):
            out["timing"] = {k: (_v(f) if k not in ("amounts", "more") else f) for k, f in out["timing"].items()}
        for key in ("mode",):
            if key in out:
                out[key] = _v(out[key])
        return _keep({**out, "page": _page(item, evidence)})

    def sort_key(kv: tuple[str, dict[str, Any]]) -> Any:
        seq = kv[1].get("seq")
        return (seq if isinstance(seq, (int, float)) else 1e9, kv[0])

    return _keep({
        "visits": [clean(v) for _, v in sorted(_active(vmap, "visits").items(), key=sort_key)],
        "events": [clean(e) for _, e in sorted(_active(vmap, "events").items())],
        "branches": [clean(b) for _, b in sorted(_active(vmap, "branches").items())],
        "inputs": [clean(i) for _, i in sorted(_active(vmap, "inputs").items())],
        "rules": [clean(r) for _, r in sorted(_active(vmap, "rules").items())],
        "links": [clean(link) for _, link in sorted(_active(vmap, "links").items())],
        "paths": [_keep({"id": p.get("id"), "visits": p.get("visits"), "end": p.get("end"),
                         "decisions": [c.get("label") or c.get("option") for c in p.get("choices") or []],
                         "canAlsoHappen": p.get("overlays")}) for p in vmap.get("paths") or []],
        "conventions": {k: _v(f) for k, f in (vmap.get("conventions") or {}).items()},
        "questions": [_keep({"id": q.get("id"), "question": q.get("question"), "about": q.get("about")})
                      for q in vmap.get("questions") or []],
    })


def shared_rule_book(vmap: dict[str, Any]) -> dict[str, Any]:
    """The second cached block of WRITE, FIX and JUDGE (never of TESTS or COVER)."""
    return {"role": "user", "content": "RULE BOOK (step 2, read from this protocol with quotations):\n" + _j(rule_book(vmap))}


def task_tests(vocab: dict[str, Any]) -> str:
    return "\n\n".join(["TASK: TESTS", "VISITS AND INPUTS (ids and names only):\n" + _j(vocab)])


def task_cover(vocab: dict[str, Any], passages: list[dict[str, Any]], have: list[str]) -> str:
    lines = [f"P{n}: " + " | ".join(f"(page {q['page']}) {q['quote']}" for q in p["passages"])
             for n, p in enumerate(passages, 1)]
    return "\n\n".join(["TASK: COVER", "VISITS AND INPUTS (ids and names only):\n" + _j(vocab),
                        "PASSAGES NO TEST EXERCISES YET:\n" + "\n".join(lines),
                        "TESTS ALREADY WRITTEN (do not repeat them):\n" + ("\n".join(have) or "(none)")])


def task_write(tests: list[str]) -> str:
    return "\n\n".join(["TASK: WRITE", "TESTS (record, and what must come out):\n" + "\n".join(tests)])


def task_fix(code: str | None, settings: list[dict[str, Any]], failures: list[str]) -> str:
    return "\n\n".join(["TASK: FIX", "YOUR PROGRAM:\n```python\n" + (code or "(no program was found)") + "```",
                        "YOUR SETTINGS:\n" + _j({"settings": settings}),
                        f"WHAT IS WRONG ({len(failures)}):\n" + "\n".join(f"- {f}" for f in failures)])


def task_judge(cases: list[dict[str, Any]]) -> str:
    return "\n\n".join(["TASK: JUDGE", "FAILED TESTS:\n" + "\n".join(_j(c) for c in cases)])
