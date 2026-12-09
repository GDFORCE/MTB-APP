"""Score a visits-and-paths map (step 2b) against an answer key: the program part of the step-2 test.

python scripts/visit_path_score.py <key.json> <visits.json> [--map <overrides.json>] [--out <folder>]
    [--conditions <inventory.json> --condition-key <condition reference.json>]

Matching uses evidence first, like the condition scorer: an output item whose quotation overlaps a key item's
quotation on the same page (at least 60% of the shorter quotation's words) is that item. Names help, and numbers in
a name must agree ("Month 1" never matches "Month 12"). Every match is listed in the adjudication sheet so a person
can confirm or overrule it; ``--map`` takes {"KV01": ["V01"], ...} to overrule.

What is measured:
  visits          key visits found (scheduled ones and event-triggered ones apart); for each: counted from the right
                  visit or event, key activities found among its activities, no invented window
  events          key events found (by evidence or name)
  branches        point branches found with their options; overlays found (any branch whose options say the same)
  links           each key relationship shown in the output: by a link, a visit's "counted from", a branch option or
                  an activity condition (how it can show depends on the relationship)
  paths           each key path matched by an output path with the same visits (exact), or close (1-2 differences)
  conflicts       key conflicts the output flags (a conflict, an unresolved field, an unplaced finding, a problem)
  not stated      what the protocol does not state must not be given a value (e.g. a visit window)
  conditions      with --conditions and --condition-key, the condition list is scored by condition_inventory_score
"""

from __future__ import annotations

import argparse
import json
from pathlib import Path
import re
import sys
from typing import Any

BACKEND = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(BACKEND))

from app.protocol_v3.checks import normalize as norm_text  # noqa: E402

STOP = {"the", "a", "an", "of", "and", "or", "to", "at", "in", "on", "for", "with", "by", "visit", "visits", "study",
        "subject", "subjects", "participant", "participants", "s"}


def _singular(w: str) -> str:
    if len(w) > 4 and w.endswith("ies"):
        return w[:-3] + "y"
    if len(w) > 3 and w.endswith("s") and not w.endswith("ss"):
        return w[:-1]
    return w


def words(text: Any) -> set[str]:
    return {_singular(w) for w in re.findall(r"[a-z0-9]+", norm_text(str(text or ""))) if w not in STOP}


def numbers(text: Any) -> set[float]:
    return {float(n) for n in re.findall(r"\d+(?:\.\d+)?", str(text or ""))}


def quote_overlap(a: str, b: str) -> float:
    x, y = words(a), words(b)
    return len(x & y) / min(len(x), len(y)) if x and y else 0.0


def active(out: dict[str, Any], kind: str) -> dict[str, Any]:
    return {k: v for k, v in (out.get(kind) or {}).items() if not v.get("removed")}


def item_evidence(item: dict[str, Any]) -> list[str]:
    """Every evidence id anywhere on an item (its own, its fields', its activities' and options')."""
    found: list[str] = []

    def walk(node: Any) -> None:
        if isinstance(node, dict):
            for key, value in node.items():
                if key == "ev":
                    if isinstance(value, dict):
                        found.extend(v for v in [value.get("primary"), *(value.get("supporting") or [])] if v)
                    elif isinstance(value, list):
                        found.extend(v for v in value if isinstance(v, str))
                else:
                    walk(value)
        elif isinstance(node, list):
            for value in node:
                walk(value)

    walk(item)
    return found


def evidence_hit(key_item: dict[str, Any], out_item: dict[str, Any], evidence: dict[str, Any]) -> bool:
    for eid in item_evidence(out_item):
        ev = evidence.get(eid) or {}
        if ev.get("page") == key_item.get("page") and quote_overlap(ev.get("quote", ""), key_item.get("quote", "")) >= 0.6:
            return True
    return False


def name_score(key_names: list[str], key_numbers: list[float], out_item: dict[str, Any]) -> float:
    """0..1.5: word overlap of the best name pair, plus 0.5 when the numbers agree; -1 when they disagree."""
    names = [out_item.get("name")] + list(out_item.get("aliases") or [])
    best = 0.0
    for kn in key_names:
        kw, knum = words(re.sub(r"\d+(?:\.\d+)?", " ", kn)), numbers(kn)
        for on in names:
            ow, onum = words(re.sub(r"\d+(?:\.\d+)?", " ", on or "")), numbers(on)
            if knum and onum and not (knum & onum):
                continue
            if onum and key_numbers and not (onum & set(key_numbers)):
                continue
            sim = len(kw & ow) / max(1, min(len(kw), len(ow))) if kw and ow else 0.0
            if knum and onum and knum & onum:
                sim += 0.5
            best = max(best, sim)
    out_numbers = set().union(*(numbers(n) for n in names if n)) if names else set()
    if key_numbers and out_numbers and not (out_numbers & set(key_numbers)):
        return -1.0
    return best


class Scorer:
    def __init__(self, key: dict[str, Any], out: dict[str, Any], overrides: dict[str, list[str]] | None = None):
        self.key, self.out = key, out
        self.evidence = out.get("evidence") or {}
        self.visits, self.events = active(out, "visits"), active(out, "events")
        self.branches, self.links = active(out, "branches"), active(out, "links")
        self.overrides = overrides or {}
        self.map: dict[str, list[str]] = {}
        self.how: dict[str, str] = {}

    # ---------------------------------------------------------------------------------------------
    def match(self, kind: str, key_items: list[dict[str, Any]], pool: dict[str, Any]) -> None:
        for k in key_items:
            if k["id"] in self.overrides:
                self.map[k["id"]] = [i for i in self.overrides[k["id"]] if i in pool]
                self.how[k["id"]] = "override"
                continue
            scored = []
            for oid, item in pool.items():
                hit = evidence_hit(k, item, self.evidence)
                name = name_score(k.get("names") or [], k.get("numbers") or [], item)
                if name < 0:
                    continue
                scored.append((2.0 * hit + name, hit, name, oid))
            scored.sort(reverse=True)
            if k.get("occurrences"):  # one key visit standing for several dated ones
                chosen = [s for s in scored if s[0] >= 1.0]
            else:
                chosen = scored[:1] if scored and scored[0][0] >= 1.0 else []
            self.map[k["id"]] = [s[3] for s in chosen]
            self.how[k["id"]] = ("evidence" if chosen and chosen[0][1] else "name") if chosen else "not found"

    def mapped(self, ref: Any) -> set[str]:
        refs = ref if isinstance(ref, list) else [ref]
        out: set[str] = set()
        for r in refs:
            out |= set(self.map.get(str(r), []))
        return out

    # ---------------------------------------------------------------------------------------------
    def score_visits(self) -> dict[str, Any]:
        rows = []
        for k in self.key["visits"]:
            found = self.map.get(k["id"], [])
            row: dict[str, Any] = {"key": k["id"], "names": k["names"][:2], "required": k.get("required"),
                                   "found": found, "how": self.how.get(k["id"])}
            if found:
                v = self.visits[found[0]]
                if k.get("from"):
                    want = self.mapped(k["from"])
                    got = str(((v.get("timing") or {}).get("from") or {}).get("v") or "").split("/")[0]
                    by_link = any(str(l.get("from", "")).split("/")[0] in want and
                                  str(l.get("to", "")).split("/")[0] in found and "when" in (l.get("changes") or [])
                                  for l in self.links.values())
                    row["countedFrom"] = "right" if got in want else "by a link" if by_link else \
                        ("wrong: " + got if got else "not given") if want else "key item not found"
                acts = [a.get("name", "") + " " + str(a.get("if") or "") for vid in found
                        for a in self.visits[vid].get("activities") or []]
                have = [a for a in k.get("activities") or []
                        if any(len(words(a) & words(o)) / max(1, len(words(a))) >= 0.5 for o in acts)]
                row["activities"] = f"{len(have)}/{len(k.get('activities') or [])}"
                row["activitiesMissing"] = [a for a in k.get("activities") or [] if a not in have]
                windows = [(vid, ((self.visits[vid].get("timing") or {}).get("window") or {}).get("v")) for vid in found
                           if ((self.visits[vid].get("timing") or {}).get("window") or {}).get("s") == "stated"]
                if windows:
                    row["inventedWindow"] = windows
            rows.append(row)
        req = [r for r in rows if r["required"]]
        opt = [r for r in rows if not r["required"]]
        used = {o for r in rows for o in r["found"]}
        return {"rows": rows, "scheduledFound": f"{sum(bool(r['found']) for r in req)}/{len(req)}",
                "eventVisitsFound": f"{sum(bool(r['found']) for r in opt)}/{len(opt)}",
                "countedFromRight": f"{sum(r.get('countedFrom') in ('right', 'by a link') for r in rows if 'countedFrom' in r)}"
                                    f"/{sum('countedFrom' in r for r in rows)}",
                "inventedWindows": [w for r in rows for w in r.get("inventedWindow", [])],
                "outputVisitsNotInKey": sorted(set(self.visits) - used)}

    def score_events(self) -> dict[str, Any]:
        pool = {**self.events, **self.branches}
        rows = []
        for k in self.key["events"]:
            found = [oid for oid, item in pool.items() if evidence_hit(k, item, self.evidence)
                     or name_score(k["names"], [], item) >= 0.6]
            rows.append({"key": k["id"], "names": k["names"][:2], "found": found[:3]})
        return {"rows": rows, "found": f"{sum(bool(r['found']) for r in rows)}/{len(rows)}"}

    def score_branches(self) -> dict[str, Any]:
        rows = []
        overlays = self.out.get("overlays") or []
        for k in self.key["branches"]:
            found = [bid for bid, b in self.branches.items()
                     if evidence_hit(k, b, self.evidence) or name_score(k["names"], [], b) >= 0.6
                     or any(name_score(k["names"], [], {"name": o.get("label")}) >= 0.6 for o in b.get("options") or [])]
            row = {"key": k["id"], "kind": k["kind"], "names": k["names"][:2], "found": found[:3]}
            if found and k["kind"] == "point":
                b = self.branches[found[0]]
                row["options"] = f"{len(b.get('options') or []) + bool(b.get('otherwise'))} given, {len(k['options'])} in the key"
            if k["kind"] == "overlay":
                row["asOverlay"] = any(o.get("branch") in found for o in overlays)
                wants_end = (k.get("effect") or {}).get("ends") is True
                if wants_end and found:
                    row["ends"] = any(((o.get("then") or {}).get("ends")) for bid in found
                                      for o in (self.branches[bid].get("options") or []))
            rows.append(row)
        point = [r for r in rows if r["kind"] == "point"]
        over = [r for r in rows if r["kind"] == "overlay"]
        return {"rows": rows, "pointFound": f"{sum(bool(r['found']) for r in point)}/{len(point)}",
                "overlaysFound": f"{sum(bool(r['found']) for r in over)}/{len(over)}"}

    def score_links(self) -> dict[str, Any]:
        rows = []
        texts = []
        for l in self.links.values():
            texts.append(" ".join(str(l.get(k) or "") for k in ("name", "rule", "plain")) + " " + json.dumps(l.get("numbers")))
        for v in self.visits.values():
            texts.append(json.dumps(v.get("timing") or {}, ensure_ascii=False) + " " +
                         " ".join(f"{a.get('name')} {a.get('if') or ''}" for a in v.get("activities") or []))
        for b in self.branches.values():
            texts.append(" ".join(str(o.get("if") or "") + " " + str(o.get("label") or "") for o in b.get("options") or []))
        for k in self.key["links"]:
            status, why = "missing", ""
            to = self.mapped(k["to"]) if not isinstance(k["to"], str) or k["to"] in self.map else set()
            frm = self.mapped(k["from"]) if not isinstance(k["from"], str) or k["from"] in self.map else set()
            link_hit = [lid for lid, l in self.links.items() if evidence_hit(k, l, self.evidence)
                        or (str(l.get("to", "")).split("/")[0] in to and (not frm or str(l.get("from", "")).split("/")[0] in frm))]
            if link_hit:
                status, why = "found", f"link {', '.join(link_hit[:3])}"
            elif k["how"] == "anchor" and to and frm and all(
                    str(((self.visits[v].get("timing") or {}).get("from") or {}).get("v") or "").split("/")[0] in frm
                    for v in to if v in self.visits):
                status, why = "found", "counted from"
            elif k["how"] in ("gate", "ends") and to and any(v in ((o.get("then") or {}).get("adds") or [])
                                                             for b in self.branches.values() for o in b.get("options") or []
                                                             for v in to):
                status, why = "found", "a branch option adds it"
            else:
                key_words = words(k["rule"]) - {"not", "no"}
                nums = set(k.get("numbers") or [])
                for t in texts:
                    tw = words(t)
                    if key_words and len(key_words & tw) / len(key_words) >= 0.5 and (not nums or nums <= set(re.findall(r"\d+(?:\.\d+)?", t))):
                        status, why = "probable", "same words and numbers in the map (check)"
                        break
            rows.append({"key": k["id"], "how": k["how"], "rule": k["rule"], "status": status, "why": why})
        count = {s: sum(r["status"] == s for r in rows) for s in ("found", "probable", "missing")}
        return {"rows": rows, **count, "of": len(rows)}

    def score_paths(self) -> dict[str, Any]:
        inverse: dict[str, set[str]] = {}
        for kid, oids in self.map.items():
            if kid.startswith("KV"):
                for o in oids:
                    inverse.setdefault(o, set()).add(kid)
        out_paths = []
        for p in self.out.get("paths") or []:
            keys: set[str] = set()
            unmapped = []
            for v in p["visits"]:
                if v in inverse:
                    keys |= inverse[v]
                else:
                    unmapped.append(v)
            out_paths.append((p["id"], keys, unmapped, p))
        overlay_adds = {v for o in self.out.get("overlays") or [] for v in (o.get("then") or {}).get("adds") or []}
        rows = []
        for k in self.key["paths"]:
            want = set(k["visits"])
            best = None
            for pid, keys, unmapped, p in out_paths:
                missing, extra = want - keys, (keys - want)
                cost = len(missing) + len(extra) + len(unmapped)
                if best is None or cost < best[0]:
                    best = (cost, pid, sorted(missing), sorted(extra), unmapped, (p.get("end") or {}).get("how"))
            if best is None:
                rows.append({"key": k["id"], "status": "missing", "names": k["names"]})
                continue
            cost, pid, missing, extra, unmapped, end = best
            status = "exact" if cost == 0 else "close" if cost <= 2 else "partial" if len(missing) < len(want) / 2 else "missing"
            via_overlay = [m for m in missing if self.mapped(m) & overlay_adds]
            rows.append({"key": k["id"], "names": k["names"], "status": status, "path": pid, "missing": missing,
                         "extra": extra, "unmappedVisits": unmapped, "end": end,
                         **({"missingButOnAnOverlay": via_overlay} if via_overlay else {})})
        return {"rows": rows, **{s: sum(r["status"] == s for r in rows) for s in ("exact", "close", "partial", "missing")},
                "of": len(rows), "outputPaths": len(out_paths)}

    def score_conflicts(self) -> dict[str, Any]:
        doubts: list[tuple[str, list[str]]] = []  # (text, evidence ids)
        for c in self.out.get("conflicts") or []:
            doubts.append((f"{c.get('where')} {c.get('kept')} {c.get('also')}", []))
        for p in self.out.get("problems") or []:
            if p.get("level") in ("blocking", "review"):
                doubts.append((p.get("message") or "", []))
        for u in self.out.get("unplaced") or []:
            doubts.append((f"{u.get('text')} {u.get('why')}", list(u.get("ev") or [])))
        for kind in ("visits", "events", "branches", "links"):
            for item in active(self.out, kind).values():
                for text in item.get("unresolved") or []:
                    doubts.append((str(text), item_evidence(item)))
                for field in [*(item.get("timing") or {}).values(), item.get("mode")]:
                    if isinstance(field, dict) and field.get("s") == "unresolved":
                        doubts.append((str(field.get("v")), list(field.get("ev") or [])))
        rows = []
        for k in self.key["conflicts"]:
            sides = [k[s] for s in ("a", "b") if s in k]
            hit = None
            for text, evs in doubts:
                if any(self.evidence.get(e, {}).get("page") == side["page"] and
                       quote_overlap(self.evidence[e].get("quote", ""), side["quote"]) >= 0.6 for e in evs for side in sides):
                    hit = ("found", text[:160])
                    break
                kw = words(k["about"])
                if kw and len(kw & words(text)) / len(kw) >= 0.5:
                    hit = hit or ("probable", text[:160])
            rows.append({"key": k["id"], "about": k["about"], "status": hit[0] if hit else "missing",
                         "flaggedAs": hit[1] if hit else None})
        return {"rows": rows, **{s: sum(r["status"] == s for r in rows) for s in ("found", "probable", "missing")},
                "of": len(rows)}

    def run(self) -> dict[str, Any]:
        self.match("visits", self.key["visits"], self.visits)
        result = {"visits": self.score_visits(), "events": self.score_events(), "branches": self.score_branches(),
                  "links": self.score_links(), "paths": self.score_paths(), "conflicts": self.score_conflicts(),
                  "mapping": {k: {"to": v, "how": self.how.get(k)} for k, v in self.map.items()},
                  "output": {"counts": self.out.get("counts"), "complete": (self.out.get("run") or {}).get("complete"),
                             "document": (self.out.get("document") or {}).get("note")}}
        return result


def report(result: dict[str, Any], conditions: dict[str, Any] | None = None) -> str:
    v, e, b, l, p, c = (result[k] for k in ("visits", "events", "branches", "links", "paths", "conflicts"))
    lines = ["# Step-2 test: visits and paths against the answer key", "",
             "| Measure | Result |", "|---|---|",
             f"| Scheduled visits found | {v['scheduledFound']} |",
             f"| Event-triggered visits found | {v['eventVisitsFound']} |",
             f"| Visits counted from the right visit or event | {v['countedFromRight']} |",
             f"| Invented visit windows (the protocol states none) | {len(v['inventedWindows'])} |",
             f"| Events found | {e['found']} |",
             f"| Point branches found | {b['pointFound']} |",
             f"| Overlays (any-time events) found | {b['overlaysFound']} |",
             f"| Relationships shown | {l['found']} found, {l['probable']} probable, {l['missing']} missing, of {l['of']} |",
             f"| Complete paths | {p['exact']} exact, {p['close']} close, {p['partial']} partial, {p['missing']} missing, of {p['of']} ({p['outputPaths']} output paths) |",
             f"| Conflicts flagged | {c['found']} found, {c['probable']} probable, {c['missing']} missing, of {c['of']} |"]
    if conditions:
        lines.append(f"| Conditions (if-then requirements) | recall {conditions.get('recallAny')} "
                     f"(primary {conditions.get('recallPrimary')}); missing {', '.join(conditions.get('missing') or []) or 'none'} |")
    out = result["output"]
    lines += ["", f"Output: {json.dumps(out['counts'])}; complete: {out['complete']}. {out['document'] or ''}", "",
              "## Visits (check every match)", "", "| Key | Name | Found as | How | Counted from | Activities | Missing activities |",
              "|---|---|---|---|---|---|---|"]
    for r in v["rows"]:
        lines.append(f"| {r['key']} | {r['names'][0]} | {', '.join(r['found']) or '—'} | {r['how']} | {r.get('countedFrom', '')} | "
                     f"{r.get('activities', '')} | {'; '.join(r.get('activitiesMissing') or [])} |")
    if v["inventedWindows"]:
        lines += ["", "Invented windows: " + ", ".join(f"{vid}: {w}" for vid, w in v["inventedWindows"])]
    lines += ["", f"Output visits not matched to the key (the key may have missed them; check): {', '.join(v['outputVisitsNotInKey']) or 'none'}",
              "", "## Paths", "", "| Key | Path | Status | Output path | Missing | Extra | End |", "|---|---|---|---|---|---|---|"]
    for r in p["rows"]:
        lines.append(f"| {r['key']} | {r['names'][0]} | {r['status']} | {r.get('path', '')} | {', '.join(r.get('missing') or [])} "
                     f"{'(on an overlay: ' + ', '.join(r['missingButOnAnOverlay']) + ')' if r.get('missingButOnAnOverlay') else ''} | "
                     f"{', '.join(r.get('extra') or []) + (' + unmatched ' + ', '.join(r['unmappedVisits']) if r.get('unmappedVisits') else '')} | {r.get('end', '')} |")
    lines += ["", "## Branches and overlays", "", "| Key | Kind | Name | Found as | Notes |", "|---|---|---|---|---|"]
    for r in b["rows"]:
        notes = "; ".join(x for x in (r.get("options") or "", "overlay" if r.get("asOverlay") else "",
                                      ("ends: " + str(r["ends"])) if "ends" in r else "") if x)
        lines.append(f"| {r['key']} | {r['kind']} | {r['names'][0]} | {', '.join(r['found']) or '—'} | {notes} |")
    lines += ["", "## Relationships", "", "| Key | How | Rule | Status | Shown by |", "|---|---|---|---|---|"]
    for r in l["rows"]:
        lines.append(f"| {r['key']} | {r['how']} | {r['rule']} | {r['status']} | {r['why']} |")
    lines += ["", "## Events", "", "| Key | Event | Found as |", "|---|---|---|"]
    for r in e["rows"]:
        lines.append(f"| {r['key']} | {r['names'][0]} | {', '.join(r['found']) or '—'} |")
    lines += ["", "## Conflicts", "", "| Key | About | Status | Flagged as |", "|---|---|---|---|"]
    for r in c["rows"]:
        lines.append(f"| {r['key']} | {r['about']} | {r['status']} | {(r['flaggedAs'] or '').replace('|', '/')} |")
    lines += ["", "Matches by name only, and every 'probable', need a person's check; overrule with --map."]
    return "\n".join(lines) + "\n"


def main(argv: list[str] | None = None) -> int:
    parser = argparse.ArgumentParser()
    parser.add_argument("key", type=Path)
    parser.add_argument("visits", type=Path)
    parser.add_argument("--map", type=Path, help='overrides: {"KV01": ["V01"], ...}')
    parser.add_argument("--conditions", type=Path, help="the condition list (inventory.json)")
    parser.add_argument("--condition-key", type=Path, help="the condition reference (requirements)")
    parser.add_argument("--out", type=Path)
    args = parser.parse_args(argv)
    key = json.loads(args.key.read_text(encoding="utf-8"))
    out = json.loads(args.visits.read_text(encoding="utf-8"))
    overrides = json.loads(args.map.read_text(encoding="utf-8")) if args.map else None
    result = Scorer(key, out, overrides).run()
    cond = None
    if args.conditions and args.condition_key:
        sys.path.insert(0, str(Path(__file__).resolve().parent))
        import condition_inventory_score as cs

        inv = json.loads(args.conditions.read_text(encoding="utf-8"))
        cond = cs.score(json.loads(args.condition_key.read_text(encoding="utf-8")), inv["conditions"], inv["evidence"],
                        inv.get("links") or [], "inventory")
        result["conditions"] = cond
    text = report(result, cond)
    folder = args.out or args.visits.parent / "score"
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "visit-path-score.json").write_text(json.dumps(result, ensure_ascii=False, indent=1), encoding="utf-8")
    (folder / "visit-path-score.md").write_text(text, encoding="utf-8")
    print(text.split("\n## Visits")[0])
    print(f"Wrote {folder}")
    return 0


if __name__ == "__main__":
    sys.exit(main())
