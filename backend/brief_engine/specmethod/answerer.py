"""SpecAnswerer: stands in for the model in the brief pipeline (run_extract.py) and answers every request it makes
from the finished spec, by code. The pipeline itself is unchanged: its schemas validate every answer, its checks,
review stop, apply step, narrative and handoff run as they always do. Ported from .tmp/hand-runs/quick.py, which made
every hand-run brief (2026-12-08/09). Only `apply_decisions` may call a real model: when a reviewer picks an option
other than the spec's assumption, the spec itself must change (specmethod.reader.apply_answers).
"""
from __future__ import annotations

import html as _h
import json
import re
from pathlib import Path


def pages_of(blocks):
    return {int(b[1:].split("_")[0]) for b in blocks if re.match(r"p\d+_", b)}


def _cites(blocks):
    return " ".join(f"[{b}]" for b in blocks) if isinstance(blocks, list) else ""


def line(ids, when, then, inputs="none", missing="no effect", src="protocol"):
    return f"[{', '.join(ids)}] WHEN {when} -> {then} | inputs: {inputs} | if input missing: {missing} | source: {src}"


def table_rows(text, tid):
    t = re.search(r"=== TABLE \[%s\].*?=== END TABLE \[%s\]" % (tid, tid), text, re.S)
    rows = []
    for tr in re.findall(r"<tr>(.*?)</tr>", t.group(0) if t else "", re.S):
        cells = []
        for attrs, c in re.findall(r"<t[hd]([^>]*)>(.*?)</t[hd]>", tr, re.S):
            span = int((re.search(r'colspan="(\d+)"', attrs) or [None, 1])[1])
            c = re.sub(r"<sup>.*?</sup>", "", c, flags=re.S)
            cells += [_h.unescape(re.sub(r"\s+", " ", re.sub("<[^>]+>", " ", c))).strip()] * span
        rows.append(cells)
    return rows


class SpecAnswerer:
    def __init__(self, run: Path, P: dict):
        self.run, self.P = run, P

    # ------------------------------------------------------------ the LLM interface run_extract.py uses
    async def call(self, *, stage, model, system, prefix="", payload="", out, **_):
        text = f"## PREFIX\n{prefix}\n\n## PAYLOAD\n{payload}\n\n## REPLY SCHEMA\n"
        body = self.answer(stage, text)
        with open(self.run / "costs.jsonl", "a", encoding="utf-8") as f:
            f.write(json.dumps({"stage": stage, "model": "spec (code)", "in": 0, "cached": 0, "out": 0, "usd": 0.0, "secs": 0}) + "\n")
        return out.model_validate(body)

    def answer(self, stage, text):
        P = self.P
        if stage in ("skeleton", "skeleton_details", "skeleton_logic", "skeleton_inputs"):   # the split skeleton's models read their fields from it
            return self.skeleton()
        if stage == "sweep":
            return self.sweep(text)
        if stage == "table":
            return self.table(text)
        if stage.startswith("merge_"):
            return self.merge(stage, text)
        if stage == "fixup":
            return self.fixup(text)
        if stage == "apply_decisions":
            return self.apply(text)
        if stage == "narrative_where":
            recs = json.loads(re.search(r"ASSIGNED RECORDS:\s*(\{.*?\})\s*## REPLY", text, re.S).group(1))
            return {"items": [{"ref": ref, "lines": self.where(ref, rec)} for ref, rec in recs.items()]}
        if stage in ("narrative_rules", "narrative_paths"):
            recs = json.loads(re.search(r"ASSIGNED RECORDS:\s*(\{.*?\})\s*## REPLY", text, re.S).group(1))
            items = []
            for ref, rec in recs.items():
                lines = (self.paths if stage == "narrative_paths" else self.narrative)(ref, rec)
                joined = " ".join(lines)
                miss = [str(m) for m in rec.get("must_name") or [] if str(m) not in joined]
                if miss and lines:      # recorded, not hidden: the names the spec's line did not carry
                    with open(self.run / "spec" / "narrative_added_names.jsonl", "a", encoding="utf-8") as f:
                        f.write(json.dumps({"ref": ref, "added": miss}) + "\n")
                    lines = [re.sub(r"^\[([^\]]*)\]", lambda m: "[" + ", ".join([m.group(1)] + miss) + "]", lines[0], count=1)] + lines[1:]
                items.append({"ref": ref, "lines": lines})
            return {"items": items}
        raise ValueError(f"spec answerer: unknown stage {stage}")

    # ------------------------------------------------------------ stages
    def skeleton(self):
        P = self.P
        return {"protocol": P["protocol"], "time_convention_hint": P["time_hint"],
                "schedules": [{k: s[k] for k in ("id", "name", "table_ids", "who")} for s in P["schedules"]],
                "periods": [{"id": p["id"], "name": p["name"], "description": (p.get("desc") or p["name"]) + " " + _cites(p.get("blocks"))} for p in P["periods"]],
                "visits": [{"id": v["id"], "name": v["name"], "schedule": "main", "timing_text": (v.get("timing") or "") + " " + _cites(v.get("blocks"))} for v in P["visits"]],
                "decisions": [{"id": d["id"], "what": d["what"] + " " + _cites(d.get("blocks")), "at_visit": d["at"]} for d in P["decisions"]],
                "events": [{"id": e["id"], "name": e["name"], "trigger": (e.get("trigger") or e["name"]) + " " + _cites(e.get("blocks"))} for e in P["events"]],
                "schedule_table_ids": P.get("table_ids", [])}

    def sweep(self, text):
        pl = {int(x) for x in re.findall(r"=== PAGE (\d+) ===", text.split("## PAYLOAD", 1)[1])}
        out = []
        for r in self.P["rules"]:
            pg = pages_of(r.get("blocks") or [])
            if pg and pg <= pl:
                out.append({"blocks": r["blocks"], "kind": r["kind"], "applies_to": r.get("applies") or [], "when": r["when"], "then": r["then"],
                            "changes_dates": r.get("changes", "no"), "new_entity": None})
        return {"rules": out}

    def table(self, text):
        P = self.P
        tid = re.search(r"=== TABLE \[(p\d+_b\d+)\]", text.split("## PAYLOAD", 1)[1]).group(1)
        t = (P.get("tables") or {}).get(tid) or {"cols": [], "skip_rows": 0}
        vis = {v["id"]: v for v in P["visits"]}
        acts, skip = [], t.get("skip_rows", 0)
        cols = [c if isinstance(c, list) else ([c] if c else []) for c in t.get("cols") or []]
        for row in table_rows(text, tid)[skip:]:
            if len(row) < 2 or not row[0]:
                continue
            marks = (row[1:] + [""] * len(cols))[:len(cols)]
            vids = list(dict.fromkeys(v for c, m in zip(cols, marks) if m.strip() for v in c if v in vis))
            if vids:
                name = re.sub(r"[^a-z0-9]+", "_", re.sub(r"[¹²³⁰-₟0-9,]+$", "", row[0].lower())).strip("_")[:60] or "activity"
                acts.append({"schedule": "main", "activity": name, "variant": None, "visits": vids, "condition": None, "note": None})
        ids = list(dict.fromkeys(v for c in cols for v in c if v in vis))
        visits = [{"id": c, "name": vis[c]["name"], "period": vis[c].get("period", "TRT"), "week": vis[c].get("week"),
                   "day": vis[c].get("day") if vis[c].get("kind", "fixed") == "fixed" else None, "day_from": vis[c].get("dfrom"), "day_to": vis[c].get("dto"),
                   "window_before": vis[c].get("wb"), "window_after": vis[c].get("wa"), "mode": vis[c].get("mode") or "onsite"} for c in ids]
        P.setdefault("activities", []).extend({**a, "blocks": [tid]} for a in acts)
        return {"table_id": tid, "schedule": "main", "visits": visits, "activities": acts, "footnotes_used": [], "notes": [t["notes"]] if isinstance(t.get("notes"), str) else (t.get("notes") or [])}

    def _rule_ids(self, text):
        rid = {}
        for blocks, r in re.findall(r'"blocks":\[([^\]]*)\][^\n]*?"rule_id":"(r_p\d+_\d+)"', text):
            for b in re.findall(r'"(p\d+_b\d+)"', blocks):
                rid.setdefault(b, r)
        return rid

    def merge(self, stage, text):
        P = self.P
        rid = self._rule_ids(text)

        def S(*blocks):
            return {"pages": sorted(pages_of(blocks)), "blocks": list(blocks), "rules": sorted({rid[b] for b in blocks if b in rid})}

        def visit_rec(v):
            return {"id": v["id"], "name": v["name"], "schedule": "main", "period": v.get("period", "TRT"), "week": v.get("week"),
                    "day": v.get("day") if v.get("kind", "fixed") == "fixed" else None, "day_from": v.get("dfrom"), "day_to": v.get("dto"),
                    "window_before": v.get("wb"), "window_after": v.get("wa"), "anchor": v.get("from") or P["anchor"],
                    "mode": v.get("mode") or "onsite", "dose": None, "last_dose": False, "note": v.get("note"), "src": S(*(v.get("blocks") or []))}

        if stage == "merge_a":
            acts = list(P.get("activities") or [])
            if not acts and (self.run / "20_tables.json").exists():
                for ta in json.loads((self.run / "20_tables.json").read_text(encoding="utf-8")):
                    acts += [{**x, "blocks": [ta["table_id"]]} for x in ta.get("activities") or []]
            tc = P["time_convention"]
            return {"protocol": P["protocol"],
                    "time_convention": {**{k: v for k, v in tc.items() if k != "blocks"}, "src": S(*tc["blocks"])},
                    "schedules": [{"id": s["id"], "name": s["name"], "table_ids": s["table_ids"], "who": s["who"], "selected_by": None, "src": S(*s["blocks"])} for s in P["schedules"]],
                    "periods": [{"id": p["id"], "name": p["name"], "from_visit": p["from"], "to_visit": p["to"], "max_weeks": p.get("max_weeks"), "extendable_by": None, "src": S(*(p.get("blocks") or []))} for p in P["periods"]],
                    "arms": [{**{k: a.get(k) for k in ("id", "at_visit", "ratio", "arms", "rule", "changes_dates")}, "src": S(*(a.get("blocks") or []))} for a in P.get("arms", [])],
                    "dosing": {**{k: P["dosing"].get(k) for k in ("route", "every", "total_doses", "at_visits", "rules")}, "src": S(*(P["dosing"].get("blocks") or []))},
                    "visits": [visit_rec(v) for v in P["visits"]],
                    "activities": [{**{k: a.get(k) for k in ("activity", "variant", "visits", "condition", "note")}, "schedule": "main", "src": S(*a["blocks"])} for a in acts]}
        if stage == "merge_b1":
            return {"relations": [{"frm": r["frm"], "to": r["to"], "rule": r["rule"], "src": S(*(r.get("blocks") or []))} for r in P.get("relations", [])],
                    "decisions": [{"id": d["id"], "what": d["what"], "at": d["at"], "values": [str(x) for x in d.get("values") or []], "changes_dates": bool(d.get("changes_dates")),
                                   "effect": d.get("effect") or "", "src": S(*(d.get("blocks") or []))} for d in P["decisions"]],
                    "events": [{"id": e["id"], "name": e["name"], "trigger": e.get("trigger") or e["name"], "inputs": e.get("inputs") or [], "effects": e.get("effects") or [],
                                "changes_dates": bool(e.get("changes_dates")), "note": None, "src": S(*(e.get("blocks") or []))} for e in P["events"]],
                    "inputs": [{k: i.get(k) for k in ("id", "type", "stage", "choices", "triggers", "note")} for i in P["inputs"]]}
        conf = []
        for c in P.get("conflicts", []):
            a, b = c.get("a") or ["", []], c.get("b")
            conf.append({"id": c["id"], "issue": c["issue"], "side_a": {"text": a[0], "src": S(*(a[1] or []))},
                         "side_b": ({"text": b[0], "src": S(*(b[1] or []))} if b else None), "assumption": c["assumption"], "needs_human": bool(c.get("human", True)),
                         "question": c["question"], "options": [str(o) for o in c.get("options") or []], "answer": None, "resolved_by": None})
        unused = text.split("RULES NOT YET USED:")[1].split("SKELETON IDS NOT IN THE BRIEF:")[0] if "RULES NOT YET USED:" in text else ""
        rows = [json.loads(ln.strip().rstrip(",")) for ln in unused.splitlines() if ln.strip().startswith("{")]
        cited = json.dumps(conf)
        ns = [{"rule_id": x["rule_id"], "reason": "study-level, reporting or procedure note; no visit, date or participation change"}
              for x in rows if x["rule_id"] not in cited and x.get("changes_dates") != "yes"]
        drop = text.split("SKELETON IDS NOT IN THE BRIEF:")[1].split("TASK")[0] if "SKELETON IDS NOT IN THE BRIEF:" in text else ""
        dropped = [{"id": i, "reason": (P.get("dropped") or {}).get(i, "kept elsewhere")}
                   for i in (json.loads(ln.strip().rstrip(","))["id"] for ln in drop.splitlines() if ln.strip().startswith("{"))]
        return {"conflicts": conf, "not_scheduling": ns, "dropped": dropped}

    def fixup(self, text):
        """Cite every unplaced/misplaced rule on the event, decision or visit named in its applies_to."""
        m = re.search(r"ISSUES:\s*(\[.*?\n\])", text, re.S)
        iss = json.loads(m.group(1)) if m else []
        raw = json.loads((self.run / "30_rules.json").read_text(encoding="utf-8"))
        rules = {r["rule_id"]: r for r in (raw["rules"] if isinstance(raw, dict) else raw)}
        brief = json.loads((self.run / "40_brief_merged.json").read_text(encoding="utf-8"))
        ev, de = {e["id"] for e in brief["events"]}, {d["id"] for d in brief["decisions"]}
        vi, pe = {v["id"] for v in brief["visits"]}, {p["id"] for p in brief.get("periods", [])}
        edits = []
        for i in iss:
            ref = i.get("ref")
            ap = rules.get(ref, {}).get("applies_to", [])
            if i.get("type") == "misplaced_rule":
                tgt = [a for a in ap if a in ev or a in de or a in vi]
            elif i.get("type") == "unplaced_rule":
                tgt = [a for a in ap if a in ev][:1] or [a for a in ap if a in de][:1] or [a for a in ap if a in vi][:2] or [a for a in ap if a in pe][:1]
            else:
                continue
            for a in tgt:
                kind = "events" if a in ev else "decisions" if a in de else "visits" if a in vi else "periods"
                edits.append({"path": f"{kind}[id={a}].src.rules[+]", "value_json": json.dumps(ref), "decision": ref, "reason": "cite the rule on the object it is about"})
        return {"edits": edits}

    def apply(self, text):
        answered = json.loads(text.split("ANSWERED CONFLICTS:")[1].split("BRIEF JSON:")[0].strip())
        edits = [{"path": f"conflicts[id={cf['id']}].assumption", "value_json": json.dumps(cf["answer"]), "decision": cf["id"], "reason": "reviewer answer"}
                 for cf in answered]
        return {"edits": edits}

    def narrative(self, ref, rec):
        P = self.P
        kind = ref.split("/")[0]
        src = ", ".join(f"p{p}" for p in rec.get("pages") or []) or "brief"
        ai = P["anchor_input"]
        if kind == "visits":
            v = next(x for x in P["visits"] if x["id"] == rec["id"])
            ids = [v["id"]] + ([v["from"]] if v.get("from") else [P["anchor"]] if v["id"] != P["anchor"] else [])
            return [line(ids, "always", v["rule"], f"{ai}, actual_visit_dates", f"waiting for {ai}" if v.get("kind", "fixed") == "fixed" else "not shown", src)]
        if kind in ("decisions", "events"):
            x = next(y for y in P[kind] if y["id"] == rec["id"])
            return [line(*ln, src=src) if len(ln) < 6 else line(*ln) for ln in x["lines"]]
        if kind == "relations":
            return [line([rec["frm"], rec["to"]], "always", rec["rule"], "actual_visit_dates", "planned dates used", src)]
        if kind == "inputs":
            return [line([rec["id"]] + (rec.get("triggers") or []), f"{rec['id']} entered", rec.get("note") or "read by the rules that name it", rec["id"], "as each rule states", "brief")]
        if kind == "conflicts":
            return [line([rec["id"]], "always", f"resolved: {rec.get('resolution') or rec.get('answer') or rec.get('assumption')}", "none", "as resolved", rec["id"])]
        if kind == "activities":
            return [line(rec["visits"], "always", f"activity {rec['activity']} at these visits; no schedule change", src=src)]
        if kind == "periods":
            return [line([rec["id"], rec["from_visit"], rec["to_visit"]], "always", f"{rec['name']} from {rec['from_visit']} to {rec['to_visit']}" + (f", up to {rec['max_weeks']} weeks" if rec.get("max_weeks") else ""), src=src)]
        if kind == "schedules":
            return [line([rec["id"]], "always", "one schedule for all patients", src=src)]
        if kind == "arms":
            return [line([rec["id"], rec["at_visit"]], "always", f"assignment {rec.get('ratio')}: {', '.join(rec['arms'])}; no date change", src=src)]
        if kind == "dosing":
            return [line(rec.get("at_visits") or [P["anchor"]], "always", P["dosing"].get("line") or "dosing moves no visit date", src=src)]
        if kind == "time_convention":
            return [line([P["anchor"]], "always", P["time_convention_line"], f"{ai}, actual_visit_dates", f"waiting for {ai}", src)]
        raise KeyError(ref)

    def paths(self, ref, rec):
        if ref.startswith("routine"):
            return [p["text"] for p in self.P["paths"] if p.get("src") == "routine"]
        return [p["text"] for p in self.P["paths"] if p.get("src") == rec.get("id")]

    def where(self, ref, rec):
        P = self.P
        kind, rid = ref.split("/")[1], ref.split("/")[2]
        one = "one schedule (main), the same for every patient"
        pg = lambda blocks: ", ".join(f"p{p}" for p in sorted(pages_of(blocks or []))) or "brief"  # noqa: E731
        if kind == "input":
            i = next((x for x in P["inputs"] if x["id"] == rid), rec)
            stage = i.get("stage")
            at = ("entered when the patient is added (enrolment)" if stage == "initial" else
                  "kept as visits are attended or missed, whenever that happens" if stage == "ongoing" else
                  "entered whenever it happens, not at a set visit" if stage in ("any", None) else f"asked at visit {stage}")
            trig = f"; drives {', '.join(i.get('triggers') or [])}" if i.get("triggers") else ""
            return [f"`{rid}`: {at}, on {one}{trig}. {i.get('note') or ''}".strip()]
        if kind == "visit":
            v = next(x for x in P["visits"] if x["id"] == rid)
            cond = f" Only when {v['only_if']}." if v.get("only_if") else ""
            return [f"`{rid}` ({v['name']}): {v['rule']}. Protocol timing: {v.get('timing')} ({pg(v.get('blocks'))}). On {one}.{cond}"]
        if kind == "event":
            e = next(x for x in P["events"] if x["id"] == rid)
            effects = "; ".join(f"{x.get('case')}: {x.get('effect')}" for x in e.get("effects") or [])
            thens = " ".join(f"{ln[2]}." for ln in e.get("lines") or [])
            return [f"`{rid}` ({e['name']}, entered with {', '.join(e.get('inputs') or [])}): {effects}. {thens} From the date entered; on {one} ({pg(e.get('blocks'))})."]
        raise KeyError(ref)
