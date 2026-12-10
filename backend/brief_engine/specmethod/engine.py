"""Spec -> the engine's full SPEC (defaults filled by code) and spec + S-rules + hooks -> one trial's schedule.py."""
from __future__ import annotations

import json
import re
from datetime import date, timedelta
from pathlib import Path

HERE = Path(__file__).resolve().parent
TEMPLATE = HERE / "engine_template.py"


def I(id, type, stage, note, triggers=(), choices=None):  # noqa: E741,A002
    return {"id": id, "type": type, "stage": stage, "choices": choices, "triggers": list(triggers), "note": note}


def build(S: dict, start: str = "2026-03-02") -> dict:
    """The model's spec plus everything the program fills itself (base inputs, relations, example patient)."""
    visits = S["visits"]
    vis = {v["id"]: v for v in visits}
    anchor, anchor_input = S["anchor"], S["anchor_input"]
    screen_input = S.get("screen_input") or "screening_date"
    blocks = list(S.get("table_ids") or (vis[anchor].get("blocks") or []))
    fixed = [v for v in visits if (v.get("kind", "fixed") == "fixed" and v.get("day") is not None) or v.get("kind") == "month"]
    scr = [v for v in visits if v.get("kind") == "screen"]
    base_inputs = ([I(screen_input, "date", "initial", "Screening visit.")] if scr else []) + [I(anchor_input, "date", "initial", f"Day {0 if S.get('day_zero') else 1} ({vis[anchor]['name']}).")]
    declared = [i for i in S.get("inputs", []) if i["id"] not in {anchor_input, screen_input, "actual_visit_dates", "missed_visits"}]
    allin = base_inputs + declared + [I("actual_visit_dates", "map", "ongoing", "Actual visit dates."),
                                      I("missed_visits", "map", "ongoing", "Visits whose window passed without a visit.")]
    d0 = date.fromisoformat(start)
    act = {anchor: start}
    if scr:
        act[scr[0]["id"]] = (d0 - timedelta(days=3)).isoformat()
    base = {**({screen_input: (d0 - timedelta(days=3)).isoformat()} if scr else {}), anchor_input: start, "actual_visit_dates": act,
            "missed_visits": {}, "events": [], "today": (d0 + timedelta(days=1)).isoformat()}
    relations = S.get("relations")
    if not relations:
        relations = [{"frm": v.get("from") or anchor, "to": v["id"], "rule": v["rule"], "blocks": v.get("blocks") or blocks} for v in fixed if v["id"] != anchor]
        relations += [{"frm": anchor, "to": v["id"], "rule": v["rule"], "blocks": v.get("blocks") or blocks} for v in scr]
    day_zero = bool(S.get("day_zero"))
    paths = []
    for k, p in enumerate(S.get("paths") or [], 1):
        paths.append({**p, "id": p.get("id") or f"P{k}"})
    tc_blocks = (vis[anchor].get("blocks") or blocks)
    return {
        "protocol": S["protocol"], "time_hint": S.get("time_hint") or f"Day 1 = {vis[anchor]['name']}.",
        "schedules": [{"id": "main", "name": "Schedule of assessments", "table_ids": list(S.get("table_ids") or []), "who": "all patients", "blocks": blocks}],
        "table_ids": list(S.get("table_ids") or []), "tables": S.get("tables") or {},
        "periods": S.get("periods") or [{"id": "TRT", "name": "Study period", "from": visits[0]["id"], "to": visits[-1]["id"], "max_weeks": None, "blocks": blocks, "desc": "study visits"}],
        "anchor": anchor, "anchor_input": anchor_input, "screen_input": screen_input if scr else None,
        "visits": visits, "day_zero": day_zero,
        "time_convention": {"anchor_visit": anchor, "day_zero_exists": day_zero, "week_to_day": "day = 7 * week" if day_zero else "day = 7 * week + 1",
                            "target_date": f"{anchor_input} + day" if day_zero else f"{anchor_input} + (day - 1)",
                            "targets_from": "actual_anchor (study days count from the anchor's actual date once attended)", "blocks": tc_blocks},
        "time_convention_line": (f"Day 0 = {anchor_input} ({anchor}, actual once attended); visit days count from it" if day_zero
                                 else f"Day 1 = {anchor_input} ({anchor}, actual once attended); visit days count from it; no Day 0"),
        "relations": relations, "arms": S.get("arms") or [],
        "dosing": S.get("dosing") or {"route": None, "every": None, "total_doses": None, "at_visits": [v["id"] for v in visits if v.get("dose")] or [anchor], "rules": [], "blocks": blocks,
                                      "line": "dosing moves no visit date"},
        "decisions": S.get("decisions") or [], "events": S.get("events") or [], "inputs": allin, "rules": S.get("rules") or [],
        "conflicts": S.get("conflicts") or [], "answers": {}, "activities": S.get("activities") or [], "paths": paths,
        "ends": S.get("ends") or [], "holds": S.get("holds") or [], "example_base": base, "trial": S.get("trial") or {},
        "notes": S.get("notes") or "", "dropped": S.get("dropped") or {}, "rule_examples": S.get("rule_examples") or {},
    }


def disagreements(S: dict) -> list[dict]:
    """Where the spec's choice differs from protocol text: questions with two quoted sides or from a disagreement."""
    out = []
    for c in S.get("conflicts", []):
        a = c.get("a") or [None, []]
        if (c.get("b") or c.get("from_disagreement")) and a and a[0] and a[1]:
            out.append({"item": c["id"], "json_says": c.get("assumption"), "text_says": c.get("issue"),
                        "page": int(re.match(r"p(\d+)_", a[1][0]).group(1)), "quote": a[0], "used": c.get("assumption")})
    return out


def parse_rules(text: str) -> dict:
    """S-rules from the template request or brief.md: {S1: {ids, when, then}}."""
    rules = {}
    for n, ids, when, then in re.findall(r"^\s*S(\d+)\s*\[([^\]]*)\]\s*WHEN (.*?) -> (.*?)(?: \| inputs:|$)", text, re.M):
        rules[f"S{n}"] = {"ids": [t for t in re.split(r"[,\s]+", ids) if t], "when": when.strip(), "then": then.strip()}
    return rules


def engine_spec(P: dict, brief_md: str) -> dict:
    """The part of the spec the engine reads (paths numbered as the brief numbers them)."""
    plines = dict(re.findall(r"^(P\d+) (.*)$", brief_md, re.M))
    keys = ("anchor", "anchor_input", "screen_input", "ends", "holds", "example_base", "rule_examples", "day_zero")
    spec = {k: P[k] for k in keys if k in P}
    spec["visits"] = P["visits"]
    spec["decisions"] = [{"id": d["id"], "at": d["at"]} for d in P["decisions"]]
    spec["events"] = [{"id": e["id"], "inputs": e.get("inputs") or []} for e in P["events"]]
    spec["inputs"] = [{"id": i["id"], "type": i["type"], "stage": i.get("stage")} for i in P["inputs"]]
    spec["paths"] = []
    for p in P.get("paths", []):
        pid = next((k for k, t in plines.items() if t.strip().startswith(p["text"][:60].strip())), None)
        if pid:
            spec["paths"].append({"id": pid, "if": p.get("if"), "example": p.get("example")})
    spec["paths"].sort(key=lambda p: (p["if"] is None, int(p["id"][1:])))
    return spec


def make_code(P: dict, brief_md: str, hooks_code: str = "", dis: list | None = None) -> str:
    src = TEMPLATE.read_text(encoding="utf-8")
    hooks = hooks_code.strip() or "HOOKS = []"
    if "HOOKS" not in hooks:
        hooks += "\n\nHOOKS = []"
    return (src.replace("__RULES__", repr(parse_rules(brief_md)))
               .replace("__SPEC__", repr(engine_spec(P, brief_md)))
               .replace("__DISAGREEMENTS__", repr(dis if dis is not None else []))
               .replace("__HOOKS__", hooks))


def load_json(p: Path, default=None):
    return json.loads(p.read_text(encoding="utf-8")) if p.exists() else default
