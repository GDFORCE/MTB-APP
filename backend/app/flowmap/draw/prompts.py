"""Instructions for drawing a protocol's flow map from its Condition Inventory (stage C).

**The shared prefix**, byte-identical for every request so the provider can cache it:
- the instructions;
- the keyword reference, generated from the registry;
- the library pieces;
- an example map;
- the protocol's full page-marked text.

**The tasks:**
- FRAME: the base schedule, lanes, inputs and conventions;
- GROUP: the conditions of one group;
- CORRECT: the checker's problems;
- TESTS: independent tests for a code tool, written without seeing its code.
"""

from __future__ import annotations

import json
from pathlib import Path
from typing import Any

from ..keywords import KEYWORDS
from ..library import load_library
from ..shapes import SHAPES_TEXT

VERSION = "fm-5"  # fm-2: repeat.until on CYCLE lanes, COMPARE "which"; fm-3: steps name their schedule-table columns;
# fm-4: every case is its own path (rule 8), steps take appliesTo, BRANCH forks, one target per arrow, linked conditions;
# fm-5: ITEM SHAPES (the fields the program reads, app roles, conditions as objects) and a second example map with
# the patterns the first real drawing got wrong (NCT02365467, 30 November 2026: 569 problems, mostly invented fields)
EXAMPLES = [Path(__file__).resolve().parents[1] / "examples" / name
            for name in ("cycles_toxicity.map.json", "patterns.map.json")]

COMMON = """You draw one clinical-trial protocol as a FLOW MAP: lanes, steps (boxes), arrows and conditions, built ONLY
from the keywords listed in the KEYWORD REFERENCE. A deterministic program follows the map for each participant and
does all date arithmetic. Reply with ONE compact JSON object (no prose, no markdown fences).

THE RULES
1. Represent the protocol exactly. Every lane, step, input, arrow, ask, convention, formula and code tool carries
   "source": {"page": <PDF page number>, "quote": "<verbatim words from that page>"}. Quote; never paraphrase.
2. Never guess. A value the protocol does not state is {"pending": "Q<n>"} with a reviewer question in "questions"
   ({"id", "text"}). Typical cases: a visit window that is not stated, the end of a repeat the protocol leaves
   open, what happens to doses missed during a hold, an undefined word such as "persistent".
   An end the protocol DOES state as an event ("until progression or unacceptable toxicity") is not a doubt: give
   the repeat or CYCLE lane "until": {"input": <that event's input>} and keep its STOP arrows; never invent a count.
   A COMPARE on an input recorded more than once (one value per lesion, per visit) says which entries it reads:
   "which": "latest", "any" or "all".
3. Counting rules come only from the protocol. Put them in "conventions", each {"value": ..., "source": ...}:
   monthLength ("calendar" or {"days": N} when the protocol defines a month in days), monthEnd, dayNumbering
   (day1 or day0), workingDays, holidays ("none", "site" or dates), timezone. Plain days never skip weekends;
   use OFFSET-BUSINESS only when the protocol says business or working days; skip holidays only if it says so.
4. Questions are ONLY for doubts. Clinical judgment (relatedness, discretion, suitability) is an ASK (ASK-JUDGMENT,
   ASK-CLASSIFY, ASK-PARTICIPANT, ASK-COMMITTEE, ASK-CONFIRM) answered by a named role. NEVER ask staff for a
   schedule value: no ask may have a date or time answer. Dates that happen are INPUTs; planned dates are computed.
5. When no keyword fits, in this order:
   (a) reuse a LIBRARY piece: {"kind": "USE", "piece": "ID@version", "args": {...}};
   (b) combine keywords into a named piece in "pieces"
       ({id, version: 1, kind: "COMBINED", meaning, params, template, source}; mark arguments with {"$param": name});
   (c) a formula in "formulas" ({id, returns: date|number|boolean, meaning, expr, tests: >= 2, source}) in the JSON
       expression language below;
   (d) a code tool in "codeTools":
       - {id, returns, meaning, reads, code, origin: "ai", developerReviewed: false, source};
       - code defines compute(facts, this);
       - it may import only datetime, calendar and math;
       - no names or attributes starting with "_";
       - no format(), eval, exec, open or getattr.
       Its tests are written separately: leave "tests" empty.
   A formula or code tool only has to be exactly right for THIS protocol; it need not be general.
   If even (d) cannot express it, add a "newKeywordRequests" entry
   ({name, meaning, quote, page, why}) and a reviewer question.
6. Ids: lower_snake_case, unique across the whole map, stable. Do not rename items that already exist.
7. Traceability. For EVERY requirement id given in the task (C###.A##, C###.B##, C###.B##.A##, C###.X##, C###),
   give either "implements" (requirement id -> the map items that carry it, as "steps.<id>", "arrows.<id>",
   "lanes.<id>", "inputs.<id>", "asks.<id>", "formulas.<id>", "codeTools.<id>", "conventions.<name>") or a
   "disposition":
   - {"as": "not_scheduling", "why"} for a requirement that gives no participant a dated visit, procedure, contact or
     task (see NOT DRAWN below);
   - {"as": "same_as", "id"} for a duplicate;
   - {"as": "unclear", "question": "Q<n>"} only for a real doubt.
   A requirement is implemented only by items that really carry it: an item whose change you send but may not make
   (it belongs to another task) does not count. When a condition has a trigger, say how it is drawn:
   {"items": [...], "case": "inputs.<id>" | "asks.<id>"} (the input or ask that records the case, read by those
   items), or {"items": [...], "case": "schedule"} only when the trigger is a fixed point of every participant's
   schedule ("Month 23 visit", "at baseline"). "Pregnancy", "withdrawal", "AST > 3 × ULN", "MRI sub-study" are cases,
   never "schedule"; the reviewer sees every "schedule" rule in a list.
8. Every case is its own path. A condition is WHEN <trigger> THEN <actions>; its branches (C###.B##, with their
   actions) and exceptions (C###.X##) apply only in some cases. Draw each such case so the follower can tell it apart:
   - the case is recorded by an INPUT (an event, a finding, a value) or an ASK (a judgment or a choice);
   - its effect is an arrow from that input or ask, with the case's "condition" (ADD a step, STOP, PAUSE,
     SUBSTITUTE, SWITCH to another lane, MOVE, CHANGE-INTERVAL, SET-ANCHOR, RE-ENTER, DOSE-STEP), or a lane or step
     with "appliesTo" (who or when it applies: "only for women of childbearing potential", "if the centre does the
     optional tests"), or a step started by each recorded event;
   - one trigger with several outcomes is a BRANCH arrow: {"kind": "BRANCH", "id", "from", "branches": [{"id",
     "condition", "then": {"kind": "ADD"|"STOP"|..., "to": ...}}], "otherwise": {...}} (one case per branch); in
     "implements" a case is "arrows.<branch id>__<case id>" (or "__otherwise");
   - never point a case at a visit every participant gets: that loses the case;
   - two branches that point at the same items are one path: draw each, or dispose of one as same_as the other when
     the protocol schedules both the same way; a case that changes nothing in the schedule is not_scheduling (why).
   The end of participation is built in: every map has the input "participation_ended" (its date, a "reason":
   death, consent_withdrawn, lost_to_follow_up, investigator_decision, sponsor_or_study_stopped, screen_failure or
   other, and "details"). From its date the follower cancels everything not yet recorded. Never draw your own input
   for it. Draw only what the protocol says happens because of it (an early-termination visit, vital status from
   registries) as arrows from it with a condition on "reason", or steps started by each entry of it; those are kept.
   Stopping study treatment while follow-up continues is NOT the end of participation: draw it as its own event.
   An arrow changes exactly one step {"step": id} or one lane {"lane": id}; for several, stop their lane or draw one
   arrow each. A step's or lane's condition goes in "appliesTo" ("condition" is for arrows and CHECK steps only;
   "when" only filters a step started by each recorded event).
9. Write every item in the ITEM SHAPES below, as in the EXAMPLE MAPS. THE MAP SO FAR in a task is a summary that
   leaves fields out; copy shapes from ITEM SHAPES and the examples, never from the summary.

""" + SHAPES_TEXT + """

FORMULA LANGUAGE (JSON, evaluated with a step budget)
literals: numbers, true, false, null, {"str": "x"}, {"date": "YYYY-MM-DD"}
facts:
- {"fact": "today"};
- {"fact": "entries", "id": <input>}: oldest first, each {id, date, dates, fields, state};
- {"fact": "occurrences", "id": <step>}: each {key, n, planned, actual, status, window_start, window_end};
- {"fact": "anchor", "id": <anchor>};
- {"fact": "answer", "id": <ask>}.
ops {"op": name, "args": [...]}: add_days, add_months (follows conventions), add_business, days_between, weekday
(0 = Sunday), if, and, or, not, == != < <= > >=, + - * / %, floor, min, max, is_null, coalesce, count, first, last,
nth, text.
lists: {"map": list, "as": "x", "do": expr}, {"filter": list, "as": "x", "where": expr}.
binding: {"let": {...}, "in": expr}.
this: {"var": "this.anchor"} in OFFSET-COMPUTED, {"var": "this.at"} in a condition.
tests: [{"facts": {"entries": {"<input>": [...]}, "occurrences": {...}, "anchors": {...}, "answers": {...},
"today": "YYYY-MM-DD"}, "this": {...}, "expect": <value>}].

REPLY SHAPES
FRAME:
- {"protocol": {"id", "title", "version"}, "conventions": {...}, "anchors": [...], "inputs": [...], "asks": [...],
  "lanes": [...], "steps": [...], "doses": [...], "questions": [...], "pieces": [...], "formulas": [...],
  "codeTools": [...]};
- the base schedule: every lane, scheduled step and recorded input, from the schedule of assessments and the visit
  descriptions.
GROUP and CORRECT:
- {"items": {"inputs": [...], "asks": [...], "lanes": [...], "steps": [...], "arrows": [...], "questions": [...],
  "pieces": [...], "formulas": [...], "codeTools": [...], "precedence": [...]}, "conventions": {...},
  "implements": {...}, "dispositions": {...}, "newKeywordRequests": [...]};
- an item whose id already exists replaces it only if the task lists that id as yours to change.
TESTS:
- {"tests": [{"facts": {...}, "this": {...}, "expect": ...}, ...]};
- at least 3 tests, worked out from the protocol quote and the meaning, including an edge case.
"""


def reference() -> str:
    rows = []
    for k in sorted(KEYWORDS.values(), key=lambda k: (k.group, k.name)):
        if k.name == "USE":
            continue
        rows.append(f"{k.name} [{k.group}; {'/'.join(k.roles)}]" + (f": {k.note}" if k.note else ""))
    return "\n".join(rows)


def library_text() -> str:
    pieces = []
    for ref, piece in load_library().items():
        pieces.append({"piece": ref, "meaning": piece.get("meaning"), "params": piece.get("params")})
    return json.dumps(pieces, ensure_ascii=False, separators=(",", ":"))


def prefix(protocol_markdown: str) -> list[dict[str, Any]]:
    examples = "\n".join(json.dumps(json.loads(path.read_text(encoding="utf-8")), ensure_ascii=False,
                                    separators=(",", ":")) for path in EXAMPLES)
    shared = ("KEYWORD REFERENCE (name [group; where it may appear]: note)\n" + reference()
              + "\n\nLIBRARY PIECES\n" + library_text()
              + "\n\nEXAMPLE MAPS (format only; synthetic protocols; both pass the checker)\n" + examples
              + "\n\nTHE PROTOCOL (page-marked text)\n" + protocol_markdown)
    return [{"role": "developer", "content": COMMON}, {"role": "user", "content": shared}]


def _j(value: Any) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def task_frame(sections: list[dict[str, Any]]) -> str:
    return ("TASK: FRAME\nFRAME base\nDraw the base map: conventions, anchors, recorded inputs, lanes and every "
            "scheduled step with its timing, window and repeats, from the schedule of assessments and the visit "
            "descriptions. Do not draw the conditional rules yet (later tasks do).\n"
            "Every column of a schedule-of-assessments table is a visit: give the step that is that visit "
            "\"table\": [{\"page\": <page>, \"column\": \"<the column's header text as printed>\"}] (one step may "
            "name several columns; several steps may name one column, e.g. \"2 - 5 Year FU\"). What is done at each "
            "visit is read from the table's marks by the program; do not list it yourself.\n"
            "SECTIONS OF THE PROTOCOL:\n" + _j(sections))


def task_group(group: dict[str, Any], entries: list[dict[str, Any]], evidence: dict[str, Any],
               current: dict[str, Any], yours: list[str], linked: list[dict[str, Any]] | None = None) -> str:
    parts = [
        f"TASK: GROUP\nGROUP {group['id']} (section {group['section']}): {len(entries)} conditions. Draw what each "
        "requirement id changes for a participant, and give 'implements' or a 'disposition' for every one. Each "
        "branch, branch action and exception is its own path (rule 8).",
        "CONDITIONS:\n" + "\n".join(_j(e) for e in entries),
        "EVIDENCE:\n" + _j(evidence),
        "THE MAP SO FAR (read it; refer to its ids; wire your cases to the inputs, steps and lanes that exist):\n"
        + _j(current),
        "ITEMS YOU MAY CHANGE (ids): " + (", ".join(yours) or "none; add new items"),
    ]
    if linked:
        parts.append("LINKED CONDITIONS IN OTHER GROUPS (read only; reuse their inputs and items, do not redraw "
                     "them):\n" + "\n".join(_j(c) for c in linked))
    return "\n".join(parts)


def map_so_far(index: dict[str, Any]) -> str:
    """The map summary shared by every correction of one round, sent once as its own cached block."""
    return ("THE MAP SO FAR at the start of this correction round (read only; a summary that leaves fields out: copy "
            "shapes from ITEM SHAPES and the examples, never from it):\n" + _j(index))


def task_correct(batch_id: str, problems: list[dict[str, Any]], objects: dict[str, Any],
                 entries: list[dict[str, Any]], current: dict[str, Any] | None = None) -> str:
    return "\n".join([
        f"TASK: CORRECT\nBATCH {batch_id}: fix every problem below. Change only the items listed; keep "
        "'implements' and 'dispositions' complete for the requirement ids involved. Write every item you change in "
        "the ITEM SHAPES.",
        "PROBLEMS:\n" + "\n".join(_j(p) for p in problems),
        "ITEMS YOU MAY CHANGE:\n" + _j(objects),
        "REQUIREMENTS INVOLVED:\n" + "\n".join(_j(e) for e in entries),
        ("THE MAP SO FAR (read only):\n" + _j(current)) if current is not None
        else "THE MAP SO FAR: the block before this task (read only).",
    ])


def task_tests(tool: dict[str, Any]) -> str:
    about = {k: tool.get(k) for k in ("id", "returns", "meaning", "reads", "source")}
    return ("TASK: TESTS\nTOOL " + str(tool.get("id")) + ": write independent tests for this calculation from its "
            "meaning and protocol quote. You do not see its code.\n" + _j(about))
