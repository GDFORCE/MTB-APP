"""Brief JSON -> Part B YAML (compact, like the hand-made brief), brief.md, handoff folder."""
from __future__ import annotations

import json
import shutil
from pathlib import Path

import yaml

from render import block_index
from schema import Brief


def _pages(src) -> str:
    return ", ".join(f"p{p}" for p in sorted(set(src.pages)))


def _more(x) -> list | None:
    """A record's `more` (what its fields cannot hold), kept in full for the coder: [{what, text, pages}]."""
    items = getattr(x, "more", None) or []
    return [{"what": m.what, "text": m.text, "src": ", ".join(f"p{n}" for n in sorted(set(m.pages)))} for m in items] or None


def more_count(b: Brief) -> dict[str, int]:
    """How many `more` items each kind of record carries (the report lists them; nothing is dropped)."""
    out: dict[str, int] = {}
    for kind in ("schedules", "periods", "arms", "visits", "activities", "relations", "decisions", "events", "inputs"):
        n = sum(len(getattr(r, "more", None) or []) for r in getattr(b, kind))
        if n:
            out[kind] = n
    for kind in ("time_convention", "dosing"):
        n = len(getattr(getattr(b, kind), "more", None) or [])
        if n:
            out[kind] = n
    return out


def _clean(d: dict) -> dict:
    return {k: v for k, v in d.items() if v not in (None, [], "", {})}


def to_yaml_dict(b: Brief) -> dict:
    tc = b.time_convention
    out = {
        "protocol": _clean(b.protocol.model_dump()),
        "time_convention": _clean({"anchor_visit": tc.anchor_visit, "day_zero_exists": tc.day_zero_exists,
                                   "week_to_day": tc.week_to_day, "target_date": tc.target_date,
                                   "targets_from": tc.targets_from, "more": _more(tc), "src": _pages(tc.src)}),
        "schedules": [_clean({"id": x.id, "name": x.name, "who": x.who, "tables": x.table_ids,
                              "selected_by": x.selected_by, "more": _more(x), "src": _pages(x.src)}) for x in b.schedules],
        "periods": [_clean({"id": p.id, "name": p.name, "from": p.from_visit, "to": p.to_visit,
                            "max_weeks": p.max_weeks, "extendable": p.extendable_by, "more": _more(p), "src": _pages(p.src)})
                    for p in b.periods],
        "arms": {a.id: _clean({"at": a.at_visit, "ratio": a.ratio, "arms": a.arms,
                               "changes_dates": a.changes_dates, "rule": a.rule, "more": _more(a), "src": _pages(a.src)})
                 for a in b.arms},
        "dosing": _clean({"route": b.dosing.route, "every": b.dosing.every,
                          "total_doses": b.dosing.total_doses, "at": b.dosing.at_visits,
                          "rules": b.dosing.rules, "more": _more(b.dosing), "src": _pages(b.dosing.src)}),
        "visits": [],
        "activities": {},
        "relations": [f"{r.frm} -> {r.to}: {r.rule}" + "".join(f" | {m['what']}: {m['text']} ({m['src']})" for m in _more(r) or [])
                      for r in b.relations],
        "decisions": [_clean({"id": d.id, "what": d.what, "at": d.at, "values": d.values,
                              "changes_dates": d.changes_dates, "effect": d.effect, "more": _more(d), "src": _pages(d.src)})
                      for d in b.decisions],
        "events": [],
        "inputs": [_clean({"id": i.id, "type": i.type, "stage": i.stage, "values": i.choices,
                           "triggers": i.triggers, "note": i.note, "more": _more(i)}) for i in b.inputs],
        "conflicts": [],
    }
    for v in b.visits:
        win = [-v.window_before, v.window_after] if v.window_before is not None else None
        day = v.day if v.day is not None else ([v.day_from, v.day_to] if v.day_from is not None else None)
        out["visits"].append(_clean({"id": v.id, "name": v.name,
                                     "schedule": v.schedule if len(b.schedules) > 1 else None,
                                     "period": v.period, "week": v.week,
                                     "day": day, "window": win, "anchor": v.anchor, "mode": v.mode,
                                     "dose": v.dose, "last_dose": v.last_dose or None,
                                     "note": v.note, "more": _more(v), "src": _pages(v.src)}))
    multi = len({x.id for x in b.schedules}) > 1
    groups: dict[tuple[str, str], list] = {}   # (schedule, activity) -> rows, in brief order
    for a in b.activities:
        groups.setdefault((a.schedule if multi else "", a.activity), []).append(a)

    def row(a):                                # visits alone, or {visits, condition, note}
        return ({"visits": a.visits, **_clean({"condition": a.condition, "note": a.note, "more": _more(a)})}
                if a.condition or a.note or _more(a) else a.visits)

    for (sched, name), rows in groups.items():  # one schedule: activity -> ...; several: schedule -> activity -> ...
        bucket = out["activities"].setdefault(sched, {}) if multi else out["activities"]
        if len(rows) == 1 and not rows[0].variant:
            bucket[name] = row(rows[0])
            continue
        entry = {}                             # several rows / variants: one key per row, each keeps its OWN
        for a in rows:                         # visits and condition (a row without variant = "default")
            k, n = a.variant or "default", 2
            while k in entry:                  # two rows with the same variant: keep both
                k, n = f"{a.variant or 'default'}#{n}", n + 1
            entry[k] = row(a)
        bucket[name] = entry
    for e in b.events:
        eff = ({c.case: c.effect for c in e.effects} if len(e.effects) > 1
               else (e.effects[0].effect if e.effects else None))
        out["events"].append(_clean({"id": e.id, "name": e.name, "trigger": e.trigger, "inputs": e.inputs,
                                     "effect": eff, "changes_dates": e.changes_dates, "note": e.note,
                                     "screen_again": e.screen_again.model_dump() if e.screen_again else None,
                                     "more": _more(e), "src": _pages(e.src)}))
    for c in b.conflicts:
        sides = {}
        for k, s in (("a", c.side_a), ("b", c.side_b)):
            if s:
                sides[k] = {_pages(s.src) or "?": s.text}
        out["conflicts"].append(_clean({"id": c.id, "issue": c.issue, **sides,
                                        "assumption": c.assumption, "needs_human": c.needs_human,
                                        "question": c.question, "options": c.options,
                                        "answer": c.answer, "resolved_by": c.resolved_by}))
    return out


class _Flow(dict):
    """dict rendered on one line: {id: V4, day: 15, window: [-3, 3], ...}"""


class _Dumper(yaml.SafeDumper):
    pass


_Dumper.add_representer(_Flow, lambda d, data: d.represent_mapping("tag:yaml.org,2002:map", data, flow_style=True))

ONE_LINE = {"protocol", "time_convention", "schedules", "periods", "visits", "decisions", "inputs"}


def to_yaml(b: Brief) -> str:
    d = to_yaml_dict(b)
    parts = []
    for k, v in d.items():
        if k in ONE_LINE:
            v = [_Flow(x) for x in v] if isinstance(v, list) else _Flow(v)
        parts.append(yaml.dump({k: v}, Dumper=_Dumper, sort_keys=False, allow_unicode=True,
                               default_flow_style=None, width=10_000).rstrip())
    return "\n\n".join(parts) + "\n"


def decisions_md(b: Brief) -> str:
    """Reviewer decisions: the coder must follow these over any assumption elsewhere."""
    rows = [c for c in b.conflicts if c.needs_human]
    if not rows:
        return ""
    lines = ["## Reviewer decisions (already applied in Part A and Part B)", "",
             "| Id | Question | Answer |", "|---|---|---|"]
    for c in rows:
        ans = f"**{c.answer}**" if c.answer else "_OPEN: not answered yet_"
        lines.append(f"| {c.id} | {c.question or c.issue} | {ans} |")
    return "\n".join(lines) + "\n\n---\n\n"


def to_markdown(b: Brief, narrative: str) -> str:
    p = b.protocol
    head = f"# Protocol Brief — {p.id}" + (f" ({p.sponsor}, {p.version})" if p.sponsor or p.version else "")
    return (f"{head}\n\n{p.title}\n\nPart A is the narrative; Part B is the same content as YAML for the coder.\n\n"
            f"---\n\n{decisions_md(b)}## Part A — Narrative\n\n{narrative.strip()}\n\n---\n\n## Part B — YAML\n\n"
            f"```yaml\n{to_yaml(b)}```\n")


def write_handoff(run_dir: Path, b: Brief, narrative: str, doc, issues: list[dict]):
    h = run_dir / "handoff"
    h.mkdir(parents=True, exist_ok=True)
    (h / "brief.json").write_text(b.model_dump_json(indent=2), encoding="utf-8")
    (h / "brief.md").write_text(to_markdown(b, narrative), encoding="utf-8")
    from render import page_md                  # the template writer reads these pages and the check finds quotes on them
    (h / "protocol_pages.json").write_text(json.dumps(
        {str(pg.number): {"md": page_md(doc, pg), "text": pg.source_text or ""} for pg in doc.pages}, ensure_ascii=False),
        encoding="utf-8")
    idx = block_index(doc)
    cited = sorted({blk for s in _iter_src(b) for blk in s["blocks"] if blk in idx})
    (h / "blocks.json").write_text(json.dumps({k: idx[k] for k in cited}, indent=1, ensure_ascii=False), encoding="utf-8")
    (h / "decisions.json").write_text(json.dumps(
        {c.id: {"question": c.question or c.issue, "answer": c.answer, "resolved_by": c.resolved_by}
         for c in b.conflicts if c.needs_human}, indent=2, ensure_ascii=False), encoding="utf-8")
    log = run_dir / "55_apply_log.json"
    if log.exists():
        (h / "applied_decisions.json").write_text(log.read_text(encoding="utf-8"), encoding="utf-8")
    lines = ["# Extraction report", ""]
    errs = [i for i in issues if i["severity"] == "error"]
    lines.append(f"Open errors: {len(errs)}   warnings: {len(issues) - len(errs)}")
    lines += [f"- [{i['severity']}] {i['type']} {i['ref']}: {i['detail']}" for i in issues]
    counts = more_count(b)
    lines += ["", "## Kept in `more` (what the JSON fields could not hold; in brief.md Part B, read by the coder)",
              ("- " + ", ".join(f"{k}: {n}" for k, n in counts.items())) if counts else "- none"]
    if b.dropped:
        lines += ["", "## Skeleton ids left out on purpose"]
        lines += [f"- {x.id}: {x.reason}" for x in b.dropped]
    fix = run_dir / "45_fix_log.json"
    if fix.exists():
        fl = json.loads(fix.read_text(encoding="utf-8"))
        if fl:
            lines += ["", f"## Fix-up edits ({sum(x['status'] == 'applied' for x in fl)} applied, "
                          f"{sum(x['status'] == 'rejected' for x in fl)} rejected)"]
            lines += [f"- [{x['status']}] {x['decision']} {x['path']}: {x.get('reason') or x.get('why', '')}" for x in fl]
    lines += ["", "## Reviewer decisions"]
    lines += [f"- {c.id}: {c.question or c.issue} -> {c.answer}" for c in b.conflicts if c.needs_human]
    (h / "report.md").write_text("\n".join(lines) + "\n", encoding="utf-8")
    for f in ("coder_prompt.md", "check_coverage.py"):   # step 3 kit: same 2 files for every protocol
        shutil.copy(Path(__file__).parent / "codegen" / f, h / f)


def _iter_src(b: Brief):
    def walk(x):
        if isinstance(x, dict):
            if {"pages", "blocks", "rules"} <= x.keys():
                yield x
            for v in x.values():
                yield from walk(v)
        elif isinstance(x, list):
            for v in x:
                yield from walk(v)
    yield from walk(b.model_dump())
