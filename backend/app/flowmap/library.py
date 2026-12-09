"""The piece library: keyword creation steps 1 and 2 (reuse, and combine).

A **combined piece** is a named template built only from existing keywords:
`{id, version, kind: "COMBINED", meaning, params, template, source, approvedBy, usedBy}`. Inside the template,
`{"$param": "name"}` marks where an argument goes.

A map uses a piece anywhere it could write the expanded JSON: `{"kind": "USE", "piece": "ID@version", "args": {...}}`.
Inside a list, a template that is itself a list is spliced in.

**Where pieces come from:**
- the shared library (`library/*.json`, reviewed once and reused by every protocol);
- the map's own `pieces`, which are created for this protocol and reviewed with its map.

`expand` replaces every use before the map is checked or followed. Each expanded item keeps `fromPiece`, so the
flowchart can show where it came from. Nothing in a piece is code: it is only a shorthand for keywords that are
already tested.
"""

from __future__ import annotations

import copy
import json
from pathlib import Path
from typing import Any

from .participation import add_builtins

LIBRARY_DIR = Path(__file__).resolve().parent / "library"
MAX_DEPTH = 10


def load_library(path: Path = LIBRARY_DIR) -> dict[str, dict]:
    pieces: dict[str, dict] = {}
    for file in sorted(path.glob("*.json")):
        piece = json.loads(file.read_text(encoding="utf-8"))
        pieces[f"{piece['id']}@{piece.get('version', 1)}"] = piece
    return pieces


def _substitute(node: Any, args: dict, missing: set[str]) -> Any:
    if isinstance(node, dict):
        if set(node) == {"$param"}:
            name = node["$param"]
            if name not in args:
                missing.add(name)
                return None
            return copy.deepcopy(args[name])
        return {k: _substitute(v, args, missing) for k, v in node.items()}
    if isinstance(node, list):
        return [_substitute(v, args, missing) for v in node]
    return node


def expand(fmap: dict, library: dict[str, dict] | None = None) -> tuple[dict, list[dict]]:
    """(the map with every USE replaced, problems). The original map is not changed."""
    pieces = dict(load_library() if library is None else library)
    for piece in fmap.get("pieces", []):
        pieces[f"{piece['id']}@{piece.get('version', 1)}"] = piece
    problems: list[dict] = []

    def use(node: dict, where: str, depth: int) -> Any:
        ref = str(node.get("piece"))
        piece = pieces.get(ref)
        if piece is None:
            problems.append({"code": "unknown_piece", "where": where, "message": f"No library piece {ref!r}."})
            return node
        if depth >= MAX_DEPTH:
            problems.append({"code": "piece_too_deep", "where": where, "message": "Pieces nest more than 10 deep."})
            return node
        args = node.get("args") or {}
        declared = piece.get("params") or {}
        missing = {name for name, spec in declared.items() if (spec or {}).get("required", True) and name not in args}
        result = _substitute(copy.deepcopy(piece.get("template")), args, missing)
        for name in sorted(missing):
            problems.append({"code": "missing_piece_argument", "where": where,
                             "message": f"Piece {ref} needs the argument {name!r}."})
        for extra in sorted(set(args) - set(declared)):
            problems.append({"code": "unknown_piece_argument", "where": where,
                             "message": f"Piece {ref} has no argument {extra!r}."})
        result = walk(result, where, depth + 1)
        if isinstance(result, dict):
            result.setdefault("fromPiece", ref)
        elif isinstance(result, list):
            for item in result:
                if isinstance(item, dict):
                    item.setdefault("fromPiece", ref)
        return result

    def walk(node: Any, where: str, depth: int) -> Any:
        if isinstance(node, dict):
            if node.get("kind") == "USE":
                return use(node, where, depth)
            return {k: walk(v, f"{where}.{k}", depth) for k, v in node.items()}
        if isinstance(node, list):
            out: list[Any] = []
            for i, item in enumerate(node):
                value = walk(item, f"{where}[{i}]", depth)
                if isinstance(item, dict) and item.get("kind") == "USE" and isinstance(value, list):
                    out.extend(value)
                else:
                    out.append(value)
            return out
        return node

    body = {k: v for k, v in fmap.items() if k != "pieces"}
    expanded = walk(copy.deepcopy(body), "map", 0)
    if fmap.get("pieces"):
        expanded["pieces"] = copy.deepcopy(fmap["pieces"])
    if isinstance(expanded.get("arrows"), list):
        expanded["arrows"] = expand_branches(expanded["arrows"], problems)
    add_builtins(expanded)  # the end of participation, which every map has (participation.py)
    return expanded, problems


def expand_branches(arrows: list[Any], problems: list[dict]) -> list[Any]:
    """A BRANCH arrow is one fork with several cases: `{"kind": "BRANCH", "id", "from", "condition"?,
    "branches": [{"id", "condition", "then": <an arrow without from>, "source"?}], "otherwise"?: <an arrow>}`.

    It becomes one ordinary arrow per case, fired from the same input with the fork's condition AND the case's, plus
    an `otherwise` arrow when none of the cases holds. Each keeps `branchOf`, so the flowchart and the traceability
    can still show the fork. Before this, a BRANCH passed the checker and the follower did nothing with it."""
    out: list[Any] = []
    for arrow in arrows:
        if not (isinstance(arrow, dict) and arrow.get("kind") == "BRANCH"):
            out.append(arrow)
            continue
        aid = str(arrow.get("id") or "branch")
        cases = arrow.get("branches")
        if not isinstance(cases, list) or not cases or not all(isinstance(c, dict) for c in cases):
            problems.append({"code": "branch_without_cases", "where": f"arrows.{aid}",
                             "message": "A BRANCH needs 'branches': [{id, condition, then: {kind, to, ...}}], one per "
                                        "case, and 'otherwise' when the protocol says what happens in the other "
                                        "cases."})
            continue
        shared = arrow.get("condition")
        conditions = []
        for i, case in enumerate(cases, 1):
            then = case.get("then")
            cond = case.get("condition")
            if not isinstance(then, dict) or not then.get("kind") or cond is None:
                problems.append({"code": "branch_case_incomplete", "where": f"arrows.{aid}.branches[{i - 1}]",
                                 "message": "Each case needs its 'condition' and 'then' (the change it makes: an "
                                            "arrow such as ADD, STOP or SWITCH, without 'from')."})
                continue
            conditions.append(cond)
            out.append(_branch_arrow(arrow, then, f"{aid}__{case.get('id') or i}",
                                     cond if shared is None else {"kind": "ALL", "of": [shared, cond]},
                                     case.get("source")))
        otherwise = arrow.get("otherwise")
        if isinstance(otherwise, dict) and otherwise.get("kind") and conditions:
            rest = {"kind": "NOT", "of": {"kind": "ANY", "of": conditions}}
            out.append(_branch_arrow(arrow, otherwise, f"{aid}__otherwise",
                                     rest if shared is None else {"kind": "ALL", "of": [shared, rest]},
                                     otherwise.get("source")))
    return out


def _branch_arrow(fork: dict, then: dict, aid: str, condition: dict, source: Any) -> dict:
    arrow = {k: copy.deepcopy(v) for k, v in then.items() if k not in ("from", "condition", "id")}
    arrow.update({"id": aid, "from": copy.deepcopy(fork.get("from")), "condition": copy.deepcopy(condition),
                  "branchOf": fork.get("id"), "source": copy.deepcopy(source or fork.get("source"))})
    for key in ("needsApproval", "once", "origin", "confirmed", "fromPiece"):
        if key in fork and key not in arrow:
            arrow[key] = copy.deepcopy(fork[key])
    return arrow
