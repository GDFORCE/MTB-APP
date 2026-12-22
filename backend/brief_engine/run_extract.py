"""Step 2 orchestrator:  01_parse.json (LlamaParse)  ->  handoff/brief.md (+ brief.json, report.md ...)

Runs until the brief is checked/fixed. If it has open questions for the reviewer it STOPS
(review_status.json = awaiting_review). Answer them in the UI (api.py) or `python resolve.py <run_dir>`,
then run this again: finished stages are skipped, and the narrative + handoff are written WITH the answers.

    python run_extract.py runs/bp11_301            # expects runs/bp11_301/01_parse.json
    python run_extract.py runs/bp11_301 --redo merge   # re-run from a stage (deletes its checkpoint and later ones)

Every stage is checkpointed (runs/<id>/1x_*.json); re-runs skip finished stages for free.
"""
from __future__ import annotations

import argparse
import asyncio
import json
from pathlib import Path

from pydantic import TypeAdapter

import render
from fileio import has_content, write_atomic
from apply_decisions import apply_all
import resolve
import single_merge
import stages
from checks import FIXABLE, check, narrative_coverage
from llm import LLM, cost_summary
from narrative import write_narrative
from output import write_handoff
from schema import (Brief, RuleRecord, Skeleton, SkeletonCore, SkeletonDetails, TableResult, core_skeleton,
                    join_skeleton)

ORDER = ["skeleton", "tables", "sweep", "merge", "fix", "apply", "narrative"]   # review sits between fix and apply
FILES = {"skeleton": "10_skeleton.json", "skeleton_core": "10_skeleton_core.json",
         "skeleton_details": "11_skeleton_details.json", "tables": "20_tables.json", "sweep": "30_rules.json",
         "merge": "40_brief_merged.json", "fix": "45_brief_fixed.json", "apply": "55_brief_final.json",
         "narrative": "60_narrative.md"}


STAGES = ["parse", "render", "skeleton", "skeleton_details", "tables", "sweep", "merge", "fix", "review", "apply", "narrative", "handoff"]


def progress(run: Path, stage: str, state: str = "running", **extra):
    """runs/<id>/progress.json: {"stages": {stage: running|done|waiting|error}, "current": ..., ...}
    Read by the UI to show where the pipeline is."""
    p = run / "progress.json"
    try:
        d = json.loads(p.read_text(encoding="utf-8")) if p.exists() else {"stages": {}}
    except ValueError:
        d = {"stages": {}}
    d.setdefault("stages", {})[stage] = state
    d["current"] = stage
    d.update(extra)
    write_atomic(p, json.dumps(d, indent=1))          # the UI never reads a half-written file


async def cached(run: Path, name: str, typ, make):
    p = run / FILES[name]
    if has_content(p):                               # empty file from a crash = not done
        raw = p.read_text(encoding="utf-8")
        return raw if typ is str else TypeAdapter(typ).validate_json(raw)
    val = await make()
    write_atomic(p, val if typ is str else TypeAdapter(typ).dump_json(val, indent=2).decode())
    return val


async def run_pipeline(run: Path, llm, max_fix_rounds: int = 2) -> Brief:
    progress(run, "render")
    doc = render.load(json.loads((run / "01_parse.json").read_text(encoding="utf-8")))
    (run / "05_render_report.json").write_text(json.dumps(
        {"parser_version": doc.parser_version, "warnings": doc.warnings,
         "low_coverage_pages": render.repair(doc)}, indent=1), encoding="utf-8")
    progress(run, "render", "done")

    async def step(name, typ, make):
        progress(run, name)
        val = await cached(run, name, typ, make)
        progress(run, name, "done")
        return val

    from checks import skeleton_issues                    # answers, cases and site inputs, checked by code (no call)
    unknown: list[str] = []
    if stages.skeleton_mode() == "one" or has_content(run / FILES["skeleton"]):   # a run saved whole keeps its skeleton
        sk = await step("skeleton", Skeleton, lambda: stages.skeleton(llm, doc))
        tabs, rules = await asyncio.gather(                   # independent -> run together
            step("tables", list[TableResult], lambda: stages.tables(llm, doc, sk)),
            step("sweep", list[RuleRecord], lambda: stages.sweep(llm, doc, sk)))
    else:
        # split (2026-12-19): the ids first, then answers/cases/inputs beside the tables and sweep (which read only
        # the ids); joined by code into the same 10_skeleton.json as before.
        progress(run, "skeleton")
        core = await cached(run, "skeleton_core", SkeletonCore, lambda: stages.skeleton_core(llm, doc))
        progress(run, "skeleton", "done")
        ids = core_skeleton(core)
        det, tabs, rules = await asyncio.gather(
            step("skeleton_details", SkeletonDetails, lambda: stages.skeleton_details(llm, doc, core, run)),
            step("tables", list[TableResult], lambda: stages.tables(llm, doc, ids)),
            step("sweep", list[RuleRecord], lambda: stages.sweep(llm, doc, ids)))
        sk, unknown = join_skeleton(core, det)
        write_atomic(run / FILES["skeleton"], sk.model_dump_json(indent=2))
    problems = skeleton_issues(sk, doc) + [
        {"type": "details_unknown_id", "ref": x, "severity": "warn",
         "detail": "the details call answered for an id the skeleton does not have (not added)"} for x in unknown]
    write_atomic(run / "10_skeleton_problems.json", json.dumps(problems, ensure_ascii=False, indent=1))
    how = single_merge.mode()
    single = how != "staged"                  # single and parallel share everything after the merge
    made = single_merge.method(run) or ("staged" if has_content(run / FILES["merge"]) else None)
    if made and made != how:
        raise RuntimeError(f"this run's brief was merged with BRIEF_MERGE={made}; rerun from the merge "
                           f"(run_extract.py {run} --redo merge) to switch methods")
    if how == "parallel":                     # focused calls side by side, joined by code, one review call
        import parallel_merge
        brief = await step("merge", Brief, lambda: parallel_merge.merge(run, llm, sk, tabs, rules, doc))
    elif single:                              # BRIEF_MERGE=single: one call writes the coder brief, code builds the rest
        brief = await step("merge", Brief, lambda: single_merge.merge(run, llm, sk, tabs, rules, doc))
    else:
        brief = await step("merge", Brief, lambda: stages.merge(llm, sk, tabs, rules))

    def all_checks(b):
        return single_merge.all_issues(b, rules, doc, sk, tabs, run) if single else check(b, rules, doc, sk, tabs)

    async def fix_loop():                     # targeted edits on parts A and B, applied + checked by code
        if single:
            return await single_merge.fix(run, llm, brief, rules, doc, sk, tabs, max_fix_rounds)
        b, log = brief, []
        for n in range(1, max_fix_rounds + 1):
            todo = [i for i in check(b, rules, doc, sk, tabs) if i["type"] in FIXABLE and i["severity"] == "error"]
            if not todo:
                break
            b, lg = await stages.fixup(llm, b, todo, rules, sk)
            log += [{"round": n, **x} for x in lg]
        write_atomic(run / "45_fix_log.json", json.dumps(log, indent=1, ensure_ascii=False))
        return b
    brief = await step("fix", Brief, fix_loop)
    issues = all_checks(brief) + (single_merge.open_meaning(run) if single else [])

    # ---- reviewer questions must be answered before the final output is written
    brief = resolve.with_answers(run, brief)
    open_q = [c.id for c in brief.conflicts if c.needs_human and not c.answer]
    (run / "costs_summary.json").write_text(json.dumps(cost_summary(run), indent=1), encoding="utf-8")
    if open_q:
        (run / "review_status.json").write_text(json.dumps(
            {"status": "awaiting_review", "pending": open_q, "open_errors":
             [i for i in issues if i["severity"] == "error"]}, indent=1), encoding="utf-8")
        progress(run, "review", "waiting")
        return None
    progress(run, "review", "done")

    async def do_apply():                     # make the JSON/YAML agree with the answers
        if single:                            # picked options apply their saved patches by code
            final, log = await single_merge.apply_answers(run, llm, brief)
            redo = [i for i in all_checks(final) if i["type"] in single_merge.FIXABLE and i["severity"] == "error"]
            if log and redo:                  # revalidate what the answers touched: one targeted repair
                final, more = await single_merge.repair(llm, final, redo, rules)
                log += [{"round": "after answers", **x} for x in more]
            write_atomic(run / "55_apply_log.json", json.dumps(log, indent=1, ensure_ascii=False))
            return final
        reviewed = brief
        edits = await stages.decision_edits(llm, reviewed)
        final, log = apply_all(reviewed, edits)
        write_atomic(run / "55_apply_log.json", json.dumps(log, indent=1, ensure_ascii=False))
        return final
    brief = await step("apply", Brief, do_apply)
    issues = all_checks(brief) + (single_merge.open_meaning(run) if single else [])

    async def rendered():                     # single: brief.md Part A is written by code from the brief
        return single_merge.render_md(brief, rules)
    narr = await step("narrative", str, rendered if single else lambda: write_narrative(run, llm, brief))
    issues += narrative_coverage(brief, narr)
    progress(run, "handoff")
    write_handoff(run, brief, narr, doc, issues)
    if single:
        single_merge.write_extras(run, brief, sk, tabs, rules, doc)
    if how == "parallel":
        import parallel_merge
        parallel_merge.write_coder_brief(run, brief, sk, tabs, rules)
    progress(run, "handoff", "done")
    (run / "review_status.json").write_text(json.dumps({"status": "done", "pending": []}, indent=1), encoding="utf-8")
    (run / "costs_summary.json").write_text(json.dumps(cost_summary(run), indent=1), encoding="utf-8")
    return brief


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("run_dir")
    ap.add_argument("--redo", choices=ORDER)
    a = ap.parse_args()
    run = Path(a.run_dir)
    if a.redo:
        for name in ORDER[ORDER.index(a.redo):]:
            (run / FILES[name]).unlink(missing_ok=True)
        if a.redo == "skeleton":                   # the split skeleton's two answers go with it
            for name in ("skeleton_core", "skeleton_details"):
                (run / FILES[name]).unlink(missing_ok=True)
            for name in ("11_skeleton_logic.json", "11_skeleton_inputs.json"):
                (run / name).unlink(missing_ok=True)
        if ORDER.index(a.redo) <= ORDER.index("merge"):
            for name in (single_merge.METHOD_FILE, single_merge.ANSWER_FILE, single_merge.PATCH_FILE,
                         "40_assembly_problems.json", single_merge.VERIFY_FILE, "42_review.json", "42_review_log.json"):
                (run / name).unlink(missing_ok=True)
            for part in run.glob("41_part_*.json"):
                part.unlink()
        for part in (run / "narrative_parts").glob("narrative_*.json"):
            part.unlink()
        if ORDER.index(a.redo) <= ORDER.index("fix"):
            (run / "45_fix_log.json").unlink(missing_ok=True)
    done = asyncio.run(run_pipeline(run, LLM(run)))
    if done is None:
        st = json.loads((run / "review_status.json").read_text(encoding="utf-8"))
        print(f"Waiting for reviewer answers: {st['pending']}\n"
              f"Answer in the UI or: python resolve.py {run}   then run this command again.")
    else:
        print((run / "handoff" / "report.md").read_text(encoding="utf-8"))
    print(json.dumps(cost_summary(run), indent=1))


if __name__ == "__main__":
    main()
