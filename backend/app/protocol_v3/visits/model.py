"""The visit map's store, and how each AI reply is cleaned and merged into it (program only).

Nothing the AI writes is dropped or renamed: labels, link names, "changes" words and unknown fields are kept as
written (unknown fields stay on the item); what a field cannot take whole is kept beside it. When two sections state
different values for the same field, the first is kept, the second is kept beside it ("also"), and the difference is
recorded as a conflict for review. An item the review says is wrong is marked "removed" with its reason, never
deleted.

Ids: visits V01, events E01, branches B01 (options B01.o1), links L001, inputs I01, rules R001, evidence Q0001. The AI
writes "new:V1" for a new item; the program gives it the next global id and rewrites every reference to it in the same
reply.

The rule book (vi-2) adds inputs (what the site enters), rules (if-then requirements in full), timing "amounts" (every
number as a number), conventions (how the protocol counts time), questions and excluded requirements. A vi-1 map has
none of them, and nothing about vi-1 changes.
"""

from __future__ import annotations

import json
import re
from typing import Any

from ..checks import normalize as norm_text
from ..conditions.run import _clean_field, _evidence_ids

KINDS = {"visits": "V", "events": "E", "branches": "B", "links": "L", "inputs": "I", "rules": "R"}
WIDTH = {"visits": 2, "events": 2, "branches": 2, "links": 3, "inputs": 2, "rules": 3}
LISTS = ("aliases", "conditions", "unresolved")
#: The parts of a visit's timing the program reads; any other part the AI writes is kept as written.
TIMING_READ = ("from", "basis", "offset", "window", "repeat", "until", "amounts")
#: Timing parts kept as written, not as F values.
TIMING_RAW = ("more", "amounts")
#: Lists of a rule's "then"/"else" and a branch option's "then" that hold visit ids.
VISIT_LISTS = ("adds", "removes", "keeps")
#: Lists of notes the rule book keeps beside its items (each entry with its section).
NOTES = ("questions", "excluded")


def new_store() -> dict[str, Any]:
    return {"visits": {}, "events": {}, "branches": {}, "links": {}, "inputs": {}, "rules": {}, "unplaced": [],
            "accounts": {}, "conventions": {}, "questions": [], "excluded": [], "evidence": {}, "removed": [],
            "conflicts": [], "answers": [], "renamed": []}


def active(store: dict[str, Any], kind: str) -> dict[str, Any]:
    return {k: v for k, v in store[kind].items() if not v.get("removed")}


def _next_id(store: dict[str, Any], kind: str) -> str:
    n = len(store[kind]) + 1
    while f"{KINDS[kind]}{n:0{WIDTH[kind]}d}" in store[kind]:
        n += 1
    return f"{KINDS[kind]}{n:0{WIDTH[kind]}d}"


def as_field(value: Any) -> dict[str, Any]:
    """An F value: {"s", "v", "ev"}. A plain value the AI wrote without the wrapper is what it states."""
    if isinstance(value, dict) and ("s" in value or "v" in value):
        return _clean_field(value)
    if value in (None, "", [], {}):
        return {"s": "not_specified"}
    return {"s": "stated", "v": value}


def stated(field: Any) -> bool:
    return isinstance(field, dict) and field.get("s") == "stated" and field.get("v") not in (None, "")


def _ev(value: Any) -> dict[str, Any]:
    if isinstance(value, dict):
        return {"primary": value.get("primary"),
                "supporting": [e for e in value.get("supporting") or [] if isinstance(e, str)]}
    if isinstance(value, list):
        ids = [e for e in value if isinstance(e, str)]
        return {"primary": ids[0] if ids else None, "supporting": ids[1:]}
    return {"primary": value if isinstance(value, str) else None, "supporting": []}


def _strings(value: Any) -> list[str]:
    if isinstance(value, list):
        return [str(v) for v in value if v not in (None, "")]
    return [str(value)] if value not in (None, "") else []


def clean_timing(raw: Any) -> dict[str, Any]:
    """A timing: F values for the parts as written, "amounts" as numbers, "more" kept. A bare text is "asWritten"."""
    if isinstance(raw, dict):
        out: dict[str, Any] = {}
        for k, v in raw.items():
            if k == "amounts":
                out[k] = _clean_amounts(v)
            elif k in TIMING_RAW:
                out[k] = v
            else:
                out[k] = as_field(v)
        return out
    return {"asWritten": as_field(raw)} if raw not in (None, "") else {}


def _clean_amounts(value: Any) -> list[dict[str, Any]]:
    """Every amount kept as written; one that is not an object is kept as text."""
    items = value if isinstance(value, list) else [value] if value not in (None, "") else []
    return [dict(a) if isinstance(a, dict) else {"asWritten": str(a)} for a in items]


def _clean_on(value: Any) -> dict[str, Any]:
    """A trigger or a scope ("when", "for", "if"): {"text", "on", "test"}; a bare text is the text."""
    if isinstance(value, str):
        return {"text": value} if value else {}
    if not isinstance(value, dict):
        return {}
    out = dict(value)
    if "on" in value:
        out["on"] = _strings(value["on"])
    if "test" in value:
        tests = value["test"] if isinstance(value["test"], list) else [value["test"]]
        out["test"] = [t if isinstance(t, dict) else {"asWritten": str(t)} for t in tests if t not in (None, "")]
    return out


def _clean_effect(raw: Any) -> dict[str, Any] | None:
    if isinstance(raw, str):
        return {"text": raw} if raw else None
    if not isinstance(raw, dict):
        return None
    out = dict(raw)
    if "timing" in raw:
        out["timing"] = clean_timing(raw["timing"])
    if "ev" in raw:
        out["ev"] = _strings(raw["ev"])
    return out


def clean_then(raw: Any) -> dict[str, Any]:
    """A rule's "then" or "else": the visit lists as ids, every effect kept (a bare text is one effect)."""
    if isinstance(raw, str):
        return {"effects": [{"text": raw}]} if raw else {}
    if isinstance(raw, list):
        return {"effects": [e for e in (_clean_effect(x) for x in raw) if e]}
    if not isinstance(raw, dict):
        return {}
    out = dict(raw)
    for key in VISIT_LISTS:
        if key in raw:
            out[key] = _strings(raw[key])
    if "effects" in raw:
        effects = raw["effects"] if isinstance(raw["effects"], list) else [raw["effects"]]
        out["effects"] = [e for e in (_clean_effect(x) for x in effects) if e]
    return out


def _clean_note(raw: Any, text_key: str) -> dict[str, Any] | None:
    """A question, an excluded requirement or an exception: kept as written; a bare text is its text."""
    if isinstance(raw, str):
        return {text_key: raw} if raw else None
    if not isinstance(raw, dict):
        return None
    out = dict(raw)
    for key in ("about", "on", "ev"):
        if key in raw:
            out[key] = _strings(raw[key])
    return out


def clean_item(kind: str, raw: dict[str, Any]) -> dict[str, Any]:
    """The item as the AI wrote it, with the fields the program reads put in one shape. Every other key is kept."""
    item = dict(raw)
    item["ev"] = _ev(raw.get("ev"))
    for key in LISTS:
        if key in raw:
            item[key] = _strings(raw[key])
    if kind == "visits":
        if "timing" in raw:
            item["timing"] = clean_timing(raw["timing"])
            if not item["timing"]:
                item.pop("timing")
        if "mode" in raw:
            item["mode"] = as_field(raw["mode"])
        if "activities" in raw:
            item["activities"] = [a for a in (_clean_activity(x) for x in raw.get("activities") or []) if a]
        if "table" in raw:
            item["table"] = [t for t in (raw["table"] if isinstance(raw["table"], list) else [raw["table"]])
                             if isinstance(t, dict)]
    if kind == "branches":
        item["options"] = [_clean_option(o, i) for i, o in enumerate(raw.get("options") or []) if isinstance(o, dict)]
        if isinstance(raw.get("otherwise"), dict):
            item["otherwise"] = _clean_option({**raw["otherwise"], "id": "otherwise"}, 0)
    if kind == "links":
        item["changes"] = _strings(raw.get("changes"))
        if isinstance(raw.get("if"), str):
            item["if"] = {"text": raw["if"]}
        elif isinstance(raw.get("if"), dict) and "on" in raw["if"]:
            item["if"] = _clean_on(raw["if"])
    if kind == "inputs":
        if "choices" in raw:
            item["choices"] = _strings(raw["choices"])
        if isinstance(raw.get("when"), str):
            item["when"] = {"text": raw["when"]}
    if kind == "rules":
        item["when"] = _clean_on(raw.get("when"))
        if "for" in raw:
            item["for"] = _clean_on(raw["for"])
        item["then"] = clean_then(raw.get("then"))
        if raw.get("else") not in (None, "", {}, []):
            item["else"] = clean_then(raw["else"])
        if "exceptions" in raw:
            given = raw["exceptions"] if isinstance(raw["exceptions"], list) else [raw["exceptions"]]
            item["exceptions"] = [e for e in (_clean_note(x, "text") for x in given) if e]
    return item


def _clean_activity(raw: Any) -> dict[str, Any] | None:
    if isinstance(raw, str):
        raw = {"name": raw}
    if not isinstance(raw, dict) or not raw.get("name"):
        return None
    out = dict(raw)
    out["conditions"] = _strings(raw.get("conditions"))
    if "on" in raw:
        out["on"] = _strings(raw["on"])
    if "ev" in raw:
        out["ev"] = _strings(raw["ev"])
    return out


def _clean_option(raw: dict[str, Any], index: int) -> dict[str, Any]:
    out = dict(raw)
    out["id"] = str(raw.get("id") or f"o{index + 1}")
    given = raw.get("then")
    then: dict[str, Any] = given if isinstance(given, dict) else {}
    out["then"] = {**then, **{k: _strings(then.get(k)) for k in VISIT_LISTS if k in then}}
    out["requires"] = _strings(raw.get("requires"))
    if "requiresAny" in raw:
        out["requiresAny"] = _strings(raw.get("requiresAny"))
    if "on" in raw:
        out["on"] = _strings(raw["on"])
    out["conditions"] = _strings(raw.get("conditions"))
    if "ev" in raw:
        out["ev"] = _strings(raw["ev"])
    return out


# ------------------------------------------------------------------------------------------------
# Reply shape (what must be fixed before the reply can be used at all)

def shape_problems(parsed: Any) -> list[str]:
    if not isinstance(parsed, dict):
        return ["The reply was not one JSON object."]
    problems: list[str] = []
    evidence = parsed.get("evidence") or {}
    if not isinstance(evidence, dict):
        return ['"evidence" must be an object keyed by evidence id.']
    for kind in (*KINDS, "unplaced", *NOTES):
        if kind in parsed and not isinstance(parsed[kind], list):
            problems.append(f'"{kind}" must be a list.')
            continue
        for i, item in enumerate(parsed.get(kind) or []):
            if not isinstance(item, dict):
                if kind in NOTES and isinstance(item, str):
                    continue  # a bare question or excluded text is kept as its text
                problems.append(f"{kind}[{i}] is not an object.")
                continue
            for key in _evidence_ids(item):
                if key not in evidence:
                    problems.append(f"{kind} {item.get('id', i)}: evidence id {key} is not in \"evidence\".")
    if "conventions" in parsed:
        if not isinstance(parsed["conventions"], dict):
            problems.append('"conventions" must be an object keyed by the convention\'s name.')
        else:
            for key in _evidence_ids(parsed["conventions"]):
                if key not in evidence:
                    problems.append(f"conventions: evidence id {key} is not in \"evidence\".")
    for key, ev in evidence.items():
        if not isinstance(ev, dict) or not isinstance(ev.get("page"), int) or not isinstance(ev.get("quote"), str):
            problems.append(f"evidence {key} needs an integer page and a quote.")
    return problems[:30]


# ------------------------------------------------------------------------------------------------
# Merging a reply into the store

def _remap_ev(node: Any, mapping: dict[str, str]) -> Any:
    if isinstance(node, dict):
        out = {}
        for key, value in node.items():
            if key == "ev":
                if isinstance(value, list):
                    out[key] = [mapping.get(v, v) for v in value]
                elif isinstance(value, dict):
                    out[key] = {"primary": mapping.get(value.get("primary"), value.get("primary")),
                                "supporting": [mapping.get(v, v) for v in value.get("supporting") or []]}
                else:
                    out[key] = mapping.get(value, value) if isinstance(value, str) else value
            else:
                out[key] = _remap_ev(value, mapping)
        return out
    if isinstance(node, list):
        return [_remap_ev(v, mapping) for v in node]
    return node


_FREE_TEXT = {"quote", "rule", "plain", "text", "why", "note", "name", "label", "aliases", "answer", "recorded",
              "question", "by", "unit", "choices", "do", "asWritten"}


def _remap_refs(node: Any, ids: dict[str, str], key: str | None = None) -> Any:
    """Every reference to a new item, in fields that hold references (not in free text)."""
    if isinstance(node, dict):
        return {k: (v if k in _FREE_TEXT else _remap_refs(v, ids, k)) for k, v in node.items()}
    if isinstance(node, list):
        return [_remap_refs(v, ids, key) for v in node]
    if isinstance(node, str):
        if node in ids:
            return ids[node]
        m = re.match(r"^([^/.\s]+(?::[^/.\s]+)?)([/.].*)$", node)
        if m and m.group(1) in ids:
            return ids[m.group(1)] + m.group(2)
    return node


def _norm(text: Any) -> str:
    return norm_text(str(text or "")).strip()


def merge_field(old: Any, new: Any, where: str, section: str, conflicts: list[dict[str, Any]]) -> dict[str, Any]:
    if not isinstance(old, dict):
        return new
    if not isinstance(new, dict):
        return old
    old_s, new_s = old.get("s"), new.get("s")
    if old_s in ("not_specified", "na", None) and new_s not in ("not_specified", None):
        return {**new, "before": old} if old_s == "na" else new
    if new_s in ("not_specified", None):
        return old
    if _norm(old.get("v")) == _norm(new.get("v")) and old_s == new_s:
        merged = dict(old)
        merged["ev"] = list(dict.fromkeys((old.get("ev") or []) + (new.get("ev") or [])))
        return merged
    merged = dict(old)
    merged.setdefault("also", []).append({**new, "section": section})
    conflicts.append({"where": where, "kept": old.get("v") if old_s == "stated" else old_s,
                      "also": new.get("v") if new_s == "stated" else new_s, "section": section})
    return merged


def _merge_activities(old: list[dict[str, Any]], new: list[dict[str, Any]]) -> list[dict[str, Any]]:
    out = [dict(a) for a in old]
    keys = {(_norm(a.get("name")), _norm(a.get("if"))): i for i, a in enumerate(out)}
    for a in new:
        key = (_norm(a.get("name")), _norm(a.get("if")))
        if key in keys:
            have = out[keys[key]]
            have["conditions"] = list(dict.fromkeys((have.get("conditions") or []) + (a.get("conditions") or [])))
            have["ev"] = list(dict.fromkeys((have.get("ev") or []) + (a.get("ev") or [])))
            if have.get("on") or a.get("on"):
                have["on"] = list(dict.fromkeys((have.get("on") or []) + (a.get("on") or [])))
            for k, v in a.items():
                have.setdefault(k, v)
        else:
            keys[key] = len(out)
            out.append(dict(a))
    return out


def _merge_option(old: dict[str, Any], new: dict[str, Any], where: str, section: str,
                  conflicts: list[dict[str, Any]]) -> dict[str, Any]:
    out = dict(old)
    then = dict(old.get("then") or {})
    for k, v in (new.get("then") or {}).items():
        if k in VISIT_LISTS:
            then[k] = list(dict.fromkeys((then.get(k) or []) + v))
        elif k not in then:
            then[k] = v
        elif then[k] != v:
            conflicts.append({"where": f"{where}.then.{k}", "kept": then[k], "also": v, "section": section})
    out["then"] = then
    for k, v in new.items():
        if k in ("then", "id"):
            continue
        if k in ("requires", "requiresAny", "on", "conditions", "ev"):
            out[k] = list(dict.fromkeys((out.get(k) or []) + (v or [])))
        elif k not in out or out[k] in (None, ""):
            out[k] = v
        elif out[k] != v and k not in ("label",):
            conflicts.append({"where": f"{where}.{k}", "kept": out[k], "also": v, "section": section})
    return out


def _union_json(old: list[Any], new: list[Any]) -> list[Any]:
    """Both lists, in order, each entry once (entries compared as JSON)."""
    seen = {json.dumps(x, sort_keys=True, ensure_ascii=False) for x in old}
    return list(old) + [x for x in new if json.dumps(x, sort_keys=True, ensure_ascii=False) not in seen]


def _merge_on(old: Any, new: Any, where: str, section: str, conflicts: list[dict[str, Any]]) -> dict[str, Any]:
    """A rule's "when" or "for": the items and tests of both; a different text is kept beside and reported."""
    if not isinstance(old, dict) or not old:
        return new
    if not isinstance(new, dict) or not new:
        return old
    out = dict(old)
    for k, v in new.items():
        if k == "on":
            out[k] = list(dict.fromkeys((out.get(k) or []) + (v or [])))
        elif k == "test":
            out[k] = _union_json(out.get(k) or [], v or [])
        elif k not in out or out[k] in (None, ""):
            out[k] = v
        elif _norm(out[k]) != _norm(v):
            out.setdefault("also", []).append({k: v, "section": section})
            conflicts.append({"where": f"{where}.{k}", "kept": out[k], "also": v, "section": section})
    return out


def merge_then(old: Any, new: Any, where: str, section: str, conflicts: list[dict[str, Any]]) -> dict[str, Any]:
    """A rule's "then" or "else": visit lists joined, every effect kept once, "ends" that differs reported."""
    if not isinstance(old, dict) or not old:
        return new
    if not isinstance(new, dict) or not new:
        return old
    out = dict(old)
    for k, v in new.items():
        if k in VISIT_LISTS:
            out[k] = list(dict.fromkeys((out.get(k) or []) + (v or [])))
        elif k == "effects":
            out[k] = _union_json(out.get(k) or [], v or [])
        elif k not in out or out[k] in (None, "", [], {}):
            out[k] = v
        elif out[k] != v:
            conflicts.append({"where": f"{where}.{k}", "kept": out[k], "also": v, "section": section})
    return out


def merge_item(old: dict[str, Any], new: dict[str, Any], kind: str, section: str,
               conflicts: list[dict[str, Any]]) -> dict[str, Any]:
    out = dict(old)
    iid = old.get("id")
    for key, value in new.items():
        if key == "id" or value is None:
            continue
        where = f"{iid}.{key}"
        if key == "ev":
            ev = dict(out.get("ev") or {"primary": None, "supporting": []})
            extra = [e for e in [value.get("primary"), *(value.get("supporting") or [])] if e]
            if not ev.get("primary") and extra:
                ev["primary"], extra = extra[0], extra[1:]
            ev["supporting"] = list(dict.fromkeys((ev.get("supporting") or []) + [e for e in extra if e != ev["primary"]]))
            out["ev"] = ev
        elif key in LISTS:
            out[key] = list(dict.fromkeys((out.get(key) or []) + value))
        elif key == "name" and kind in ("visits", "events") and out.get("name") and _norm(out["name"]) != _norm(value):
            out["aliases"] = list(dict.fromkeys((out.get("aliases") or []) + [value]))
        elif key == "activities":
            out[key] = _merge_activities(out.get(key) or [], value)
        elif key == "table":
            have = out.get(key) or []
            seen = {json.dumps(t, sort_keys=True) for t in have}
            out[key] = have + [t for t in value if json.dumps(t, sort_keys=True) not in seen]
        elif key == "timing" and isinstance(value, dict):
            timing = dict(out.get("timing") or {})
            for part, field in value.items():
                if part == "more":
                    timing["more"] = {**(timing.get("more") or {}), **(field or {})}
                elif part == "amounts":
                    timing["amounts"] = _union_json(timing.get("amounts") or [], field or [])
                else:
                    timing[part] = merge_field(timing.get(part), field, f"{where}.{part}", section, conflicts)
            out["timing"] = timing
        elif kind == "rules" and key in ("when", "for"):
            out[key] = _merge_on(out.get(key), value, where, section, conflicts)
        elif kind == "rules" and key in ("then", "else"):
            out[key] = merge_then(out.get(key), value, where, section, conflicts)
        elif kind == "rules" and key == "exceptions" and isinstance(value, list):
            out[key] = _union_json(out.get(key) or [], value)
        elif isinstance(value, dict) and ("s" in value) and isinstance(out.get(key), dict) and "s" in out[key]:
            out[key] = merge_field(out[key], value, where, section, conflicts)
        elif key == "options":
            options = {o["id"]: o for o in out.get("options") or []}
            for o in value:
                options[o["id"]] = _merge_option(options[o["id"]], o, f"{iid}.{o['id']}", section, conflicts) \
                    if o["id"] in options else o
            out["options"] = list(options.values())
        elif key == "otherwise" and isinstance(value, dict):
            out[key] = _merge_option(out[key], value, f"{iid}.otherwise", section, conflicts) \
                if isinstance(out.get(key), dict) else value
        elif key == "more" and isinstance(value, dict):
            more = dict(out.get("more") or {})
            for k, v in value.items():
                if k in more and more[k] != v:
                    more[k] = [more[k], v] if not isinstance(more[k], list) else more[k] + [v]
                else:
                    more[k] = v
            out["more"] = more
        elif key not in out or out[key] in (None, "", [], {}):
            out[key] = value
        elif out[key] != value:
            if isinstance(out[key], list) and isinstance(value, list):
                out[key] = out[key] + [v for v in value if v not in out[key]]
            elif key not in ("section", "provenance"):
                conflicts.append({"where": where, "kept": out[key], "also": value, "section": section})
    out["sections"] = list(dict.fromkeys((old.get("sections") or []) + [section]))
    return out


def merge_reply(store: dict[str, Any], parsed: dict[str, Any], evidence: dict[str, Any], section: str,
                provenance: str, frame: bool = False) -> dict[str, Any]:
    """Merge one checked reply (its evidence already verified) into the store. Returns what changed."""
    report: dict[str, Any] = {"added": [], "extended": [], "renamed": [], "removed": [], "unplaced": 0, "questions": 0,
                              "excluded": 0, "conventions": []}
    ev_map: dict[str, str] = {}
    for key, ev in evidence.items():
        gid = f"Q{len(store['evidence']) + 1:04d}"
        ev_map[key] = gid
        store["evidence"][gid] = {**ev, "section": section, "provenance": provenance}
    parsed = _remap_ev(parsed, ev_map)
    # New ids: "new:..." always; an id not in the store is accepted as given only by the frame (it numbers the map);
    # later an unknown id is treated as new, so two sections cannot collide on an id they both made up.
    ids: dict[str, str] = {}
    planned: dict[str, list[tuple[dict[str, Any], str]]] = {}
    for kind in KINDS:
        for raw in parsed.get(kind) or []:
            if not isinstance(raw, dict):
                continue
            given = str(raw.get("id") or "")
            if given and given in store[kind]:
                continue
            ok_as_given = frame and re.fullmatch(KINDS[kind] + r"\d{1,4}", given) and given not in ids.values()
            gid = given if ok_as_given else None
            planned.setdefault(kind, []).append((raw, gid or ""))
    for kind, items in planned.items():
        for raw, gid in items:
            given = str(raw.get("id") or "")
            if not gid:
                gid = _next_id(store, kind)
                while gid in ids.values():
                    gid = f"{KINDS[kind]}{int(gid[1:]) + 1:0{WIDTH[kind]}d}"
                if given:
                    ids[given] = gid
                    if not given.startswith("new:"):
                        report["renamed"].append({"given": given, "as": gid})
            store[kind].setdefault(gid, {"id": gid})  # reserve, so the next id moves on
            raw["__gid"] = gid
    parsed = _remap_refs(parsed, ids)
    for kind in KINDS:
        for raw in parsed.get(kind) or []:
            if not isinstance(raw, dict):
                continue
            gid = raw.pop("__gid", None) or str(raw.get("id") or "")
            item = clean_item(kind, {**raw, "id": gid})
            have = store[kind].get(gid)
            if have is None or set(have) == {"id"}:
                store[kind][gid] = {**item, "section": section, "sections": [section], "provenance": provenance}
                report["added"].append(gid)
            else:
                store[kind][gid] = merge_item(have, item, kind, section, store["conflicts"])
                report["extended"].append(gid)
    for raw in parsed.get("unplaced") or []:
        if isinstance(raw, dict):
            store["unplaced"].append({**raw, "conditions": _strings(raw.get("conditions")),
                                      "ev": _strings(raw.get("ev")), "section": section, "provenance": provenance})
            report["unplaced"] += 1
    conventions = parsed.get("conventions")
    for name, value in (conventions.items() if isinstance(conventions, dict) else []):
        new = as_field(value)
        have = store["conventions"].get(str(name))
        store["conventions"][str(name)] = {**new, "section": section} if have is None else \
            merge_field(have, new, f"conventions.{name}", section, store["conflicts"])
        report["conventions"].append(str(name))
    for kind, text_key in (("questions", "question"), ("excluded", "text")):
        for raw in parsed.get(kind) or []:
            note = _clean_note(raw, text_key)
            if note:
                store[kind].append({**note, "section": section, "provenance": provenance})
                report[kind] += 1
    for cid, account in (parsed.get("account") or {}).items():
        if not isinstance(account, dict):
            account = {"none": str(account)}
        have = store["accounts"].setdefault(str(cid), {"items": [], "none": [], "sections": []})
        have["items"] = list(dict.fromkeys(have["items"] + _strings(account.get("items"))))
        if account.get("none"):
            have["none"].append(str(account["none"]))
        have["sections"] = list(dict.fromkeys(have["sections"] + [section]))
    for rm in parsed.get("remove") or []:
        if not isinstance(rm, dict):
            continue
        rid = str(rm.get("id") or "")
        kind = next((k for k, p in KINDS.items() if rid.startswith(p) and rid in store[k]), None)
        if kind:
            store[kind][rid]["removed"] = {"why": rm.get("why"), "section": section}
            store["removed"].append({"id": rid, "why": rm.get("why"), "section": section})
            report["removed"].append(rid)
    for answer in parsed.get("answers") or []:
        if isinstance(answer, dict):
            store["answers"].append({**answer, "section": section})
    store["renamed"] += report["renamed"]
    return report


# ------------------------------------------------------------------------------------------------
# The map in compact form, for the AI

def _v(field: Any) -> Any:
    if not isinstance(field, dict):
        return field
    return field.get("v") if field.get("s") == "stated" else field.get("s")


def map_lines(store: dict[str, Any], only: set[str] | None = None) -> list[str]:
    """One compact JSON line per active item (all, or those in ``only``)."""
    lines: list[str] = []

    def keep(iid: str) -> bool:
        return only is None or iid in only

    for vid, v in sorted(active(store, "visits").items(), key=lambda kv: (_seq(kv[1]), kv[0])):
        if not keep(vid):
            continue
        row = {"id": vid, "name": v.get("name"), "aliases": v.get("aliases"), "label": v.get("label"),
               "seq": v.get("seq"), "forEveryone": v.get("forEveryone"), "entry": v.get("entry"), "end": v.get("end"),
               "timing": {k: _v(f) for k, f in (v.get("timing") or {}).items() if k != "more"} or None,
               "table": v.get("table"), "activities": [activity_short(a) for a in v.get("activities") or []] or None,
               "conditions": v.get("conditions")}
        lines.append("V " + json.dumps({k: x for k, x in row.items() if x not in (None, [], {})}, ensure_ascii=False,
                                       separators=(",", ":")))
    for eid, e in sorted(active(store, "events").items()):
        if keep(eid):
            row = {"id": eid, "name": e.get("name"), "label": e.get("label"), "canHappen": e.get("canHappen"),
                   "conditions": e.get("conditions")}
            lines.append("E " + json.dumps({k: x for k, x in row.items() if x not in (None, [], {})},
                                           ensure_ascii=False, separators=(",", ":")))
    for bid, b in sorted(active(store, "branches").items()):
        if keep(bid):
            row = {"id": bid, "name": b.get("name"), "decided": b.get("decided"), "exclusive": b.get("exclusive"),
                   "options": [{k: o.get(k) for k in ("id", "label", "if", "requires", "then") if o.get(k)}
                               for o in b.get("options") or []],
                   "otherwise": ({k: b["otherwise"].get(k) for k in ("label", "then") if b["otherwise"].get(k)}
                                 if isinstance(b.get("otherwise"), dict) else None)}
            lines.append("B " + json.dumps({k: x for k, x in row.items() if x not in (None, [], {})},
                                           ensure_ascii=False, separators=(",", ":")))
    for lid, link in sorted(active(store, "links").items()):
        if keep(lid):
            row = {"id": lid, "name": link.get("name"), "from": link.get("from"), "to": link.get("to"),
                   "changes": link.get("changes"), "plain": link.get("plain"), "if": link.get("if")}
            lines.append("L " + json.dumps({k: x for k, x in row.items() if x not in (None, [], {})},
                                           ensure_ascii=False, separators=(",", ":")))
    # The rule book's own parts (vi-2); a vi-1 map has none, so its lines are unchanged.
    for iid, i in sorted(active(store, "inputs").items()):
        if keep(iid):
            row = {"id": iid, "name": i.get("name"), "type": i.get("type"), "choices": i.get("choices"),
                   "records": i.get("records"), "decides": i.get("decides"), "when": i.get("when")}
            lines.append("I " + json.dumps({k: x for k, x in row.items() if x not in (None, [], {}, "")},
                                           ensure_ascii=False, separators=(",", ":")))
    for rid, r in sorted(active(store, "rules").items()):
        if keep(rid):
            when = r.get("when") or {}
            row = {"id": rid, "name": r.get("name"), "text": r.get("text"),
                   "when": {k: when[k] for k in ("text", "on") if when.get(k)} or None,
                   "for": (r.get("for") or {}).get("on") or None, "then": then_short(r.get("then")),
                   "else": then_short(r.get("else"))}
            lines.append("R " + json.dumps({k: x for k, x in row.items() if x not in (None, [], {}, "")},
                                           ensure_ascii=False, separators=(",", ":")))
    if only is None and store.get("conventions"):
        lines.append("C " + json.dumps({k: _v(f) for k, f in store["conventions"].items()}, ensure_ascii=False,
                                       separators=(",", ":")))
    return lines


def then_short(then: Any) -> dict[str, Any] | None:
    """A rule's "then"/"else" in short: its visit lists and each effect as "do target"."""
    if not isinstance(then, dict) or not then:
        return None
    out: dict[str, Any] = {k: then[k] for k in (*VISIT_LISTS, "ends") if then.get(k)}
    effects = [" ".join(str(x) for x in (e.get("do"), e.get("target")) if x) or str(e.get("text") or "")[:60]
               for e in then.get("effects") or [] if isinstance(e, dict)]
    if effects:
        out["effects"] = effects
    return out or None


def activity_short(a: dict[str, Any]) -> str:
    """An activity in short: its name, its condition as written and, in the rule book, what decides it."""
    text = str(a.get("name") or "") + (f" (if {a['if']})" if a.get("if") else "")
    return text + (f" [on {', '.join(a['on'])}]" if a.get("on") else "")


def _seq(visit: dict[str, Any]) -> float:
    try:
        return float(visit.get("seq"))  # type: ignore[arg-type]
    except (TypeError, ValueError):
        return float("inf")


def home_section(item: dict[str, Any], evidence: dict[str, Any], page_sections: dict[int, str]) -> str | None:
    """The section an item belongs to for review: the first section that stated it, or, for an item only the frame
    stated, the section holding the page of its primary quotation."""
    for s in item.get("sections") or [item.get("section")]:
        if s and s != "frame":
            return s
    ev = item.get("ev") or {}
    primary = ev.get("primary") if isinstance(ev, dict) else None
    page = (evidence.get(primary) or {}).get("page") if primary else None
    return page_sections.get(page) if isinstance(page, int) else None
