"""Assemble the map from the model's replies, keep ownership, and keep the traceability of every requirement id.

**Ownership.** An item belongs to the request that created it. A later request may change it only if the task names
it as changeable (a correction scope). A request that tries otherwise is rejected and reported; nothing is overwritten
silently.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any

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


def refs(fmap: dict) -> set[str]:
    out = {f"{coll}.{item_id(item)}" for coll in COLLECTIONS for item in fmap.get(coll, []) if item_id(item)}
    out |= {f"conventions.{name}" for name in (fmap.get("conventions") or {})}
    return out


def find(fmap: dict, ref: str) -> dict | None:
    coll, _, iid = ref.partition(".")
    if coll == "conventions":
        value = (fmap.get("conventions") or {}).get(iid)
        return {"name": iid, **value} if isinstance(value, dict) else None
    return next((i for i in fmap.get(coll, []) if item_id(i) == iid), None)


def _upsert(state: State, coll: str, item: Any, key: str, replaceable: set[str], report: dict) -> None:
    iid = item_id(item)
    if iid is None:
        report["rejected"].append({"collection": coll, "why": "an item needs an id", "item": str(item)[:200]})
        return
    ref = f"{coll}.{iid}"
    items = state.map[coll]
    existing = next((i for i, x in enumerate(items) if item_id(x) == iid), None)
    if existing is not None:
        if state.owner.get(ref) != key and ref not in replaceable:
            report["rejected"].append({"ref": ref, "why": "it already exists and this task may not change it"})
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
    report: dict[str, list] = {"added": [], "replaced": [], "rejected": [], "traced": []}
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
        targets = [t for t in (targets if isinstance(targets, list) else [targets]) if isinstance(t, str)]
        good = [t for t in targets if t in known]
        for bad in sorted(set(targets) - set(good)):
            report["rejected"].append({"requirement": rid, "ref": bad, "why": "no such map item"})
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
        if rid not in state.implements:
            state.dispositions[rid] = copy.deepcopy(disposition)
            report["traced"].append(rid)
    for request in reply.get("newKeywordRequests") or []:
        if isinstance(request, dict):
            state.map["newKeywordRequests"].append(copy.deepcopy(request))
    state.log.append({"key": key, **{k: v for k, v in report.items() if v}})
    return report


def trace_problems(state: State, requirement_ids: set[str]) -> list[dict]:
    """Every requirement id handled so far needs implements or a disposition, pointing at items that still exist."""
    known = refs(state.map)
    problems = []
    for rid in sorted(requirement_ids):
        if rid in state.implements:
            missing = [r for r in state.implements[rid] if r not in known]
            if missing:
                problems.append({"code": "broken_trace", "where": rid, "requirement": rid, "blocking": True,
                                 "message": f"Implemented by items that no longer exist: {', '.join(missing)}."})
        elif rid not in state.dispositions:
            problems.append({"code": "missing_disposition", "where": rid, "requirement": rid, "blocking": True,
                             "message": "No map item implements this requirement and it has no disposition."})
    return problems
