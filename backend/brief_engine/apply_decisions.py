"""Make the brief JSON agree with the reviewer's answers.

The LLM proposes targeted edits (schema.Edits); this code applies them, one at a time, keeping only
edits that leave a valid Brief and point at things that exist. Nothing else in the brief changes.
Every applied/rejected edit is logged (handoff/applied_decisions.json) so you can see what moved.
"""
from __future__ import annotations

import copy
import json
import re

from pydantic import ValidationError

from schema import Brief, Edit

_SEG = re.compile(r"([A-Za-z_]\w*)(\[[^\]]*\])?")


def _select(lst: list, sel: str):
    """'[id=V2]' / '[activity=x,variant=y]' / '[3]' -> (index, element); '[+]' -> ('+', None)."""
    sel = sel[1:-1].strip()
    if sel == "+":
        return "+", None
    if sel.isdigit():
        i = int(sel)
        return (i, lst[i]) if i < len(lst) else (None, None)
    conds = dict(c.split("=", 1) for c in sel.split(",") if "=" in c)
    for i, el in enumerate(lst):
        if isinstance(el, dict) and all(str(el.get(k.strip())) == v.strip() for k, v in conds.items()):
            return i, el
    return None, None


def apply_edit(data: dict, edit: Edit) -> None:
    """Apply one edit in place. Raises ValueError if the path doesn't exist."""
    value = json.loads(edit.value_json)
    segs = _SEG.findall(edit.path)
    if not segs or "".join(k + (s or "") for k, s in segs).replace(".", "") != edit.path.replace(".", ""):
        raise ValueError(f"bad path {edit.path!r}")
    cur = data
    for n, (key, sel) in enumerate(segs):
        last = n == len(segs) - 1
        if not isinstance(cur, dict) or key not in cur:
            raise ValueError(f"{edit.path}: no field {key!r}")
        if not sel:
            if last:
                cur[key] = value
                return
            cur = cur[key]
            continue
        lst = cur[key]
        if not isinstance(lst, list):
            raise ValueError(f"{edit.path}: {key} is not a list")
        i, el = _select(lst, sel)
        if i == "+":
            if not last:
                raise ValueError(f"{edit.path}: [+] must be last")
            lst.append(value)
            return
        if i is None:
            raise ValueError(f"{edit.path}: nothing matches {sel}")
        if last:
            if value is None:
                lst.pop(i)
            else:
                lst[i] = value
            return
        cur = el


def apply_all(brief: Brief, edits: list[Edit], guard=None) -> tuple[Brief, list[dict]]:
    """Apply edits one by one; an edit that breaks the path or the schema is skipped and logged.
    guard(edit) -> reason string to reject an edit before trying it (None = allowed)."""
    data = brief.model_dump()
    log = []
    for e in edits:
        why = guard(e) if guard else None
        if why:
            log.append({"decision": e.decision, "path": e.path, "status": "rejected", "why": why})
            continue
        trial = copy.deepcopy(data)
        try:
            apply_edit(trial, e)
            Brief.model_validate(trial)
        except (ValueError, KeyError, ValidationError, json.JSONDecodeError) as err:
            log.append({"decision": e.decision, "path": e.path, "status": "rejected",
                        "why": str(err).splitlines()[0][:200]})
            continue
        data = trial
        log.append({"decision": e.decision, "path": e.path, "status": "applied",
                    "value": e.value_json[:300], "reason": e.reason})
    return Brief.model_validate(data), log
