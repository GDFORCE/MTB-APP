"""Stable ids for every action, branch and exception of a Condition Inventory, and the groups of related
conditions that are generated together (program only).

Ids, in inventory order:
  C###.A##        an action
  C###.B##        an alternative (branch); its actions C###.B##.A##
  C###.X##        an exception
  C###            a condition with none of the above (it still needs a disposition)
A condition merged as a duplicate (``mergedInto``) keeps its ids; they are disposed as "same_as" by the program.
"""

from __future__ import annotations

from dataclasses import dataclass, field
import hashlib
import json
import re
from typing import Any

from ..checks import normalize


def items(inventory: dict[str, Any]) -> dict[str, dict[str, Any]]:
    out: dict[str, dict[str, Any]] = {}
    for cid, c in inventory["conditions"].items():
        base = {"condition": cid, "section": c.get("section"), "mergedInto": c.get("mergedInto")}
        before = len(out)
        for i, a in enumerate(c.get("actions") or [], start=1):
            out[f"{cid}.A{i:02d}"] = {**base, "kind": "action", **_action(a)}
        for j, alt in enumerate(c.get("alternatives") or [], start=1):
            bid = f"{cid}.B{j:02d}"
            out[bid] = {**base, "kind": "branch", "text": alt.get("when"), "ev": list(alt.get("ev") or [])}
            for i, a in enumerate(alt.get("actions") or [], start=1):
                out[f"{bid}.A{i:02d}"] = {**base, "kind": "branch_action", "branch": bid, **_action(a)}
        for k, x in enumerate(c.get("exceptions") or [], start=1):
            out[f"{cid}.X{k:02d}"] = {**base, "kind": "exception", "text": x.get("text"), "ev": list(x.get("ev") or [])}
        if len(out) == before:
            out[cid] = {**base, "kind": "condition", "text": c.get("title"),
                        "ev": [e for e in [(c.get("ev") or {}).get("primary")] if e]}
    return out


def _action(a: dict[str, Any]) -> dict[str, Any]:
    return {"text": a.get("text"), "action": a.get("kind"), "modality": a.get("modality"), "role": a.get("role"),
            "timing": a.get("timing"),
            "visits": a.get("visits") or [], "activities": a.get("activities") or [], "ev": list(a.get("ev") or [])}


def fingerprint(inventory: dict[str, Any]) -> str:
    """Changes when any condition, action, branch or exception changes, so ids are never reused silently."""
    stable = {cid: {k: c.get(k) for k in ("title", "actions", "alternatives", "exceptions", "mergedInto")}
              for cid, c in inventory["conditions"].items()}
    return hashlib.sha256(json.dumps(stable, ensure_ascii=False, sort_keys=True).encode()).hexdigest()


# --------------------------------------------------------------------------------------------
# Groups

@dataclass
class Group:
    id: str
    section: str
    conditions: list[str]
    context: list[str] = field(default_factory=list)  # linked conditions in other groups, read only

    def as_dict(self) -> dict[str, Any]:
        return {"id": self.id, "section": self.section, "conditions": self.conditions, "context": self.context}


def _words(text: str) -> set[str]:
    return set(re.findall(r"\w+", normalize(text or "")))


def _shares_passage(a: dict[str, Any], b: dict[str, Any], evidence: dict[str, Any]) -> bool:
    def cited(c):
        ev = c.get("ev") or {}
        return [evidence[e] for e in [ev.get("primary"), *(ev.get("supporting") or [])] if e in evidence]
    for x in cited(a):
        for y in cited(b):
            if x.get("page") == y.get("page"):
                wx, wy = _words(x.get("quote", "")), _words(y.get("quote", ""))
                if wx and wy and len(wx & wy) / min(len(wx), len(wy)) >= 0.6:
                    return True
    return False


def groups(inventory: dict[str, Any], target: int = 15, hard_max: int = 25, min_size: int = 6) -> list[Group]:
    """Consecutive conditions of one section, closed at about ``target``; a condition linked to (or sharing a
    passage with) one already in the group may still join up to ``hard_max``, so related requirements stay
    together, and a remainder smaller than ``min_size`` joins the group before it in the same section.
    Conditions merged as duplicates are left out (disposed by the program)."""
    conditions = inventory["conditions"]
    evidence = inventory.get("evidence") or {}
    linked: dict[str, set[str]] = {}
    for link in inventory.get("links") or []:
        a, b = link.get("a"), link.get("b")
        if a in conditions and b in conditions:
            linked.setdefault(a, set()).add(b)
            linked.setdefault(b, set()).add(a)
    out: list[Group] = []
    current: list[str] = []
    section = None

    def close():
        if not current:
            return
        previous = out[-1] if out else None
        if (previous and previous.section == (section or "") and len(current) < min_size
                and len(previous.conditions) + len(current) <= hard_max):
            previous.conditions.extend(current)  # a small remainder stays with the rest of its section
        else:
            out.append(Group(f"G{len(out) + 1:02d}", section or "", list(current)))

    # Section order first (conditions added by a review come last in the inventory but belong to their section).
    order = {s.get("id"): n for n, s in enumerate(inventory.get("sections") or []) if isinstance(s, dict)}
    position = {cid: n for n, cid in enumerate(conditions)}
    ordered = sorted(conditions, key=lambda cid: (order.get(conditions[cid].get("section"), len(order)), position[cid]))
    for cid in ordered:
        c = conditions[cid]
        if c.get("mergedInto"):
            continue
        related = any(other in current for other in linked.get(cid, set())) or any(
            _shares_passage(c, conditions[other], evidence) for other in current[-5:])
        if current and (c.get("section") != section or len(current) >= hard_max
                        or (len(current) >= target and not related)):
            close()
            current = []
        section = c.get("section")
        current.append(cid)
    close()
    where = {cid: g.id for g in out for cid in g.conditions}
    for g in out:
        g.context = sorted({other for cid in g.conditions for other in linked.get(cid, set())
                            if other in where and where[other] != g.id})
    return out
