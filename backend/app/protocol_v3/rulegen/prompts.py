"""Requests for rule generation. Every request of a run starts with the same two messages (instructions,
then the v3 schema, the engine capability list, examples and the base definition), cached after the first
call; the group or correction task comes last."""

from __future__ import annotations

import json
from typing import Any

from .. import checks as v3checks
from ..prompts import SHAPES

VERSION = "rg-1"

COMMON = """\
You turn protocol-defined conditions into an executable MTB schedule definition (schema v3, in the next
message). The conditions were already identified from the protocol and their quotations verified; you do not
re-read the protocol from scratch. Your output becomes inputs (v3 facts), rules, event-only activities and a
disposition for every requirement id, which a program checks before anything is kept.

RULES
- Use only the v3 schema and the ENGINE CAPABILITIES listed; never write a "pending" placeholder inside a rule.
  If a requirement needs information that cannot be recorded or derived, or an operation the engine lacks,
  dispose it as "unsupported" (name the missing capability) or "unresolved" (say why) instead of guessing.
- Never invent a value, threshold, window, timing, trigger or branch the protocol does not state. A window the
  protocol does not give stays windowStatus "unstated".
- Inputs: reuse an existing fact (base definition or REGISTRY) when it holds the same information; add a field
  to an existing event fact rather than a new fact when the information belongs to that event (put it under
  "extend"). Repeated assessments of one thing are one fact with occurrences "multiple", not one fact per visit.
  A decision taken by authorized staff is valueType "decision" with choices and captureRoles or approvalRoles. A
  calculated value is capture "derived" with derivedBy (an existing calculation) or is set by a rule (set_fact).
  New facts need label, scope, valueType, capture, visibility and source.
- For each new or extended fact give inputsMeta: requestedBy (condition ids), description, collection (when or
  at which visit it is collected), whenMissing: "wait" (the rule waits until it is recorded) or "ask" (a rule
  raises request_input). Missing information is never treated as a negative result.
- Rules: the trigger is the protocol's own event or decision; criteria go in condition or appliesWhen; actions
  name existing activity ids or new event-only activities; timing uses the protocol's units (calendar "month"
  is not 28 or 30 days; hours are elapsed spans). Every rule lists "implements": the requirement ids it covers.
  Branches of one decision are separate rules (or one rule with exclusive conditions), each implementing its
  branch id. An exception is a condition on the rule it modifies, or its own rule; it is disposed by id.
- Event-only visits and tasks (follow-up, reporting, unscheduled, rescue, confirmatory tests) are activities with
  schedule kind "triggered"; a rule with a reachable trigger must activate each one.
- Existing visits and activities: change one only through activityPatches, only to add what the protocol states
  and it lacks (a window, a "when" condition, occursIn, a timing unit), giving the requirement id. An activity
  marked "pending" waits on an open item; fill it only when a requirement in the task states the missing part
  (for example an input that records the date it needs), otherwise leave it.
- Dispositions: one for EVERY requirement id in the task. "as" is one of rule, visit_applicability,
  activity_applicability, timing, workflow, reporting_task, manual_decision (each with "by": the objects that
  implement it, as "rules.<id>", "activities.<id>" or "facts.<id>"), or not_scheduling ("why"), same_as
  ("condition": C###, "why"), unsupported ("capability", "why"), unresolved ("why").
- Evidence: every "source" lists inventory evidence ids (E####) from the task. Write new ids as short
  snake_case (a letter first; letters, digits, "_", "." or "-").
- Reply with one JSON object on one line, no indentation, in the shape of the task. No explanations.

SHAPES
GENERATE reply: {"facts":{"<new id>":Fact},"extend":{"<existing fact id>":{"fields":{...}}},
 "activities":{"<new id>":Activity},"activityPatches":{"<existing activity id>":{"when":...,"schedule":...,"occursIn":...,
 "item":"C###.A##"}},"rules":{"<new id>":Rule+{"implements":["C###.A##",...]}},
 "precedence":[Precedence (only when the protocol orders two rules that can affect the same occurrence)],
 "inputsMeta":{"<fact id>":{"requestedBy":["C###"],"description":"...","collection":"...","whenMissing":"wait|ask"}},
 "dispositions":[{"ref":"C###.A##","as":"rule","by":["rules.r_x"]},{"ref":"C###.X01","as":"not_scheduling","why":"..."}]}
CORRECT reply: the same keys, plus "dependencyChanges":[{"object":"rules.<id>","why":"..."}] and
 "remove":["rules.<id>"|"facts.<id>"|"activities.<id>"] (a duplicate or unused object named in the PROBLEMS).
 Only the AFFECTED OBJECTS, new objects, and objects listed in dependencyChanges (with the reason) may be added,
 replaced or removed; RELATED OBJECTS are read only; anything else in the reply is ignored.

TASKS (the last message names one)
GENERATE: the conditions of one group, with their requirement ids, verified quotations and the text of the pages
 they come from; linked conditions elsewhere and what was already generated are given for context. Produce what
 these requirements need and a disposition for every id of the group.
CORRECT: a list of PROBLEMS found by the program, each with the affected object, the requirement ids, the current
 JSON of the affected objects and the quotations. Fix only those problems.
"""


def capabilities(schema: dict[str, Any] | None = None) -> str:
    """What the engine runs, read from the schema (the engine executes every kind the schema lists, except the
    'pending' placeholder)."""
    s = (schema or v3checks.schema())["$defs"]

    def kinds(name: str) -> list[str]:
        out = []
        for alt in s[name].get("oneOf") or []:
            const = ((alt.get("properties") or {}).get("kind") or {}).get("const")
            if const and const != "pending":
                out.append(const)
        return out

    actions = []
    for alt in s["Action"].get("oneOf") or []:
        props = alt.get("properties") or {}
        kind = (props.get("kind") or {}).get("const")
        if kind and kind != "pending":
            actions.append(f"{kind}({', '.join(r for r in alt.get('required', []) if r != 'kind')})")
    fact = s["Fact"]["properties"]
    lines = [
        "triggers: " + ", ".join(kinds("Trigger")),
        "conditions: " + ", ".join(kinds("Condition")),
        "values: " + ", ".join(kinds("Value")),
        "actions (required fields): " + "; ".join(actions),
        "schedules: " + ", ".join(kinds("Schedule")),
        "spans: " + ", ".join(kinds("Span")) + " (calendar units: day, week, month, year; elapsed: second, minute, hour, day, week)",
        "fact valueType: " + ", ".join(fact["valueType"]["enum"]),
        "fact scope: " + ", ".join(fact["scope"]["enum"]) + "; capture: " + ", ".join(fact["capture"]["enum"]),
        "fact fields valueType: " + ", ".join(fact["fields"]["additionalProperties"]["properties"]["valueType"]["enum"]),
        "Unknown inputs make the engine wait (listed as needs); they never count as false.",
    ]
    return "\n".join(lines)


def compact_base(doc: dict[str, Any]) -> dict[str, Any]:
    """The base definition as the model needs it: ids, labels, types and schedule kinds."""
    acts = {}
    for aid, a in (doc.get("activities") or {}).items():
        sched = a.get("schedule") or {}
        pending = sorted({n.get("issue") or "?" for n in _walk([sched, a.get("when")]) if n.get("kind") == "pending"})
        acts[aid] = {k: v for k, v in {"label": a.get("label"), "kind": a.get("kind"), "parent": a.get("parent"),
                                       "track": a.get("track"), "schedule": sched.get("kind"),
                                       "window": _window_state(sched), "when": bool(a.get("when")),
                                       "pending": pending or None}.items() if v not in (None, False)}
    return {
        "facts": {fid: {k: v for k, v in {"label": f.get("label"), "valueType": f.get("valueType"), "scope": f.get("scope"),
                                          "fields": sorted(f.get("fields") or {}) or None, "choices": f.get("choices"),
                                          "capture": f.get("capture"), "occurrences": f.get("occurrences")}.items() if v}
                  for fid, f in (doc.get("facts") or {}).items()},
        "tracks": {tid: {"label": t.get("label"), "kind": t.get("kind")} for tid, t in (doc.get("tracks") or {}).items()},
        "anchors": {aid: a.get("label") for aid, a in (doc.get("anchors") or {}).items()},
        "doses": sorted(doc.get("doses") or {}),
        "calculations": sorted(doc.get("calculations") or {}),
        "calendars": sorted(doc.get("calendars") or {}),
        "activities": acts,
        "openItems": {oid: (oi.get("description") or "")[:300] for oid, oi in (doc.get("openItems") or {}).items()},
    }


def _walk(node: Any):
    if isinstance(node, dict):
        yield node
        for value in node.values():
            yield from _walk(value)
    elif isinstance(node, list):
        for value in node:
            yield from _walk(value)


def _window_state(schedule: dict[str, Any]) -> str | None:
    text = json.dumps(schedule)
    for state in ("stated", "exact", "unstated", "pending"):
        if f'"windowStatus": "{state}"' in text:
            return state
    return None


def prefix(base: dict[str, Any]) -> list[dict[str, Any]]:
    schema = v3checks.schema()
    shared = ("V3 SCHEMA\n" + json.dumps(schema, ensure_ascii=False, separators=(",", ":"))
              + "\n\nENGINE CAPABILITIES\n" + capabilities(schema)
              + "\n\nEXAMPLES (v3 shapes)\n" + SHAPES
              + "\n\nBASE DEFINITION (existing facts, tracks, anchors and activities)\n"
              + json.dumps(compact_base(base), ensure_ascii=False, separators=(",", ":")))
    return [{"role": "developer", "content": COMMON}, {"role": "user", "content": shared}]


def task_generate(group: dict[str, Any], entries: list[dict[str, Any]], evidence: dict[str, Any],
                  pages: dict[int, str], context: list[dict[str, Any]], registry: dict[str, Any]) -> str:
    parts = [
        f"TASK: GENERATE\nGROUP {group['id']} (section {group['section']}): {len(entries)} conditions. "
        "Give a disposition for every requirement id listed under each condition's \"ids\".",
        "CONDITIONS:\n" + "\n".join(json.dumps(e, ensure_ascii=False, separators=(",", ":")) for e in entries),
        "EVIDENCE:\n" + json.dumps(evidence, ensure_ascii=False, separators=(",", ":")),
    ]
    if context:
        parts.append("LINKED CONDITIONS ELSEWHERE (context only, already or later handled):\n"
                     + "\n".join(json.dumps(c, ensure_ascii=False, separators=(",", ":")) for c in context))
    if registry.get("facts") or registry.get("rules"):
        parts.append("REGISTRY (generated by earlier groups; reuse these inputs):\n"
                     + json.dumps(registry, ensure_ascii=False, separators=(",", ":")))
    parts.append("PAGES (exact protocol text of the pages the quotations come from):\n"
                 + "\n\n".join(f"<!-- Page {n} -->\n{text}" for n, text in sorted(pages.items())))
    return "\n\n".join(parts)


def task_correct(batch_id: str, problems: list[dict[str, Any]], objects: dict[str, Any], entries: list[dict[str, Any]],
                 evidence: dict[str, Any], pages: dict[int, str], registry: dict[str, Any],
                 context: dict[str, Any] | None = None) -> str:
    parts = [
        f"TASK: CORRECT\nBATCH {batch_id}: {len(problems)} problems.",
        "PROBLEMS:\n" + "\n".join(json.dumps(p, ensure_ascii=False, separators=(",", ":")) for p in problems),
        "AFFECTED OBJECTS (current JSON):\n" + json.dumps(objects, ensure_ascii=False, separators=(",", ":")),
    ]
    if context:
        parts.append("RELATED OBJECTS (read only):\n" + json.dumps(context, ensure_ascii=False, separators=(",", ":")))
    parts += [
        "REQUIREMENTS:\n" + "\n".join(json.dumps(e, ensure_ascii=False, separators=(",", ":")) for e in entries),
        "EVIDENCE:\n" + json.dumps(evidence, ensure_ascii=False, separators=(",", ":")),
        "REGISTRY:\n" + json.dumps(registry, ensure_ascii=False, separators=(",", ":")),
    ]
    if pages:
        parts.append("PAGES:\n" + "\n\n".join(f"<!-- Page {n} -->\n{text}" for n, text in sorted(pages.items())))
    return "\n\n".join(parts)
