"""Free (no model call) replay of the single-call merge on a finished staged run.

    python -X utf8 tools/single_merge_replay.py <staged run dir> <out dir>

It converts the run's reviewed staged brief (55_brief_final.json, else 45_brief_fixed.json) into the single-call answer
shape (SingleBrief) - decision branches and event effects become logic items, visits keep only what the tables lack -
then runs the single-call code path on it: assembly from the saved skeleton/tables/rules, the code checks, the coverage
manifest and the code-rendered brief.md. It measures what the single call would have to WRITE (tokens of the answer
JSON) against what the staged path wrote, and how big the coder's request becomes.

What it does NOT show: what a real model writes in one call, its time, or whether its meaning matches the protocol.
Those need the paid benchmark (docs/brief-single-merge-2026-12-15.md).
"""
from __future__ import annotations

import json
import shutil
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(HERE))

import render  # noqa: E402
import single_merge as sm  # noqa: E402
from schema import (Accounted, Brief, LogicItem, PathItem, RuleRecord, SArm, SConflict, SConvention, SDecision,  # noqa: E402
                    SDosing, SEvent, SInput, SingleBrief, SPeriod, SRelation, SScheduleChoice, Skeleton, SVisit,
                    TableResult)
from pydantic import TypeAdapter  # noqa: E402

TIMING = ("name", "schedule", "period", "week", "day", "day_from", "day_to", "window_before", "window_after", "mode",
          "note")


def to_single(b: Brief, tabs: list[TableResult], rules: list[RuleRecord], narrative: str) -> SingleBrief:
    table_visit = {}
    for t in tabs:
        for v in t.visits:
            table_visit.setdefault(v.id, (t, v))
    visits = []
    for v in b.visits:
        if v.id in table_visit:
            t, tv = table_visit[v.id]
            have = {**tv.model_dump(), "schedule": t.schedule, "period": tv.period or ""}
            diff = {k: getattr(v, k) for k in TIMING if getattr(v, k) != have.get(k) and getattr(v, k) is not None}
        else:
            diff = {k: getattr(v, k) for k in TIMING if getattr(v, k) is not None}
        visits.append(SVisit(id=v.id, anchor=v.anchor, dose=v.dose if v.dose is not None else -1,
                             last_dose=v.last_dose, set_json=json.dumps(diff, ensure_ascii=False) if diff else "{}",
                             sources=v.src.rules))
    logic, n = [], 0

    def add(applies, case, rule, inputs, changes, sources):
        nonlocal n
        n += 1
        logic.append(LogicItem(id=f"L{n}", applies_to=applies, case=case, rule=rule, inputs=inputs, if_missing="",
                               changes_dates=changes, sources=sources))
    for d in b.decisions:
        add([d.id, *([d.at] if d.at != "any" else [])], "", d.effect, [i.id for i in b.inputs if d.id in i.triggers],
            d.changes_dates, d.src.rules)
        for m in d.more:
            add([d.id], "", f"{m.what}: {m.text}", [], d.changes_dates, [])
    for e in b.events:
        for c in e.effects:
            add([e.id], c.case if len(e.effects) > 1 else "", c.effect, e.inputs, e.changes_dates, e.src.rules)
        for m in e.more:
            add([e.id], "", f"{m.what}: {m.text}", e.inputs, e.changes_dates, [])
    for kind in ("visits", "periods", "arms", "relations", "inputs", "schedules"):
        for x in getattr(b, kind):
            for m in x.more:
                add([getattr(x, "id", None) or getattr(x, "frm")], "", f"{m.what}: {m.text}", [], True, [])
    paths = []
    sec = narrative.split("### All patient paths", 1)[1].split("\n### ", 1)[0] if "### All patient paths" in narrative else ""
    for line in sec.splitlines():
        if line.startswith("P") and " " in line:
            paths.append(PathItem(id=f"P{len(paths) + 1}", text=line.split(" ", 1)[1], logic=[]))
    cited = {r for x in logic for r in x.sources} | {r for v in b.visits for r in v.src.rules}
    for kind in ("periods", "arms", "relations"):
        cited |= {r for x in getattr(b, kind) for r in x.src.rules}
    cited |= set(b.time_convention.src.rules) | set(b.dosing.src.rules)
    cited |= {r for c in b.conflicts for s in (c.side_a, c.side_b) if s for r in s.src.rules}
    acts = {a.activity for t in tabs for a in t.activities}
    accounted = [Accounted(rule_id=n.rule_id, how="not_scheduling", where=n.reason) for n in b.not_scheduling
                 if n.rule_id not in cited]
    done = cited | {a.rule_id for a in accounted}
    for a in b.activities:
        for r in a.src.rules:
            if r not in done and a.activity in acts:
                accounted.append(Accounted(rule_id=r, how="table", where=a.activity))
                done.add(r)
    tc = b.time_convention
    return SingleBrief(
        time_convention=SConvention(anchor_visit=tc.anchor_visit, day_zero_exists=tc.day_zero_exists,
                                    week_to_day=tc.week_to_day, target_date=tc.target_date,
                                    targets_from=tc.targets_from, sources=tc.src.rules),
        schedules=[SScheduleChoice(schedule=s.id, selected_by=s.selected_by or "") for s in b.schedules],
        periods=[SPeriod(id=p.id, from_visit=p.from_visit, to_visit=p.to_visit,
                         max_weeks=p.max_weeks if p.max_weeks is not None else -1,
                         extendable_by=p.extendable_by or "", sources=p.src.rules) for p in b.periods],
        arms=[SArm(id=a.id, at_visit=a.at_visit, ratio=a.ratio or "", arms=a.arms, rule=a.rule or "",
                   changes_dates=a.changes_dates, sources=a.src.rules) for a in b.arms],
        dosing=SDosing(route=b.dosing.route or "", every=b.dosing.every or "",
                       total_doses=b.dosing.total_doses if b.dosing.total_doses is not None else -1,
                       at_visits=b.dosing.at_visits, rules=b.dosing.rules, sources=b.dosing.src.rules),
        visits=visits,
        inputs=[SInput(id=i.id, type=i.type, stage=i.stage, choices=i.choices or [], triggers=i.triggers,
                       asked_at="", note=i.note or "") for i in b.inputs],
        decisions=[SDecision(id=d.id, what=d.what, at=d.at, values=d.values, changes_dates=d.changes_dates,
                             sources=[]) for d in b.decisions],
        events=[SEvent(id=e.id, name=e.name, trigger=e.trigger, inputs=e.inputs,
                       cases=[c.case for c in e.effects] if len(e.effects) > 1 else ["default"],
                       changes_dates=e.changes_dates, note=e.note or "", sources=[]) for e in b.events],
        relations=[SRelation(frm=r.frm, to=r.to, rule=r.rule, sources=r.src.rules) for r in b.relations],
        logic=logic, structures=[], paths=paths,
        conflicts=[SConflict(id=c.id, issue=c.issue, side_a=c.side_a.text if c.side_a else "",
                             side_a_sources=c.side_a.src.rules if c.side_a else [],
                             side_b=c.side_b.text if c.side_b else "",
                             side_b_sources=c.side_b.src.rules if c.side_b else [], assumption=c.assumption,
                             needs_human=c.needs_human, question=c.question, options=c.options, patches=[])
                   for c in b.conflicts],
        accounted=accounted, dropped=b.dropped)


def main(src: Path, out: Path) -> dict:
    out.mkdir(parents=True, exist_ok=True)
    for name in ("01_parse.json", "10_skeleton.json", "20_tables.json", "30_rules.json"):
        shutil.copy(src / name, out / name)
    staged_file = src / ("55_brief_final.json" if (src / "55_brief_final.json").exists() else "45_brief_fixed.json")
    staged = Brief.model_validate_json(staged_file.read_text(encoding="utf-8"))
    sk = Skeleton.model_validate_json((src / "10_skeleton.json").read_text(encoding="utf-8"))
    tabs = TypeAdapter(list[TableResult]).validate_json((src / "20_tables.json").read_text(encoding="utf-8"))
    rules = TypeAdapter(list[RuleRecord]).validate_json((src / "30_rules.json").read_text(encoding="utf-8"))
    narrative = (src / "60_narrative.md").read_text(encoding="utf-8") if (src / "60_narrative.md").exists() else ""
    doc = render.load(json.loads((src / "01_parse.json").read_text(encoding="utf-8")))

    ans = to_single(staged, tabs, rules, narrative)
    (out / sm.ANSWER_FILE).write_text(ans.model_dump_json(indent=1), encoding="utf-8")
    brief, patches, problems = sm.assemble(ans, sk, tabs, rules, doc)
    issues = sm.all_issues(brief, rules, doc, sk, tabs) + problems
    md = sm.render_md(brief, rules)
    from narrative import _overview  # noqa: F401 - render_md uses it
    from output import to_markdown, write_handoff
    write_handoff(out, brief, md, doc, issues)
    sm.write_extras(out, brief, sk, tabs, rules, doc)
    cover = json.loads((out / "handoff" / "coverage.json").read_text(encoding="utf-8"))
    prefix, payload = sm.request(sk, tabs, rules)
    costs = [json.loads(x) for x in (src / "costs.jsonl").read_text(encoding="utf-8").splitlines()] \
        if (src / "costs.jsonl").exists() else []
    staged_out = {s: sum(c["out"] for c in costs if c["stage"] == s) for s in
                  ("merge_a", "merge_b1", "merge_b2", "apply_decisions", "narrative_rules", "narrative_paths",
                   "narrative_where")}
    staged_secs = {s: round(sum(c["secs"] for c in costs if c["stage"] == s)) for s in staged_out}
    by_type = {}
    for i in issues:
        key = f"{i['severity']}:{i['type']}"
        by_type[key] = by_type.get(key, 0) + 1
    report = {
        "staged_brief_file": staged_file.name,
        "single_request_input_tokens": sm.tokens(sm.SYSTEM + prefix + payload),
        "single_answer_tokens (content the one call writes, before its thinking tokens)":
            sm.tokens(ans.model_dump_json()),
        "staged_merge_json_tokens (40_brief_merged.json content)":
            sm.tokens(Brief.model_validate_json((src / "40_brief_merged.json").read_text(encoding="utf-8"))
                      .model_dump_json()) if (src / "40_brief_merged.json").exists() else None,
        "staged_output_tokens_logged (incl. thinking)": staged_out,
        "staged_seconds_logged (sum of calls)": staged_secs,
        "brief_md_chars": {"single (code-rendered)": len(to_markdown(brief, md)),
                           "staged": len((src / "handoff" / "brief.md").read_text(encoding="utf-8"))
                           if (src / "handoff" / "brief.md").exists() else None},
        "logic_items": len(brief.logic), "paths": len(brief.paths),
        "coverage_counts": cover["counts"], "rules_total": cover["rules_total"],
        "issues_by_type": by_type,
    }
    try:
        from template_writer import request_prefix
        _, info = request_prefix(out)
        report["coder_request_tokens"] = {k: v for k, v in info.items() if "tokens" in k}
    except Exception as error:  # noqa: BLE001
        report["coder_request_tokens"] = f"not measured: {error}"
    (out / "replay_report.json").write_text(json.dumps(report, indent=1, ensure_ascii=False), encoding="utf-8")
    return report


if __name__ == "__main__":
    print(json.dumps(main(Path(sys.argv[1]), Path(sys.argv[2])), indent=1, ensure_ascii=False))
