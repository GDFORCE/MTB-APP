"""Assemble the map from the model's replies, keep ownership, and keep the traceability of every requirement id.

**Ownership.** An item belongs to the request that created it. A later request may change it only if the task names
it as changeable (a correction scope). A request that tries otherwise is rejected and reported; nothing is overwritten
silently.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any

from ..library import expand
from ..participation import END_INPUT
from ..shapes import canonical, canonical_convention

COLLECTIONS = ("inputs", "asks", "anchors", "lanes", "steps", "arrows", "doses", "questions", "pieces", "formulas",
               "codeTools")
DISPOSITIONS = {"not_scheduling", "same_as", "unclear"}


@dataclass
class State:
    map: dict
    owner: dict[str, str] = field(default_factory=dict)
    implements: dict[str, list[str]] = field(default_factory=dict)
    dispositions: dict[str, dict] = field(default_factory=dict)
    log: list[dict] = field(default_factory=list)
    #: requirement id -> map items its reply tried to change but may not (so they do not carry it)
    refused: dict[str, list[str]] = field(default_factory=dict)
    #: requirement id -> how its trigger is drawn: the input or ask that records the case, or "schedule" (a fixed point
    #: of every participant's schedule, listed for the reviewer)
    cases: dict[str, str] = field(default_factory=dict)


def new_state() -> State:
    fmap: dict[str, Any] = {"flowmap": "0.1", "protocol": {}, "conventions": {}, "precedence": [],
                            "newKeywordRequests": []}
    for coll in COLLECTIONS:
        fmap[coll] = []
    return State(fmap)


def item_id(item: Any) -> str | None:
    """An item's id; a library piece used as an item (`USE`) carries it in its arguments."""
    if not isinstance(item, dict):
        return None
    iid = item.get("id") or (item.get("args") or {}).get("id") if item.get("kind") == "USE" else item.get("id")
    return iid if isinstance(iid, str) and iid else None


def branch_cases(arrow: Any) -> list[str]:
    """The refs of a BRANCH arrow's cases, `arrows.<fork>__<case>` (and `__otherwise`): the ids its cases get when it
    is expanded, so traceability can say which case carries which branch."""
    if not (isinstance(arrow, dict) and arrow.get("kind") == "BRANCH" and item_id(arrow)):
        return []
    cases = [f"arrows.{arrow['id']}__{c.get('id') or i}" for i, c in enumerate(arrow.get("branches") or [], 1)
             if isinstance(c, dict)]
    return cases + ([f"arrows.{arrow['id']}__otherwise"] if arrow.get("otherwise") else [])


def refs(fmap: dict) -> set[str]:
    out = {f"{coll}.{item_id(item)}" for coll in COLLECTIONS for item in fmap.get(coll, []) if item_id(item)}
    out |= {f"conventions.{name}" for name in (fmap.get("conventions") or {})}
    out |= {case for arrow in fmap.get("arrows", []) for case in branch_cases(arrow)}
    out.add(f"inputs.{END_INPUT}")  # built into every map (participation.py)
    return out


def base_ref(fmap: dict, ref: str) -> str:
    """The item a ref changes: a BRANCH case's fork, otherwise the ref itself."""
    if ref.startswith("arrows.") and "__" in ref:
        fork = next((a for a in fmap.get("arrows", []) if ref in branch_cases(a)), None)
        if fork is not None:
            return f"arrows.{item_id(fork)}"
    return ref


def find(fmap: dict, ref: str) -> dict | None:
    coll, _, iid = ref.partition(".")
    if coll == "conventions":
        value = (fmap.get("conventions") or {}).get(iid)
        return {"name": iid, **value} if isinstance(value, dict) else None
    found = next((i for i in fmap.get(coll, []) if item_id(i) == iid), None)
    if found is None and coll == "arrows":  # a BRANCH case is changed through its fork
        found = next((a for a in fmap.get("arrows", []) if ref in branch_cases(a)), None)
    return found


def _upsert(state: State, coll: str, item: Any, key: str, replaceable: set[str], report: dict) -> None:
    item, moved = canonical(coll, item)  # fields the model wrote under another name, moved to the name read
    report["normalized"].extend(moved)
    iid = item_id(item)
    if iid is None:
        report["rejected"].append({"collection": coll, "why": "an item needs an id", "item": str(item)[:200]})
        return
    ref = f"{coll}.{iid}"
    items = state.map[coll]
    existing = next((i for i, x in enumerate(items) if item_id(x) == iid), None)
    if existing is not None:
        if items[existing] == item:  # sent back unchanged: nothing to refuse
            report["unchanged"].append(ref)
            return
        if state.owner.get(ref) != key and ref not in replaceable:
            report["rejected"].append({"ref": ref, "why": "it already exists and this task may not change it"})
            report["refused"].append(ref)
            return
        items[existing] = copy.deepcopy(item)
        report["replaced"].append(ref)
    else:
        items.append(copy.deepcopy(item))
        state.owner[ref] = key
        report["added"].append(ref)


def apply(state: State, reply: dict, key: str, scope: set[str], replaceable: set[str] | None = None,
          frame: bool = False) -> dict:
    """Merge one reply. `scope`: the requirement ids this request disposes. `replaceable`: map refs it may change."""
    replaceable = replaceable or set()
    report: dict[str, list] = {"added": [], "replaced": [], "rejected": [], "traced": [], "unchanged": [],
                               "refused": [], "normalized": []}
    if frame:
        if isinstance(reply.get("protocol"), dict):
            state.map["protocol"] = {**state.map.get("protocol", {}), **reply["protocol"]}
        source = reply
    else:
        source = reply.get("items") or {}
    for coll in COLLECTIONS:
        for item in source.get(coll) or []:
            _upsert(state, coll, item, key, replaceable, report)
    for rule in source.get("precedence") or []:
        if isinstance(rule, dict):
            state.map["precedence"].append(copy.deepcopy(rule))
            report["added"].append("precedence")
    for name, value in (reply.get("conventions") or {}).items():
        value, moved = canonical_convention(name, value)
        report["normalized"].extend(moved)
        ref = f"conventions.{name}"
        if name in state.map["conventions"] and state.owner.get(ref) != key and ref not in replaceable:
            report["rejected"].append({"ref": ref, "why": "the convention is already stated; change it in a correction"})
            continue
        state.map["conventions"][name] = copy.deepcopy(value)
        state.owner.setdefault(ref, key)
        report["added"].append(ref)
    known = refs(state.map)
    for rid, targets in (reply.get("implements") or {}).items():
        if rid not in scope:
            report["rejected"].append({"requirement": rid, "why": "not a requirement id of this task"})
            continue
        case = None
        if isinstance(targets, dict):  # {"items": [...], "case": "inputs.<id>" | "asks.<id>" | "schedule"}
            case = targets.get("case")
            targets = targets.get("items") or []
        targets = [t for t in (targets if isinstance(targets, list) else [targets]) if isinstance(t, str)]
        if case == "schedule" or (isinstance(case, str) and case.split(".", 1)[0] in ("inputs", "asks")
                                  and case in known):
            state.cases[rid] = case
        else:
            state.cases.pop(rid, None)
            if case is not None:
                report["rejected"].append({"requirement": rid, "case": case,
                                           "why": "a case is the input or ask that records it, or \"schedule\""})
        # An item this reply tried to change but may not does not carry the requirement: the map still holds the old
        # version. Accepting the trace would hide the lost change.
        refused = sorted(t for t in set(targets) if base_ref(state.map, t) in report["refused"])
        if refused:
            state.refused[rid] = refused
        else:
            state.refused.pop(rid, None)
        good = [t for t in targets if t in known and t not in refused]
        for bad in sorted(set(targets) - set(good) - set(refused)):
            report["rejected"].append({"requirement": rid, "ref": bad, "why": "no such map item"})
        for bad in refused:
            report["rejected"].append({"requirement": rid, "ref": bad, "why": "its change was refused, so the map item "
                                                                            "does not carry this requirement"})
        if good:
            state.implements[rid] = sorted(set(state.implements.get(rid, [])) | set(good))
            state.dispositions.pop(rid, None)
            report["traced"].append(rid)
    questions = {q.get("id") for q in state.map["questions"]}
    for rid, disposition in (reply.get("dispositions") or {}).items():
        if rid not in scope:
            report["rejected"].append({"requirement": rid, "why": "not a requirement id of this task"})
            continue
        if not isinstance(disposition, dict) or disposition.get("as") not in DISPOSITIONS:
            report["rejected"].append({"requirement": rid, "why": f"a disposition is one of {sorted(DISPOSITIONS)}"})
            continue
        if disposition["as"] == "unclear" and disposition.get("question") not in questions:
            report["rejected"].append({"requirement": rid, "why": "an unclear requirement needs its question in "
                                                                  "'questions'"})
            continue
        if rid in (reply.get("implements") or {}) and rid in state.implements:
            continue  # the same reply drew it: the drawing wins
        # A disposition sent for a requirement in this task's scope replaces an earlier implementation (a correction
        # that says two branches are scheduled the same way, or that a case changes nothing in the schedule).
        state.implements.pop(rid, None)
        state.cases.pop(rid, None)
        state.dispositions[rid] = copy.deepcopy(disposition)
        report["traced"].append(rid)
    for request in reply.get("newKeywordRequests") or []:
        if isinstance(request, dict):
            state.map["newKeywordRequests"].append(copy.deepcopy(request))
    state.log.append({"key": key, **{k: v for k, v in report.items() if v}})
    return report


CASE_KINDS = ("branch", "branch_action", "exception")


def _reads(node: Any) -> set[str]:
    """The inputs and asks an item reads anywhere (anchors, conditions, arrow sources)."""
    found: set[str] = set()
    if isinstance(node, dict):
        for key, value in node.items():
            if key in ("input", "ask") and isinstance(value, str):
                found.add(f"{'inputs' if key == 'input' else 'asks'}.{value}")
            elif key != "source":
                found |= _reads(value)
    elif isinstance(node, list):
        for value in node:
            found |= _reads(value)
    return found


def case_carriers(fmap: dict) -> dict[str, Any]:
    """What can carry a case that applies only when something happens or holds, and what each item reads.

    `effects`: arrows (they fire from a recorded input, ask or step status), steps and lanes that apply to some
    participants (appliesTo), steps added by an arrow or by each recorded event, checks, lanes started by an arrow,
    episodes, formulas and code tools. A step or lane that every participant gets is not one."""
    try:
        m, _ = expand(fmap)
    except Exception:  # noqa: BLE001 - a broken piece is the checker's problem; read the map as written
        m = fmap
    effects: set[str] = set()
    reads: dict[str, set[str]] = {}
    for a in m.get("arrows", []):
        for aid in {a.get("id"), a.get("branchOf")} - {None}:
            effects.add(f"arrows.{aid}")
            reads.setdefault(f"arrows.{aid}", set()).update(
                _reads({k: v for k, v in a.items() if k in ("from", "condition", "appliesTo", "resumeWhen")}))
    for s in m.get("steps", []):
        ref = f"steps.{s.get('id')}"
        reads[ref] = _reads({k: v for k, v in s.items() if k in ("timing", "appliesTo", "when", "condition")})
        anchor = (s.get("timing") or {}).get("anchor") or {}
        if (s.get("appliesTo") is not None or s.get("activation") == "arrow" or s.get("kind") == "CHECK"
                or anchor.get("occurrence") == "each" or anchor.get("kind") in ("ANCHOR-TRIGGER", "ANCHOR-ARROW")):
            effects.add(ref)
    for lane in m.get("lanes", []):
        ref = f"lanes.{lane.get('id')}"
        reads[ref] = _reads({k: v for k, v in lane.items() if k in ("start", "appliesTo", "repeat", "startEach")})
        start = lane.get("start") or {}
        if (lane.get("appliesTo") is not None or start.get("kind") == "ANCHOR-ARROW" or lane.get("startEach")
                or lane.get("kind") == "EPISODE"):
            effects.add(ref)
    effects |= {f"formulas.{f.get('id')}" for f in m.get("formulas", [])}
    effects |= {f"codeTools.{c.get('id')}" for c in m.get("codeTools", [])}
    records = {f"inputs.{i.get('id')}" for i in m.get("inputs", [])} | {f"asks.{a.get('id')}" for a in m.get("asks", [])}
    return {"effects": effects, "records": records, "reads": reads}


def carries_case(targets: list[str], carriers: dict[str, Any]) -> bool:
    """True when the items draw a path: an item that applies only in some cases, or a recorded input or ask in the
    list together with a step or lane of the list that counts from it or reads it."""
    if any(t in carriers["effects"] for t in targets):
        return True
    named = {t for t in targets if t in carriers["records"]}
    return any(named & carriers["reads"].get(t, set()) for t in targets)


def _rule_problem(rid: str, trigger: str, targets: list[str], case: str | None,
                  carriers: dict[str, Any]) -> dict | None:
    """A rule whose condition has a trigger ("Pregnancy", "AST > 1.5 × ULN", "Month 23 visit"). Drawn on items that
    apply only in some cases, it is a path. Drawn only on items every participant gets, the drawer must say that the
    trigger is a fixed point of everyone's schedule ("case": "schedule"; listed for the reviewer). A declared case
    must be read by one of the items, or the claim is false."""
    if case == "schedule":
        return None
    if case:
        if any(case in carriers["reads"].get(t, set()) for t in targets):
            return None
        return {"code": "case_not_connected", "where": rid, "requirement": rid, "blocking": True,
                "message": f"Declared as the case {case}, but none of {', '.join(targets)} reads it, so recording "
                           f"{case} changes nothing. Wire the items to it (an arrow from it, an appliesTo that reads "
                           "it, or a step started by each entry of it)."}
    if carries_case(targets, carriers):
        return None
    return {"code": "case_not_declared", "where": rid, "requirement": rid, "blocking": True,
            "message": f"This rule applies when “{trigger}”, but {', '.join(targets)} apply to every participant. If "
                       "that is a fixed point of everyone's schedule, write its implements as "
                       "{\"items\": [...], \"case\": \"schedule\"}; otherwise draw the case's path (an arrow from "
                       "the input or ask that records it, or a lane or step with appliesTo) and give "
                       "\"case\": \"inputs.<id>\"."}


def trace_problems(state: State, requirement_ids: set[str], items: dict[str, dict] | None = None,
                   answered: dict[str, Any] | None = None, triggers: dict[str, str] | None = None) -> list[dict]:
    """Every requirement id handled so far needs implements or a disposition, pointing at items that still exist.

    With `items` (the inventory's requirement ids), the paths are checked too:
    - a branch, a branch's action or an exception applies only in some cases, so it must be carried by an item that
      applies only then (`case_not_drawn`), not by a visit every participant gets;
    - the branches of one condition must not all point at the same items (`branches_not_separate`).
    With `answered` (question id -> answer), a requirement left unclear on a question the reviewer has answered must
    now be drawn (`answered_question`); before this, answering such a question changed nothing in the map."""
    known = refs(state.map)
    problems = []
    carriers = case_carriers(state.map) if items else None
    for rid in sorted(requirement_ids):
        if rid in state.implements:
            missing = [r for r in state.implements[rid] if r not in known]
            if missing:
                problems.append({"code": "broken_trace", "where": rid, "requirement": rid, "blocking": True,
                                 "message": f"Implemented by items that no longer exist: {', '.join(missing)}."})
            elif items and carriers is not None and (items.get(rid) or {}).get("kind") in CASE_KINDS \
                    and not carries_case(state.implements[rid], carriers):
                problems.append(_case_not_drawn(rid, items, state.implements[rid]))
            elif items and carriers is not None and triggers and (items.get(rid) or {}).get("kind") in \
                    ("action", "condition") and triggers.get(items[rid]["condition"]):
                found = _rule_problem(rid, triggers[items[rid]["condition"]], state.implements[rid],
                                      state.cases.get(rid), carriers)
                if found:
                    problems.append(found)
        elif rid not in state.dispositions:
            refused = state.refused.get(rid) or []
            problems.append({"code": "change_not_applied" if refused else "missing_disposition", "where": rid,
                             "requirement": rid, "blocking": True, **({"refs": refused} if refused else {}),
                             "message": (f"The change to {', '.join(refused)} that was to carry this requirement was "
                                         "refused (the item belongs to another request). Change it here, or draw the "
                                         "requirement with new items." if refused else
                                         "No map item implements this requirement and it has no disposition.")})
        elif answered and state.dispositions[rid].get("as") == "unclear" \
                and state.dispositions[rid].get("question") in answered:
            qid = state.dispositions[rid]["question"]
            text = str((answered[qid] or {}).get("text") or "").strip()
            problems.append({"code": "answered_question", "where": rid, "requirement": rid, "blocking": True,
                             "message": f"The reviewer answered {qid}: “{text}”. Draw this requirement now "
                                        "(implements), or dispose of it as not_scheduling with the reason the answer "
                                        "gives. It may no longer be unclear on an answered question."})
    if items:
        problems += _collapsed_branches(state, requirement_ids, items)
    return problems


def _case_not_drawn(rid: str, items: dict[str, dict], targets: list[str]) -> dict:
    item = items[rid]
    when = item.get("text") if item["kind"] in ("branch", "exception") else \
        (items.get(item.get("branch") or "") or {}).get("text")
    return {"code": "case_not_drawn", "where": rid, "requirement": rid, "blocking": True,
            "message": f"This {item['kind'].replace('_', ' ')} applies only "
                       + (f"when “{when}”" if when else "in some cases")
                       + f", but {', '.join(targets)} apply to every participant, so the case is not in the map. "
                       "Draw its path: an arrow (with a condition) from the input or ask that records the case, a "
                       "lane or step with appliesTo, or a step added by the event. If this case changes nothing in "
                       "the schedule compared with the others, dispose of it as not_scheduling and say why."}


def _collapsed_branches(state: State, requirement_ids: set[str], items: dict[str, dict]) -> list[dict]:
    """Branches of one condition that point at exactly the same items: the fork is not in the map."""
    by_condition: dict[str, dict[str, set[str]]] = {}
    for rid, item in items.items():
        if rid not in requirement_ids or item.get("kind") not in ("branch", "branch_action"):
            continue
        branch = rid if item["kind"] == "branch" else str(item.get("branch") or rid)
        if rid in state.dispositions and rid not in state.implements:
            # A disposed branch (same_as, not_scheduling) is a stated answer, not a collapsed fork.
            by_condition.setdefault(item["condition"], {})[branch] = {f"disposed:{rid}"}
        elif rid in state.implements:
            targets = by_condition.setdefault(item["condition"], {}).setdefault(branch, set())
            if not any(t.startswith("disposed:") for t in targets):
                targets.update(state.implements[rid])
    problems = []
    for cid, branches in sorted(by_condition.items()):
        seen: dict[frozenset, str] = {}
        for bid, targets in sorted(branches.items()):
            key = frozenset(targets)
            if not key or any(t.startswith("disposed:") for t in key):
                continue
            if key in seen:
                problems.append({
                    "code": "branches_not_separate", "where": bid, "requirement": bid, "blocking": True,
                    "message": f"{bid} and {seen[key]} of {cid} point at exactly the same map items "
                               f"({', '.join(sorted(targets))}), so the map cannot tell the two cases apart. Draw "
                               "each case's own path (a BRANCH arrow with one case each, or lanes or steps with "
                               "appliesTo), or, if the protocol schedules both the same way, dispose of this one as "
                               f"same_as {seen[key]}."})
            else:
                seen[key] = bid
    return problems
