"""The LLM stages of step 2. Each takes an `llm` with an async .call(...)."""
from __future__ import annotations

import asyncio
import json
import os
import re

from fileio import has_content, write_atomic
from llm import CHEAP, STRONG, prompt
from render import block_index, chunks, full_doc, tables as doc_tables
from apply_decisions import apply_all
from schema import (Brief, BriefA, BriefADetails, BriefAVisitPlan, BriefB1, BriefB2, Edits,
                    RuleRecord, Skeleton, SkeletonCore, SkeletonDetails, SweepOut, TableResult)

SYSTEM = prompt("system")


def _dump(obj) -> str:
    if isinstance(obj, list):
        return "[\n" + ",\n".join(_dump(x) for x in obj) + "\n]"
    return obj.model_dump_json() if hasattr(obj, "model_dump_json") else json.dumps(obj)


# ------------------------------------------------------------------ 1. skeleton
def skeleton_mode() -> str:
    """BRIEF_SKELETON: split (default, 2026-12-19) = core ids first, then answers/cases/inputs in a second call beside
    the tables and sweep; one = the single 2026-12-15 call that writes everything (ran past 600 s on 150 pages)."""
    return "one" if os.getenv("BRIEF_SKELETON", "split").strip().lower() == "one" else "split"


async def skeleton(llm, doc) -> Skeleton:
    return await llm.call(stage="skeleton", model=STRONG, system=SYSTEM,
                          prefix=prompt("skeleton"), payload="DOCUMENT:\n" + full_doc(doc),
                          out=Skeleton)


# Split skeleton: both calls send the document as the shared (cached) part and the task after it, so the details
# call - sent after the core answer - reads the document from the prompt cache.
async def skeleton_core(llm, doc) -> SkeletonCore:
    return await llm.call(stage="skeleton", model=STRONG, system=SYSTEM,
                          prefix="DOCUMENT:\n" + full_doc(doc), payload=prompt("skeleton_core"), out=SkeletonCore)


def details_mode() -> str:
    """BRIEF_DETAILS: split (default, 2026-12-22) = answers + cases in one call and site inputs in another, side by
    side (T5: one 13.8k-token answer took 169 s while the sweep was done in 95 s); one = the single details call."""
    return "one" if os.getenv("BRIEF_DETAILS", "split").strip().lower() == "one" else "split"


async def skeleton_details(llm, doc, core: SkeletonCore, run=None) -> SkeletonDetails:
    async def ask(stage: str) -> SkeletonDetails:
        saved = run / f"11_{stage}.json" if run is not None and stage != "skeleton_details" else None
        if saved is not None and has_content(saved):
            return SkeletonDetails.model_validate_json(saved.read_text(encoding="utf-8"))
        got = await llm.call(stage=stage, model=STRONG, system=SYSTEM, prefix="DOCUMENT:\n" + full_doc(doc),
                             payload=prompt(stage) + "\n\nSKELETON:\n" + core.model_dump_json(),
                             out=SkeletonDetails)          # one reply format for both halves: they can share the cache
        if saved is not None:
            write_atomic(saved, got.model_dump_json(indent=1))   # kept even when the other half fails
        return got

    if details_mode() == "one":
        return await ask("skeleton_details")
    got = await asyncio.gather(ask("skeleton_logic"), ask("skeleton_inputs"), return_exceptions=True)
    for x in got:
        if isinstance(x, BaseException):
            raise x
    logic, inputs = got
    return SkeletonDetails(decisions=logic.decisions, events=logic.events, inputs=inputs.inputs)


# ------------------------------------------------------------------ 2. tables
def schedule_tables(doc, sk: Skeleton) -> list[dict]:
    """Union of what the skeleton named and what the caption regex flagged: one missing doesn't drop a table."""
    want = set(sk.schedule_table_ids)
    return [t for t in doc_tables(doc) if want & set(t["parts"]) or t["is_soa"]]   # any part's id counts


async def tables(llm, doc, sk: Skeleton) -> list[TableResult]:
    prefix = prompt("table") + "\n\nSKELETON:\n" + sk.model_dump_json()
    jobs = [llm.call(stage="table", model=STRONG, system=SYSTEM, prefix=prefix,
                     payload=t["text"], out=TableResult) for t in schedule_tables(doc, sk)]
    return list(await asyncio.gather(*jobs))


# ------------------------------------------------------------------ 3. sweep
_PAGE_OF = re.compile(r"^p(\d+)_")


def _page_of(block_id: str, idx: dict) -> int | None:
    if block_id in idx:
        return idx[block_id]["page"]
    m = _PAGE_OF.match(block_id)
    return int(m.group(1)) if m else None


async def sweep(llm, doc, sk: Skeleton, size: int = 4, overlap: int = 1) -> list[RuleRecord]:
    idx = block_index(doc)
    prefix = prompt("sweep") + "\n\nSKELETON:\n" + sk.model_dump_json()   # same every call -> cached
    parts = chunks(doc, size, overlap)
    outs = await asyncio.gather(*[
        llm.call(stage="sweep", model=CHEAP, system=SYSTEM, prefix=prefix,
                 payload="PAGES:\n" + md, out=SweepOut) for _, md in parts])

    records, seen = [], {}
    for (pages, _), out in zip(parts, outs):
        for r in out.rules:
            seen_pages = set(pages)                             # pages this call actually read
            blocks = [b for b in r.blocks if b in idx and idx[b]["page"] in seen_pages]   # drop invented / off-chunk ids
            if not blocks:
                continue
            pg = sorted({_page_of(b, idx) for b in blocks} - {None})
            key = (tuple(sorted(blocks)), r.kind, tuple(sorted(r.applies_to)))
            if key in seen:                                     # overlap duplicate
                continue
            n = sum(1 for x in records if x.pages and x.pages[0] == pg[0]) + 1
            rec = RuleRecord(**{**r.model_dump(), "blocks": blocks},
                             rule_id=f"r_p{pg[0]}_{n}", pages=pg)
            seen[key] = rec.rule_id
            records.append(rec)
    return records


# ------------------------------------------------------------------ 4. merge
async def _merge_structure(llm, base: str) -> BriefA:
    instructions = prompt("merge_a")
    if getattr(llm, "provider", None) != "anthropic":
        return await llm.call(stage="merge_a", model=STRONG, system=SYSTEM,
                              prefix=instructions, payload=base, out=BriefA)

    # Claude limits strict schemas to 16 union fields. These two responses share the source material.
    prefix = instructions + "\n\n" + base
    plan = await llm.call(
        stage="merge_a_visits", model=STRONG, system=SYSTEM, prefix=prefix, out=BriefAVisitPlan,
        payload=("For this call, return only protocol, time_convention, schedules, and visits. "
                 "Reuse the skeleton's visit, schedule, and period IDs where applicable."))
    details = await llm.call(
        stage="merge_a_details", model=STRONG, system=SYSTEM, prefix=prefix, out=BriefADetails,
        payload=("For this call, return only periods, arms, dosing, and activities. "
                 "Use the finalized visit and schedule IDs below for all references. "
                 "Keep the period IDs used by the visits and the skeleton.\n\n"
                 "FINAL VISIT PLAN:\n" + plan.model_dump_json()))
    return BriefA(**plan.model_dump(), **details.model_dump())


async def merge(llm, sk: Skeleton, tabs: list[TableResult], rules: list[RuleRecord]) -> Brief:
    base = ("SKELETON:\n" + sk.model_dump_json() + "\n\nTABLE RESULTS:\n" + _dump(tabs)
            + "\n\nRULES:\n" + _dump(rules))
    a = await _merge_structure(llm, base)
    used_a = sorted(used_rule_ids(a))
    # B1 and B2 start with the same block (part A + inputs) -> B2 reuses B1's prompt cache.
    # The task instructions come after it, in the payload.
    shared = ("STRUCTURE (part A, final):\n" + a.model_dump_json()
              + "\n\nUSED_IN_A: " + json.dumps(used_a) + "\n\n" + base)
    b1: BriefB1 = await llm.call(stage="merge_b1", model=STRONG, system=SYSTEM, prefix=shared,
                                 payload=prompt("merge_b1"), out=BriefB1)
    # code, not the model, works out what is still unaccounted for
    used = used_rule_ids(a) | used_rule_ids(b1)
    left = [r for r in rules if r.rule_id not in used]
    kept = {e.id for e in b1.events} | {d.id for d in b1.decisions}
    lost = [x for x in [*sk.events, *sk.decisions] if x.id not in kept]
    b2: BriefB2 = await llm.call(
        stage="merge_b2", model=STRONG, system=SYSTEM, prefix=shared,
        payload=("LOGIC (part B1, final):\n" + b1.model_dump_json()
                 + "\n\nRULES NOT YET USED:\n" + _dump(left)
                 + "\n\nSKELETON IDS NOT IN THE BRIEF:\n" + _dump(lost)
                 + "\n\n" + prompt("merge_b2")),
        out=BriefB2)
    return Brief(**a.model_dump(), **b1.model_dump(), **b2.model_dump())


def used_rule_ids(model) -> set[str]:
    """All rule ids referenced in any src (works on Brief, BriefA, BriefB)."""
    found = set()

    def walk(x):
        if isinstance(x, dict):
            if "rules" in x and "blocks" in x and "pages" in x:
                found.update(x["rules"])
            if isinstance(x.get("sources"), list):          # single-call merge items cite rule ids directly
                found.update(r for r in x["sources"] if isinstance(r, str))
            for v in x.values():
                walk(v)
        elif isinstance(x, list):
            for v in x:
                walk(v)
    walk(model.model_dump())
    if hasattr(model, "not_scheduling"):
        found.update(n.rule_id for n in model.not_scheduling)
    return found


# ------------------------------------------------------------------ 5b. fix-ups
_PROTECTED = re.compile(r"^conflicts\[[^\]]*\](\.(question|options|answer|resolved_by))?$")


def _fix_guard(edit) -> str | None:
    """Fix-up may add conflicts but never rewrite an existing one's question/options/answer:
    saved reviewer answers are matched by question text."""
    if _PROTECTED.match(edit.path) and not edit.path.startswith("conflicts[+]"):
        return "protected: fix-up may not change an existing conflict's question, options or answer"
    return None


async def fixup(llm, brief: Brief, issues: list[dict], rules: list[RuleRecord],
                sk: Skeleton | None = None) -> tuple[Brief, list[dict]]:
    """Targeted edits (same path syntax as the apply step) on parts A and B; code applies them
    one by one and rejects any edit that breaks the brief. Returns (brief, edit log)."""
    refs = {i["ref"] for i in issues}
    concerned = [r for r in rules if r.rule_id in refs]
    stubs = [x for x in ([*sk.events, *sk.decisions] if sk else []) if x.id in refs]
    payload = ("ISSUES:\n" + json.dumps(issues, indent=1)
               + "\n\nRULES NAMED IN THE ISSUES:\n" + _dump(concerned)
               + "\n\nSKELETON ENTRIES NAMED IN THE ISSUES:\n" + _dump(stubs)
               + "\n\nBRIEF JSON:\n" + brief.model_dump_json())
    out: Edits = await llm.call(stage="fixup", model=STRONG, system=SYSTEM,
                                prefix=prompt("fix_unplaced"), payload=payload, out=Edits)
    return apply_all(brief, out.edits, guard=_fix_guard)


# ------------------------------------------------------------------ 5c. apply reviewer answers
async def decision_edits(llm, brief: Brief) -> list:
    """Targeted edits that make the brief JSON agree with the answered conflicts (applied by code)."""
    answered = [c for c in brief.conflicts if c.answer]
    if not answered:
        return []
    payload = ("ANSWERED CONFLICTS:\n" + _dump(answered) + "\n\nBRIEF JSON:\n" + brief.model_dump_json())
    out: Edits = await llm.call(stage="apply_decisions", model=STRONG, system=SYSTEM,
                                prefix=prompt("apply_decisions"), payload=payload, out=Edits)
    return out.edits


