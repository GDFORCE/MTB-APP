"""Rules: find when each trigger happened, then apply the actions in date order.

Effects are rebuilt from scratch on every round; the schedule is rebuilt from the effects; this
repeats until the effects stop changing (a rule can start an activity whose status triggers
another rule).
"""

from __future__ import annotations

from typing import Any

from . import moments as M
from .build import Build, Effects, Instance, Occ, Pause, TrackOcc
from .evaluate import Ctx, is_unknown
from .moments import Moment, Unknown, unknown
from .records import FactRec


def trigger_instances(build: Build, rule_id: str, trigger: dict, effects: Effects) -> list[Instance]:
    kind = trigger.get("kind")
    now = build.now()
    out: list[Instance] = []

    def past(moment: Moment) -> bool:
        return M.compare(moment, now, build.cal) in (-1, 0)

    if kind == "fact_recorded":
        for rec in build.facts.visible(trigger["fact"], build.asof):
            basis = trigger["basis"]
            point = rec.time("occurred" if basis == "occurred" else basis) or (rec.main_time if basis == "occurred" else None)
            if point is None:
                continue
            moment = Moment.at(point)
            inst = Instance(rule_id, moment, rec, f"{build.label('facts', rec.fact)} recorded")
            if trigger.get("qualifier"):
                ok = build.cond(trigger["qualifier"], Ctx(asof=point, trigger=inst, candidate=rec))
                if is_unknown(ok):
                    effects.waiting.append({"rule": rule_id, "waitingFor": list(ok.needs)})
                    continue
                if not ok:
                    continue
            out.append(inst)
    elif kind == "activity_status":
        status = trigger["status"]
        occs = [o for o in build.occs(trigger["activity"]) if not o.cancelled or status == "cancelled"]
        spec = trigger.get("occurrences")
        for occ in occs:
            if spec not in (None, "all") and not _static_match(spec, occ.index):
                continue
            if status == "window_closed":
                if occ.status != "overdue":
                    continue
                close = occ.latest if isinstance(occ.latest, Moment) else occ.target
                if not isinstance(close, Moment):
                    continue
                moment = build.shift(close, ("calendar", 1, "day", "clamp", None))
            elif occ.status_is(status):
                if occ.record is not None:
                    point = occ.actual_start or occ.actual_end
                    if point is not None:
                        moment = Moment.at(point)
                    else:  # a missed or withheld visit counts from its planned date, not from when it was entered
                        planned = occ.latest if isinstance(occ.latest, Moment) else occ.target
                        moment = Moment.at(planned.hi) if isinstance(planned, Moment) else Moment.at(occ.record.recorded)
                elif occ.status == "overdue":
                    close = occ.latest if isinstance(occ.latest, Moment) else occ.target
                    if not isinstance(close, Moment):
                        continue
                    moment = build.shift(close, ("calendar", 1, "day", "clamp", None))
                else:
                    continue
            else:
                continue
            if isinstance(moment, Moment) and past(moment):
                out.append(Instance(rule_id, moment, occ, f"{build.label('activities', occ.activity)} #{occ.index} {status}"))
    elif kind == "time_reached":
        at = build.time(trigger["at"], build.base_ctx())
        if isinstance(at, Moment):
            point = Moment.at(at.hi)
            if past(point):
                out.append(Instance(rule_id, point, None, f"date reached {point.iso()}"))
            else:
                effects.upcoming.append({"rule": rule_id, "on": at.iso()})
        elif is_unknown(at):
            effects.waiting.append({"rule": rule_id, "waitingFor": list(at.needs)})
    elif kind == "condition_became_true":
        became = build.became_true(trigger["condition"], None)
        if isinstance(became, Moment):
            out.append(Instance(rule_id, became, None, "condition met"))
        elif is_unknown(became):
            effects.waiting.append({"rule": rule_id, "waitingFor": list(became.needs)})
    elif kind == "track_event":
        event = trigger["event"]
        track = trigger["track"]
        items = build.track_occs(track) if event.startswith("occurrence") else build.episodes(track)
        for occ in items:
            if occ.cancelled or occ.conditional is not None:
                continue
            if event in ("entered", "occurrence_started"):
                moment = Moment.at(occ.actual_start) if occ.actual_start is not None else occ.start
            else:
                moment = Moment.at(occ.actual_end) if occ.actual_end is not None else occ.end
            if isinstance(moment, Moment) and moment.exact and past(moment):
                out.append(Instance(rule_id, moment, occ, f"{build.label('tracks', track)} {event}"))
    elif kind == "first_of":
        firsts = [trigger_instances(build, rule_id, sub, effects) for sub in trigger["triggers"]]
        candidates = [insts[0] for insts in firsts if insts]
        if candidates:
            first = min(candidates, key=lambda i: M._key(i.time.lo, build.cal))
            out.append(first)
    elif kind == "pending":
        effects.waiting.append({"rule": rule_id, "waitingFor": [f"open item {trigger.get('issue')}"]})
    return out


def _static_match(spec: Any, index: int) -> bool:
    from .build import _position_in_set
    return _position_in_set(spec, index) is not None


def rule_order(definition: dict) -> dict[str, int]:
    """Rank from `precedence` (higher first); ties keep id order."""
    rules = sorted((definition.get("rules") or {}).keys())
    before: dict[str, set[str]] = {r: set() for r in rules}
    for item in definition.get("precedence") or []:
        if item.get("mode") != "pending" and item["higher"] in before and item["lower"] in before:
            before[item["lower"]].add(item["higher"])
    ranked: list[str] = []
    while len(ranked) < len(rules):
        ready = [r for r in rules if r not in ranked and before[r] <= set(ranked)]
        if not ready:  # a loop in precedence: keep the rest in id order
            ready = [r for r in rules if r not in ranked]
        ranked.append(ready[0])
    return {r: i for i, r in enumerate(ranked)}


def collect_effects(build: Build) -> Effects:
    definition = build.definition
    effects = Effects()
    instances: list[Instance] = []
    for rule_id, rule in sorted((definition.get("rules") or {}).items()):
        instances.extend(trigger_instances(build, rule_id, rule["trigger"], effects))
    rank = rule_order(definition)
    instances.sort(key=lambda i: (M._key(i.time.lo, build.cal), rank.get(i.rule, 0), i.rule, _record_key(i.record)))
    applied_count: dict[str, int] = {}
    episode_seen: set[tuple[str, Any]] = set()
    study_start = build.study_start()
    for inst in instances:
        rule = definition["rules"][inst.rule]
        verdict, inst, needs = decide(build, rule, inst)
        ctx = Ctx(asof=inst.time.hi, trigger=inst, candidate=inst.record)
        if verdict == "wait":
            effects.waiting.append({"rule": inst.rule, "at": inst.time.iso(), "waitingFor": needs})
        elif verdict == "apply":
            once = rule.get("once", "every_time")
            count = applied_count.get(inst.rule, 0)
            if once in ("per_participant", "per_scope") and count >= 1:
                continue
            if once == "per_episode":
                episode = getattr(inst.record, "episode", None) or 1
                if (inst.rule, episode) in episode_seen:
                    continue
            if rule.get("maxApplications") is not None and count >= rule["maxApplications"]:
                effects.applied.append({"rule": inst.rule, "at": inst.time.iso(), "skipped": f"limit of {rule['maxApplications']} reached"})
                continue
            scope = rule.get("scope", "participant")
            if scope != "participant" and rule.get("appliesTo") in ("new_participants", "existing_participants"):
                if not isinstance(study_start, Moment):
                    effects.waiting.append({"rule": inst.rule, "waitingFor": ["the participant's study start"]})
                    continue
                newer = M.compare(study_start, inst.time, build.cal) == 1
                if (rule["appliesTo"] == "new_participants") != newer:
                    continue
            auth = rule.get("authorization")
            if auth and auth.get("decisionFact"):
                decided = build.facts.visible(auth["decisionFact"], build.asof)
                if not decided:
                    effects.decisions.append({"rule": inst.rule, "fact": auth["decisionFact"], "roles": auth["roles"],
                                              "since": inst.time.iso(), "why": f"approval needed before {rule.get('label', inst.rule)}"})
                    continue
            applied_count[inst.rule] = count + 1
            if once == "per_episode":
                episode_seen.add((inst.rule, getattr(inst.record, "episode", None) or 1))
            done = [apply_action(build, effects, inst, action, ctx) for action in rule["actions"]]
            effects.applied.append({"rule": inst.rule, "at": inst.time.iso(), "trigger": inst.label, "actions": done})
    _close_resumes(effects)
    return effects


def decide(build: Build, rule: dict, inst: Instance) -> tuple[str, Instance, list[str]]:
    """Apply, skip, or wait. A condition that cannot be decided when the trigger happens is decided
    when the missing data is recorded (the dose decision entered the day after the Day 14 visit)."""
    def check(point: Any, at: Instance) -> Any:
        ctx = Ctx(asof=point, trigger=at, candidate=at.record)
        results = [build.cond(rule[key], ctx) for key in ("appliesWhen", "condition") if rule.get(key)]
        if any(r is False for r in results):
            return False
        if all(r is True for r in results):
            return True
        return M.merged(*[r for r in results if is_unknown(r)])

    first = check(inst.time.hi, inst)
    if first is True:
        return "apply", inst, []
    if first is False:
        return "skip", inst, []
    now = build.now()
    for point in build.facts.change_times():
        moment = Moment.at(point)
        if M.compare(moment, inst.time, build.cal) != 1 or M.compare(moment, now, build.cal) == 1:
            continue
        later = Instance(inst.rule, moment, inst.record, inst.label + " (applied when the missing data was recorded)")
        result = check(point, later)
        if result is True:
            return "apply", later, []
        if result is False:
            return "skip", inst, []
    return "wait", inst, list(first.needs)


def _record_key(record: Any) -> str:
    if isinstance(record, FactRec):
        return record.record_id
    if isinstance(record, Occ):
        return f"{record.activity}#{record.index}"
    if isinstance(record, TrackOcc):
        return f"{record.track}#{record.index}"
    return ""


def apply_action(build: Build, effects: Effects, inst: Instance, action: dict, ctx: Ctx) -> str:
    kind = action.get("kind")
    target = action.get("target") or {}
    if kind == "activate":
        if target.get("activity"):
            effects.activations.setdefault(target["activity"], []).append(inst)
            return f"start {build.label('activities', target['activity'])}"
        if target.get("track"):
            effects.track_changes.append((target["track"], "enter", "current", None, inst))
            return f"enter {build.label('tracks', target['track'])}"
    if kind == "cancel":
        effects.cancels.append((target, inst, action.get("reason", "cancelled")))
        return f"cancel {_what(build, target)}"
    if kind == "change_timing":
        effects.timing_changes.append((target, inst, action["timing"]))
        return f"change timing of {_what(build, target)}"
    if kind == "change_interval":
        frm = build.time(action["from"], ctx)
        effects.interval_changes.append((target, inst, action["step"], frm))
        return f"change interval of {_what(build, target)}"
    if kind == "pause":
        end: Any
        if action.get("resumeAt") is not None:
            end = build.time(action["resumeAt"], ctx)
        elif action.get("resumeWhen"):
            became = build.became_true(action["resumeWhen"], inst.time, ctx)
            end = became if isinstance(became, Moment) else (became if is_unknown(became) else unknown("the resume condition to be met"))
        else:
            end = unknown(f"a resume decision (rule {inst.rule})")
        mode = action.get("onResume", "pending")
        if mode == "pending":
            end = unknown("what happens to held visits (open item)") if not isinstance(end, Moment) else end
            mode = "shift"
        effects.pauses.append(Pause(target, inst, inst.time, end, mode))
        return f"hold {_what(build, target)}" + (f" until {end.iso()}" if isinstance(end, Moment) else "")
    if kind == "resume":
        effects.pauses.append(Pause(target, inst, inst.time, inst.time, "resume"))
        return f"resume {_what(build, target)}"
    if kind == "track_transition":
        effects.track_changes.append((action["track"], action["change"], action.get("episode", "current"), action.get("from"), inst))
        return f"{action['change']} {build.label('tracks', action['track'])}"
    if kind == "set_anchor":
        value = build.time(action["time"], ctx) if action["mode"] != "restore_original" else None
        effects.anchors.setdefault(action["anchor"], []).append((inst, value if isinstance(value, Moment) else None, action["mode"]))
        return f"{action['mode']} anchor {action['anchor']}"
    if kind == "substitute":
        effects.substitutions.append((target, inst, action.get("withActivity"), action.get("withModality")))
        return f"substitute {_what(build, target)}"
    if kind == "request_input":
        later = [r for r in build.facts.visible(action["fact"], build.asof)
                 if M.compare(Moment.at(r.main_time), inst.time, build.cal) != -1]
        if not later:
            item = {"rule": inst.rule, "fact": action["fact"], "roles": action.get("roles", []), "since": inst.time.iso(),
                    "why": build.definition["rules"][inst.rule].get("label", inst.rule)}
            if action.get("deadline"):
                span = build.span(action["deadline"], ctx)
                due = build.shift(inst.time, span) if not is_unknown(span) else None
                item["due"] = due.iso() if isinstance(due, Moment) else None
            effects.decisions.append(item)
        return f"ask for {build.label('facts', action['fact'])}"
    if kind == "set_fact":
        value = build.value(action["value"], ctx)
        if is_unknown(value):
            effects.waiting.append({"rule": inst.rule, "waitingFor": list(value.needs)})
            return "set a value (waiting)"
        point = inst.time.lo
        effects.facts.append(FactRec(f"engine:{inst.rule}:{inst.time.iso()}", action["fact"], 90_000 + len(effects.facts),
                                     "known", value, {}, {"occurred": point, "recorded": point}, set(), "engine"))
        return f"record {build.label('facts', action['fact'])} = {value}"
    if kind == "dose_plan":
        effects.doses.append((target.get("dose") or "", inst, action))
        return f"dose {action['change']}"
    if kind == "combine_appointments":
        effects.combines.append((action["first"], action["second"], inst, action.get("keepTimeFrom", "first")))
        return "combine appointments"
    if kind == "end_participation":
        if effects.end is None:
            effects.end = (inst, action["reason"], list(action.get("keep") or []))
        return f"end participation ({action['reason']})"
    effects.waiting.append({"rule": inst.rule, "waitingFor": [f"action {kind!r} is not stated (open item)"]})
    return f"{kind} (not applied)"


def _what(build: Build, target: dict) -> str:
    if target.get("activity"):
        return build.label("activities", target["activity"])
    if target.get("track"):
        return build.label("tracks", target["track"]) + (f" ({', '.join(target['components'])})" if target.get("components") else "")
    if target.get("dose"):
        return f"dose {target['dose']}"
    return "?"


def _close_resumes(effects: Effects) -> None:
    """A resume action ends the open hold on the same target."""
    resumes = [p for p in effects.pauses if p.mode == "resume"]
    effects.pauses = [p for p in effects.pauses if p.mode != "resume"]
    for resume in resumes:
        for pause in effects.pauses:
            same = {k: v for k, v in pause.target.items() if k != "occurrences"} == {k: v for k, v in resume.target.items() if k != "occurrences"}
            if same and not isinstance(pause.end, Moment) and M._key(pause.start.lo, M.Calendar(M.timezone.utc, set(), set())) <= M._key(resume.start.lo, M.Calendar(M.timezone.utc, set(), set())):
                pause.end = resume.start
