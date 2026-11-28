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
from .keywords import KEYWORDS, LANE_KINDS, STEP_KINDS
from .library import expand
from .pieces import formula_failures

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
INPUT_TYPES = {"boolean", "choice", "number", "quantity", "date", "time", "text", "event"}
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
            elif not isinstance(rep.get("count"), (int, dict)):
                add(Problem("repeat_without_end", where, "Say how many cycles, or make it a pending question."))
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
        if kind in TARGETED and not (spec.get("to") or {}):
            add(Problem("arrow_without_target", where, "An arrow needs 'to': the step or lane it changes."))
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
            add(Problem("input_not_recordable", where, "Say who records this input (recordedBy)."))
        if i.get("kind") == "INPUT-EVENT" and not i.get("dates"):
            add(Problem("event_without_dates", where, "Say which dates the event has (e.g. onset, awareness)."))
        if i.get("kind") != "INPUT-EVENT" and i.get("valueType") not in INPUT_TYPES and not i.get("fields"):
            add(Problem("input_without_type", where, f"valueType must be one of {sorted(INPUT_TYPES)}."))
    for a in fmap.get("asks", []):
        where = f"asks.{a['id']}"
        if not a.get("roles"):
            add(Problem("ask_without_role", where, "Say who may answer (roles)."))
        if not str(a.get("text") or "").strip():
            add(Problem("ask_without_text", where, "An ask needs its question text."))
        if (a.get("answer") or {}).get("valueType") in ("date", "time", "instant"):
            add(Problem("ask_for_schedule_value", where, "An ask is for a judgment or a doubt, never a schedule "
                        "value. Record a date that happened as an input; let the map compute planned dates."))
    for d in fmap.get("doses", []):
        if not d.get("levels"):
            add(Problem("dose_without_levels", f"doses.{d['id']}", "A dose ladder needs its levels."))
    for kind, _, where, node in scan.kinds:
        if kind == "ANCHOR-STUDY" and (inputs.get(node.get("input")) or {}).get("scope") != "study":
            add(Problem("study_anchor_needs_study_input", where, "ANCHOR-STUDY reads an input with scope 'study'."))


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
