"""Single-call merge and coder brief (BRIEF_MERGE=single; the staged merge A -> B1 -> B2 + AI narrative stays the
default until this one is shown to be as correct).

Why (CG03, 2026-12-10): after the extraction (skeleton, tables, sweep) the pipeline wrote the protocol out again three
times - merge 61k output tokens (13.3 min), apply-answers 25k (4.7 min), narrative 149k (~11 min) - most of it copying
what the extraction already held. Here:

  code      builds what the extraction already holds: protocol, schedules, every table visit's timing and every
            activity row, every record's src (pages and blocks from the cited sweep rule ids);
  one call  writes only what needs reasoning, once: time convention, visit anchors and corrections, inputs, decisions,
            events, relations, the scheduling rules (`logic`, each in the form that fits it: prose, JSON, formula),
            optional protocol-wide `structures`, the patient paths, conflicts with a ready edit patch per option, and
            an account of every rule it does not cite;
  code      checks coverage (every rule, visit, decision value, event case, input, path) and that numbers survived;
  one cheap check per ~80 rules reads each rule against the items citing it (meaning, not just ids);
  repair    a call that gets only the issues, the rules and items concerned and the id index, and returns edits;
  review    unchanged (resolve.py); a picked option applies its saved patch by code, a typed answer or a patch that no
            longer applies goes to one call with only those conflicts;
  brief.md  rendered by code from the brief (S-rules, paths, where each input is asked...), no AI narrative.

Files in the run: 40_single_answer.json (the model's answer, for audit and free re-assembly), 40_option_patches.json,
40_merge_method.txt, 44_verify.json, 45_fix_log.json; handoff/coverage.json and handoff/extraction.json for the coder.
"""
from __future__ import annotations

import asyncio
import json
import os
import re
from pathlib import Path

from pydantic import BaseModel

from apply_decisions import apply_all
from fileio import has_content, write_atomic
from llm import CHEAP, STRONG, prompt
from render import block_index
from schema import (Activity, Arm, Brief, Conflict, Decision, Dosing, EffectCase, Edit, Edits, Event, InputField,
                    More, NotScheduling, Period, ProtocolInfo, QuestionCheck, QuestionCheckOut, Relation, RuleRecord,
                    Schedule, Side, SingleBrief, Skeleton, Src, TableResult, TimeConvention, VerifyOut, Visit)

SYSTEM = prompt("system")
METHOD_FILE = "40_merge_method.txt"
ANSWER_FILE = "40_single_answer.json"
PATCH_FILE = "40_option_patches.json"
VERIFY_FILE = "44_verify.json"
# The whole request must fit the model's context with room for the answer.
MAX_INPUT_TOKENS = int(os.getenv("BRIEF_SINGLE_MAX_INPUT_TOKENS", "300000"))
VERIFY_CHUNK = int(os.getenv("BRIEF_SINGLE_VERIFY_CHUNK", "80"))
VISIT_FIELDS = {"name", "schedule", "period", "week", "day", "day_from", "day_to", "window_before", "window_after",
                "mode", "note"}
TIME_UNIT = r"(?:days?|weeks?|months?|hours?|hrs?|years?|cycles?|doses?|visits?)"   # not minutes: infusion times
_NUMBER = re.compile(rf"(?:±|\+/-|\+/−)\s*(\d+(?:\.\d+)?)|(\d+(?:\.\d+)?)\s*-?\s*{TIME_UNIT}\b", re.I)


def mode() -> str:
    """BRIEF_MERGE: parallel (default since 2026-12-17, owner: focused calls side by side, parallel_merge.py), single
    (one call) or staged (merge A/B1/B2 + AI narrative). single and parallel share everything after the merge."""
    m = (os.getenv("BRIEF_MERGE") or "parallel").strip().lower()
    if m not in ("staged", "single", "parallel"):
        raise ValueError(f"BRIEF_MERGE must be staged, single or parallel, not {m!r}")
    return m


def enabled() -> bool:
    """True when the merge is single or parallel: the code-built brief, checks, repair and rendering are used."""
    return mode() != "staged"


def verify_enabled() -> bool:
    return (os.getenv("BRIEF_SINGLE_VERIFY") or "1").strip().lower() not in ("0", "false", "off", "no")


def question_check_enabled() -> bool:
    """Reviewer questions checked against the protocol text in the meaning-check step (on by default)."""
    return verify_enabled() and (os.getenv("BRIEF_QUESTION_CHECK") or "1").strip().lower() not in ("0", "false", "off",
                                                                                                    "no")


def _issue(t, ref, detail, sev="error"):
    return {"type": t, "ref": ref, "detail": detail, "severity": sev}


def _json(value) -> str:
    return json.dumps(value, ensure_ascii=False, separators=(",", ":"))


def tokens(text: str) -> int:
    try:
        import tiktoken
        return len(tiktoken.get_encoding("o200k_base").encode(text))
    except Exception:  # noqa: BLE001 - an estimate is enough for the limit check
        return len(text) // 4


def one_line(text: str) -> str:
    """A rule on one line: JSON compacted, prose with its line breaks joined."""
    s = (text or "").strip()
    if s[:1] in "{[":
        try:
            return _json(json.loads(s))
        except ValueError:
            pass
    return " ".join(s.split())


# ------------------------------------------------------------------ the request
def compact_rules(rules: list[RuleRecord]) -> list[dict]:
    """The sweep rules without block ids (code maps rule ids back to blocks and pages)."""
    out = []
    for r in rules:
        d = {"id": r.rule_id, "kind": r.kind, "applies_to": r.applies_to, "when": r.when, "then": r.then,
             "changes_dates": r.changes_dates, "pages": r.pages}
        if r.new_entity:
            d["new_entity"] = r.new_entity
        out.append(d)
    return out


def request(sk: Skeleton, tabs: list[TableResult], rules: list[RuleRecord]) -> tuple[str, str]:
    prefix = (prompt("single_merge") + "\n\nSKELETON:\n" + sk.model_dump_json()
              + "\n\nTABLE RESULTS:\n" + _json([t.model_dump() for t in tabs])
              + "\n\nRULES:\n" + "\n".join(_json(r) for r in compact_rules(rules)))
    payload = (f"Write the coder brief now. There are {len(rules)} rules: every one must end up cited in `sources` "
               "(or a conflict side) or listed in `accounted`.")
    return prefix, payload


def check_limits(prefix: str, payload: str) -> int:
    n = tokens(SYSTEM + prefix + payload)
    if n > MAX_INPUT_TOKENS:
        raise RuntimeError(f"merge_single: the request is {n} tokens, over BRIEF_SINGLE_MAX_INPUT_TOKENS="
                           f"{MAX_INPUT_TOKENS}; nothing was sent. Run with BRIEF_MERGE=staged for this protocol.")
    return n


# ------------------------------------------------------------------ assembly (code only)
class _Ctx:
    def __init__(self, rules: list[RuleRecord], doc):
        self.rmap = {r.rule_id: r for r in rules}
        self.idx = block_index(doc) if doc is not None else {}
        self.unknown: set[str] = set()

    def known(self, ids) -> list[str]:
        out = []
        for i in ids or []:
            if i in self.rmap:
                if i not in out:
                    out.append(i)
            else:
                self.unknown.add(i)
        return out

    def src(self, rule_ids=(), blocks=()) -> Src:
        rids = self.known(rule_ids)
        blks = [b for b in blocks if b in self.idx]
        for r in rids:
            blks += [b for b in self.rmap[r].blocks if b not in blks and (b in self.idx or not self.idx)]
        pages = sorted({p for r in rids for p in self.rmap[r].pages} | {self.idx[b]["page"] for b in blks if b in self.idx})
        return Src(pages=pages, blocks=list(dict.fromkeys(blks)), rules=rids)


def _logic_text(items) -> str:
    return " ".join(f"{i.id}: {one_line(i.rule)}" for i in items)


def convert_conflicts(ctx: "_Ctx", items) -> tuple[list[Conflict], dict]:
    """SConflict -> Conflict (sides cite rule ids) and the option patches by conflict id."""
    conflicts, patches = [], {}
    for c in items:
        side = lambda text, ids: Side(text=text, src=ctx.src(ids)) if text.strip() else None  # noqa: E731
        options = c.options or [c.assumption]
        conflicts.append(Conflict(id=c.id, issue=c.issue, side_a=side(c.side_a, c.side_a_sources),
                                  side_b=side(c.side_b, c.side_b_sources), assumption=c.assumption,
                                  needs_human=c.needs_human, question=c.question, options=options,
                                  answer=None, resolved_by=None))
        patches[c.id] = {"question": c.question or c.issue, "options": options,
                         "patches": {str(p.option): [e.model_dump() for e in p.edits] for p in c.patches
                                     if 0 <= p.option < len(options)}}
    return conflicts, patches


def account(ctx: "_Ctx", accounted, activities, visits, schedules, problems: list) -> list[NotScheduling]:
    """Rules the model did not cite: not_scheduling with the reason, or cited on the table activity / visit /
    schedule whose cells hold them. Returns the not_scheduling entries."""
    not_scheduling = []
    for a in accounted:
        if a.rule_id not in ctx.rmap:
            problems.append(_issue("unknown_source", a.rule_id, "accounted for a rule id that does not exist", "warn"))
            continue
        if a.how == "not_scheduling":
            not_scheduling.append(NotScheduling(rule_id=a.rule_id, reason=a.where))
            continue
        hosts = ([x.src for x in activities if x.activity == a.where] + [v.src for v in visits if v.id == a.where]
                 + [s.src for s in schedules if a.where in s.table_ids or a.where == s.id])
        if not hosts:
            problems.append(_issue("unplaced_rule", a.rule_id, f"matched to table item '{a.where}', which does not "
                                   "exist; cite it in a logic item or relation instead"))
            continue
        r = ctx.rmap[a.rule_id]
        for h in hosts:
            if a.rule_id not in h.rules:
                h.rules.append(a.rule_id)
                h.pages = sorted(set(h.pages) | set(r.pages))
    return not_scheduling


def assemble(ans: SingleBrief, sk: Skeleton, tabs: list[TableResult], rules: list[RuleRecord],
             doc) -> tuple[Brief, dict, list[dict]]:
    """The model's answer + the extraction -> a Brief (same shape the rest of the pipeline and the app read), the option
    patches by conflict, and the problems found while building it."""
    ctx = _Ctx(rules, doc)
    problems: list[dict] = []

    # sources: unknown rule ids are removed and reported, never kept
    for item in [*ans.logic, *ans.structures]:
        bad = [r for r in item.sources if r not in ctx.rmap]
        if bad:
            problems.append(_issue("unknown_source", item.id, f"cites rule ids that do not exist: {bad} (removed)", "warn"))
            item.sources = [r for r in item.sources if r in ctx.rmap]

    choice = {c.schedule: c.selected_by for c in ans.schedules}
    schedules = []
    for s in sk.schedules:
        tids = list(dict.fromkeys([*s.table_ids, *(t.table_id for t in tabs if t.schedule == s.id)]))
        schedules.append(Schedule(id=s.id, name=s.name, table_ids=tids, who=s.who,
                                  selected_by=choice.get(s.id) or None, src=ctx.src(blocks=tids), more=[]))
    for t in tabs:                                        # a table naming a schedule the skeleton lacks
        if t.schedule not in {x.id for x in schedules}:
            schedules.append(Schedule(id=t.schedule, name=t.schedule, table_ids=[t.table_id], who="",
                                      selected_by=choice.get(t.schedule) or None, src=ctx.src(blocks=[t.table_id]),
                                      more=[]))
    if not schedules:
        schedules.append(Schedule(id="main", name="main", table_ids=[], who="all", selected_by=None,
                                  src=ctx.src(), more=[]))

    # visits: skeleton order, timing from the first table holding the visit, then the model's corrections
    table_visit: dict[str, tuple] = {}
    for t in tabs:
        for v in t.visits:
            table_visit.setdefault(v.id, (t, v))
    order = list(dict.fromkeys([*(v.id for v in sk.visits), *table_visit, *(v.id for v in ans.visits)]))
    sk_visit = {v.id: v for v in sk.visits}
    fixes = {v.id: v for v in ans.visits}
    visits = []
    for vid in order:
        base = {"id": vid, "name": vid, "schedule": schedules[0].id, "period": "", "week": None, "day": None,
                "day_from": None, "day_to": None, "window_before": None, "window_after": None, "anchor": "",
                "mode": "other", "dose": None, "last_dose": False, "note": None}
        blocks, more = [], []
        if vid in sk_visit:
            s = sk_visit[vid]
            base.update(name=s.name, schedule=s.schedule)
            if s.timing_text:
                more.append(More(what="timing as written", text=s.timing_text, pages=[]))
        if vid in table_visit:
            t, tv = table_visit[vid]
            base.update({k: getattr(tv, k) for k in ("name", "week", "day", "day_from", "day_to", "window_before",
                                                    "window_after", "mode")})
            base.update(schedule=t.schedule, period=tv.period or "")
            blocks.append(t.table_id)
        fix = fixes.get(vid)
        rids: list[str] = []
        table_only = dict(base)
        if fix:
            base.update(anchor=fix.anchor, dose=fix.dose if fix.dose >= 0 else None, last_dose=fix.last_dose)
            table_only.update(anchor=fix.anchor, dose=base["dose"], last_dose=fix.last_dose)
            rids = fix.sources
            try:
                upd = json.loads(fix.set_json or "{}")
                if not isinstance(upd, dict):
                    raise ValueError("not an object")
                extra = sorted(set(upd) - VISIT_FIELDS)
                if extra:
                    problems.append(_issue("bad_json", vid, f"visit set_json has fields a visit does not have: {extra}",
                                           "warn"))
                base.update({k: v for k, v in upd.items() if k in VISIT_FIELDS})
            except ValueError as err:
                problems.append(_issue("bad_json", vid, f"visit set_json is not a JSON object ({err})"))
                more.append(More(what="visit fields (not valid JSON)", text=fix.set_json, pages=[]))
        else:
            problems.append(_issue("dangling_ref", vid, "the brief gives this visit no anchor (no visits entry)"))
        try:
            visits.append(Visit(**base, src=ctx.src(rids, blocks), more=more))
        except Exception as err:  # noqa: BLE001 - a value of the wrong type in set_json: the table's values are kept
            problems.append(_issue("bad_json", vid, f"visit set_json values do not fit: {str(err).splitlines()[0][:160]}"))
            more.append(More(what="visit fields (wrong types)", text=fix.set_json if fix else "", pages=[]))
            visits.append(Visit(**table_only, src=ctx.src(rids, blocks), more=more))

    # periods: the model's spans; a skeleton period it skipped spans its visits in order
    names = {p.id: p.name for p in sk.periods}
    periods, seen = [], set()
    for p in ans.periods:
        seen.add(p.id)
        periods.append(Period(id=p.id, name=names.get(p.id, p.id), from_visit=p.from_visit, to_visit=p.to_visit,
                              max_weeks=p.max_weeks if p.max_weeks >= 0 else None,
                              extendable_by=p.extendable_by or None, src=ctx.src(p.sources), more=[]))
    for p in sk.periods:
        if p.id not in seen:
            inside = [v.id for v in visits if v.period == p.id]
            periods.append(Period(id=p.id, name=p.name, from_visit=inside[0] if inside else "",
                                  to_visit=inside[-1] if inside else "", max_weeks=None, extendable_by=None,
                                  src=ctx.src(), more=[More(what="description", text=p.description, pages=[])]
                                  if p.description else []))

    # A protocol that prints its schedule table twice (synopsis + appendix, PICN p4 and p42) gives the same rows twice:
    # one activity per identical row, citing every table it came from.
    rows_by_key: dict[str, tuple[dict, list[str]]] = {}
    for t in tabs:
        for row in t.activities:
            data = row.model_dump()
            key = json.dumps(data, sort_keys=True, ensure_ascii=False)
            if key in rows_by_key:
                rows_by_key[key][1].append(t.table_id)
            else:
                rows_by_key[key] = (data, [t.table_id])
    activities = [Activity(**data, src=ctx.src(blocks=blocks), more=[]) for data, blocks in rows_by_key.values()]

    tc = ans.time_convention
    time_convention = TimeConvention(anchor_visit=tc.anchor_visit, day_zero_exists=tc.day_zero_exists,
                                     week_to_day=tc.week_to_day, target_date=tc.target_date,
                                     targets_from=tc.targets_from, src=ctx.src(tc.sources), more=[])
    arms = [Arm(id=a.id, at_visit=a.at_visit, ratio=a.ratio or None, arms=a.arms, rule=a.rule or None,
                changes_dates=a.changes_dates, src=ctx.src(a.sources), more=[]) for a in ans.arms]
    d = ans.dosing
    dosing = Dosing(route=d.route or None, every=d.every or None, total_doses=d.total_doses if d.total_doses >= 0
                    else None, at_visits=d.at_visits, rules=d.rules, src=ctx.src(d.sources), more=[])
    inputs = [InputField(id=i.id, type=i.type, stage=i.stage, choices=i.choices or None, triggers=i.triggers,
                         note=i.note or None,
                         more=[More(what="asked at", text=i.asked_at, pages=[])] if i.asked_at.strip() else [])
              for i in ans.inputs]

    by_target: dict[str, list] = {}
    for item in ans.logic:
        for t in item.applies_to:
            by_target.setdefault(t, []).append(item)
    decisions = [Decision(id=x.id, what=x.what, at=x.at, values=x.values, changes_dates=x.changes_dates,
                          effect=_logic_text(by_target.get(x.id, [])) or "no rule written",
                          src=ctx.src([*x.sources, *(r for i in by_target.get(x.id, []) for r in i.sources)]), more=[])
                 for x in ans.decisions]
    events = []
    for e in ans.events:
        items = by_target.get(e.id, [])
        cases = e.cases or ["default"]
        effects = []
        for c in cases:
            own = [i for i in items if i.case == c or (not i.case and len(cases) == 1)]
            effects.append(EffectCase(case=c, effect=_logic_text(own) or "no rule written"))
        general = [i for i in items if not i.case and len(cases) > 1]
        note = e.note or ""
        if general:
            note = (note + " | every case: " + _logic_text(general)).strip(" |")
        events.append(Event(id=e.id, name=e.name, trigger=e.trigger, inputs=e.inputs, effects=effects,
                            changes_dates=e.changes_dates, screen_again=e.screen_again, note=note or None,
                            src=ctx.src([*e.sources, *(r for i in items for r in i.sources)]), more=[]))
    relations = [Relation(frm=r.frm, to=r.to, rule=r.rule, src=ctx.src(r.sources), more=[]) for r in ans.relations]

    conflicts, patches = convert_conflicts(ctx, ans.conflicts)
    not_scheduling = account(ctx, ans.accounted, activities, visits, schedules, problems)

    brief = Brief(protocol=ProtocolInfo(**sk.protocol.model_dump()), time_convention=time_convention,
                  schedules=schedules, periods=periods, arms=arms, dosing=dosing, visits=visits,
                  activities=activities, relations=relations, decisions=decisions, events=events, inputs=inputs,
                  conflicts=conflicts, not_scheduling=not_scheduling, dropped=ans.dropped, logic=ans.logic,
                  structures=ans.structures, paths=ans.paths)
    if ctx.unknown:
        problems.append(_issue("unknown_source", ",".join(sorted(ctx.unknown))[:200],
                               "rule ids cited that do not exist (removed from src)", "warn"))
    return brief, patches, problems


# ------------------------------------------------------------------ the merge stage
async def merge(run: Path, llm, sk: Skeleton, tabs: list[TableResult], rules: list[RuleRecord], doc) -> Brief:
    """One model call (its answer saved, so re-assembly after a code change is free), then code assembly."""
    write_atomic(run / METHOD_FILE, "single\n")
    answer_file = run / ANSWER_FILE
    if has_content(answer_file):
        ans = SingleBrief.model_validate_json(answer_file.read_text(encoding="utf-8"))
    else:
        prefix, payload = request(sk, tabs, rules)
        check_limits(prefix, payload)
        ans = await llm.call(stage="merge_single", model=STRONG, system=SYSTEM, prefix=prefix, payload=payload,
                             out=SingleBrief)
        write_atomic(answer_file, ans.model_dump_json(indent=1))
    brief, patches, problems = assemble(ans, sk, tabs, rules, doc)
    write_atomic(run / PATCH_FILE, json.dumps(patches, indent=1, ensure_ascii=False))
    write_atomic(run / "40_assembly_problems.json", json.dumps(problems, indent=1, ensure_ascii=False))
    return brief


def method(run: Path) -> str | None:
    p = run / METHOD_FILE
    return p.read_text(encoding="utf-8").strip() if p.exists() else None


# ------------------------------------------------------------------ checks (code only)
def _known_ids(b: Brief) -> set[str]:
    ids = ({v.id for v in b.visits} | {p.id for p in b.periods} | {s.id for s in b.schedules} | {a.id for a in b.arms}
           | {g for a in b.arms for g in a.arms} | {d.id for d in b.decisions} | {e.id for e in b.events}
           | {i.id for i in b.inputs} | {a.activity for a in b.activities} | {x.id for x in b.logic}
           | {x.id for x in b.structures})
    return ids | {"all", "any", "study"}


def _named(term: str, text: str) -> bool:
    return bool(re.search(rf"(?<![A-Za-z0-9_]){re.escape(' '.join(term.split()))}(?![A-Za-z0-9_])", text, re.I))


def citing(b: Brief) -> dict[str, list[tuple[str, dict]]]:
    """rule id -> [(label, the citing object without src)] for every place the brief cites it."""
    out: dict[str, list[tuple[str, dict]]] = {}

    def add(rids, label, obj):
        for r in rids:
            out.setdefault(r, []).append((label, obj))

    def plain(x: BaseModel) -> dict:
        return x.model_dump(exclude={"src"}, exclude_none=True)

    add(b.time_convention.src.rules, "time_convention", plain(b.time_convention))
    add(b.dosing.src.rules, "dosing", plain(b.dosing))
    for kind, key in (("schedules", "id"), ("periods", "id"), ("arms", "id"), ("visits", "id"), ("decisions", "id"),
                      ("events", "id")):
        for x in getattr(b, kind):
            add(x.src.rules, f"{kind}:{getattr(x, key)}", plain(x))
    for x in b.activities:
        add(x.src.rules, f"activities:{x.activity}", plain(x))
    for x in b.relations:
        add(x.src.rules, f"relations:{x.frm}->{x.to}", plain(x))
    for x in b.logic:
        add(x.sources, f"logic:{x.id}", x.model_dump())
    for x in b.structures:
        add(x.sources, f"structures:{x.id}", x.model_dump())
    for c in b.conflicts:
        for s in (c.side_a, c.side_b):
            if s:
                add(s.src.rules, f"conflicts:{c.id}", {"id": c.id, "issue": c.issue, "assumption": c.assumption,
                                                       "answer": c.answer, "side": s.text})
    for n in b.not_scheduling:
        add([n.rule_id], "not_scheduling", n.model_dump())
    return out


def _numbers(text: str) -> set[str]:
    """Numbers stated with a time unit or as a ± window ("28 days", "±3"): the ones a date rule cannot lose."""
    return {m.group(1) or m.group(2) for m in _NUMBER.finditer(text or "")}


_COMPLETION = re.compile(r"complet", re.I)
_TELLS_APART = re.compile(r"\b(before|prior to|early|earlier|premature\w*|reason|instead of)\b", re.I)


def completion_items(b: Brief) -> list:
    return [x for x in b.logic if _COMPLETION.search(x.case or "")]


def completion_issues(b: Brief) -> list[dict]:
    """Normal completion is written for every schedule, and an input entered at completion does not by itself mean an
    early-stop event happened (2026-12-16, owner; ARENA hand walk-through: SSA-P2 completers got an ET visit because
    last_dose_date was only the input of E1, early discontinuation).
    - no_completion: a schedule has no logic item with case "completion" naming the schedule or one of its visits;
    - shared_trigger_input: an event's input is also read by a completion item, and the event's trigger does not say
      what tells the event apart (its date before the end of treatment, or a reason)."""
    issues: list[dict] = []
    done = completion_items(b)
    schedules = [s.id for s in b.schedules] or ["main"]
    single = len(schedules) == 1
    for s in schedules:
        own = {v.id for v in b.visits if single or v.schedule == s}
        if not own:
            continue
        if not any(s in x.applies_to or own & set(x.applies_to) for x in done):
            issues.append(_issue("no_completion", s, f"schedule {s}: no logic item with case \"completion\" says what "
                                 "happens after its last visit when the patient does not go on (follow-up visits and "
                                 "their dates, whether an early-termination visit is done)"))
    read_at_end = {i for x in done for i in x.inputs}
    for e in b.events:
        shared = [i for i in e.inputs if i in read_at_end and i not in ("actual_visit_dates", "missed_visits")]
        if shared and not _TELLS_APART.search(e.trigger or ""):
            issues.append(_issue("shared_trigger_input", e.id, f"{shared} is entered at a normal completion too, but "
                                 f"{e.id}'s trigger ({e.trigger!r}) does not say what tells {e.id} apart (e.g. a date "
                                 "before the end of treatment, or a reason): say it in the trigger, so completing the "
                                 "schedule is not read as this event"))
    return issues


def single_issues(b: Brief, rules: list[RuleRecord]) -> list[dict]:
    """What the shared check (checks.check) cannot see in a single-call brief: every decision value and event case has
    its rule, logic/paths point at things that exist, JSON fields parse, visits have timing, numbers survived."""
    issues: list[dict] = []
    known = _known_ids(b)
    inputs = {i.id for i in b.inputs}
    logic_ids = [x.id for x in b.logic]
    # Add Patient must ask the date the fixed grid counts from, or a new patient has no dates until a visit is attended
    if any(v.day is not None for v in b.visits) and not any(
            i.stage == "initial" and i.type == "date" for i in b.inputs):
        anchor = b.time_convention.anchor_visit or "the anchor visit"
        issues.append(_issue("no_enrolment_date", "inputs",
                             f"visits have fixed days but no input has type date and stage initial: declare the planned "
                             f"date of {anchor} (and any other date the protocol needs when a patient is added, e.g. "
                             f"screening) so a new patient is dated before any visit is attended"))
    for d in sorted({x for x in logic_ids if logic_ids.count(x) > 1}):
        issues.append(_issue("duplicate_id", d, "duplicate logic id"))
    for x in b.logic:
        bad = [t for t in x.applies_to if t not in known]
        if bad:
            issues.append(_issue("logic_unknown_ref", x.id, f"applies_to names ids that do not exist: {bad}"))
        for i in x.inputs:
            if i not in inputs:
                issues.append(_issue("missing_input", i, f"logic {x.id} reads an input that is not declared"))
        if not x.sources:
            issues.append(_issue("unsourced_logic", x.id, "cites no rule id", "warn"))
    for item, text in [*((x.id, x.rule) for x in b.logic), *((x.id, x.content) for x in b.structures)]:
        s = (text or "").strip()
        if s[:1] in "{[":
            try:
                json.loads(s)
            except ValueError as err:
                issues.append(_issue("bad_json", item, f"starts like JSON but does not parse ({err})"))

    by_target: dict[str, list] = {}
    for x in b.logic:
        for t in x.applies_to:
            by_target.setdefault(t, []).append(x)
    for d in b.decisions:
        items = by_target.get(d.id, [])
        for v in d.values:
            if not any(i.case == v or (not i.case and _named(v, i.rule)) for i in items):
                issues.append(_issue("value_without_rule", d.id, f"no logic item says what happens when {d.id} = {v!r}"))
    for e in b.events:
        items = by_target.get(e.id, [])
        if e.changes_dates and not items:
            issues.append(_issue("case_without_rule", e.id, "event changes dates but no logic item applies to it"))
        for c in e.effects:
            if c.effect == "no rule written" and (len(e.effects) > 1 or not items):
                issues.append(_issue("case_without_rule", e.id, f"no logic item for case {c.case!r}"))

    relation_ids = {x for r in b.relations for x in (r.frm, r.to)}
    other = ({e.id for e in b.events} | inputs | {d.id for d in b.decisions})
    for v in b.visits:
        timed = (v.day is not None or v.week is not None or v.day_from is not None or v.period == "any"
                 or v.id in by_target or v.id in relation_ids or v.anchor in other)
        if not timed:
            issues.append(_issue("visit_without_timing", v.id, "no day/week/window, no logic item, relation or "
                                 "event/input anchor dates this visit"))

    path_logic = {i for p in b.paths for i in p.logic}
    for p in b.paths:
        bad = [i for i in p.logic if i not in set(logic_ids)]
        if bad:
            issues.append(_issue("logic_unknown_ref", p.id, f"path follows logic ids that do not exist: {bad}"))
    if not b.paths:
        issues.append(_issue("no_paths", "paths", "the brief describes no patient path"))
    for d in b.decisions:
        if d.changes_dates and len(d.values) > 1 and not any(i.id in path_logic for i in by_target.get(d.id, [])):
            issues.append(_issue("decision_not_in_path", d.id, "changes dates but no path follows any of its rules"))
    for e in b.events:
        if e.changes_dates and not any(i.id in path_logic for i in by_target.get(e.id, [])):
            issues.append(_issue("event_not_in_path", e.id, "changes dates but no path follows any of its rules"))

    issues += completion_issues(b)

    # numbers a date-changing rule states must be in some item that cites it
    cites = citing(b)
    for r in rules:
        if r.changes_dates != "yes" or r.rule_id not in cites:
            continue
        if all(label == "not_scheduling" for label, _ in cites[r.rule_id]):
            continue
        text = " ".join(_json(o) for _, o in cites[r.rule_id])
        lost = sorted(n for n in _numbers(f"{r.when} {r.then}") if not re.search(rf"(?<![\d.]){re.escape(n)}(?![\d])", text))
        if lost:
            issues.append(_issue("number_lost", r.rule_id, f"states {lost} ({r.when} -> {r.then})"[:300] +
                                 f"; cited on {[label for label, _ in cites[r.rule_id]]}"))
    return issues


FIXABLE = {"unplaced_rule", "dangling_ref", "missing_input", "skeleton_id_lost", "misplaced_rule", "value_without_rule",
           "case_without_rule", "logic_unknown_ref", "visit_without_timing", "bad_json", "no_paths",
           "decision_not_in_path", "event_not_in_path", "number_lost", "meaning_lost", "duplicate_id",
           "no_enrolment_date", "skeleton_input_lost", "skeleton_answer_lost", "question_answered_by_protocol",
           "no_completion", "shared_trigger_input"}


def all_issues(b: Brief, rules, doc, sk, tabs, run: Path | None = None) -> list[dict]:
    from checks import check
    from checks import skeleton_kept
    found = check(b, rules, doc, sk, tabs) + single_issues(b, rules) + skeleton_kept(b, sk)
    if run is not None and (run / "40_assembly_problems.json").exists():
        found += [i for i in json.loads((run / "40_assembly_problems.json").read_text(encoding="utf-8"))
                  if i["type"] in ("unknown_source",)]
    return found


# ------------------------------------------------------------------ meaning check (cheap model)
async def verify(llm, b: Brief, rules: list[RuleRecord], only: set[str] | None = None) -> list[dict]:
    """Each cited rule read against the items citing it, ~VERIFY_CHUNK rules per call, all calls side by side."""
    cites = citing(b)
    todo = [r for r in rules if r.rule_id in cites and (only is None or r.rule_id in only)
            and not all(label == "not_scheduling" for label, _ in cites[r.rule_id])]
    todo += [r for r in rules if r.rule_id in cites and (only is None or r.rule_id in only)
             and all(label == "not_scheduling" for label, _ in cites[r.rule_id]) and r.changes_dates == "yes"]
    if not todo:
        return []
    chunks = [todo[i:i + VERIFY_CHUNK] for i in range(0, len(todo), VERIFY_CHUNK)]

    def payload(chunk):
        items, lines = {}, []
        for r in chunk:
            labels = []
            for label, obj in cites[r.rule_id]:
                items.setdefault(label, obj)
                labels.append(label)
            lines.append(_json({**compact_rules([r])[0], "cited_on": labels}))
        return ("RULES:\n" + "\n".join(lines) + "\n\nITEMS:\n"
                + "\n".join(f"{label}: {_json(obj)}" for label, obj in items.items()))

    outs = await asyncio.gather(*[llm.call(stage="single_verify", model=CHEAP, system=SYSTEM,
                                           prefix=prompt("single_verify"), payload=payload(c), out=VerifyOut)
                                  for c in chunks])
    known = {r.rule_id for r in todo}
    return [_issue("meaning_lost" if p.severity == "error" else "meaning_note", p.rule_id,
                   (f"{p.item}: " if p.item else "") + p.problem, p.severity)
            for out in outs for p in out.problems if p.rule_id in known]


# ------------------------------------------------------------------ targeted repair
_PROTECTED = re.compile(r"^conflicts\[[^\]]*\](\.(question|options|answer|resolved_by))?$")
_LISTS = {"schedules", "periods", "arms", "visits", "activities", "relations", "decisions", "events", "inputs",
          "conflicts", "not_scheduling", "dropped", "logic", "structures", "paths"}


def _guard(edit) -> str | None:
    if _PROTECTED.match(edit.path) and not edit.path.startswith("conflicts[+]"):
        return "protected: a repair may not change an existing conflict's question, options or answer"
    if edit.path.strip() in _LISTS:
        return "a repair may not replace a whole list; edit or append items"
    return None


def id_index(b: Brief) -> str:
    lines = [f"visits: " + "; ".join(f"{v.id}={v.name}" for v in b.visits),
             f"periods: " + ", ".join(p.id for p in b.periods),
             f"schedules: " + ", ".join(s.id for s in b.schedules),
             f"arms: " + "; ".join(f"{a.id}={a.arms}" for a in b.arms),
             f"inputs: " + "; ".join(f"{i.id} ({i.type})" for i in b.inputs),
             f"decisions: " + "; ".join(f"{d.id}={d.what} values {d.values}" for d in b.decisions),
             f"events: " + "; ".join(f"{e.id}={e.name} cases {[c.case for c in e.effects]}" for e in b.events),
             f"logic: " + "; ".join(f"{x.id}{x.applies_to}{('/' + x.case) if x.case else ''}" for x in b.logic),
             f"paths: " + ", ".join(p.id for p in b.paths)]
    return "\n".join(lines)


def concerned(b: Brief, issues: list[dict], rules: list[RuleRecord]) -> tuple[list[RuleRecord], dict]:
    refs = {x for i in issues for x in str(i["ref"]).split(",")}
    rmap = {r.rule_id: r for r in rules}
    items: dict[str, dict] = {}
    for x in b.logic:
        if x.id in refs or refs & set(x.applies_to) or refs & set(x.sources):
            items[f"logic[id={x.id}]"] = x.model_dump()
    for kind in ("visits", "decisions", "events", "inputs", "periods", "arms"):
        for x in getattr(b, kind):
            if x.id in refs:
                items[f"{kind}[id={x.id}]"] = x.model_dump(exclude={"src"})
    for p in b.paths:
        if p.id in refs:
            items[f"paths[id={p.id}]"] = p.model_dump()
    for r in b.relations:
        if refs & {r.frm, r.to} or refs & set(r.src.rules):
            items[f"relations[frm={r.frm},to={r.to}]"] = r.model_dump(exclude={"src"})
    wanted = {x for x in refs if x in rmap}
    for x in items.values():
        wanted |= {r for r in x.get("sources", []) if r in rmap}
    wanted |= {r.rule_id for r in rules if refs & set(r.applies_to) and r.changes_dates != "no"}
    return [rmap[r] for r in sorted(wanted)], items


async def repair(llm, b: Brief, issues: list[dict], rules: list[RuleRecord]) -> tuple[Brief, list[dict]]:
    named, items = concerned(b, issues, rules)
    payload = ("ISSUES:\n" + json.dumps(issues, indent=1, ensure_ascii=False)
               + "\n\nRULES NAMED:\n" + "\n".join(_json(r) for r in compact_rules(named))
               + "\n\nITEMS:\n" + "\n".join(f"{k}: {_json(v)}" for k, v in items.items())
               + "\n\nID INDEX:\n" + id_index(b))
    out: Edits = await llm.call(stage="single_repair", model=STRONG, system=SYSTEM, prefix=prompt("single_repair"),
                                payload=payload, out=Edits)
    return apply_all(b, out.edits, guard=_guard)


# ------------------------------------------------------------------ reviewer questions checked against the protocol
QUESTION_BLOCKS = int(os.getenv("BRIEF_QUESTION_BLOCKS", "30"))       # protocol passages per question
QUESTION_BLOCK_CHARS = 1500                                            # one passage is cut after this many characters
_PATH_ID = re.compile(r"\[id=([^\],]+)\]")


def open_questions(b: Brief) -> list[Conflict]:
    return [c for c in b.conflicts if c.needs_human and not c.answer]


def _patches(run: Path | None) -> dict:
    p = (run / PATCH_FILE) if run else None
    return json.loads(p.read_text(encoding="utf-8")) if p and p.exists() else {}


def _question_ids(b: Brief, c: Conflict, patch: dict) -> set[str]:
    """Ids a question is about: the items its option edits touch, what those items concern, ids it names."""
    ids = {m for edits in (patch.get("patches") or {}).values() for e in edits for m in _PATH_ID.findall(e["path"])}
    text = " ".join([c.issue, c.question, c.assumption, *c.options,
                     c.side_a.text if c.side_a else "", c.side_b.text if c.side_b else ""])
    known = {x.id for x in [*b.visits, *b.events, *b.decisions, *b.logic]}
    ids |= {w for w in re.findall(r"[A-Za-z]+\d*", text) if w in known}
    sides = {r for s in (c.side_a, c.side_b) if s for r in s.src.rules}
    ids |= {x.id for x in b.logic if sides & set(x.sources)}      # the items written from the question's passages
    for x in b.logic:
        if x.id in ids:
            ids |= set(x.applies_to)
    return ids


def _phrases(b: Brief, ids: set[str], c: Conflict) -> list[str]:
    """Names of the visits and events a question is about (or names its text uses), as phrases to find in the text."""
    text = " ".join([c.issue, c.question, *c.options]).lower()
    names = [v.name for v in b.visits if v.id in ids or (v.name and v.name.lower() in text)]
    names += [e.name for e in b.events if e.id in ids or (e.name and e.name.lower() in text)]
    out = []
    for n in names:
        for part in re.split(r"[(/;,]", n or ""):
            p = " ".join(re.sub(r"[^\w\s-]", " ", part).lower().split())
            if len(p) >= 6 and len(p.split()) >= 2 and p not in out:
                out.append(p)
    return out


def question_passages(b: Brief, c: Conflict, patch: dict, rules: list[RuleRecord], idx: dict) -> list[str]:
    """The protocol text a question needs: blocks of the rules its sides and items cite, then every block naming one
    of the visits/events it is about. Page order, at most QUESTION_BLOCKS."""
    rmap = {r.rule_id: r for r in rules}
    ids = _question_ids(b, c, patch)
    cited = [*(c.side_a.src.rules if c.side_a else []), *(c.side_b.src.rules if c.side_b else [])]
    cited += [r for x in b.logic if x.id in ids for r in x.sources]
    first = [blk for r in cited if r in rmap for blk in rmap[r].blocks]
    first += [blk for side in (c.side_a, c.side_b) if side for blk in side.src.blocks]
    phrases = _phrases(b, ids, c)
    found = [k for k, v in idx.items() if any(p in " ".join(str(v["text"]).lower().split()) for p in phrases)]
    keep = list(dict.fromkeys([k for k in first + found if k in idx]))[:QUESTION_BLOCKS]

    def order(k):
        tail = k.rsplit("_b", 1)[-1]
        return idx[k]["page"], int(tail) if tail.isdigit() else 0
    keep.sort(key=order)
    return [f"[{k}] (page {idx[k]['page']}) {str(idx[k]['text'])[:QUESTION_BLOCK_CHARS]}" for k in keep]


def question_payload(b: Brief, rules: list[RuleRecord], idx: dict, patches: dict) -> str:
    parts = []
    for c in open_questions(b):
        parts.append("QUESTION " + c.id + ": " + (c.question or c.issue)
                     + "\nissue: " + c.issue
                     + "\noptions: " + json.dumps(c.options, ensure_ascii=False)
                     + "\nreading A: " + (c.side_a.text if c.side_a else "")
                     + "\nreading B: " + (c.side_b.text if c.side_b else "")
                     + "\nPROTOCOL TEXT:\n" + "\n".join(question_passages(b, c, patches.get(c.id) or {}, rules, idx)))
    return "\n\n".join(parts)


async def check_questions(llm, b: Brief, rules: list[RuleRecord], doc, run: Path | None) -> list[QuestionCheck]:
    """One cheap request beside the meaning check: does the protocol really leave each open question open?"""
    if not question_check_enabled() or not open_questions(b) or doc is None:
        return []
    out: QuestionCheckOut = await llm.call(stage="single_verify_questions", model=CHEAP, system=SYSTEM,
                                           prefix=prompt("question_check"),
                                           payload=question_payload(b, rules, block_index(doc), _patches(run)),
                                           out=QuestionCheckOut)
    return out.checks


def _page_texts(idx: dict) -> dict[int, str]:
    pages: dict[int, list[str]] = {}
    for v in idx.values():
        pages.setdefault(v["page"], []).append(str(v["text"]))
    return {p: "\n".join(t) for p, t in pages.items()}


def close_questions(run: Path | None, b: Brief, checks: list[QuestionCheck], doc) -> tuple[Brief, list[dict], list[dict]]:
    """Code acts on the verdicts. A question is closed (needs_human false) only when the protocol settles it with every
    quote found on its page, or the app handles it; the matching option's saved patch is applied, and a protocol answer
    that is none of the options goes to the targeted repair. Everything else is still asked."""
    from template_runner import quote_on_page
    pages = _page_texts(block_index(doc)) if doc is not None else {}
    patches = _patches(run)
    open_ids = {c.id: c for c in open_questions(b)}
    log, issues, edits, close = [], [], [], {}
    for chk in checks:
        c = open_ids.get(chk.conflict_id)
        if c is None or c.id in close:
            continue
        good = [q for q in chk.quotes if quote_on_page(q.quote, pages.get(q.page))]
        bad = [q.model_dump() for q in chk.quotes if q not in good]
        entry = {"conflict": c.id, "verdict": chk.verdict, "option": chk.option, "answer": chk.answer, "why": chk.why,
                 "quotes": [q.model_dump() for q in good], "quotes_not_found": bad}
        settled = (chk.verdict == "answered" and bool(good) and not bad) or chk.verdict == "app_handled"
        if not settled:
            entry["status"] = ("asked" if chk.verdict == "needs_human"
                               else "asked: no quote, or a quote not found on its page")
            if chk.verdict == "needs_human" and not good:
                issues.append(_issue("question_unsupported", c.id, "no protocol passage shown for either reading: "
                                     + chk.why, "warn"))
            log.append(entry)
            continue
        quote = "; ".join(f'p{q.page}: "{q.quote}"' for q in good)
        p = patches.get(c.id) or {}
        if 0 <= chk.option < len(c.options):
            got = (p.get("patches") or {}).get(str(chk.option))
            if got is None and chk.option != 0:
                refs = ",".join(sorted(_question_ids(b, c, p))) or c.id
                issues.append(_issue("question_answered_by_protocol", refs, f"the protocol answers {c.id} with option "
                                     f"{chk.option} ({c.options[chk.option]}) and no saved patch exists: make the "
                                     f"brief follow it. {quote}"))
            edits += [Edit(**e) for e in (got or [])]
            assumption = c.options[chk.option]
        else:
            refs = ",".join(sorted(_question_ids(b, c, p))) or c.id
            issues.append(_issue("question_answered_by_protocol", refs, f"{c.id} ({c.question}) is answered by the "
                                 f"protocol: {chk.answer}. Make the brief follow it. {quote}"))
            assumption = chk.answer
        how = f"protocol {quote}" if chk.verdict == "answered" else f"handled by the app: {chk.why}"
        close[c.id] = f"{assumption} ({how})"
        entry["status"] = "closed"
        log.append(entry)
    if edits:
        b, applied = apply_all(b, edits)
        log += [{**x, "by": "question check"} for x in applied]
    if close:
        b = b.model_copy(update={"conflicts": [c.model_copy(update={"needs_human": False, "assumption": close[c.id]})
                                               if c.id in close else c for c in b.conflicts]})
    return b, log, issues


async def fix(run: Path, llm, brief: Brief, rules, doc, sk, tabs, rounds: int = 2) -> Brief:
    """Code checks + the meaning check, then up to `rounds` targeted repairs; the meaning check reruns only on the
    rules it flagged. The same step checks every open reviewer question against the protocol text (a second cheap
    request beside the meaning check): a question the protocol answers is closed by code. Everything is logged in
    45_fix_log.json and 44_verify.json."""
    b, log = brief, []

    async def no_meaning():
        return []
    meaning, checks = await asyncio.gather(verify(llm, b, rules) if verify_enabled() else no_meaning(),
                                           check_questions(llm, b, rules, doc, run))
    b, qlog, qissues = close_questions(run, b, checks, doc)
    meaning = meaning + [i for i in qissues if i["severity"] != "error"]
    write_atomic(run / VERIFY_FILE, json.dumps({"first": meaning, "questions": qlog}, indent=1, ensure_ascii=False))
    for n in range(1, rounds + 1):
        todo = [i for i in all_issues(b, rules, doc, sk, tabs, run) if i["type"] in FIXABLE and i["severity"] == "error"]
        todo += [i for i in meaning if i["severity"] == "error"]
        todo += [i for i in qissues if i["severity"] == "error"] if n == 1 else []
        if not todo:
            break
        b, lg = await repair(llm, b, todo, rules)
        log += [{"round": n, **x} for x in lg]
        flagged = {i["ref"] for i in meaning if i["type"] in ("meaning_lost", "meaning_note")}
        if flagged and verify_enabled():
            meaning = await verify(llm, b, rules, only=flagged)
    write_atomic(run / VERIFY_FILE, json.dumps({**json.loads((run / VERIFY_FILE).read_text(encoding="utf-8")),
                                                "last": meaning + [i for i in qissues if i["severity"] != "error"
                                                                   and i not in meaning]},
                                                indent=1, ensure_ascii=False))
    write_atomic(run / "45_fix_log.json", json.dumps(log, indent=1, ensure_ascii=False))
    return b


def open_meaning(run: Path) -> list[dict]:
    p = run / VERIFY_FILE
    if not p.exists():
        return []
    d = json.loads(p.read_text(encoding="utf-8"))
    return d.get("last", d.get("first", []))


# ------------------------------------------------------------------ reviewer answers
async def apply_answers(run: Path, llm, brief: Brief) -> tuple[Brief, list[dict]]:
    """A picked option applies its saved patch (code only). A typed answer, or a patch that no longer applies to the
    brief as repaired, goes to one call with only those conflicts."""
    answered = [c for c in brief.conflicts if c.answer]
    if not answered:
        return brief, []
    pf = run / PATCH_FILE
    patches = json.loads(pf.read_text(encoding="utf-8")) if pf.exists() else {}
    edits, ai, log = [], [], []
    for c in answered:
        p = patches.get(c.id)
        if p and p.get("question") == (c.question or c.issue) and c.answer in p.get("options", []):
            got = p.get("patches", {}).get(str(p["options"].index(c.answer)))
            if got is not None:
                edits += [Edit(**e) for e in got]
                log.append({"decision": c.id, "status": "patch", "edits": len(got)})
                continue
        ai.append(c)
    b, applied = apply_all(brief, edits)
    log += applied
    rejected = {x["decision"] for x in applied if x["status"] == "rejected"}
    ai += [c for c in answered if c.id in rejected and c not in ai]
    if ai:
        payload = ("ANSWERED CONFLICTS:\n" + "\n".join(c.model_dump_json() for c in ai)
                   + "\n\nBRIEF JSON:\n" + b.model_dump_json(exclude={"activities"}))
        out: Edits = await llm.call(stage="single_apply", model=STRONG, system=SYSTEM,
                                    prefix=prompt("apply_decisions"), payload=payload, out=Edits)
        b, more = apply_all(b, out.edits)
        log += [{**x, "by": "model"} for x in more]
    return b, log


# ------------------------------------------------------------------ brief.md, by code
def s_numbers(b: Brief) -> dict[str, str]:
    return {x.id: f"S{n}" for n, x in enumerate(b.logic, 1)}


def _pages(b: Brief, rule_ids, rmap) -> str:
    pages = sorted({p for r in rule_ids if r in rmap for p in rmap[r].pages})
    return ", ".join(f"p{p}" for p in pages) or "-"


def render_md(b: Brief, rules: list[RuleRecord]) -> str:
    """Part A of brief.md, written by code from the brief: no fact is written by the model twice."""
    from narrative import _overview
    rmap = {r.rule_id: r for r in rules}
    sn = s_numbers(b)
    rule_lines = []
    for x in b.logic:
        case = f"(case {x.case}) " if x.case else ""
        rule_lines.append(f"{sn[x.id]} [{', '.join(x.applies_to)}] {case}{one_line(x.rule)}"
                          f" | inputs: {', '.join(x.inputs) or 'none'}"
                          f" | if input missing: {one_line(x.if_missing) or 'not applicable'}"
                          f" | source: {_pages(b, x.sources, rmap)} ({x.id})")
    out = [*_overview(b), "### Scheduling rules for the programmer", "", *rule_lines, ""]
    if b.arms:                                            # the shared check needs every arm id named in Part A
        out += ["### Arms", "", *(f"- {a.id} at {a.at_visit}" + (f" ({a.ratio})" if a.ratio else "")
                                  + f": {', '.join(a.arms)}" + (f" - {one_line(a.rule)}" if a.rule else "")
                                  for a in b.arms), ""]
    if b.relations:
        out += ["### Date relations", "", *(f"- {r.frm} -> {r.to}: {r.rule}" for r in b.relations), ""]
    if b.structures:
        out += ["### Protocol structures", ""]
        for x in b.structures:
            out += [f"#### {x.id} — {x.form} ({', '.join(x.about)})", ""]
            try:
                out += ["```json", json.dumps(json.loads(x.content), indent=1, ensure_ascii=False), "```", ""]
            except ValueError:
                out += [x.content.strip(), ""]
    if b.conflicts:
        out += ["### Reviewer answers and assumptions (already applied above)", ""]
        for c in b.conflicts:
            used = f"answer: {c.answer}" if c.answer else f"assumption: {c.assumption}"
            out.append(f"- {c.id} ({'reviewer' if c.needs_human else 'protocol gap'}): {one_line(c.question or c.issue)}"
                       f" -> {one_line(used)}")
        out.append("")
    out += ["### All patient paths", ""]
    for n, p in enumerate(b.paths, 1):
        refs = [sn[i] for i in p.logic if i in sn]
        out.append(f"P{n} {one_line(p.text)}" + (f" (rules {', '.join(refs)})" if refs else ""))
    out += ["", "### Where each question is asked, what dates each visit, what each event changes", "", "#### Inputs", ""]
    for i in b.inputs:
        asked = next((m.text for m in i.more if m.what == "asked at"), "") or f"entered at {i.stage}"
        out.append(f"- `{i.id}`: {one_line(asked)}")
    by_target: dict[str, list[str]] = {}
    for x in b.logic:
        for t in x.applies_to:
            by_target.setdefault(t, []).append(sn[x.id])
    out += ["", "#### Visits", ""]
    for v in b.visits:
        parts = []
        if v.day is not None:
            parts.append(f"day {v.day}")
        elif v.day_from is not None or v.day_to is not None:
            parts.append(f"days {v.day_from} to {v.day_to}")
        if v.week is not None:
            parts.append(f"week {v.week}")
        if v.window_before is not None or v.window_after is not None:
            parts.append(f"window -{v.window_before or 0}/+{v.window_after or 0} days")
        parts.append(f"counted from {v.anchor or 'not stated'}")
        if len(b.schedules) > 1:
            parts.append(f"schedule {v.schedule}")
        if v.note:
            parts.append(one_line(v.note))
        if by_target.get(v.id):
            parts.append("rules " + ", ".join(by_target[v.id]))
        out.append(f"- `{v.id}` ({v.name}): " + "; ".join(parts))
    out += ["", "#### Events", ""]
    for e in b.events:
        cases = [c.case for c in e.effects]
        out.append(f"- `{e.id}` ({e.name}): cases {', '.join(cases)}; rules {', '.join(by_target.get(e.id, [])) or 'none'}")
    out += ["", "### Inputs the user must supply", ""]
    for i in b.inputs:
        line = f"- `{i.id}` ({i.type}, entered at {i.stage})"
        if i.choices:
            line += " — choices: " + " | ".join(i.choices)
        if i.triggers:
            line += " — drives: " + ", ".join(i.triggers)
        out.append(line + (f" — {i.note}" if i.note else ""))
    return "\n".join(out)


# ------------------------------------------------------------------ coverage manifest + coder extras
def coverage(b: Brief, rules: list[RuleRecord], sk: Skeleton | None, tabs: list[TableResult]) -> dict:
    """Machine-readable account of every sweep rule and every extracted entity."""
    cites = citing(b)
    rule_rows, counts = {}, {}
    for r in rules:
        labels = [label for label, _ in cites.get(r.rule_id, [])]
        kinds = {label.split(":")[0] for label in labels}
        if not labels:
            status = "missing"
        elif kinds <= {"not_scheduling"}:
            status = "not_applicable"
        elif kinds <= {"conflicts"}:
            open_ = [c for c in b.conflicts if f"conflicts:{c.id}" in labels and c.needs_human and not c.answer]
            status = "unresolved" if open_ else "represented"
        elif kinds <= {"activities", "schedules", "not_scheduling"}:
            status = "table_reference"
        elif any(label.startswith("logic:") and _text_rule(b, label) for label in labels):
            status = "represented_text"
        else:
            status = "represented"
        counts[status] = counts.get(status, 0) + 1
        row = {"status": status, "where": labels}
        if status == "not_applicable":
            row["reason"] = next(n.reason for n in b.not_scheduling if n.rule_id == r.rule_id)
        rule_rows[r.rule_id] = row
    by_target = {}
    for x in b.logic:
        for t in x.applies_to:
            by_target.setdefault(t, []).append(x.id)
    ents = {
        "visits": {v.id: by_target.get(v.id, []) for v in b.visits},
        "decisions": {d.id: {"values": {v: [x.id for x in b.logic if d.id in x.applies_to
                                            and (x.case == v or (not x.case and _named(v, x.rule)))] for v in d.values}}
                      for d in b.decisions},
        "events": {e.id: {"cases": {c.case: [x.id for x in b.logic if e.id in x.applies_to and
                                             (x.case == c.case or (not x.case and len(e.effects) == 1))]
                                    for c in e.effects}} for e in b.events},
        "inputs": {i.id: [x.id for x in b.logic if i.id in x.inputs] for i in b.inputs},
        "skeleton_lost": sorted({s.id for s in [*(sk.events if sk else []), *(sk.decisions if sk else [])]}
                                - {e.id for e in b.events} - {d.id for d in b.decisions} - {x.id for x in b.dropped}),
        "table_activities": sum(len(t.activities) for t in tabs),
        "brief_activities": len(b.activities),
    }
    return {"rules_total": len(rules), "counts": counts, "rules": rule_rows, "entities": ents}


def _text_rule(b: Brief, label: str) -> bool:
    lid = label.split(":", 1)[1]
    x = next((i for i in b.logic if i.id == lid), None)
    return bool(x) and not (x.rule or "").strip()[:1] in "{["


def write_extras(run: Path, b: Brief, sk: Skeleton, tabs: list[TableResult], rules: list[RuleRecord], doc):
    """handoff/coverage.json and handoff/extraction.json (skeleton, table reads, every sweep rule) for the coder;
    blocks.json also gets the blocks of the rules the logic cites."""
    h = run / "handoff"
    h.mkdir(parents=True, exist_ok=True)
    write_atomic(h / "coverage.json", json.dumps(coverage(b, rules, sk, tabs), indent=1, ensure_ascii=False))
    write_atomic(h / "extraction.json", json.dumps({"skeleton": sk.model_dump(), "tables": [t.model_dump() for t in tabs],
                                                    "rules": compact_rules(rules)}, ensure_ascii=False))
    idx = block_index(doc) if doc is not None else {}
    blocks_file = h / "blocks.json"
    blocks = json.loads(blocks_file.read_text(encoding="utf-8")) if blocks_file.exists() else {}
    rmap = {r.rule_id: r for r in rules}
    for x in [*b.logic, *b.structures]:
        for rid in x.sources:
            for blk in rmap[rid].blocks if rid in rmap else []:
                if blk in idx:
                    blocks.setdefault(blk, idx[blk])
    write_atomic(blocks_file, json.dumps(blocks, indent=1, ensure_ascii=False))
