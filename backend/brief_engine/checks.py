"""Pure-code checks on a Brief. No LLM, no cost.
Each issue: {"type", "ref", "detail", "severity": "error"|"warn"}."""
from __future__ import annotations

from render import block_index
from schema import Brief, RuleRecord, Skeleton, TableResult
from stages import used_rule_ids

import re

FIXABLE = {"unplaced_rule", "dangling_ref", "missing_input", "skeleton_id_lost", "misplaced_rule"}
GLOBAL_HOSTS = {"protocol", "time_convention", "schedules", "dosing", "conflicts"}   # a rule here is never "misplaced"


def _issue(t, ref, detail, sev="error"):
    return {"type": t, "ref": ref, "detail": detail, "severity": sev}


def rule_hosts(brief: Brief) -> dict[str, list[tuple[str, set[str]]]]:
    """rule id -> [(host label, ids the host object is about)]. "*" = a global section (fits any rule).
    An object is about: its own id, the visits/periods it names in its fields, and any brief id its
    text mentions (e.g. an event whose effect says "cancel V8-V12")."""
    period_of = {v.id: v.period for v in brief.visits}
    known = ({v.id for v in brief.visits} | {p.id for p in brief.periods} | {e.id for e in brief.events}
             | {d.id for d in brief.decisions} | {i.id for i in brief.inputs})
    tok = re.compile(r"[A-Za-z][A-Za-z0-9_]*")

    def about(ids, *texts):
        s = {x for x in ids if x}
        for t in texts:
            s |= {w for w in tok.findall(t or "") if w in known}
        return s | {period_of[x] for x in s if x in period_of}

    out: dict[str, list[tuple[str, set[str]]]] = {}

    def add(label, src, ids):
        for r in src.rules:
            out.setdefault(r, []).append((label, ids))

    for sec in GLOBAL_HOSTS - {"conflicts", "protocol"}:
        val = getattr(brief, sec)
        for x in (val if isinstance(val, list) else [val]):
            add(sec, x.src, {"*"})
    for c in brief.conflicts:
        for s in (c.side_a, c.side_b):
            if s:
                add(f"conflicts:{c.id}", s.src, {"*"})
    for p in brief.periods:
        add(f"periods:{p.id}", p.src, about([p.id, p.from_visit, p.to_visit]))
    for a in brief.arms:
        add(f"arms:{a.id}", a.src, about([a.id, a.at_visit], a.rule))
    for v in brief.visits:
        add(f"visits:{v.id}", v.src, about([v.id, v.period, v.schedule, v.anchor], v.note))
    for a in brief.activities:
        add(f"activities:{a.activity}", a.src, about([*a.visits, a.activity], a.condition, a.note))
    for r in brief.relations:
        add(f"relations:{r.frm}->{r.to}", r.src, about([r.frm, r.to], r.rule))
    for d in brief.decisions:
        add(f"decisions:{d.id}", d.src, about([d.id, d.at], d.effect, d.what))
    for e in brief.events:
        add(f"events:{e.id}", e.src, about([e.id, *e.inputs], e.trigger, e.note, *[c.effect for c in e.effects]))
    return out


def _all_src(brief: Brief):
    def walk(x):
        if isinstance(x, dict):
            if {"pages", "blocks", "rules"} <= x.keys():
                yield x
            for v in x.values():
                yield from walk(v)
        elif isinstance(x, list):
            for v in x:
                yield from walk(v)
    yield from walk(brief.model_dump())


def check(brief: Brief, rules: list[RuleRecord], doc, sk: Skeleton | None = None,
          tables: list[TableResult] | None = None) -> list[dict]:
    issues: list[dict] = []
    idx = block_index(doc)

    # 1. every rule placed or explicitly excluded
    used = used_rule_ids(brief)
    issues += [_issue("unplaced_rule", r.rule_id, f"{r.kind}: {r.when} -> {r.then}")
               for r in rules if r.rule_id not in used]
    known_rules = {r.rule_id for r in rules}
    issues += [_issue("unknown_rule_id", rid, "cited rule id does not exist", "warn")
               for rid in sorted(used - known_rules)]

    # 1b. placed on an object it is about (being cited *somewhere* is not enough)
    hosts = rule_hosts(brief)
    excluded = {n.rule_id for n in brief.not_scheduling}
    for r in rules:
        h = hosts.get(r.rule_id)
        if not h or not r.applies_to or r.rule_id in excluded:
            continue                          # unplaced (reported above) / study-wide / excluded
        if not any("*" in ids or ids & set(r.applies_to) for _, ids in h):
            dates = r.changes_dates == "yes"
            issues.append(_issue("misplaced_rule", r.rule_id,
                                 f"applies to {r.applies_to} but cited only on {[x for x, _ in h]}: {r.then[:120]}",
                                 "error" if dates else "warn"))
    rmap = {r.rule_id: r for r in rules}
    for rid in sorted(excluded):
        if rid in rmap and rmap[rid].changes_dates == "yes":
            issues.append(_issue("excluded_date_rule", rid, "rule changes dates but is in not_scheduling: "
                                 + next(n.reason for n in brief.not_scheduling if n.rule_id == rid)[:120], "warn"))

    # 2. block ids exist
    bad = sorted({b for s in _all_src(brief) for b in s["blocks"] if b not in idx})
    issues += [_issue("bad_block", b, "block id not in document") for b in bad]

    # 3. ids unique
    visit_ids = [v.id for v in brief.visits]
    for kind, ids in [("visit", visit_ids), ("event", [e.id for e in brief.events]),
                      ("decision", [d.id for d in brief.decisions]), ("input", [i.id for i in brief.inputs])]:
        for d in sorted({x for x in ids if ids.count(x) > 1}):
            issues.append(_issue("duplicate_id", d, f"duplicate {kind} id"))

    # 4. references point to real things
    vset = set(visit_ids)
    inputs = {i.id for i in brief.inputs}
    events = {e.id for e in brief.events}
    decisions = {d.id for d in brief.decisions}
    periods = {p.id for p in brief.periods}
    everything = vset | inputs | events | decisions | periods

    def ref(where, x, allowed):
        if x not in allowed:
            issues.append(_issue("dangling_ref", x, where))

    for v in brief.visits:
        ref(f"visit {v.id}.anchor", v.anchor, everything)
        if v.period not in periods and "/" not in v.period and v.period != "any":
            issues.append(_issue("dangling_ref", v.period, f"visit {v.id}.period", "warn"))
    for p in brief.periods:
        for x in (p.from_visit, p.to_visit):
            if x.split()[0] not in vset:
                issues.append(_issue("dangling_ref", x, f"period {p.id}", "warn"))
    for a in brief.arms:
        ref(f"arm {a.id}.at_visit", a.at_visit, vset)
    for x in brief.dosing.at_visits:
        ref("dosing.at_visits", x, vset)
    for a in brief.activities:
        for x in a.visits:
            ref(f"activity {a.activity}", x, vset)
    for d in brief.decisions:
        if d.at != "any":                  # "any" = event-triggered, can happen at any time
            ref(f"decision {d.id}.at", d.at, vset)
    for e in brief.events:
        for x in e.inputs:
            if x not in inputs:
                issues.append(_issue("missing_input", x, f"event {e.id} needs input not declared"))
    for i in brief.inputs:
        for x in i.triggers:
            ref(f"input {i.id}.triggers", x, events | decisions)
    if "actual_visit_dates" not in inputs:
        issues.append(_issue("missing_input", "actual_visit_dates", "always required"))
    ref("time_convention.anchor_visit", brief.time_convention.anchor_visit, vset)

    # 4b. schedules: every visit/activity belongs to a declared schedule, activities stay within it
    sched = {x.id for x in brief.schedules}
    if not sched:
        issues.append(_issue("no_schedule", "-", "brief declares no schedule (use id 'main' if only one)"))
    vsched = {v.id: v.schedule for v in brief.visits}
    for v in brief.visits:
        if v.schedule not in sched:
            issues.append(_issue("dangling_ref", v.schedule, f"visit {v.id}.schedule"))
    for a in brief.activities:
        if a.schedule not in sched:
            issues.append(_issue("dangling_ref", a.schedule, f"activity {a.activity}.schedule"))
        mixed = sorted(x for x in a.visits if x in vsched and vsched[x] != a.schedule)
        if mixed:
            issues.append(_issue("schedule_mix", a.activity, f"schedule {a.schedule} row lists visits of another schedule: {mixed}"))
    if len(sched) > 1:
        for x in brief.schedules:
            if not x.selected_by:
                issues.append(_issue("missing_input", f"{x.id}.selected_by", "with several schedules, say which input/decision puts a patient on it"))
            elif x.selected_by not in inputs | decisions:
                issues.append(_issue("dangling_ref", x.selected_by, f"schedule {x.id}.selected_by"))
        empty = sorted(sched - set(vsched.values()))
        issues += [_issue("empty_schedule", e, "schedule has no visits") for e in empty]

    # 5. skeleton/table visits all present in the brief
    if sk:
        for v in sk.visits:
            if v.id not in vset:
                issues.append(_issue("visit_lost", v.id, f"skeleton visit '{v.name}' missing from brief"))
        # every skeleton event/decision is in the brief OR in `dropped` with a reason: nothing vanishes silently
        dropped = {x.id for x in brief.dropped}
        for kind, stubs, have in (("event", sk.events, events), ("decision", sk.decisions, decisions)):
            for s in stubs:
                if s.id not in have and s.id not in dropped:
                    issues.append(_issue("skeleton_id_lost", s.id, f"skeleton {kind} '{getattr(s, 'name', None) or s.what}'"
                                         " is neither in the brief nor in dropped (with a reason)"))
        sk_ids = {s.id for s in [*sk.events, *sk.decisions]}
        for x in brief.dropped:
            if x.id in events | decisions:
                issues.append(_issue("dropped_but_present", x.id, "listed in dropped but also kept in the brief", "warn"))
            elif x.id not in sk_ids:
                issues.append(_issue("dropped_unknown_id", x.id, "dropped id is not a skeleton event/decision", "warn"))
    for t in tables or []:
        for v in t.visits:
            if v.id not in vset:
                issues.append(_issue("visit_lost", v.id, f"table {t.table_id} visit '{v.name}' missing"))

    # 6. day/week arithmetic: first see which convention the visit days actually follow
    z = brief.time_convention.day_zero_exists
    pairs = []
    for v in brief.visits:
        try:
            w = float(v.week) if v.week is not None else None
        except ValueError:
            w = None
        if w is not None and v.day is not None and w >= 0:
            pairs.append((v, w))
    fits = lambda zero: [v.id for v, w in pairs if int(7 * w + (0 if zero else 1)) != v.day]   # noqa: E731
    bad_now, bad_other = fits(z), fits(not z)
    if pairs and len(bad_now) == len(pairs) and not bad_other:
        issues.append(_issue("day_zero_contradiction", "time_convention.day_zero_exists",
                             f"day_zero_exists={z}, but every visit day follows the {'no-' if z else ''}Day-0 convention "
                             f"(e.g. Week {pairs[0][1]:g} = Day {pairs[0][0].day}); the flag is probably wrong", "warn"))
    else:
        for vid in bad_now:
            v, w = next((v, w) for v, w in pairs if v.id == vid)
            issues.append(_issue("day_week_mismatch", vid, f"week {v.week} -> expected day "
                                 f"{int(7 * w + (0 if z else 1))}, brief says {v.day}", "warn"))
    for v in brief.visits:
        for x in (v.window_before, v.window_after):
            if x is not None and x < 0:
                issues.append(_issue("negative_window", v.id, "windows are day counts >= 0"))
    return issues



def narrative_coverage(brief: Brief, narrative: str) -> list[dict]:
    """Final safety net for the document the coder reads: every visit, period, arm, decision (and each of its
    values), event (and each case), input and reviewer answer must be named in Part A. The narrative step
    already refuses an incomplete batch, so anything reported here is an error, not a warning."""
    import re as _re

    def named(term):
        words = _re.escape(" ".join(term.split()))
        return _re.search(rf"(?<![A-Za-z0-9_]){words}(?![A-Za-z0-9_])", narrative, _re.I)

    needs = ([("visit", v.id) for v in brief.visits] + [("period", p.id) for p in brief.periods]
             + [("schedule", x.id) for x in brief.schedules if x.id != "main"]
             + [("arm", a.id) for a in brief.arms] + [(f"arm {a.id} group", g) for a in brief.arms for g in a.arms]
             + [("decision", d.id) for d in brief.decisions]
             + [(f"decision {d.id} value", v) for d in brief.decisions for v in d.values]
             + [("event", e.id) for e in brief.events]
             + [(f"event {e.id} case", c.case) for e in brief.events for c in e.effects]
             + [("input", i.id) for i in brief.inputs]
             + [("reviewer answer", c.id) for c in brief.conflicts if c.needs_human])
    out = [_issue("narrative_missing_id", term, f"{kind} {term} is not named in the narrative (Part A)", "error")
           for kind, term in dict.fromkeys(needs) if not named(term)]
    for sec in ("Scheduling rules for the programmer", "All patient paths",
                "Where each question is asked, what dates each visit, what each event changes",
                "Inputs the user must supply"):
        if sec.lower() not in narrative.lower():
            out.append(_issue("narrative_missing_section", sec, "required section missing from the narrative", "error"))
    return out
