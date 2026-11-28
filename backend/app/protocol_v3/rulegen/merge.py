"""Applying generation and correction replies to the definition (program only).

Generation may add new objects, extend an existing event fact with new fields, and patch an existing
activity for a named requirement. A correction may also replace the objects named in its problems, or
objects it lists in dependencyChanges with a reason. Anything else is refused and recorded, so a
successful component is never changed by accident. Every change is logged.
"""

from __future__ import annotations

import copy
from dataclasses import dataclass, field
from typing import Any

from .. import checks as v3checks
from ..pipeline import ID_PATTERN

COLLECTIONS = {"facts": "Fact", "activities": "Activity", "rules": "Rule"}
PATCHABLE = {"when", "schedule", "occursIn", "requirement"}
EVIDENCE_KIND = {"pdf_text": "text", "table": "table_cell", "diagram": "figure", "picture_text": "figure",
                 "page_image_text": "page_image"}
VERIFIED = {"exact", "part_corrected", "page_corrected", "split"}


@dataclass
class State:
    doc: dict[str, Any]
    base: set[str]                                         # "facts.x" ... present before generation
    generated: set[str] = field(default_factory=set)       # objects added or changed by this stage
    owners: dict[str, list[str]] = field(default_factory=dict)       # object -> requirement ids
    trace: dict[str, list[str]] = field(default_factory=dict)        # requirement id -> implementing objects
    dispositions: dict[str, dict[str, Any]] = field(default_factory=dict)
    meta: dict[str, dict[str, Any]] = field(default_factory=dict)    # input (fact) id -> inputsMeta
    history: list[dict[str, Any]] = field(default_factory=list)
    rejected: list[dict[str, Any]] = field(default_factory=list)


def prepare_base(base: dict[str, Any]) -> tuple[dict[str, Any], dict[str, Any]]:
    """(the base without its rules, what was left out). Rules are regenerated from the inventory; the frame
    and activities are kept. Open items that concern only rules, and list entries (precedence, coverage) that
    name a removed rule or open item, go with the rules and are listed so the report can show them."""
    doc = copy.deepcopy(base)
    removed: dict[str, Any] = {"rules": doc.get("rules") or {}, "openItems": {}, "listEntries": []}
    doc["rules"] = {}
    open_items = doc.get("openItems") or {}
    doc["openItems"] = {}
    for oid, oi in open_items.items():
        if all(a.get("collection") == "rules" for a in oi.get("affects") or [{}]):
            removed["openItems"][oid] = oi
        else:
            doc["openItems"][oid] = oi
    gone = set(removed["rules"]) | set(removed["openItems"])
    for key in ("precedence", "coverage"):
        kept = []
        for value in doc.get(key) or []:
            refs = {ref for _, ref in v3checks.references(value)}
            if refs & gone:
                removed["listEntries"].append({"collection": key, "value": value})
            else:
                kept.append(value)
        if key in doc:
            doc[key] = kept
    doc.setdefault("evidence", {})
    for key in ("facts", "activities", "anchors", "tracks", "calculations", "doses"):
        doc.setdefault(key, {})
    return doc, removed


def new_state(doc: dict[str, Any]) -> State:
    base = {f"{c}.{i}" for c in ("facts", "activities", "rules", "anchors", "tracks") for i in (doc.get(c) or {})}
    return State(doc=doc, base=base)


def _add_owner(state: State, ref: str, item_ids: list[str]) -> None:
    current = state.owners.setdefault(ref, [])
    for item_id in item_ids:
        if item_id not in current:
            current.append(item_id)


def _add_trace(state: State, item_id: str, ref: str) -> None:
    current = state.trace.setdefault(item_id, [])
    if ref not in current:
        current.append(ref)


def _copy_evidence(state: State, value: Any, inventory_evidence: dict[str, Any]) -> None:
    document = (state.doc.get("protocol") or {}).get("primaryDocument") or "protocol_pdf"
    for eid in value.get("source") or [] if isinstance(value, dict) else []:
        if eid in state.doc["evidence"] or eid not in inventory_evidence:
            continue
        ev = inventory_evidence[eid]
        state.doc["evidence"][eid] = {
            "document": document, "page": ev.get("page"), "quote": ev.get("quote", ""),
            "kind": EVIDENCE_KIND.get(ev.get("part") or "pdf_text", "text"),
            "verification": "exact_text" if (ev.get("check") or {}).get("state") in VERIFIED else "awaiting_review"}


def apply(state: State, reply: dict[str, Any], items: dict[str, dict[str, Any]], inventory_evidence: dict[str, Any],
          *, stage: str, key: str, replaceable: set[str] | None = None, item_scope: set[str] | None = None) -> dict[str, Any]:
    """Merge one reply. ``replaceable`` (corrections only): objects the reply may replace. ``item_scope``: the
    requirement ids whose dispositions this reply may set or change."""
    applied: list[str] = []
    rejected: list[dict[str, Any]] = []
    doc = state.doc
    allowed = set(replaceable or set())
    for change in reply.get("dependencyChanges") or []:
        if isinstance(change, dict) and change.get("object") and change.get("why"):
            allowed.add(change["object"])
            state.history.append({"stage": stage, "key": key, "dependencyChange": change["object"], "why": change["why"]})

    def reject(ref: str, why: str, value: Any = None) -> None:
        entry = {"stage": stage, "key": key, "object": ref, "why": why}
        if value is not None:
            entry["value"] = value
        rejected.append(entry)

    for ref in reply.get("remove") or []:
        collection, _, oid = str(ref).partition(".")
        if collection not in COLLECTIONS or oid not in (doc.get(collection) or {}):
            reject(str(ref), "remove names an object that does not exist")
            continue
        if ref not in allowed or ref in state.base or ref not in state.generated:
            reject(ref, "only a generated object named in a problem can be removed")
            continue
        before = doc[collection].pop(oid)
        state.generated.discard(ref)
        state.owners.pop(ref, None)
        for refs in state.trace.values():
            if ref in refs:
                refs.remove(ref)
        for d in state.dispositions.values():
            if ref in d.get("by") or []:
                d["by"] = [b for b in d["by"] if b != ref]
        if collection == "facts":
            state.meta.pop(oid, None)
        state.history.append({"stage": stage, "key": key, "object": ref, "change": "removed", "before": before})
        applied.append(ref)

    for collection, definition in COLLECTIONS.items():
        for oid, value in (reply.get(collection) or {}).items():
            ref = f"{collection}.{oid}"
            if not isinstance(value, dict) or not ID_PATTERN.match(str(oid)):
                reject(ref, "not an object with a valid id")
                continue
            value = dict(value)
            implements = [i for i in value.pop("implements", []) or [] if isinstance(i, str)]
            exists = oid in (doc.get(collection) or {})
            if exists and ref not in allowed:
                if collection == "facts" and doc["facts"][oid] == value:
                    continue  # the same input given again: nothing to change
                reject(ref, "already exists and was not named for replacement", value)
                continue
            error = v3checks.item_error(definition, value)
            if error:
                reject(ref, f"does not match the v3 schema: {error}", {**value, "implements": implements})
                state.rejected.append({"object": ref, "items": implements, "error": error,
                                       "value": {**value, "implements": implements}, "key": key})
                continue
            before = doc[collection].get(oid)
            doc[collection][oid] = value
            state.generated.add(ref)
            _copy_evidence(state, value, inventory_evidence)
            valid_items = [i for i in implements if i in items]
            _add_owner(state, ref, valid_items)
            for item_id in implements:
                _add_trace(state, item_id, ref)
            state.history.append({"stage": stage, "key": key, "object": ref, "change": "replaced" if exists else "added",
                                  **({"before": before} if exists else {})})
            applied.append(ref)

    for fid, ext in (reply.get("extend") or {}).items():
        ref = f"facts.{fid}"
        fact = (doc.get("facts") or {}).get(fid)
        fields = (ext or {}).get("fields") if isinstance(ext, dict) else None
        if not fact or not isinstance(fields, dict):
            reject(ref, "extend names an input that does not exist, or gives no fields")
            continue
        new_fields = {k: v for k, v in fields.items() if k not in (fact.get("fields") or {})}
        candidate = {**fact, "fields": {**(fact.get("fields") or {}), **new_fields}}
        error = v3checks.item_error("Fact", candidate)
        if error:
            reject(ref, f"extended input does not match the v3 schema: {error}", ext)
            continue
        if new_fields:
            before = copy.deepcopy(fact)
            doc["facts"][fid] = candidate
            state.generated.add(ref)
            state.history.append({"stage": stage, "key": key, "object": ref, "change": "extended",
                                  "fields": sorted(new_fields), "before": before})
            applied.append(ref)

    for aid, patch in (reply.get("activityPatches") or {}).items():
        ref = f"activities.{aid}"
        activity = (doc.get("activities") or {}).get(aid)
        if not activity or not isinstance(patch, dict):
            reject(ref, "patch names an activity that does not exist")
            continue
        item_id = patch.get("item")
        changes = {k: v for k, v in patch.items() if k in PATCHABLE}
        if not changes or item_id not in items:
            reject(ref, "a patch needs at least one of when/schedule/occursIn/requirement and the requirement id", patch)
            continue
        candidate = {**activity, **changes}
        error = v3checks.item_error("Activity", candidate)
        if error:
            reject(ref, f"patched activity does not match the v3 schema: {error}", patch)
            continue
        before = copy.deepcopy(activity)
        doc["activities"][aid] = candidate
        state.generated.add(ref)
        _add_owner(state, ref, [item_id])
        _add_trace(state, item_id, ref)
        state.history.append({"stage": stage, "key": key, "object": ref, "change": "patched",
                              "fields": sorted(changes), "item": item_id, "before": before})
        applied.append(ref)

    for n, entry in enumerate(reply.get("precedence") or []):
        ref = f"precedence[{entry.get('higher')}>{entry.get('lower')}]" if isinstance(entry, dict) else f"precedence[{n}]"
        if not isinstance(entry, dict):
            reject(ref, "not an object")
            continue
        error = v3checks.item_error("Precedence", entry)
        if error:
            reject(ref, f"does not match the v3 schema: {error}", entry)
            continue
        current = doc.setdefault("precedence", [])
        if entry not in current:
            current.append(entry)
            _copy_evidence(state, entry, inventory_evidence)
            state.history.append({"stage": stage, "key": key, "object": ref, "change": "added"})
            applied.append(ref)

    for fid, meta in (reply.get("inputsMeta") or {}).items():
        if fid in (doc.get("facts") or {}) and isinstance(meta, dict):
            current = state.meta.setdefault(fid, {"requestedBy": []})
            for cid in meta.get("requestedBy") or []:
                if cid not in current["requestedBy"]:
                    current["requestedBy"].append(cid)
            for k in ("description", "collection", "whenMissing"):
                if meta.get(k) and not current.get(k):
                    current[k] = meta[k]
            req_items = [i for i, it in items.items() if it["condition"] in (meta.get("requestedBy") or [])]
            _add_owner(state, f"facts.{fid}", req_items)

    for disp in reply.get("dispositions") or []:
        if not isinstance(disp, dict):
            continue
        item_id = disp.get("ref")
        if item_id not in items:
            reject(f"disposition {item_id}", "names a requirement id that does not exist")
            continue
        if item_scope is not None and item_id not in item_scope:
            reject(f"disposition {item_id}", "outside the requirements of this request")
            continue
        if item_id in state.dispositions and item_scope is None and not state.dispositions[item_id].get("auto"):
            continue  # a later group does not overwrite an earlier one
        entry = {k: disp[k] for k in ("as", "by", "why", "capability", "condition") if k in disp}
        entry["by"] = [b for b in entry.get("by") or [] if isinstance(b, str)]
        before = state.dispositions.get(item_id)
        state.dispositions[item_id] = entry
        for ref in entry["by"]:
            _add_trace(state, item_id, ref)
            _add_owner(state, ref, [item_id])
        state.history.append({"stage": stage, "key": key, "disposition": item_id, "as": entry.get("as"),
                              **({"before": before} if before else {})})

    state.history.extend({"stage": stage, "key": key, "rejected": r["object"], "why": r["why"]} for r in rejected)
    return {"applied": applied, "rejected": rejected}
