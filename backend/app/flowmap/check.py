"""Checks a flow map must pass before it is approved, and the list of inputs the app must let people record.

Library pieces (`USE`) are expanded first. The checks are structural and deterministic:
- every keyword is known, used in the right place, and run by the follower;
- every id that is referred to exists;
- every lane, step, input, arrow and ask carries a page quote, and so does every convention;
- every pending value has a reviewer question;
- no step can never happen, and no repeat runs without a stated end (unless the end is a reviewer question);
- every keyword has what it needs (a pause has a resume rule, an END has a trigger, a sequence has its orders, ...);
- every formula and code tool is valid and passes its own tests (code tools: tests written independently);
- the follower runs on an empty record.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date
from typing import Any
from zoneinfo import ZoneInfo

from . import sandbox
from . import timing as T
from .keywords import FIRED_ARROWS, KEYWORDS, LANE_KINDS, STEP_KINDS, TARGET_KEYS
from .library import expand
from .participation import END_INPUT
from .pieces import formula_failures
from .shapes import FIELD_HINTS, PARTICIPANT_ROLES, STUDY_ROLES, VALUE_TYPES, read_keys

COLLECTIONS = ("anchors", "inputs", "asks", "lanes", "steps", "arrows", "doses", "questions", "formulas", "codeTools")
SCANNED = ("anchors", "inputs", "asks", "lanes", "steps", "arrows", "doses", "questions")
SOURCED = ("inputs", "asks", "lanes", "steps", "arrows")
ROLE_OF_COLLECTION = {"steps": "step", "lanes": "lane", "arrows": "arrow", "asks": "ask", "inputs": "input"}
ANCHOR_KEYS = {"anchor", "start", "end", "first", "sameTimeAs"}
SPAN_KEYS = {"offset", "every", "within", "maxPause", "atLeast", "for", "by", "extendBy", "shortenBy", "duration",
             "gap", "shift", "min", "max"}
COND_KEYS = {"condition", "appliesTo", "where", "when"}
SKIP_KEYS = {"source", "pending", "kind", "id", "name", "text", "label", "effect", "quote", "fields", "answer",
             "fromPiece", "meaning"}
INPUT_TYPES = set(VALUE_TYPES)
STATUSES = {"done", "missed", "not_done", "not_applicable"}
TARGETED = {"STOP", "PAUSE", "ADD", "SUBSTITUTE", "MOVE", "CHANGE-INTERVAL", "RE-ENTER"}


@dataclass
class Problem:
    code: str
    where: str
    message: str
    blocking: bool = True

    def as_dict(self) -> dict:
        return {"code": self.code, "where": self.where, "message": self.message, "blocking": self.blocking}


@dataclass
class _Scan:
    kinds: list[tuple[str, str, str, dict]] = field(default_factory=list)
    refs: list[tuple[str, str, str]] = field(default_factory=list)
    pending: list[tuple[str, str]] = field(default_factory=list)


def _child_role(key: str, role: str | None) -> str | None:
    if key in ANCHOR_KEYS:
        return "anchor"
    if key in SPAN_KEYS or key == "series":
        return "span"
    if key in COND_KEYS:
        return "condition"
    simple = {"window": "window", "repeat": "repeat", "constraints": "constraint", "align": "align",
              "overrides": "override", "order": "order", "then": "arrow", "onExceed": "arrow",
              "onResumeThen": "arrow", "exclude": "range"}
    if key in simple:
        return simple[key]
    if key == "of":
        return "anchor" if role == "anchor" else "condition"
    if key in ("after", "before") and role in ("window", "constraint", "condition"):
        return "anchor"
    if key in ("from", "to") and role in ("condition", "range"):
        return "anchor"
    return None


def _scan(node: Any, role: str | None, where: str, out: _Scan) -> None:
    """Collect every keyword use (kind, role, path, node), every id referred to, and every pending value."""
    if isinstance(node, list):
        for i, item in enumerate(node):
            _scan(item, role, f"{where}[{i}]", out)
        return
    if not isinstance(node, dict):
        return
    if "pending" in node:
        out.pending.append((node["pending"], where))
    kind = node.get("kind")
    if isinstance(kind, str) and role:
        out.kinds.append((kind, role, where, node))
    for ref_key, ref_kind in (("input", "input"), ("ask", "ask"), ("step", "step"), ("lane", "lane"),
                              ("dose", "dose"), ("startStep", "step"), ("guards", "step"), ("arrow", "arrow"),
                              ("sequence", "lane"), ("formula", "piece"), ("code", "piece")):
        if isinstance(node.get(ref_key), str):
            out.refs.append((ref_kind, node[ref_key], where))
    for list_key in ("lanes", "ends", "keeps"):
        if isinstance(node.get(list_key), list):
            out.refs.extend(("lane", lane, where) for lane in node[list_key] if isinstance(lane, str))
    if isinstance(node.get("orders"), dict):
        for order in node["orders"].values():
            out.refs.extend(("lane", lane, where) for lane in order)
    if kind == "ANCHOR" and isinstance(node.get("id"), str):
        out.refs.append(("anchor", node["id"], where))
    if kind in ("FORMULA", "CODE") and isinstance(node.get("id"), str):
        out.refs.append(("piece", node["id"], where))
    if kind == "SET-ANCHOR" and isinstance(node.get("anchor"), str):
        out.refs.append(("anchor", node["anchor"], where))
    if kind == "ORDER" and isinstance(node.get("after"), str):
        out.refs.append(("step", node["after"], where))
    for key, value in node.items():
        if key in SKIP_KEYS or (kind == "SET-ANCHOR" and key == "anchor") or (kind == "ORDER" and key == "after"):
            continue
        _scan(value, _child_role(key, role), f"{where}.{key}", out)


def _scan_map(fmap: dict) -> _Scan:
    out = _Scan()
    _scan(fmap.get("conventions") or {}, None, "conventions", out)
    for coll in SCANNED:
        for i, item in enumerate(fmap.get(coll, [])):
            if isinstance(item, dict):
                _scan(item, ROLE_OF_COLLECTION.get(coll), f"{coll}.{item.get('id', i)}", out)
    for i, rule in enumerate(fmap.get("precedence", [])):
        where = f"precedence[{i}]"
        if "pending" in rule:
            out.pending.append((rule["pending"], where))
        for arrow in [rule.get("winner"), *rule.get("over", []), *rule.get("between", [])]:
            if isinstance(arrow, str):
                out.refs.append(("arrow", arrow, where))
    return out


def _has_source(item: dict) -> bool:
    if item.get("builtIn") and item.get("id") == END_INPUT:  # platform rule, not read from the protocol
        return True
    src = item.get("source") or {}
    return isinstance(src.get("page"), int) and src["page"] >= 1 and bool(str(src.get("quote") or "").strip())


def check_map(fmap: dict, *, run_engine: bool = True, library: dict | None = None) -> list[Problem]:
    original = fmap
    fmap, expand_problems = expand(fmap, library)
    problems: list[Problem] = [Problem(p["code"], p["where"], p["message"]) for p in expand_problems]
    add = problems.append

    ids: dict[str, str] = {}
    for coll in COLLECTIONS:
        for i, item in enumerate(fmap.get(coll, [])):
            iid = item.get("id") if isinstance(item, dict) else None
            if not iid:
                add(Problem("missing_id", f"{coll}[{i}]", "Every item needs an id."))
            elif iid in ids:
                add(Problem("duplicate_id", f"{coll}.{iid}", f"The id {iid!r} is also used in {ids[iid]}."))
            else:
                ids[iid] = coll

    for coll in SOURCED:
        for item in fmap.get(coll, []):
            if not _has_source(item):
                add(Problem("missing_source", f"{coll}.{item.get('id')}",
                            "Needs the protocol quote and its page, so a reviewer can check it."))

    if any(isinstance(i, dict) and i.get("id") == END_INPUT for i in original.get("inputs") or []):
        add(Problem("reserved_input", f"inputs.{END_INPUT}", "Every map already has the built-in input "
                    f"{END_INPUT} (date, reason, details). Remove this one; draw what the protocol says about the end "
                    "of participation as rules that read the built-in input."))
    scan = _scan_map(fmap)
    _check_conventions(fmap, scan, add)
    for kind, role, where, _ in scan.kinds:
        kw = KEYWORDS.get(kind)
        if kw is None:
            add(Problem("unknown_keyword", where, f"{kind!r} is not in the keyword list. Create it: reuse a library "
                                                  "piece, combine pieces, write a formula, ask staff, or a code tool."))
        elif role not in kw.roles:
            add(Problem("wrong_place", where, f"{kind} is a {'/'.join(kw.roles)} keyword but is used as a {role}."))
        elif not kw.implemented:
            add(Problem("not_built_yet", where, f"{kind} is in the vocabulary but the follower does not run it yet"
                                                + (f" ({kw.note})." if kw.note else ".")))

    pieces = {p["id"] for p in fmap.get("formulas", [])} | {p["id"] for p in fmap.get("codeTools", [])}
    known = {
        "input": {i["id"] for i in fmap.get("inputs", [])} | {a["id"] for a in fmap.get("asks", [])},
        "ask": {a["id"] for a in fmap.get("asks", [])},
        "step": {s["id"] for s in fmap.get("steps", [])},
        "lane": {lane["id"] for lane in fmap.get("lanes", [])},
        "dose": {d["id"] for d in fmap.get("doses", [])},
        "anchor": {a["id"] for a in fmap.get("anchors", [])},
        "arrow": {a["id"] for a in fmap.get("arrows", [])},
        "piece": pieces,
    }
    for ref_kind, ref_id, where in scan.refs:
        if ref_id not in known[ref_kind]:
            add(Problem("unknown_reference", where, f"No {ref_kind} has the id {ref_id!r}."))

    questions = {q["id"] for q in fmap.get("questions", [])}
    used_questions = set()
    for qid, where in scan.pending:
        used_questions.add(qid)
        if qid not in questions:
            add(Problem("pending_without_question", where, f"Pending value points to {qid!r}, which is not in "
                                                            "questions."))
    for q in fmap.get("questions", []):
        where = f"questions.{q['id']}"
        answered = bool(str((q.get("answer") or {}).get("text") or "").strip())
        if not str(q.get("text") or "").strip():
            add(Problem("question_without_text", where, "A question needs its text."))
        if q.get("raisedBy"):
            if not answered:
                add(Problem("staff_question", where, f"Raised by {q['raisedBy']}"
                            + (f" about {q['about']}" if q.get("about") else "") + ": it needs the reviewer's answer.",
                            blocking=False))
        elif q["id"] not in used_questions:
            add(Problem("unused_question", where, "No pending value refers to this question.", blocking=False))
        elif answered:
            add(Problem("answered_not_applied", where, f"Answered (“{q['answer']['text']}”) but the value it answers is "
                        "still pending; the next correction applies it.", blocking=False))

    _check_steps(fmap, add)
    _check_lanes(fmap, add)
    _check_arrows(fmap, add)
    _check_inputs(fmap, scan, add)
    _check_shapes(fmap, add)
    _check_repeated_reads(fmap, add)
    _check_lost_anchors(fmap, add)
    _check_before_own_anchor(fmap, add)
    _check_values_quoted(fmap, add)
    _check_table_coverage(fmap, add)
    _check_pieces(fmap, add)
    for request in original.get("newKeywordRequests", []):
        add(Problem("new_keyword_requested", f"newKeywordRequests.{request.get('name')}",
                    f"Requested for a developer: {request.get('meaning')}", blocking=False))

    if run_engine and not any(p.blocking and p.code in ("unknown_reference", "duplicate_id", "unknown_piece")
                              for p in problems):
        from .follow import follow
        try:
            result = follow(original, {}, date.today(), library=library)
            if result.get("error"):
                add(Problem("engine_error", "map", result["error"]))
        except Exception as exc:  # the checker must report, not crash
            add(Problem("engine_error", "map", f"{type(exc).__name__}: {exc}"))
    return problems


def _check_steps(fmap: dict, add) -> None:
    added = {(a.get("to") or {}).get("step") for a in fmap.get("arrows", []) if a.get("kind") == "ADD"}
    added |= {(a.get("with") or {}).get("step") for a in fmap.get("arrows", []) if a.get("kind") == "SUBSTITUTE"}
    added |= {((a.get("then") or {}).get("to") or {}).get("step") for a in fmap.get("arrows", [])
              if a.get("kind") == "STUDY-WIDE" and (a.get("then") or {}).get("kind") == "ADD"}
    for s in fmap.get("steps", []):
        where = f"steps.{s['id']}"
        kind = s.get("kind")
        if kind not in STEP_KINDS:
            continue
        if kind == "CHECK":
            if not s.get("guards"):
                add(Problem("check_without_target", where, "Say which step this check guards (guards)."))
            if not s.get("condition"):
                add(Problem("check_without_condition", where, "A check needs the condition it checks."))
            continue
        timing = s.get("timing")
        anchor = (timing or {}).get("anchor") or {}
        by_event = anchor.get("kind") in ("ANCHOR-EVENT", "ANCHOR-STUDY") and anchor.get("occurrence") == "each"
        if s.get("condition") is not None or (s.get("when") is not None and not by_event):
            key = "condition" if s.get("condition") is not None else "when"
            add(Problem("condition_not_read", where, f"A step's '{key}' is not read, so this step would apply to "
                                                     "every participant. Who a step is for goes in 'appliesTo'."))
        if s.get("activation") == "arrow":
            if s["id"] not in added:
                add(Problem("unreachable", where, "Only an arrow can start this step, and no ADD or SUBSTITUTE "
                                                  "arrow does."))
        elif not timing:
            add(Problem("no_timing", where, "The step has no timing, so it never gets a date."))
        elif not s.get("lane") and not by_event:
            add(Problem("no_lane", where, "The step is in no lane and is not started by an event or an arrow."))
        if kind == "END" and not (by_event or (s.get("activation") == "arrow"
                                               and anchor.get("kind") == "ANCHOR-TRIGGER")):
            add(Problem("end_needs_trigger", where, "An END step must be started by an event (ANCHOR-EVENT each) or "
                                                    "by an arrow (activation: arrow, ANCHOR-TRIGGER)."))
        repeat = (timing or {}).get("repeat")
        if repeat:
            stages = repeat.get("stages") if repeat.get("kind") == "REPEAT-STAGES" else None
            last = stages[-1] if stages else repeat
            if not (isinstance(last.get("count"), (int, dict)) or last.get("until")):
                add(Problem("repeat_without_end", where, "A repeat needs a count, an 'until', or a pending reviewer "
                                                         "question for its end."))
            if not (last.get("every") or (timing or {}).get("series")):
                add(Problem("repeat_without_interval", where, "A repeat needs 'every'."))
        if s.get("dose") and kind != "DOSE":
            add(Problem("dose_on_non_dose_step", where, "Only a DOSE step can carry a dose level.", blocking=False))
        if s.get("origin") == "runtime" and not s.get("confirmed"):
            add(Problem("runtime_rule_unconfirmed", where, "Created at runtime; it is used now and shown as a new "
                                                           "rule until staff confirm it.", blocking=False))


def _check_lanes(fmap: dict, add) -> None:
    lanes = {lane["id"]: lane for lane in fmap.get("lanes", [])}
    reentered = {(a.get("to") or {}).get("lane") for a in fmap.get("arrows", []) if a.get("kind") == "RE-ENTER"}
    for lane in lanes.values():
        where = f"lanes.{lane['id']}"
        kind = lane.get("kind")
        rep = lane.get("repeat")
        for key in ("condition", "when"):
            if lane.get(key) is not None:
                add(Problem("condition_not_read", where, f"A lane's '{key}' is not read, so the lane would apply to "
                                                         "every participant. Who a lane is for goes in 'appliesTo'."))
        if kind == "EPISODE":
            if not (lane.get("start") or lane.get("startEach") or lane["id"] in reentered):
                add(Problem("episode_never_starts", where, "An EPISODE lane needs a start, startEach or a RE-ENTER "
                                                           "arrow."))
            continue
        if kind in LANE_KINDS and not lane.get("start"):
            add(Problem("lane_without_start", where, "The lane needs a start (an anchor or a pending question)."))
        if kind == "CYCLE":
            if not rep or not rep.get("every"):
                add(Problem("cycle_without_length", where, "A CYCLE lane needs repeat.every (the cycle length)."))
            elif not (isinstance(rep.get("count"), (int, dict)) or rep.get("until")):
                # "Continue until progression" is a stated end: repeat.until names the recorded event.
                add(Problem("repeat_without_end", where, "Say how many cycles, the recorded event they continue "
                                                         "until (repeat.until), or make it a pending question."))
        if kind == "SEQUENCE":
            assignment, orders = lane.get("assignment") or {}, lane.get("orders") or {}
            if not assignment.get("input") or not orders:
                add(Problem("sequence_incomplete", where, "A SEQUENCE needs assignment.input (who gets which order) "
                                                          "and orders."))
            for order in orders.values():
                for child in order:
                    start = (lanes.get(child) or {}).get("start") or {}
                    if start.get("kind") != "ANCHOR-SEQUENCE" or start.get("sequence") != lane["id"]:
                        add(Problem("sequence_child_start", f"lanes.{child}", f"A lane in sequence {lane['id']} "
                                    "must start with ANCHOR-SEQUENCE."))


def _check_repeated_reads(fmap: dict, add) -> None:
    """A lane's or step's appliesTo has no entry of its own, so a COMPARE on an input recorded more than once reads
    only the latest entry unless it says `which`. A second lesion with a high FFR then switched off the branch the
    first lesion had opened (COMPARE-ACUTE offline test, 2026-11-28)."""
    repeated = {i["id"] for i in fmap.get("inputs", []) if i.get("repeatable")}

    def walk(c: Any, where: str) -> None:
        if isinstance(c, list):
            for x in c:
                walk(x, where)
            return
        if not isinstance(c, dict):
            return
        if c.get("kind") == "COMPARE" and c.get("input") in repeated and not c.get("which"):
            add(Problem("latest_entry_only", where, f"{c['input']} can be recorded more than once; this condition "
                        "reads only its latest entry. Say which entries count: which latest, any or all.",
                        blocking=False))
        walk(c.get("of"), where)

    for coll in ("lanes", "steps"):
        for item in fmap.get(coll, []):
            walk(item.get("appliesTo"), f"{coll}.{item['id']}")


def _step_anchor_refs(anchor: Any) -> set[str]:
    """Steps an anchor counts from (ANCHOR-ACTUAL / ANCHOR-PLANNED, also inside FIRST-OF / LAST-OF)."""
    found: set[str] = set()
    if isinstance(anchor, dict):
        if anchor.get("kind") in ("ANCHOR-ACTUAL", "ANCHOR-PLANNED") and anchor.get("step"):
            found.add(anchor["step"])
        for value in anchor.values():
            if isinstance(value, (dict, list)):
                found |= _step_anchor_refs(value)
    elif isinstance(anchor, list):
        for x in anchor:
            found |= _step_anchor_refs(x)
    return found


def _check_lost_anchors(fmap: dict, add) -> None:
    """A STOP that removes a step others count from leaves them with no date, unless the same event stops them too.
    ChemoID: progression stopped F1-F10, and the survival calls counted from F10, so a participant who progressed
    never got the survival calls (2026-11-28)."""
    steps = {s["id"]: s for s in fmap.get("steps", [])}
    stopped: dict[str, set[str]] = {}  # input -> ids of steps and lanes it stops
    for a in fmap.get("arrows", []):
        if a.get("kind") == "STOP" and (a.get("from") or {}).get("input"):
            to = a.get("to") or {}
            stopped.setdefault(a["from"]["input"], set()).update(x for x in (to.get("step"), to.get("lane")) if x)
    dependents: list[tuple[str, str, set[str]]] = []  # (where, own id, steps it counts from)
    for s in steps.values():
        dependents.append((f"steps.{s['id']}", s["id"], _step_anchor_refs((s.get("timing") or {}).get("anchor"))))
    for lane in fmap.get("lanes", []):
        dependents.append((f"lanes.{lane['id']}", lane["id"], _step_anchor_refs(lane.get("start"))))
    for trigger, targets in stopped.items():
        for where, own, counts_from in dependents:
            for anchor_step in counts_from:
                anchor_lane = (steps.get(anchor_step) or {}).get("lane")
                if not ({anchor_step, anchor_lane} & targets):
                    continue
                own_lane = (steps.get(own) or {}).get("lane")
                if {own, own_lane} & targets:
                    continue  # the same event stops it too
                in_lane = [sid for sid, s in steps.items() if s.get("lane") == own and where.startswith("lanes.")]
                if in_lane and all(sid in targets for sid in in_lane):
                    continue  # a lane all of whose steps the same event stops
                add(Problem("anchor_can_be_stopped", where, f"Counts from {anchor_step}, which {trigger} stops; "
                            f"{own} is not stopped by {trigger}, so after it is recorded {own} has no date. Count it "
                            "from something that still happens, or stop it too.", blocking=False))


def _days_of(span: Any) -> int | None:
    if isinstance(span, dict) and span.get("kind") in (None, "OFFSET-DAYS") and isinstance(span.get("days"), int):
        return span["days"]
    return None


def _check_before_own_anchor(fmap: dict, add) -> None:
    """A step whose whole window ends before the recorded event it counts from is overdue as soon as that event is
    recorded (lung trial: pre-registration tests drawn as visits the day before registration)."""
    lanes = {lane["id"]: lane for lane in fmap.get("lanes", [])}
    for s in fmap.get("steps", []):
        timing = s.get("timing") or {}
        anchor = timing.get("anchor") or {}
        if anchor.get("kind") == "ANCHOR-LANE-START":
            anchor = (lanes.get(anchor.get("lane")) or {}).get("start") or {}
        if anchor.get("kind") != "ANCHOR-EVENT" or timing.get("repeat"):
            continue
        offset = _days_of(timing.get("offset") or {"kind": "OFFSET-DAYS", "days": 0})
        after = _days_of(((timing.get("window") or {}).get("after")) or {"days": 0})
        if offset is not None and after is not None and offset + after < 0:
            add(Problem("before_its_anchor", f"steps.{s['id']}", f"Its latest date is before {anchor.get('input')}, "
                        "so it is overdue the moment that is recorded. Something to be done before it is a LOOKBACK "
                        "condition (or a step recorded as done), not a planned visit.", blocking=False))


_WORDS = {1: ("daily", "one", "once"), 2: ("two", "twice"), 3: ("three",), 4: ("four",), 5: ("five",), 6: ("six",),
          7: ("weekly", "seven", "a week", "one week"), 8: ("eight",), 9: ("nine",), 10: ("ten",), 12: ("twelve",),
          14: ("biweekly", "fortnight", "every other week", "two weeks"), 30: ("monthly", "a month", "one month")}


def _shown(quote: str, value: int, unit: str) -> bool:
    """Does the quote show this number in some form (days, weeks, months, years, or a word for it)?"""
    import re

    text = quote.lower()
    numbers = {int(n) for n in re.findall(r"\d+", text)}
    for a, b in re.findall(r"(\d+)\s*(?:to|-|–|through)\s*(\d+)", text):  # "days 1 to 5", "1-5"
        if int(a) < int(b) <= int(a) + 60:
            numbers |= set(range(int(a), int(b) + 1)) | {int(b) - int(a)}  # "12-16 weeks": a 4-week window
    n = abs(value)
    forms: set[int] = set()
    if unit == "days":
        # Plain days, allowing for Day-1 numbering and inclusive counting ("Day 8" is 7 days after Day 1; "within
        # 4 weeks prior" drawn as day -1 with a 27-day window).
        forms |= {n, n - 1, n + 1}
        for d in (n - 1, n, n + 1):
            if "week" in text and d % 7 == 0:
                forms.add(d // 7)
            if "month" in text:
                forms |= {m for m in range(1, 121) if abs(d - m * 30.44) <= 2}
            if "year" in text:
                forms |= {y for y in range(1, 11) if abs(d - y * 365.25) <= 3}
    elif unit == "months":
        forms.add(n)
        if "year" in text and n % 12 == 0:
            forms.add(n // 12)
    else:
        forms.add(n)
    if forms & numbers:
        return True
    words = set()
    for f in forms:
        words |= set(_WORDS.get(f, ()))
    if unit == "months" and abs(value) == 12 or unit == "days" and abs(value) in (365, 366):
        words |= {"annual", "annually", "yearly", "a year", "one year"}
    if unit == "months" and abs(value) == 1:
        words |= {"monthly", "a month", "one month"}
    return any(w in text for w in words)


def _check_values_quoted(fmap: dict, add) -> None:
    """Every stated number in a step's or lane's timing should be visible in its own quote. A number the quote does not
    show is either taken from elsewhere (quote the sentence that states it) or invented (lung: 30 fractions quoted
    from a sentence that does not say 30; ChemoID: weeks 16-84 quoted from the table title)."""
    def spans(timing: dict) -> list[tuple[str, int, str]]:
        out: list[tuple[str, int, str]] = []

        def one(label: str, span: Any) -> None:
            if not isinstance(span, dict):
                return
            if isinstance(span.get("days"), int) and span.get("kind") in (None, "OFFSET-DAYS", "OFFSET-BUSINESS"):
                out.append((label, span["days"], "days"))
            elif isinstance(span.get("months"), int) and span.get("kind") == "OFFSET-MONTHS":
                out.append((label, span["months"], "months"))

        one("offset", timing.get("offset"))
        window = timing.get("window") or {}
        if window.get("kind") in (None, "WINDOW"):
            one("window before", window.get("before"))
            one("window after", window.get("after"))
        rep = timing.get("repeat") or {}
        one("repeat interval", rep.get("every"))
        if isinstance(rep.get("count"), int):
            out.append(("repeat count", rep["count"], "count"))
        return out

    items = [(f"steps.{s['id']}", s.get("timing") or {}, s) for s in fmap.get("steps", [])]
    items += [(f"lanes.{lane['id']}", {"repeat": lane.get("repeat") or {}}, lane) for lane in fmap.get("lanes", [])]
    for where, timing, item in items:
        quote = str((item.get("source") or {}).get("quote") or "")
        if not quote:
            continue  # a missing quote is already a blocking problem
        missing = [f"{label} {value}" + ("" if unit == "count" else f" {unit}")
                   for label, value, unit in spans(timing) if abs(value) > 1 and not _shown(quote, value, unit)]
        if missing:
            add(Problem("value_not_in_quote", where, f"Its quote does not show {', '.join(missing)}. Quote the "
                        "sentence or table cell that states it, or make it a pending question.", blocking=False))


def _check_table_coverage(fmap: dict, add) -> None:
    """Every visit column of the protocol's schedule tables (`scheduleTables`, read from the PDF by
    `activities.attach`) should be a step of the map. A table none of whose columns is a step is reported once: it
    may be a dose or lookback table rather than visits."""
    by_page: dict[int, list[dict]] = {}
    for col in fmap.get("scheduleTables") or []:
        by_page.setdefault(col.get("page"), []).append(col)
    seen: set[tuple[str, ...]] = set()
    for page, cols in sorted(by_page.items(), key=lambda kv: kv[0] or 0):
        labels = tuple(c.get("label") or "" for c in cols)
        if labels in seen:  # the same table continued on the next page
            continue
        seen.add(labels)
        where = f"scheduleTables.p{page}"
        if not any(c.get("steps") for c in cols):
            add(Problem("table_not_linked", where, f"The schedule table on page {page} ({', '.join(labels[:4])}"
                        f"{'…' if len(labels) > 4 else ''}) is linked to no visit. If it lists visits, name its "
                        "columns on the steps (\"table\": {page, column}).", blocking=False))
            continue
        for c in cols:
            if not c.get("steps"):
                maybe = f" (could be {', '.join(c['candidates'])})" if c.get("candidates") else ""
                add(Problem("table_visit_not_drawn", where, f"Column “{c.get('label')}” of the schedule table on page "
                            f"{page} is no visit of the map{maybe}: draw it, or name it on its step "
                            "(\"table\": {page, column}).", blocking=False))


_TARGET_MESSAGE = ("The follower changes exactly one step or one lane: 'to' must be {{\"step\": <id>}} or "
                   "{{\"lane\": <id>}}, with nothing else (got {got}). For several steps, stop their lane or draw "
                   "one arrow each; for some occurrences only, use the step's repeat overrides.")


def _one_target(to: Any) -> bool:
    return (isinstance(to, dict) and set(to) in TARGET_KEYS
            and all(isinstance(v, str) and v for v in to.values()))


def _check_arrows(fmap: dict, add) -> None:
    inputs = {i["id"]: i for i in fmap.get("inputs", [])}
    lanes = {lane["id"]: lane for lane in fmap.get("lanes", [])}
    for a in fmap.get("arrows", []):
        where = f"arrows.{a['id']}"
        src = a.get("from") or {}
        if not (src.get("input") or src.get("ask") or src.get("step")):
            add(Problem("arrow_without_source", where, "An arrow needs 'from': the input, ask or step status that "
                                                       "fires it."))
        if src.get("step") and src.get("status", "missed") not in STATUSES:
            add(Problem("bad_step_status", where, f"from.status must be one of {sorted(STATUSES)}."))
        spec = a
        if a.get("kind") == "STUDY-WIDE":
            spec = a.get("then") or {}
            if not spec.get("kind"):
                add(Problem("study_wide_without_effect", where, "A STUDY-WIDE arrow needs 'then': the change it "
                                                                "makes for each participant."))
            if (inputs.get(src.get("input")) or {}).get("scope") != "study":
                add(Problem("study_wide_needs_study_input", where, "A STUDY-WIDE arrow fires from an input with "
                                                                   "scope 'study'."))
        kind = spec.get("kind")
        known = KEYWORDS.get(kind) if isinstance(kind, str) else None
        if known is not None and known.implemented and kind not in FIRED_ARROWS:
            add(Problem("arrow_not_run", where, f"{kind} is not an arrow the follower runs, so this path would be "
                        f"ignored. Use one of {', '.join(sorted(FIRED_ARROWS))}; a fork with several cases is a BRANCH "
                        "with one case per branch; a lane that follows another starts at its end (ANCHOR-LANE-END)."))
        if a.get("kind") != "STUDY-WIDE" and a.get("appliesTo") is not None:
            add(Problem("condition_not_read", where, "An arrow's condition is read only from 'condition'. Move "
                                                     "appliesTo there; otherwise it fires for every participant."))
        if kind in TARGETED and not (spec.get("to") or {}):
            add(Problem("arrow_without_target", where, "An arrow needs 'to': the step or lane it changes."))
        elif kind in TARGETED and not _one_target(spec.get("to")):
            add(Problem("target_not_read", where, _TARGET_MESSAGE.format(got=spec.get("to"))))
        for then in [spec.get("onExceed")] if kind == "PAUSE" and isinstance(spec.get("onExceed"), dict) else []:
            if then.get("to") is not None and not _one_target(then["to"]):
                add(Problem("target_not_read", where + ".onExceed", _TARGET_MESSAGE.format(got=then["to"])))
        if kind == "PAUSE":
            if not spec.get("resumeWhen"):
                add(Problem("pause_without_resume", where, "Say what ends the hold (resumeWhen), or make it a pending "
                                                           "question."))
            if spec.get("onResume") is None:
                add(Problem("pause_without_policy", where, "Say what happens to held items on resume (delay or skip), "
                                                           "or make it a pending question."))
        if kind == "MOVE" and not spec.get("by"):
            add(Problem("move_without_amount", where, "A MOVE needs 'by': how far."))
        if kind == "SUBSTITUTE" and not (spec.get("with") or {}).get("step"):
            add(Problem("substitute_without_replacement", where, "A SUBSTITUTE needs 'with': the step done instead."))
        if kind == "CHANGE-INTERVAL" and not (spec.get("every") or spec.get("extendBy") or spec.get("shortenBy")):
            add(Problem("interval_change_without_amount", where, "Give every, extendBy or shortenBy."))
        if kind == "SWITCH":
            if not (spec.get("leave") or {}).get("lane") or not (spec.get("to") or {}).get("lane"):
                add(Problem("switch_incomplete", where, "A SWITCH needs 'leave' and 'to' lanes."))
            elif not (_one_target(spec["leave"]) and _one_target(spec["to"])):
                add(Problem("target_not_read", where, "A SWITCH leaves one lane and enters one lane: "
                                                      "{\"lane\": <id>} each, with nothing else."))
            else:
                start = (lanes.get(spec["to"]["lane"]) or {}).get("start") or {}
                if start.get("kind") != "ANCHOR-ARROW" or start.get("arrow") != a["id"]:
                    add(Problem("switch_target_start", where, f"Lane {spec['to']['lane']} should start at this "
                                "arrow (ANCHOR-ARROW).", blocking=False))
        if kind == "SET-ANCHOR" and not spec.get("anchor"):
            add(Problem("set_anchor_without_anchor", where, "Say which anchor it sets."))
        if a.get("origin") == "runtime" and not a.get("confirmed"):
            add(Problem("runtime_rule_unconfirmed", where, "Created at runtime; it is used now and shown as a new "
                                                           "rule until staff confirm it.", blocking=False))


def _check_inputs(fmap: dict, scan: _Scan, add) -> None:
    inputs = {i["id"]: i for i in fmap.get("inputs", [])}
    for i in fmap.get("inputs", []):
        where = f"inputs.{i['id']}"
        if not i.get("recordedBy"):
            add(Problem("input_not_recordable", where, 'Say who records this input: "recordedBy": ["crc"] and/or '
                                                       '"pi".'))
        if i.get("kind") == "INPUT-EVENT" and not i.get("dates"):
            add(Problem("event_without_dates", where, "Say which dates the event has (e.g. onset, awareness)."))
        if i.get("kind") != "INPUT-EVENT" and i.get("valueType") not in INPUT_TYPES and not i.get("fields"):
            add(Problem("input_without_type", where, f"valueType must be one of {sorted(INPUT_TYPES)}."))
    for a in fmap.get("asks", []):
        where = f"asks.{a['id']}"
        if not a.get("roles"):
            add(Problem("ask_without_role", where, 'Say who may answer: "roles": ["pi"] and/or "crc".'))
        if not str(a.get("text") or "").strip():
            add(Problem("ask_without_text", where, 'An ask needs its question in "text".'))
        if (a.get("answer") or {}).get("valueType") in ("date", "time", "instant"):
            add(Problem("ask_for_schedule_value", where, "An ask is for a judgment or a doubt, never a schedule "
                        "value. Record a date that happened as an input; let the map compute planned dates."))
    for d in fmap.get("doses", []):
        if not d.get("levels"):
            add(Problem("dose_without_levels", f"doses.{d['id']}", "A dose ladder needs its levels."))
    for kind, _, where, node in scan.kinds:
        if kind == "ANCHOR-STUDY" and (inputs.get(node.get("input")) or {}).get("scope") != "study":
            add(Problem("study_anchor_needs_study_input", where, "ANCHOR-STUDY reads an input with scope 'study'."))


CONDITION_KEYS = ("condition", "appliesTo", "where")
# Subtrees whose keys are data (field names, test facts, piece arguments, quoted text), not map fields.
DATA_KEYS = {"source", "tests", "expr", "code", "args", "params", "template", "expect", "facts", "orders", "protocol",
             "flowmap", "fields", "answer", "implements", "dispositions"}


def _choice_without_list(spec: Any) -> bool:
    return isinstance(spec, dict) and spec.get("valueType") == "choice" and not spec.get("choices")


def _check_shapes(fmap: dict, add) -> None:
    """Fields written the way the program reads them (shapes.py). The first real drawing wrote conditions as
    sentences (the follower crashed), ANSWER conditions with "value" (never true), choice lists under "values"
    (nothing offered), roles nobody in the app has, and fields nothing reads ("onlyIf", "atVisit")."""
    known = read_keys()

    def conditions(node: Any, where: str) -> None:
        if isinstance(node, list):
            for i, x in enumerate(node):
                conditions(x, f"{where}[{i}]")
            return
        if not isinstance(node, dict):
            return
        for key in CONDITION_KEYS:
            value = node.get(key)
            if isinstance(value, str):
                add(Problem("condition_not_object", f"{where}.{key}", f"“{value[:80]}” is a sentence; the program "
                            "reads only a condition object ({\"kind\": \"ANSWER\"|\"COMPARE\"|\"ALL\"|..., ...}), so "
                            "this one would apply to everyone or stop the follower. Write it as a condition, or make "
                            "it a pending question."))
            elif isinstance(value, dict) and not value.get("kind") and "pending" not in value:
                add(Problem("condition_not_object", f"{where}.{key}", "A condition needs its kind (ANSWER, COMPARE, "
                            "ALL, ...); without one it is never true."))
        if node.get("kind") == "ANSWER":
            missing = [k for k in ("ask",) if not node.get(k)] + ([] if "equals" in node or "in" in node else
                                                                   ["equals or in"])
            if missing:
                add(Problem("answer_condition_incomplete", where, f"An ANSWER condition needs {' and '.join(missing)}"
                            ': {"kind": "ANSWER", "ask": "<ask id>", "equals": <value>}. Without it the condition is '
                            "never true."))
        for key, value in node.items():
            if key != "source":
                conditions(value, f"{where}.{key}")

    def unread(node: Any, where: str, parent_key: str | None, out: dict[str, set[str]]) -> None:
        if isinstance(node, list):
            for x in node:
                unread(x, where, parent_key, out)
            return
        if not isinstance(node, dict):
            return
        if isinstance(node.get("kind"), str) or parent_key == "timing":
            out.setdefault(where, set()).update(k for k in node if k not in known)
        for key, value in node.items():
            if key not in DATA_KEYS:
                unread(value, where, key, out)

    for coll in ("inputs", "asks", "lanes", "steps", "arrows", "anchors"):
        for item in fmap.get(coll, []):
            if not isinstance(item, dict):
                continue
            where = f"{coll}.{item.get('id')}"
            conditions(item, where)
            found: dict[str, set[str]] = {}
            unread(item, where, None, found)
            keys = sorted(found.get(where, set()))
            if coll in ("steps", "lanes", "asks", "inputs") and "from" in item:
                keys.append("from")
            if keys:
                hints = [FIELD_HINTS[k] for k in keys if k in FIELD_HINTS]
                if "from" in keys:
                    hints.append('"from" is read on arrows only: a step\'s date comes from its "timing" (ANCHOR-EVENT '
                                 'each, ANCHOR-TRIGGER with activation "arrow", or its lane), an EPISODE starts at '
                                 '"startEach".')
                add(Problem("field_not_read", where, f"{', '.join(repr(k) for k in keys)}: not read by the program, so "
                            "what it says is lost. " + " ".join(hints), blocking=False))

    for i in fmap.get("inputs", []):
        where = f"inputs.{i.get('id')}"
        allowed = STUDY_ROLES if i.get("scope") == "study" else PARTICIPANT_ROLES
        bad = [r for r in (i.get("recordedBy") or []) if r not in allowed]
        if bad:
            add(Problem("role_not_in_app", where, f"{', '.join(map(repr, bad))}: nobody in the app has this role. "
                        f"recordedBy is who enters it: {' or '.join(repr(r) for r in allowed)}."))
        if _choice_without_list(i):
            add(Problem("choice_without_choices", where, 'A choice needs its list: "choices": [...].'))
        for name, spec in (i.get("fields") or {}).items() if isinstance(i.get("fields"), dict) else []:
            if _choice_without_list(spec):
                add(Problem("choice_without_choices", f"{where}.fields.{name}", 'A choice needs its list: '
                            '"choices": [...].'))
    for a in fmap.get("asks", []):
        where = f"asks.{a.get('id')}"
        bad = [r for r in (a.get("roles") or []) if r not in PARTICIPANT_ROLES]
        if bad:
            add(Problem("role_not_in_app", where, f"{', '.join(map(repr, bad))}: nobody in the app has this role, so "
                        "nobody could answer. roles is who enters the answer: \"pi\" or \"crc\"; name a committee "
                        "or specialist in the question text."))
        if _choice_without_list(a.get("answer")):
            add(Problem("choice_without_choices", f"{where}.answer", 'A choice answer needs its list: "answer": '
                        '{"valueType": "choice", "choices": [...]}.'))


def _check_pieces(fmap: dict, add) -> None:
    """A formula or code tool must be exactly right for this protocol: valid and passing all its tests. It does not
    have to be reusable. Staff never supply a schedule value in place of a failed calculation."""
    cal = T.Calendar.build(fmap.get("conventions"))
    for f in fmap.get("formulas", []):
        failures = formula_failures(f, cal)
        if failures:
            add(Problem("formula_failed", f"formulas.{f['id']}", "; ".join(failures) + ". Fix the formula; it is "
                        "not used until every test passes."))
        if not _has_source(f):
            add(Problem("missing_source", f"formulas.{f['id']}", "A formula must quote the protocol rule it encodes."))
    for tool in fmap.get("codeTools", []):
        where = f"codeTools.{tool['id']}"
        failures = sandbox.validate(tool.get("code")) or sandbox.run_tests(tool)
        if failures:
            add(Problem("code_tool_failed", where, "; ".join(failures) + ". Fix the code tool; it is not used "
                        "until every test passes."))
        if not _has_source(tool):
            add(Problem("missing_source", where, "A code tool must quote the protocol rule it encodes."))
        if tool.get("origin") == "ai" and not tool.get("developerReviewed"):
            add(Problem("ai_code_not_reviewed", where, "AI-written code: used for this protocol only, until a "
                                                       "developer reviews it.", blocking=False))


def _valid_zone(value) -> bool:
    try:
        ZoneInfo(value)
        return True
    except Exception:
        return False


def _valid_dates(value) -> bool:
    try:
        return isinstance(value, list) and all(date.fromisoformat(d) for d in value)
    except (TypeError, ValueError):
        return False


CONVENTION_VALID = {
    "monthLength": lambda v: v == "calendar" or (isinstance(v, dict) and isinstance(v.get("days"), int)
                                                 and v["days"] > 0),
    "monthEnd": lambda v: v in T.MONTH_END,
    "workingDays": lambda v: isinstance(v, list) and bool(v) and all(d in T.WEEKDAYS for d in v),
    "holidays": lambda v: v in ("none", "site") or _valid_dates(v),
    "dayNumbering": lambda v: v in T.DAY_NUMBERING,
    "timezone": _valid_zone,
}


def _uses(fmap: dict, scan: _Scan, kind: str) -> bool:
    if any(k == kind for k, _, _, _ in scan.kinds):
        return True
    if kind == "OFFSET-BUSINESS":  # a window counted in working days, or alignment to a working day
        return any((s.get("timing") or {}).get("window", {}).get("business")
                   or "workingDay" in ((s.get("timing") or {}).get("align") or {}) for s in fmap.get("steps", []))
    return False


def _check_conventions(fmap: dict, scan: _Scan, add) -> None:
    """Conventions say how this protocol counts. Each one is stated with its page quote, or is a pending question."""
    conventions = fmap.get("conventions") or {}
    for name, item in conventions.items():
        where = f"conventions.{name}"
        if name not in T.CONVENTIONS:
            add(Problem("unknown_convention", where, f"Known conventions: {sorted(T.CONVENTIONS)}."))
            continue
        if not isinstance(item, dict) or ("pending" not in item and "value" not in item):
            add(Problem("convention_shape", where, 'Write it as {"value": ..., "source": {"page": ..., "quote": ...}} '
                                                   'or {"pending": "Q..."}.'))
            continue
        if "pending" in item:
            continue
        if isinstance(item["value"], dict) and "pending" in item["value"]:
            add(Problem("convention_shape", where, f'A pending convention is {{"pending": '
                                                   f'"{item["value"]["pending"]}"}} on its own, not inside "value".'))
            continue
        if not _has_source(item):
            add(Problem("missing_source", where, "A convention must quote where the protocol states it."))
        if not CONVENTION_VALID[name](item["value"]):
            add(Problem("bad_convention", where, f"{item['value']!r} is not a valid {name}."))
    for kind, _, where, node in scan.kinds:
        if kind == "STUDY-DAY" and "dayNumbering" not in conventions and not node.get("numbering"):
            add(Problem("convention_missing", where, "Say whether the anchor is Day 0 or Day 1 "
                                                     "(conventions.dayNumbering), or make it a pending question."))
    if _uses(fmap, scan, "OFFSET-MONTHS") and "monthEnd" not in conventions and "monthLength" not in conventions:
        add(Problem("convention_may_be_needed", "conventions.monthEnd",
                    "Months are counted as calendar months. If a start date can fall on the 29th to 31st, the "
                    "month-end rule is needed; until it is stated, such dates show as waiting.", blocking=False))


def _site_settings(fmap: dict, scan: _Scan) -> list[dict]:
    conventions = fmap.get("conventions") or {}
    settings = []
    if (_uses(fmap, scan, "OFFSET-ELAPSED") or _uses(fmap, scan, "CLOCK-TIME")) and "timezone" not in conventions:
        settings.append({"setting": "timezone", "why": "Hours are counted from recorded clock times, so the site's "
                                                       "time zone is needed (daylight-saving changes)."})
    if _uses(fmap, scan, "OFFSET-BUSINESS") and "workingDays" not in conventions:
        settings.append({"setting": "workingDays", "why": "The protocol counts business days but does not say which "
                                                          "days are working days."})
    if T.convention(conventions, "holidays") == "site":
        settings.append({"setting": "holidays", "why": "The protocol skips holidays; the site's holiday list is "
                                                       "needed."})
    return settings


def required_inputs(fmap: dict, library: dict | None = None) -> dict:
    """What the app must let people record for this map, and what each input is needed for."""
    fmap, _ = expand(fmap, library)
    needed: dict[str, list[str]] = {}
    for coll in ("lanes", "steps", "arrows", "anchors"):
        for item in fmap.get(coll, []):
            out = _Scan()
            _scan(item, ROLE_OF_COLLECTION.get(coll), item["id"], out)
            for ref_kind, ref_id, _ in out.refs:
                if ref_kind in ("input", "ask"):
                    needed.setdefault(ref_id, [])
                    if item["id"] not in needed[ref_id]:
                        needed[ref_id].append(item["id"])
    # Which recorded dates also need a clock time: those that hours are counted from.
    first_role = {i["id"]: (i.get("dates") or ["effective"])[0] for i in fmap.get("inputs", [])}
    time_dates: dict[str, set[str]] = {}
    for s in fmap.get("steps", []):
        timing = s.get("timing") or {}
        anchor = timing.get("anchor") or {}
        base = anchor.get("of") if anchor.get("kind") == "CLOCK-TIME" else anchor
        if isinstance(base, dict) and (timing.get("offset") or {}).get("kind") == "OFFSET-ELAPSED" and \
                base.get("kind") in ("ANCHOR-EVENT", "ANCHOR-STUDY"):
            time_dates.setdefault(base["input"], set()).add(base.get("date") or first_role.get(base["input"], ""))

    def describe(i: dict) -> dict:
        return {"id": i["id"], "name": i.get("name"), "kind": i.get("kind"), "valueType": i.get("valueType"),
                "fields": i.get("fields"), "choices": i.get("choices"), "unit": i.get("unit"),
                "dates": i.get("dates") or ["effective"], "timeDates": sorted(time_dates.get(i["id"], set())),
                "recordedBy": i.get("recordedBy"), "repeatable": i.get("repeatable", False),
                "neededBy": needed.get(i["id"], [])}

    inputs = fmap.get("inputs", [])
    return {
        "inputs": [describe(i) for i in inputs if i.get("scope", "participant") != "study"],
        "studyInputs": [describe(i) for i in inputs if i.get("scope") == "study"],
        "asks": [{
            "id": a["id"], "kind": a.get("kind"), "text": a.get("text"), "answer": a.get("answer"),
            "roles": a.get("roles"), "askedAt": a.get("askedAt"), "validFor": a.get("validFor"),
            "neededBy": needed.get(a["id"], []),
        } for a in fmap.get("asks", [])],
        "stepRecording": [{
            "step": s["id"], "name": s.get("name"), "kind": s.get("kind"),
            "statuses": sorted(STATUSES),
            "actualDate": "time" if s.get("kind") in ("SAMPLE", "DOSE") or s.get("order") else "date",
            "dose": s.get("dose"),
        } for s in fmap.get("steps", []) if s.get("kind") != "CHECK"],
        "reviewerQuestions": [{"id": q["id"], "text": q.get("text")} for q in fmap.get("questions", [])],
        "siteSettings": _site_settings(fmap, _scan_map(fmap)),
    }
