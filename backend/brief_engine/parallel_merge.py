"""Parallel focused merge (BRIEF_MERGE=parallel, 2026-12-15): one final brief, several focused calls side by side.

    shared prefix (cached, sent once by a tiny warm-up call): instructions + skeleton + tables + every sweep rule
    focused calls, side by side, same prefix, role in the payload (BRIEF_PARALLEL_GROUPS, default four):
        timing      time convention, periods, visits (anchors, corrections), relations, timing rules
        decisions   schedules' selection, arms, inputs, decisions and every value's outcome
        paths       events and every case's effect, repeats/cycles, cancellations, end of participation, paths
        activities  dosing, conditional activities, treatment dependencies
    code        joins the parts without rewriting them (owner first; duplicates reported; convention inputs
                `dn_answer` / `en_date` declared from the decision / event when a part reads one nobody declared)
                and builds everything else exactly as the single-call path does (single_merge.assemble)
    review      one call with the same prefix: links the parts, fixes contradictions and the code's findings,
                turns conflict hints into questions; returns only edits, new conflicts and accounted rules
    then        the single-call path's checks, meaning check, targeted repair, reviewer patches and code-rendered
                brief.md (single_merge.fix / apply_answers / render_md), plus handoff/coder_brief.json

Each part is saved (41_part_<group>.json) as soon as it is written, so a failed call is the only one paid again.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
from pathlib import Path

from apply_decisions import apply_all
from fileio import has_content, write_atomic
from llm import STRONG, prompt
import single_merge as sm
from schema import (Ack, Brief, Part, ReviewOut, RuleRecord, SConvention, SDosing, SInput, SingleBrief, Skeleton,
                    TableResult)

PART_FILE = "41_part_{}.json"
REVIEW_FILE = "42_review.json"

# 2026-12-16 (owner; ARENA hand walk-through): a subject finishing SSA-P2 at Week 66 without SS4-E got an ET visit, because
# the brief's only end of treatment was event E1 (early discontinuation) and its input last_dose_date is also entered at a
# normal end. Every schedule now needs its own normal completion, and an input the site enters in several situations
# must not mean that one event happened.
COMPLETION_TASK = (
    "NORMAL COMPLETION: for EVERY schedule write one logic item with case \"completion\" whose applies_to names the "
    "schedule's last visit(s) and the visits that follow a normal end: what happens after the last scheduled visit when "
    "the patient does not go on to another part of the study (follow-up visits and their dates, whether an early-"
    "termination visit is done - usually it is NOT: it is for early stops), as the protocol states it, and add it to "
    "that schedule's path(s). An input the site enters at a normal end as well as at an early stop (e.g. the last dose "
    "date) must not by itself mean an early-stop event happened: the early-stop event needs its own trigger (its date "
    "before the end of treatment, or a reason), stated in the event's trigger.")

ROLES = {
    "timing": {
        "letter": "T", "owns": ["time_convention", "periods", "visits", "relations"],
        "kinds": ["timing", "window", "period", "screening", "eligibility_timing"],
        "task": "TIMING & MAPPINGS. Write time_convention, periods, visits (one entry for EVERY visit id: anchor, dose, "
                "set_json corrections) and relations (every date dependency). Logic items: date formulas, windows, "
                "minimum/maximum gaps, what each visit counts from, planned vs actual dates, rescheduling and "
                "recalculation rules. Not yours: decision outcomes, event effects, repeats/cycles, activities, dosing."},
    "decisions": {
        "letter": "D", "owns": ["schedules", "arms", "inputs", "decisions"],
        "kinds": ["condition"],
        "task": "INPUTS & DECISIONS. Write schedules (selected_by), arms, inputs (EVERY input any rule needs. FIRST the "
                "enrolment dates: type date, stage `initial`, one for the planned date of the anchor visit (Day 0/1) "
                "and one for every other visit the protocol dates before it, e.g. screening - without them a new "
                "patient has no dates until a visit is attended; then decision answers and event dates (the skeleton's input ids; "
                "`dn_answer` / `en_date` only where the skeleton has none), measured values, flags; type, choices, "
                "stage, asked_at on each schedule/arm/path, validation range in note) and decisions. Logic items: "
                "for EVERY value of EVERY decision, its condition and outcome (which visits, schedule or arm follow, "
                "what stops, what is asked again), and how decisions depend on each other. Not yours: event effects, "
                "repeats/cycles, timing formulas, activities, dosing."},
    "paths": {
        "letter": "E", "owns": ["events", "paths", "dropped"],
        "kinds": ["event_effect", "repeat", "stop"],
        "task": "PATHS & EVENTS. Write events (trigger, inputs, cases), dropped (skeleton events/decisions left out, "
                "with the reason) and paths (every path the protocol allows: one line each; list your logic ids, and "
                "name decision ids and values in the text). Logic items: EVERY case of EVERY event (visits added, "
                "cancelled, held, moved; early termination; end of participation and what still happens after it), "
                "repeating visits and cycles (interval, counted from planned or actual, count or stop condition, "
                "window per repeat), conditional visit activation, unscheduled visits. "
                + COMPLETION_TASK + " Not yours: decision outcomes, timing formulas of the fixed grid, activities, dosing."},
    "activities": {
        "letter": "A", "owns": ["dosing"],
        "kinds": ["activity", "dosing"],
        "task": "ACTIVITIES & TREATMENT. Write dosing. Logic items: activities done only for some patients, visits or "
                "results (with the condition), the dosing schedule, dose holds, delays, reductions and stops, and "
                "treatment dependencies that change visits or dosing. An activity rule the table rows already state "
                "exactly is `accounted` how \"table\" with where = the activity name. Not yours: decision outcomes, "
                "event effects, timing formulas, repeats/cycles of visits."},
}
SINGLE_FIELDS = ("time_convention", "dosing")
LIST_FIELDS = ("schedules", "periods", "arms", "visits", "inputs", "decisions", "events", "relations", "logic",
               "structures", "paths", "conflicts", "accounted", "dropped")


def groups() -> list[list[str]]:
    """BRIEF_PARALLEL_GROUPS: comma-separated calls, '+' joins roles in one call, e.g. "timing+decisions,paths+activities"
    for two calls. Every role must appear once."""
    raw = (os.getenv("BRIEF_PARALLEL_GROUPS") or "timing,decisions,paths,activities").replace(" ", "")
    out = [[r for r in g.split("+") if r] for g in raw.split(",") if g]
    flat = [r for g in out for r in g]
    unknown = sorted(set(flat) - set(ROLES))
    if unknown or sorted(flat) != sorted(ROLES):
        raise ValueError(f"BRIEF_PARALLEL_GROUPS must name each of {sorted(ROLES)} once (got {raw!r})")
    return out


def group_name(group: list[str]) -> str:
    return "+".join(group)


def assigned(group: list[str], rules: list[RuleRecord]) -> list[str]:
    kinds = {k for r in group for k in ROLES[r]["kinds"]}
    return [r.rule_id for r in rules if r.kind in kinds]


def shared_prefix(sk: Skeleton, tabs: list[TableResult], rules: list[RuleRecord]) -> str:
    """Identical for every focused call and the review: sent once, then read from the prompt cache."""
    single_prefix, _ = sm.request(sk, tabs, rules)
    return prompt("parallel_merge") + single_prefix


def role_payload(group: list[str], rules: list[RuleRecord]) -> str:
    letters = ", ".join(f"{r}: L{ROLES[r]['letter']}" for r in group)
    mine = assigned(group, rules)
    return ("YOUR ROLE: " + " + ".join(r.upper() for r in group) + f"\nId letters: {letters}\n\n"
            + "\n\n".join(ROLES[r]["task"] for r in group)
            + f"\n\nRULES ASSIGNED TO YOU ({len(mine)}; each cited in your `sources` or listed in `accounted`):\n"
            + " ".join(mine))


# ------------------------------------------------------------------ joining the parts (code only)
def _owner(field: str) -> list[str]:
    return [r for r, spec in ROLES.items() if field in spec["owns"]]


def _key(field: str, item) -> str:
    if field == "relations":
        return f"{item.frm}->{item.to}:{' '.join(item.rule.split()).lower()}"
    if field == "schedules":
        return item.schedule
    if field == "accounted":
        return item.rule_id
    return getattr(item, "id", None) or json.dumps(item.model_dump(), sort_keys=True)


def _rename(part: Part, old: str, new: str) -> None:
    """A logic / structure / conflict id taken by an earlier part: renamed inside this part only."""
    for x in part.logic:
        if x.id == old:
            x.id = new
    for x in part.structures:
        if x.id == old:
            x.id = new
    for p in part.paths:
        p.logic = [new if i == old else i for i in p.logic]
    for c in part.conflicts:
        if c.id == old:
            c.id = new
        for patch in c.patches:
            for e in patch.edits:
                e.path = e.path.replace(f"[id={old}]", f"[id={new}]")
                e.decision = new if e.decision == old else e.decision


def skeleton_aliases(sk: Skeleton) -> dict[str, str]:
    """`dn_answer` / `en_date` -> the skeleton's own id for that input, when the skeleton read exactly one (2026-12-16,
    NCT01086358: the parts wrote d1_answer, the skeleton said eligibility; skeleton_input_lost cost a repair call)."""
    by: dict[str, list] = {}
    for i in getattr(sk, "inputs", None) or []:
        targets = {t.strip().upper() for t in i.decides or []}
        m = re.fullmatch(r"with\s+(E\w+)", (i.asked or "").strip(), re.I)
        if m:
            targets.add(m.group(1).upper())
        for t in targets:
            by.setdefault(t, []).append(i)
    out = {}
    for target, ins in by.items():
        if target.startswith("D"):
            got, name = [i for i in ins if i.type != "date"], f"{target.lower()}_answer"
        elif target.startswith("E"):
            got, name = [i for i in ins if i.type == "date"], f"{target.lower()}_date"
        else:
            continue
        if len(got) == 1 and got[0].id != name:
            out[name] = got[0].id
    return out


def _use_skeleton_ids(part: Part, aliases: dict[str, str]) -> Part:
    """Rewrite convention input ids to the skeleton's everywhere in one part (ids, references, rule text, patches);
    an input declared under both names is kept once."""
    if not aliases:
        return part
    text = part.model_dump_json()
    for old, new in aliases.items():
        text = re.sub(rf"\b{re.escape(old)}\b", new, text)
    out = Part.model_validate_json(text)
    seen: set[str] = set()
    out.inputs = [i for i in out.inputs if not (i.id in seen or seen.add(i.id))]
    return out


def consolidate(parts: dict[str, Part], sk: Skeleton) -> tuple[SingleBrief, list[dict]]:
    """Join the parts into one answer without rewriting any item. Owners' items come first; a second item with the same
    id is reported (an owned record) or renamed (logic, structures, conflicts). Convention input ids that the skeleton
    names otherwise take the skeleton's id first."""
    aliases = skeleton_aliases(sk)
    parts = {g: _use_skeleton_ids(p, aliases) for g, p in parts.items()}
    problems: list[dict] = []
    owner_first = list(parts)                             # parts in group order

    def ordered(field: str) -> list[str]:
        owners = _owner(field)
        return ([g for g in owner_first if set(g.split("+")) & set(owners)]
                + [g for g in owner_first if not set(g.split("+")) & set(owners)])

    joined: dict[str, list] = {f: [] for f in LIST_FIELDS}
    for field in LIST_FIELDS:
        seen: dict[str, str] = {}
        for g in ordered(field):
            for item in list(getattr(parts[g], field)):
                k = _key(field, item)
                if k in seen:
                    if field in ("logic", "structures", "conflicts"):
                        new = f"{k}_{g.split('+')[0][0].upper()}"
                        _rename(parts[g], k, new)
                        problems.append(sm._issue("duplicate_across_parts", new, f"{field} id {k} was used by "
                                                  f"{seen[k]} and {g}; renamed to {new} in {g}", "warn"))
                        k = _key(field, item)
                    elif field in ("relations", "accounted"):
                        continue
                    else:
                        problems.append(sm._issue("duplicate_across_parts", k, f"{field} {k} written by {seen[k]} "
                                                  f"and {g}; kept {seen[k]}'s", "warn"))
                        continue
                    if k in seen:
                        continue
                seen[k] = g
                joined[field].append(item)
            if g not in [x for x in ordered(field) if set(x.split("+")) & set(_owner(field))] and getattr(parts[g], field) \
                    and _owner(field) and field not in ("inputs", "logic", "structures", "conflicts", "accounted"):
                problems.append(sm._issue("outside_role", g, f"wrote {field}, owned by {_owner(field)} (kept where "
                                          "no owner wrote the same id)", "warn"))
    single = {}
    for field in SINGLE_FIELDS:
        got = [x for g in ordered(field) for x in getattr(parts[g], field)]
        single[field] = got[0] if got else None
        if not got:
            problems.append(sm._issue("dangling_ref", field, f"no part wrote {field}"))
    tc = single["time_convention"] or SConvention(anchor_visit="", day_zero_exists=False, week_to_day="",
                                                  target_date="", targets_from="", sources=[])
    dosing = single["dosing"] or SDosing(route="", every="", total_doses=-1, at_visits=[], rules=[], sources=[])

    # convention inputs a part reads that nobody declared: their shape follows from the decision / event itself
    declared = {i.id for i in joined["inputs"]}
    read = {i for x in joined["logic"] for i in x.inputs} | {i for e in joined["events"] for i in e.inputs}
    dec = {d.id.lower(): d for d in joined["decisions"]}
    evt = {e.id.lower(): e for e in joined["events"]}
    stubs = {i.id: i for i in getattr(sk, "inputs", None) or []}
    for name in sorted(read - declared):
        m = re.fullmatch(r"(.+)_(answer|date)", name)
        if name in stubs:                                 # the skeleton read it: declared as the skeleton read it
            s = stubs[name]
            with_event = (s.asked or "").lower().startswith("with ")
            joined["inputs"].append(SInput(
                id=name, type=s.type if s.type in ("date", "bool", "choice", "number", "text") else "text",
                stage="any" if with_event else s.asked, choices=list(s.choices or []), triggers=list(s.decides or []),
                asked_at=s.asked if with_event else "", note=f"declared by code from the skeleton: {s.what}"))
        elif m and m.group(2) == "answer" and m.group(1) in dec:
            d = dec[m.group(1)]
            joined["inputs"].append(SInput(id=name, type="choice", stage=d.at, choices=d.values, triggers=[d.id],
                                           asked_at="", note="declared by code from the decision"))
        elif m and m.group(2) == "date" and m.group(1) in evt:
            e = evt[m.group(1)]
            joined["inputs"].append(SInput(id=name, type="date", stage="any", choices=[], triggers=[e.id],
                                           asked_at=f"with {e.id}", note="declared by code from the event"))
    if "actual_visit_dates" not in {i.id for i in joined["inputs"]}:
        joined["inputs"].append(SInput(id="actual_visit_dates", type="map", stage="ongoing", choices=[], triggers=[],
                                       asked_at="at every visit", note=""))

    cited = {r for x in [*joined["logic"], *joined["structures"]] for r in x.sources}
    cited |= {r for f in ("periods", "arms", "visits", "decisions", "events", "relations") for x in joined[f]
              for r in x.sources} | set(tc.sources) | set(dosing.sources)
    cited |= {r for c in joined["conflicts"] for r in [*c.side_a_sources, *c.side_b_sources]}
    joined["accounted"] = [a for a in joined["accounted"] if not (a.how == "not_scheduling" and a.rule_id in cited)]
    return SingleBrief(time_convention=tc, dosing=dosing, **joined), problems


# ------------------------------------------------------------------ the merge stage
def _brief_view(b: Brief) -> str:
    """What the review reads: the joined brief without activities (in the tables above) and without src."""
    d = b.model_dump(exclude={"activities", "protocol", "not_scheduling"})

    def strip(x):
        if isinstance(x, dict):
            return {k: strip(v) for k, v in x.items() if k != "src" and v not in (None, [], "")}
        if isinstance(x, list):
            return [strip(v) for v in x]
        return x
    return sm._json(strip(d))


async def merge(run: Path, llm, sk: Skeleton, tabs: list[TableResult], rules: list[RuleRecord], doc) -> Brief:
    write_atomic(run / sm.METHOD_FILE, "parallel\n")
    prefix = shared_prefix(sk, tabs, rules)
    calls = groups()
    todo = [g for g in calls if not has_content(run / PART_FILE.format(group_name(g)))]
    if todo:
        sm.check_limits(prefix, max((role_payload(g, rules) for g in todo), key=len))
        if len(todo) > 1:                     # one tiny call writes the shared prefix to the cache for the others
            await llm.call(stage="parallel_warm", model=STRONG, system=sm.SYSTEM, prefix=prefix,
                           payload="Reply ok=true. Nothing else.", out=Ack)

    async def one(g):
        f = run / PART_FILE.format(group_name(g))
        if has_content(f):
            return Part.model_validate_json(f.read_text(encoding="utf-8"))
        part = await llm.call(stage=f"part_{group_name(g)}", model=STRONG, system=sm.SYSTEM, prefix=prefix,
                              payload=role_payload(g, rules), out=Part)
        write_atomic(f, part.model_dump_json(indent=1))     # saved at once: a later failure never re-pays it
        return part

    # every part runs to its end even when another fails, so each finished part is saved and never paid again
    got = await asyncio.gather(*[one(g) for g in calls], return_exceptions=True)
    failed = [x for x in got if isinstance(x, BaseException)]
    if failed:
        raise failed[0]
    parts = dict(zip([group_name(g) for g in calls], got))
    ans, problems = consolidate(parts, sk)
    write_atomic(run / sm.ANSWER_FILE, ans.model_dump_json(indent=1))
    brief, patches, more = sm.assemble(ans, sk, tabs, rules, doc)
    problems += more

    # the global review: links parts, settles contradictions, turns conflict hints into questions
    review_file = run / REVIEW_FILE
    if has_content(review_file):
        review = ReviewOut.model_validate_json(review_file.read_text(encoding="utf-8"))
    else:
        issues = [i for i in sm.all_issues(brief, rules, doc, sk, tabs) + problems
                  if i["severity"] == "error" or i["type"] in ("duplicate_across_parts", "outside_role")]
        hints = [r for r in rules if r.kind == "conflict_hint"]
        payload = (prompt("parallel_review")
                   + "\n\nCODE ISSUES:\n" + json.dumps(issues, indent=1, ensure_ascii=False)
                   + "\n\nCONFLICT HINT RULES: " + " ".join(r.rule_id for r in hints)
                   + "\n\nID INDEX:\n" + sm.id_index(brief)
                   + "\n\nBRIEF (joined parts; activities are the table rows above):\n" + _brief_view(brief))
        review = await llm.call(stage="parallel_review", model=STRONG, system=sm.SYSTEM, prefix=prefix,
                                payload=payload, out=ReviewOut)
        write_atomic(review_file, review.model_dump_json(indent=1))
    brief, log = apply_all(brief, review.edits, guard=sm._guard)
    ctx = sm._Ctx(rules, doc)
    taken = {c.id for c in brief.conflicts}
    new_conflicts, new_patches = sm.convert_conflicts(ctx, [c for c in review.conflicts if c.id not in taken])
    cited = {r for x in [*brief.logic, *brief.structures] for r in x.sources}
    extra_ns = sm.account(ctx, review.accounted, brief.activities, brief.visits, brief.schedules, problems)
    brief = brief.model_copy(update={
        "conflicts": [*brief.conflicts, *new_conflicts],
        "not_scheduling": [*brief.not_scheduling, *(n for n in extra_ns if n.rule_id not in cited
                                                    and n.rule_id not in {x.rule_id for x in brief.not_scheduling})]})
    patches.update(new_patches)
    write_atomic(run / sm.PATCH_FILE, json.dumps(patches, indent=1, ensure_ascii=False))
    write_atomic(run / "40_assembly_problems.json", json.dumps(problems, indent=1, ensure_ascii=False))
    write_atomic(run / "42_review_log.json", json.dumps(log, indent=1, ensure_ascii=False))
    return Brief.model_validate(brief.model_dump())


# ------------------------------------------------------------------ the one final JSON for the coder
SECTION = {"T": "timing_and_mappings", "D": "inputs_and_decisions", "E": "pathways_and_events",
           "A": "activities_and_treatment"}


def _section_of(item_id: str) -> str:
    m = re.match(r"[LX]([TDEA])\d", item_id)
    return SECTION[m.group(1)] if m else "cross_section_dependencies"


def coder_brief(b: Brief, sk: Skeleton, tabs: list[TableResult], rules: list[RuleRecord], cover: dict) -> dict:
    """handoff/coder_brief.json: one JSON with a predictable outer shape; the items inside are the parts' own."""
    out = {"protocol_metadata": b.protocol.model_dump(),
           "original_extractions": {"skeleton": sk.model_dump(), "tables": [t.model_dump() for t in tabs],
                                    "rules": sm.compact_rules(rules)},
           "timing_and_mappings": {"time_convention": b.time_convention.model_dump(exclude={"src"}),
                                   "periods": [p.model_dump(exclude={"src"}) for p in b.periods],
                                   "visits": [v.model_dump(exclude={"src"}) for v in b.visits],
                                   "relations": [r.model_dump(exclude={"src"}) for r in b.relations], "logic": []},
           "inputs_and_decisions": {"schedules": [s.model_dump(exclude={"src"}) for s in b.schedules],
                                    "arms": [a.model_dump(exclude={"src"}) for a in b.arms],
                                    "inputs": [i.model_dump() for i in b.inputs],
                                    "decisions": [d.model_dump(exclude={"src"}) for d in b.decisions], "logic": []},
           "pathways_and_events": {"events": [e.model_dump(exclude={"src"}) for e in b.events],
                                   "paths": [p.model_dump() for p in b.paths], "logic": []},
           "activities_and_treatment": {"dosing": b.dosing.model_dump(exclude={"src"}),
                                        "activities": [a.model_dump(exclude={"src"}) for a in b.activities],
                                        "logic": []},
           "cross_section_dependencies": [],
           "structures": [x.model_dump() for x in b.structures],
           "conflicts": [c.model_dump() for c in b.conflicts if not c.answer],
           "reviewer_resolutions": [c.model_dump() for c in b.conflicts if c.answer],
           "coverage_manifest": {"counts": cover.get("counts"), "entities": cover.get("entities"),
                                 "rules": {k: [v["status"], *v.get("where", [])] for k, v in cover.get("rules", {}).items()},
                                 "not_scheduling": [n.model_dump() for n in b.not_scheduling]}}
    for x in b.logic:
        sec = _section_of(x.id)
        (out[sec] if sec == "cross_section_dependencies" else out[sec]["logic"]).append(x.model_dump())
    return out


def write_coder_brief(run: Path, b: Brief, sk: Skeleton, tabs: list[TableResult], rules: list[RuleRecord]) -> None:
    cover = json.loads((run / "handoff" / "coverage.json").read_text(encoding="utf-8"))
    write_atomic(run / "handoff" / "coder_brief.json",
                 json.dumps(coder_brief(b, sk, tabs, rules, cover), ensure_ascii=False, separators=(",", ":")))
