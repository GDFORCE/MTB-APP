"""Score a Protocol Condition Inventory against a reference requirement set (program part of the evaluation).

python scripts/condition_inventory_score.py <reference.json> <inventory.json> [--baseline-v3 <protocol.v3.json>]
    [--out <folder>]

Matching is by evidence, never by wording alone: a reference requirement is matched by an inventory condition
whose verified quotation overlaps one of the requirement's quotations on the same page (at least 60% of the
shorter quotation's words). "primary" means the overlap is the condition's main quotation; "supporting" means
only a supporting or action quotation overlaps. Everything the program decides is listed in an adjudication
sheet so a person can confirm or overrule it (trigger and action agreement need judgement).

Metrics:
  requirement recall    share of reference requirements matched (primary; primary or supporting)
  action completeness   share of reference actions found among the matched conditions' actions (word overlap
                        >= 50% of the reference action's content words, modality reported)
  relationships         share of reference relationships whose two passages are connected in the inventory: one
                        condition cites both, or two conditions citing them are linked
  possible merges       a single condition matched (as primary) by two or more reference requirements
  source accuracy       share of inventory quotations verified on their page, and how many needed a page fix
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys

sys.path.insert(0, str(Path(__file__).resolve().parents[1]))
from app.protocol_v3.checks import normalize  # noqa: E402

VERIFIED = {"exact", "part_corrected", "page_corrected", "split"}
STOP = set("a an the of to and or for in on at by with be is are will be if as any all that this from their they its "
           "it than then not no may must should study subject subjects participant participants".split())


def words(text: str) -> set[str]:
    return set(re.findall(r"\w+", normalize(text or "")))


def overlap(a: str, b: str) -> float:
    x, y = words(a), words(b)
    return len(x & y) / min(len(x), len(y)) if x and y else 0.0


def content(text: str) -> set[str]:
    return {w for w in words(text) if w not in STOP and len(w) > 2}


def condition_evidence(condition: dict, evidence: dict) -> tuple[list[dict], list[dict]]:
    """(primary evidence, other evidence) with verified checks only."""
    def ok(eid):
        ev = evidence.get(eid)
        return ev if ev and (ev.get("check") or {}).get("state") in VERIFIED else None

    primary = [e for e in [ok((condition.get("ev") or {}).get("primary"))] if e]
    others = []
    ids = list((condition.get("ev") or {}).get("supporting") or [])
    for key in ("actions", "alternatives", "exceptions", "related"):
        for item in condition.get(key) or []:
            ids += item.get("ev") or []
            for action in item.get("actions") or []:
                ids += action.get("ev") or []
    for name in ("trigger", "population", "period", "criteria", "timing"):
        ids += (condition.get(name) or {}).get("ev") or []
    others = [e for e in (ok(i) for i in dict.fromkeys(ids)) if e]
    return primary, others


def actions_of(condition: dict) -> list[dict]:
    out = list(condition.get("actions") or [])
    for alt in condition.get("alternatives") or []:
        out += alt.get("actions") or []
    return out


def score(reference: dict, conditions: dict, evidence: dict, links: list[dict], label: str) -> dict:
    ev_cache = {cid: condition_evidence(c, evidence) for cid, c in conditions.items()}

    def matches(quote: dict) -> tuple[list[str], list[str]]:
        prim, supp = [], []
        for cid, (p, o) in ev_cache.items():
            if any(e.get("page") == quote["page"] and overlap(e.get("quote", ""), quote["quote"]) >= 0.6 for e in p):
                prim.append(cid)
            elif any(e.get("page") == quote["page"] and overlap(e.get("quote", ""), quote["quote"]) >= 0.6 for e in o):
                supp.append(cid)
        return prim, supp

    rows = []
    primary_of: dict[str, list[str]] = {}
    for req in reference["requirements"]:
        prim, supp = set(), set()
        for q in req["quotes"]:
            p, s = matches(q)
            prim |= set(p)
            supp |= set(s)
        supp -= prim
        matched = sorted(prim) or sorted(supp)
        found_actions = []
        for action in req["actions"]:
            want = content(action["text"])
            best = None
            for cid in matched:
                for a in actions_of(conditions[cid]):
                    got = content(a.get("text", "")) | content(" ".join(a.get("activities") or []))
                    share = len(want & got) / len(want) if want else 0
                    if share >= 0.5 and (best is None or share > best[0]):
                        best = (share, cid, a.get("text"), a.get("modality"))
            found_actions.append({"reference": action, "found": best is not None,
                                  "match": None if best is None else {"condition": best[1], "text": best[2],
                                                                     "modality": best[3],
                                                                     "modalityAgrees": best[3] == action["modality"]}})
        for cid in prim:
            primary_of.setdefault(cid, []).append(req["id"])
        # The single best-fitting condition: highest similarity (Jaccard) between its main quotation and a
        # reference quotation, so a condition quoting two adjacent sentences fits the one it is about best.
        best_fit, best_score = None, -1.0
        for cid in prim:
            for e in ev_cache[cid][0]:
                for q in req["quotes"]:
                    if e.get("page") == q["page"]:
                        x, y = words(e.get("quote", "")), words(q["quote"])
                        score_ = len(x & y) / len(x | y) if x | y else 0
                        if score_ > best_score:
                            best_fit, best_score = cid, score_
        rows.append({"id": req["id"], "title": req["title"], "cases": req["cases"],
                     "status": "primary" if prim else ("supporting" if supp else "missing"),
                     "primary": sorted(prim), "supporting": sorted(supp), "bestFit": best_fit,
                     "actions": found_actions})

    linked = {(l.get("a"), l.get("b")) for l in links} | {(l.get("b"), l.get("a")) for l in links}
    for cid, c in conditions.items():
        if c.get("mergedInto"):
            linked |= {(cid, c["mergedInto"]), (c["mergedInto"], cid)}
    rel_rows = []
    for rel in reference["relationships"]:
        pa, sa = matches(rel["a"])
        pb, sb = matches(rel["b"])
        a_ids, b_ids = set(pa) | set(sa), set(pb) | set(sb)
        same = sorted(a_ids & b_ids)
        pairs = sorted({(x, y) for x in a_ids for y in b_ids if (x, y) in linked})
        rel_rows.append({"id": rel["id"], "note": rel["note"], "connected": bool(same or pairs),
                         "sameCondition": same, "linkedPairs": [list(p) for p in pairs],
                         "aCited": sorted(a_ids), "bCited": sorted(b_ids)})

    n = len(rows)
    actions_total = sum(len(r["actions"]) for r in rows)
    actions_found = sum(1 for r in rows for a in r["actions"] if a["found"])
    modality_agree = sum(1 for r in rows for a in r["actions"] if a["found"] and a["match"]["modalityAgrees"])
    # A merge: two reference requirements whose best-fitting condition is the same one (neither has its own).
    best = {r["id"]: r["bestFit"] for r in rows if r.get("bestFit")}
    merges: dict[str, list[str]] = {}
    for rid, cid in best.items():
        twins = sorted(other for other, c in best.items() if other != rid and c == cid)
        if twins:
            merges[rid] = twins + [f"in {cid}"]
    duplication = [len(r["primary"]) for r in rows if r["primary"]]
    return {
        "label": label,
        "conditions": len(conditions),
        "requirements": n,
        "recallPrimary": round(sum(r["status"] == "primary" for r in rows) / n, 3),
        "recallAny": round(sum(r["status"] != "missing" for r in rows) / n, 3),
        "missing": [r["id"] for r in rows if r["status"] == "missing"],
        "supportingOnly": [r["id"] for r in rows if r["status"] == "supporting"],
        "actionCompleteness": round(actions_found / actions_total, 3) if actions_total else None,
        "actionsFound": f"{actions_found}/{actions_total}",
        "modalityAgreesWhereFound": f"{modality_agree}/{actions_found}",
        "relationshipsConnected": f"{sum(r['connected'] for r in rel_rows)}/{len(rel_rows)}",
        "relationshipAccuracy": round(sum(r["connected"] for r in rel_rows) / len(rel_rows), 3) if rel_rows else None,
        "possibleMerges": merges,
        "conditionsPerMatchedRequirement": round(sum(duplication) / len(duplication), 2) if duplication else None,
        "requirementsWithSeveralConditions": sum(1 for d in duplication if d > 1),
        "rows": rows, "relationships": rel_rows,
    }


def source_accuracy(evidence: dict) -> dict:
    states: dict[str, int] = {}
    for ev in evidence.values():
        state = (ev.get("check") or {}).get("state", "unchecked")
        states[state] = states.get(state, 0) + 1
    total = sum(states.values())
    verified = sum(v for k, v in states.items() if k in VERIFIED)
    return {"quotations": total, "verified": verified, "share": round(verified / total, 3) if total else None,
            "states": states}


def baseline_from_v3(path: Path) -> tuple[dict, dict, list]:
    """The earlier v3 definition's rules (and conditional activities), shaped like inventory conditions."""
    doc = json.loads(path.read_text(encoding="utf-8"))
    evidence = {k: {"page": v.get("page"), "quote": v.get("quote"), "check": {"state": "exact"}}
                for k, v in (doc.get("evidence") or {}).items()}
    conditions = {}
    for rid, rule in (doc.get("rules") or {}).items():
        source = rule.get("source") or []
        actions = [{"text": f"{a.get('kind', '')} {json.dumps(a.get('target') or a.get('activity') or a.get('fact') or '')}",
                    "modality": "unstated"} for a in rule.get("actions") or []]
        conditions[rid] = {"title": rule.get("label") or rid, "actions": actions,
                           "ev": {"primary": source[0] if source else None, "supporting": source[1:]}}
    return conditions, evidence, []


def sheet(result: dict, conditions: dict, evidence: dict) -> str:
    lines = [f"# Adjudication sheet: {result['label']}", "",
             "Program matches by evidence overlap. Confirm or overrule each row (trigger and actions must agree).", ""]
    for r in result["rows"]:
        lines.append(f"## {r['id']} {r['title']} — {r['status']} (cases {r['cases']})")
        for cid in r["primary"] + r["supporting"]:
            c = conditions[cid]
            acts = "; ".join(f"{a.get('modality')}: {a.get('text')}" for a in actions_of(c))
            lines.append(f"- {cid} [{'primary' if cid in r['primary'] else 'supporting'}] {c.get('title')} | "
                         f"when: {(c.get('trigger') or {}).get('v', '')} | {acts}")
        for a in r["actions"]:
            mark = "found" if a["found"] else "MISSING"
            extra = f" -> {a['match']['condition']}: {a['match']['modality']} {a['match']['text']}" if a["found"] else ""
            lines.append(f"  - action ({a['reference']['modality']}) {a['reference']['text']}: {mark}{extra}")
        lines.append("")
    lines.append("## Relationships")
    for x in result["relationships"]:
        lines.append(f"- {x['id']} {'connected' if x['connected'] else 'NOT connected'}: {x['note']} "
                     f"(same condition {x['sameCondition']}, linked {x['linkedPairs']}, a cited by {x['aCited']}, b by {x['bCited']})")
    return "\n".join(lines) + "\n"


def main(argv=None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("reference", type=Path)
    parser.add_argument("inventory", type=Path)
    parser.add_argument("--baseline-v3", type=Path)
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    reference = json.loads(args.reference.read_text(encoding="utf-8"))
    inventory = json.loads(args.inventory.read_text(encoding="utf-8"))
    out = args.out or args.inventory.parent / "evaluation"
    out.mkdir(parents=True, exist_ok=True)
    results = {}
    conditions = inventory["conditions"]
    results["inventory"] = score(reference, conditions, inventory["evidence"], inventory.get("links") or [], "inventory")
    results["inventory"]["sourceAccuracy"] = source_accuracy(inventory["evidence"])
    results["inventory"]["reviewAddedMatches"] = sorted(
        r["id"] for r in results["inventory"]["rows"]
        if r["primary"] and all(conditions[c].get("provenance") == "review" for c in r["primary"]))
    (out / "adjudication-inventory.md").write_text(sheet(results["inventory"], conditions, inventory["evidence"]),
                                                   encoding="utf-8")
    if args.baseline_v3:
        b_conditions, b_evidence, b_links = baseline_from_v3(args.baseline_v3)
        results["baseline"] = score(reference, b_conditions, b_evidence, b_links, "baseline v3 rules")
        (out / "adjudication-baseline.md").write_text(sheet(results["baseline"], b_conditions, b_evidence), encoding="utf-8")
    (out / "scores.json").write_text(json.dumps(results, ensure_ascii=False, indent=1), encoding="utf-8")
    for key, r in results.items():
        print(f"{key}: conditions {r['conditions']}; recall primary {r['recallPrimary']}, any {r['recallAny']}; "
              f"actions {r['actionsFound']} ({r['actionCompleteness']}), modality agrees {r['modalityAgreesWhereFound']}; "
              f"relationships {r['relationshipsConnected']}; merged requirements {sorted(r['possibleMerges'])}; "
              f"conditions per matched requirement {r['conditionsPerMatchedRequirement']}; "
              f"missing {r['missing']}")
        if "sourceAccuracy" in r:
            print(f"  source accuracy {r['sourceAccuracy']}")
    print(f"Wrote {out}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
