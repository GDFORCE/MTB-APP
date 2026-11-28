"""Deterministic checks on a generated definition (program only). Each finds problems of one kind; every
problem names the affected object, the inventory ids it concerns, and whether it is critical (a critical
problem left open blocks approval of the template).

Structure only: a check passing does not mean the rule is clinically right.
"""

from __future__ import annotations

from dataclasses import asdict, dataclass, field
import json
import re
from typing import Any, Iterator

from .. import checks as v3checks

IMPLEMENTED = {"rule", "visit_applicability", "activity_applicability", "timing", "workflow", "reporting_task",
               "manual_decision"}
NOT_IMPLEMENTED = {"not_scheduling", "same_as", "unsupported", "unresolved"}
DISPOSITIONS = IMPLEMENTED | NOT_IMPLEMENTED
ORDERING_OPS = {"lt", "lte", "gt", "gte"}
ORDERED_TYPES = {"number", "quantity", "date", "instant"}
SET_TYPES = {"choice", "decision", "text", "boolean"}
RECORDABLE = {"staff", "participant", "device", "external"}
TIME_UNITS = r"(minute|min|hour|hr|day|week|wk|month|year|business day)s?"
TIMING_NUMBER = re.compile(r"(\d+(?:\.\d+)?)\s*(?:-|to|–)?\s*(?:\d+(?:\.\d+)?)?\s*" + TIME_UNITS, re.I)
WINDOW_WORDS = re.compile(r"±|\+/-|\+/−|plus or minus|window", re.I)


@dataclass
class Problem:
    category: str
    object: str            # "rules.r_x", "activities.a_y", "facts.f_z", "item C001.A01", "definition"
    items: list[str]       # inventory ids this concerns
    message: str
    critical: bool = True
    detail: dict[str, Any] = field(default_factory=dict)

    def key(self) -> str:
        return f"{self.category}|{self.object}|{','.join(sorted(self.items))}"

    def as_dict(self) -> dict[str, Any]:
        return asdict(self)


def walk(node: Any) -> Iterator[dict[str, Any]]:
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from walk(value)


# --------------------------------------------------------------------------------------------

def schema_problems(doc: dict[str, Any], owners: dict[str, list[str]]) -> list[Problem]:
    out = []
    for collection, definition in (("facts", "Fact"), ("activities", "Activity"), ("rules", "Rule")):
        for oid, value in (doc.get(collection) or {}).items():
            error = v3checks.item_error(definition, value)
            if error:
                out.append(Problem("invalid_object", f"{collection}.{oid}", owners.get(f"{collection}.{oid}", []),
                                   f"does not match the v3 schema: {error}"))
    return out


def reference_problems(doc: dict[str, Any], owners: dict[str, list[str]]) -> list[Problem]:
    out = []
    for collection, item_id, ref, targets in v3checks.missing_references(doc):
        if collection in ("facts", "activities", "rules", "anchors", "tracks", "precedence"):
            out.append(Problem("invalid_reference", f"{collection}.{item_id}", owners.get(f"{collection}.{item_id}", []),
                               f"refers to {'/'.join(targets)} '{ref}', which does not exist", detail={"missing": ref}))
    return out


def pending_problems(doc: dict[str, Any], owners: dict[str, list[str]]) -> list[Problem]:
    out = []
    for rid, rule in (doc.get("rules") or {}).items():
        for part in ("trigger", "condition", "appliesWhen", "actions"):
            if any(n.get("kind") == "pending" for n in walk(rule.get(part))):
                out.append(Problem("pending_in_rule", f"rules.{rid}", owners.get(f"rules.{rid}", []),
                                   f"its {part} holds a 'pending' placeholder, so the rule can never act; bind it to an "
                                   "input that can be recorded or derived, or dispose the requirement as unresolved",
                                   detail={"part": part}))
                break
    return out


def activity_pending_problems(doc: dict[str, Any], owners: dict[str, list[str]]) -> list[Problem]:
    """Activities whose timing or condition is still a placeholder. Not critical here: each names its open item,
    which already blocks approval; generation may fill it only from a requirement that states the missing part."""
    out = []
    for aid, activity in (doc.get("activities") or {}).items():
        pending = [n for n in walk([activity.get("schedule"), activity.get("when")]) if n.get("kind") == "pending"]
        if pending:
            issues = sorted({n.get("issue") for n in pending if n.get("issue")})
            out.append(Problem("pending_in_activity", f"activities.{aid}", owners.get(f"activities.{aid}", []),
                               f"its timing or condition is still a placeholder (open items: {', '.join(issues) or 'none'})",
                               critical=False, detail={"openItems": issues}))
    return out


def _fact_type(doc: dict[str, Any], node: dict[str, Any]) -> str | None:
    fact = (doc.get("facts") or {}).get(node.get("fact") or "")
    if not fact:
        return None
    if node.get("field"):
        return ((fact.get("fields") or {}).get(node["field"]) or {}).get("valueType")
    return fact.get("valueType")


def type_problems(doc: dict[str, Any], owners: dict[str, list[str]]) -> list[Problem]:
    out = []
    facts = doc.get("facts") or {}
    for rid, rule in (doc.get("rules") or {}).items():
        for node in walk(rule):
            kind = node.get("kind")
            sides = []
            if kind == "compare" and node.get("op") in ORDERING_OPS:
                sides = [(s, ORDERED_TYPES) for s in (node.get("left"), node.get("right"))]
            elif kind == "between":
                sides = [(node.get("value"), ORDERED_TYPES)]
            elif kind == "in":
                sides = [(node.get("value"), SET_TYPES)]
            for side, allowed in sides:
                if isinstance(side, dict) and side.get("kind") == "fact_value":
                    fact = facts.get(side.get("fact") or "")
                    if fact and side.get("field") and side["field"] not in (fact.get("fields") or {}):
                        out.append(Problem("invalid_reference", f"rules.{rid}", owners.get(f"rules.{rid}", []),
                                           f"reads field '{side['field']}' of input '{side['fact']}', which that input "
                                           "does not define", detail={"fact": side["fact"], "field": side["field"]}))
                        continue
                    vtype = _fact_type(doc, side)
                    if vtype and vtype not in allowed:
                        out.append(Problem("type_mismatch", f"rules.{rid}", owners.get(f"rules.{rid}", []),
                                           f"'{kind}' is used on input '{side['fact']}{'.' + side['field'] if side.get('field') else ''}' "
                                           f"of type {vtype}; it needs one of {sorted(allowed)}"))
    return out


def _facts_read(rule: dict[str, Any]) -> set[str]:
    read = set()
    trigger = rule.get("trigger") or {}
    if trigger.get("kind") == "fact_recorded" and trigger.get("fact"):
        read.add(trigger["fact"])
    for node in walk([rule.get("trigger"), rule.get("condition"), rule.get("appliesWhen")]):
        if node.get("kind") in ("fact_value", "event_presence", "fact_state") and node.get("fact"):
            read.add(node["fact"])
    return read


def recordability_problems(doc: dict[str, Any], owners: dict[str, list[str]]) -> list[Problem]:
    out = []
    facts = doc.get("facts") or {}
    calculations = doc.get("calculations") or {}
    set_by_rule = {a.get("fact") for r in (doc.get("rules") or {}).values() for a in r.get("actions") or []
                   if a.get("kind") == "set_fact"}
    for rid, rule in (doc.get("rules") or {}).items():
        for fid in sorted(_facts_read(rule)):
            fact = facts.get(fid)
            if not fact:
                continue  # reported by reference_problems
            capture = fact.get("capture")
            if capture in RECORDABLE:
                if (fact.get("valueType") == "decision" and capture in ("staff", "participant")
                        and not fact.get("captureRoles") and not fact.get("approvalRoles")):
                    out.append(Problem("unrecordable_input", f"facts.{fid}", owners.get(f"facts.{fid}", []),
                                       "a decision needs captureRoles or approvalRoles (who records or approves it)"))
            elif capture == "derived":
                if fact.get("derivedBy") not in calculations and fid not in set_by_rule:
                    out.append(Problem("unrecordable_input", f"facts.{fid}", owners.get(f"facts.{fid}", []),
                                       "is derived, but no calculation (derivedBy) or rule sets it"))
            elif fid not in set_by_rule:
                out.append(Problem("unrecordable_input", f"facts.{fid}", owners.get(f"facts.{fid}", []),
                                   f"is read by rule '{rid}' but has no way to be recorded (capture '{capture}')"))
            scope = rule.get("scope", "participant")
            if scope != "participant" and fact.get("scope", "participant") == "participant" and \
                    (rule.get("trigger") or {}).get("fact") == fid:
                out.append(Problem("scope_mismatch", f"rules.{rid}", owners.get(f"rules.{rid}", []),
                                   f"a {scope}-level rule is triggered by the participant-level input '{fid}'; check that "
                                   "the effect is meant for the study rather than this participant", critical=False))
    return out


def _starters(doc: dict[str, Any]) -> dict[str, list[str]]:
    """activity id -> rules that activate or substitute it."""
    out: dict[str, list[str]] = {}
    for rid, rule in (doc.get("rules") or {}).items():
        for action in rule.get("actions") or []:
            if action.get("kind") == "activate":
                aid = (action.get("target") or {}).get("activity")
                if aid:
                    out.setdefault(aid, []).append(rid)
            elif action.get("kind") == "substitute" and action.get("withActivity"):
                out.setdefault(action["withActivity"], []).append(rid)
    return out


def _trigger_reachable(doc: dict[str, Any], rule: dict[str, Any]) -> bool:
    trigger = rule.get("trigger") or {}
    if any(n.get("kind") == "pending" for n in walk(trigger)):
        return False
    kind = trigger.get("kind")
    if kind == "fact_recorded":
        fact = (doc.get("facts") or {}).get(trigger.get("fact") or "")
        return bool(fact) and fact.get("capture") in RECORDABLE | {"derived"}
    if kind == "activity_status":
        return trigger.get("activity") in (doc.get("activities") or {})
    if kind == "first_of":
        return any(_trigger_reachable(doc, {"trigger": t}) for t in trigger.get("triggers") or trigger.get("of") or [])
    return kind in ("time_reached", "condition_became_true", "track_event")


def trigger_problems(doc: dict[str, Any], owners: dict[str, list[str]]) -> list[Problem]:
    out = []
    starters = _starters(doc)
    rules = doc.get("rules") or {}
    for aid, activity in (doc.get("activities") or {}).items():
        if (activity.get("schedule") or {}).get("kind") != "triggered":
            continue
        reachable = [r for r in starters.get(aid, []) if _trigger_reachable(doc, rules[r])]
        if not reachable:
            out.append(Problem("untriggered_activity", f"activities.{aid}", owners.get(f"activities.{aid}", []),
                               "is an event-only activity, but no rule with a reachable trigger activates it"
                               + (f" (rules {starters[aid]} name it but cannot fire)" if starters.get(aid) else "")))
    return out


def coverage_problems(items: dict[str, dict[str, Any]], dispositions: dict[str, dict[str, Any]],
                      trace: dict[str, list[str]], doc: dict[str, Any], conditions: dict[str, Any]) -> list[Problem]:
    out = []
    known = {f"{c}.{i}" for c in ("rules", "activities", "facts", "anchors", "tracks") for i in (doc.get(c) or {})}
    rules = doc.get("rules") or {}
    for item_id, item in items.items():
        if item.get("mergedInto"):
            continue
        disp = dispositions.get(item_id)
        category = {"action": "missing_action", "branch_action": "missing_action", "branch": "missing_branch",
                    "exception": "missing_exception", "condition": "missing_mapping"}[item["kind"]]
        if not disp:
            out.append(Problem(category, f"item {item_id}", [item_id],
                               f"the {item['kind'].replace('_', ' ')} has no implementation or disposition"))
            continue
        how = disp.get("as")
        if how not in DISPOSITIONS:
            out.append(Problem("missing_mapping", f"item {item_id}", [item_id], f"unknown disposition '{how}'"))
            continue
        if how in IMPLEMENTED:
            by = disp.get("by") or []
            missing = [b for b in by if b not in known]
            if not by or missing:
                out.append(Problem("missing_mapping", f"item {item_id}", [item_id],
                                   f"disposed as '{how}' but names {'nothing' if not by else 'objects that do not exist: ' + ', '.join(missing)}"))
                continue
            if how == "rule":
                for ref in by:
                    if ref.startswith("rules."):
                        rule = rules[ref.split(".", 1)[1]]
                        if not [a for a in rule.get("actions") or [] if a.get("kind") != "pending"]:
                            out.append(Problem("missing_action", f"{ref}", [item_id],
                                               "is named as implementing this requirement but has no executable action"))
        elif how in ("not_scheduling", "unresolved") and not disp.get("why"):
            out.append(Problem("missing_mapping", f"item {item_id}", [item_id], f"'{how}' needs a reason"))
        elif how == "unsupported" and not disp.get("capability"):
            out.append(Problem("missing_mapping", f"item {item_id}", [item_id],
                               "'unsupported' needs the missing engine capability named"))
        elif how == "same_as" and disp.get("condition") not in conditions:
            out.append(Problem("missing_mapping", f"item {item_id}", [item_id],
                               f"'same_as' names condition {disp.get('condition')!r}, which does not exist"))
    for item_id, implementers in trace.items():
        if item_id not in items:
            out.append(Problem("invalid_reference", ", ".join(implementers), [], f"claims to implement '{item_id}', "
                               "which is not an inventory id", critical=False))
    return out


def _spans(node: Any) -> list[dict[str, Any]]:
    return [n for n in walk(node) if n.get("kind") in ("calendar", "elapsed", "business") and "amount" in n]


def _has_window(activity: dict[str, Any]) -> bool:
    return any(n.get("windowStatus") == "stated" or ("early" in n and "late" in n) for n in walk(activity.get("schedule")))


def temporal_problems(items: dict[str, dict[str, Any]], dispositions: dict[str, dict[str, Any]],
                      doc: dict[str, Any]) -> list[Problem]:
    """An item whose own timing states a number and a time unit must be represented by a span in what implements
    it; a stated window must appear as a window; a month must not become days or weeks."""
    out = []
    for item_id, item in items.items():
        disp = dispositions.get(item_id) or {}
        timing = item.get("timing") or {}
        if item.get("mergedInto") or disp.get("as") not in IMPLEMENTED or timing.get("s") != "stated":
            continue
        text = timing.get("v") or ""
        numbers = TIMING_NUMBER.findall(text)
        if not numbers:
            continue
        objects = [doc.get(ref.split(".", 1)[0], {}).get(ref.split(".", 1)[1]) for ref in disp.get("by") or []
                   if "." in ref]
        objects = [o for o in objects if o]
        spans = [s for o in objects for s in _spans(o)]
        if not spans:
            out.append(Problem("missing_timing", f"item {item_id}", [item_id],
                               f"the protocol states timing '{text}', but what implements it has no interval or offset",
                               detail={"timing": text, "by": disp.get("by")}))
            continue
        units = {u.lower().rstrip("s") for _, u in numbers}
        span_units = {str(s.get("unit", "")).lower() for s in spans}
        if units & {"month", "year"} and not span_units & {"month", "year"}:
            out.append(Problem("unit_mismatch", f"item {item_id}", [item_id],
                               f"the protocol counts in calendar months or years ('{text}'), but the implementation uses "
                               f"{sorted(span_units)}", detail={"timing": text}))
        if units & {"hour", "hr", "minute", "min"} and not span_units & {"hour", "minute"}:
            out.append(Problem("unit_mismatch", f"item {item_id}", [item_id],
                               f"the protocol states hours or minutes ('{text}'), but the implementation uses "
                               f"{sorted(span_units)}", detail={"timing": text}))
        if WINDOW_WORDS.search(text):
            acts = [doc["activities"][ref.split(".", 1)[1]] for ref in disp.get("by") or []
                    if ref.startswith("activities.") and ref.split(".", 1)[1] in (doc.get("activities") or {})]
            if acts and not any(_has_window(a) for a in acts):
                out.append(Problem("missing_window", f"item {item_id}", [item_id],
                                   f"the protocol states a window ('{text}'), but the activity has none",
                                   detail={"timing": text}))
    return out


def _activity_reads(doc: dict[str, Any]) -> set[str]:
    return {n["fact"] for a in (doc.get("activities") or {}).values() for n in walk(a)
            if n.get("kind") in ("fact_value", "event_presence", "fact_state") and n.get("fact")}


def _requested(doc: dict[str, Any]) -> set[str]:
    return {a.get("fact") for r in (doc.get("rules") or {}).values() for a in r.get("actions") or []
            if a.get("kind") == "request_input" and a.get("fact")}


def link_problems(doc: dict[str, Any], generated: set[str], base: set[str], meta: dict[str, dict[str, Any]],
                  owners: dict[str, list[str]]) -> list[Problem]:
    """A new input must be read by a rule or an activity, and say what happens while it is missing; missing
    information must never count as a negative result."""
    out = []
    read = {f for r in (doc.get("rules") or {}).values() for f in _facts_read(r)} | _activity_reads(doc)
    read |= {f for c in (doc.get("calculations") or {}).values() for n in walk(c) if n.get("fact") for f in [n["fact"]]}
    requested = _requested(doc)
    for fid in (doc.get("facts") or {}):
        ref = f"facts.{fid}"
        if ref not in generated or ref in base:
            continue
        if fid not in read:
            out.append(Problem("unlinked_input", ref, owners.get(ref, []),
                               "is a new input that no rule, activity or calculation reads; bind it to the rule that "
                               "needs it"))
        how = (meta.get(fid) or {}).get("whenMissing")
        if how not in ("wait", "ask"):
            out.append(Problem("missing_input_behaviour", ref, owners.get(ref, []),
                               "does not say what happens while it is missing (whenMissing 'wait' or 'ask')"))
        elif how == "ask" and fid not in requested:
            out.append(Problem("missing_input_behaviour", ref, owners.get(ref, []),
                               "is to be asked for when missing, but no rule raises request_input for it"))
    for rid, rule in (doc.get("rules") or {}).items():
        for node in walk([rule.get("condition"), rule.get("appliesWhen"), rule.get("trigger")]):
            if node.get("kind") == "event_presence" and node.get("expects") == "absent" and not node.get("confirmedCompleteBy"):
                out.append(Problem("absence_assumed", f"rules.{rid}", owners.get(f"rules.{rid}", []),
                                   f"treats no record of '{node.get('fact')}' as the event not happening once the period "
                                   "has passed; name the input confirming the record is complete (confirmedCompleteBy). "
                                   "Note: the engine does not read confirmedCompleteBy yet", critical=False))
                break
    return out


def _canonical(value: Any) -> str:
    return json.dumps(value, sort_keys=True, ensure_ascii=False)


_PER_VISIT = re.compile(r"\b(day|week|month|visit|cycle|period|dose|v|d|wk|c)\s*\d+\b|\b\d+\b", re.I)


def _norm_label(text: str) -> str:
    return re.sub(r"[^a-z0-9]+", " ", (text or "").lower()).strip()


def duplicate_problems(doc: dict[str, Any], generated: set[str], owners: dict[str, list[str]]) -> list[Problem]:
    """Duplicates involving at least one generated object (the base definition is not judged here)."""
    out = []
    facts = doc.get("facts") or {}
    seen: dict[tuple, str] = {}
    for fid, fact in facts.items():
        key = (_norm_label(fact.get("label", "")), fact.get("valueType"), tuple(sorted(fact.get("fields") or {})))
        if key in seen and (f"facts.{fid}" in generated or f"facts.{seen[key]}" in generated):
            out.append(Problem("duplicate_input", f"facts.{fid}", owners.get(f"facts.{fid}", []),
                               f"asks for the same information as input '{seen[key]}'", detail={"same_as": seen[key]}))
        seen.setdefault(key, fid)
    per_visit: dict[tuple, str] = {}
    for fid, fact in facts.items():
        label = fact.get("label", "")
        stem = _norm_label(_PER_VISIT.sub(" ", label))
        if stem == _norm_label(label) or not stem:
            continue  # no visit or day number in the name
        key = (stem, fact.get("valueType"))
        if key in per_visit and (f"facts.{fid}" in generated or f"facts.{per_visit[key]}" in generated):
            out.append(Problem("duplicate_input", f"facts.{fid}", owners.get(f"facts.{fid}", []),
                               f"looks like the same repeated assessment as input '{per_visit[key]}', split per visit; "
                               "use one input with occurrences 'multiple' (each record keeps its own date)",
                               detail={"same_as": per_visit[key]}))
        per_visit.setdefault(key, fid)
    rules_seen: dict[str, str] = {}
    for rid, rule in (doc.get("rules") or {}).items():
        key = _canonical([rule.get("trigger"), rule.get("condition"), rule.get("actions")])
        if key in rules_seen and (f"rules.{rid}" in generated or f"rules.{rules_seen[key]}" in generated):
            out.append(Problem("duplicate_rule", f"rules.{rid}", owners.get(f"rules.{rid}", []),
                               f"has the same trigger, condition and actions as rule '{rules_seen[key]}'",
                               detail={"same_as": rules_seen[key]}))
        rules_seen.setdefault(key, rid)
    return out


def smoke_record(doc: dict[str, Any], filled: bool = False, as_of: str = "2030-01-01") -> dict[str, Any]:
    """An empty participant record, or one with a value for every recordable input ("filled"), to show the
    engine can load and evaluate the definition and that every input fits the record format."""
    facts = []
    if filled:
        for n, (fid, fact) in enumerate((doc.get("facts") or {}).items(), start=1):
            if fact.get("capture") not in RECORDABLE:
                continue
            record: dict[str, Any] = {"recordId": f"smoke-{n}", "fact": fid, "state": "known",
                                      "recordedAt": f"{as_of}T09:00:00Z", "recordedBy": "smoke-test", "origin": "manual",
                                      "occurred": {"date": as_of, "precision": "date", "estimated": False}}
            value = _sample(fact)
            if value is not None:
                record["value"] = value
            if fact.get("unit"):
                record["unit"] = fact["unit"]
            fields = {name: _sample(spec) for name, spec in (fact.get("fields") or {}).items()}
            fields = {k: v for k, v in fields.items() if v is not None}
            if fields:
                record["fields"] = fields
            facts.append(record)
    import hashlib

    digest = hashlib.sha256(_canonical(doc).encode("utf-8")).hexdigest()
    return {"schemaVersion": "3.0", "definition": {"protocolIdentifier": (doc.get("protocol") or {}).get("identifier") or "draft",
                                                   "revision": (doc.get("revision") or {}).get("number", 1),
                                                   "contentSha256": digest},
            "participant": {"id": "P-SMOKE", "site": "site-1", "timezone": "UTC"},
            "facts": facts, "occurrences": [], "tracks": [], "anchors": [], "contacts": [], "deviations": []}


def _sample(spec: dict[str, Any]) -> Any:
    vtype = spec.get("valueType")
    if vtype == "boolean":
        return True
    if vtype in ("choice", "decision"):
        return (spec.get("choices") or ["yes"])[0]
    if vtype in ("number", "quantity"):
        return 1
    if vtype == "date":
        return "2030-01-01"
    if vtype == "instant":
        return "2030-01-01T09:00:00Z"
    if vtype == "text":
        return "x"
    return None  # event: the record itself is the value


def engine_problems(doc: dict[str, Any]) -> list[Problem]:
    from ..engine import compute_schedule

    out = []
    for filled in (False, True):
        try:
            compute_schedule(doc, smoke_record(doc, filled), "2030-01-01", require_approved=False)
        except Exception as error:  # noqa: BLE001 - any failure to load or evaluate is the finding
            out.append(Problem("engine_load", "definition", [],
                               f"the engine could not compute a schedule from the definition with "
                               f"{'a record filling every input' if filled else 'an empty record'}: "
                               f"{type(error).__name__}: {str(error)[:300]}"))
            break
    return out


def record_problems(doc: dict[str, Any]) -> list[Problem]:
    """Every recordable input must fit the participant record format (kit-participant-record-v3)."""
    from jsonschema import Draft202012Validator

    from ..checks import ROOT

    schema = json.loads((ROOT / "docs/schemas/kit-participant-record-v3.schema.json").read_text(encoding="utf-8"))
    errors = list(Draft202012Validator(schema).iter_errors(smoke_record(doc, filled=True)))
    return [Problem("record_format", "definition", [], f"an input does not fit the participant record: {e.message[:300]}")
            for e in errors[:10]]


def all_problems(doc: dict[str, Any], items: dict[str, dict[str, Any]], dispositions: dict[str, dict[str, Any]],
                 trace: dict[str, list[str]], conditions: dict[str, Any], generated: set[str],
                 owners: dict[str, list[str]], *, base: set[str] | None = None,
                 meta: dict[str, dict[str, Any]] | None = None, engine: bool = True) -> list[Problem]:
    problems = (schema_problems(doc, owners) + reference_problems(doc, owners) + pending_problems(doc, owners)
                + type_problems(doc, owners) + recordability_problems(doc, owners) + trigger_problems(doc, owners)
                + coverage_problems(items, dispositions, trace, doc, conditions)
                + temporal_problems(items, dispositions, doc) + duplicate_problems(doc, generated, owners)
                + link_problems(doc, generated, base or set(), meta or {}, owners)
                + activity_pending_problems(doc, owners))
    if engine and not any(p.category in ("invalid_object", "invalid_reference") for p in problems):
        problems += engine_problems(doc) + record_problems(doc)
    unique = {}
    for p in problems:
        unique.setdefault(p.key(), p)
    return list(unique.values())
