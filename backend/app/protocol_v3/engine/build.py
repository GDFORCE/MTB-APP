"""Building one participant's schedule from a v3 definition, their records and the rule effects.

Everything is computed lazily and memoised: an activity's occurrences ask for a track's occurrences,
which ask for an anchor, and so on. A loop in those references is reported, not followed forever.
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, timedelta, timezone
from typing import Any
from zoneinfo import ZoneInfo

from . import moments as M
from .evaluate import Ctx, Evaluator, day_offset, is_unknown
from .moments import Moment, Unknown, merged, unknown
from .records import FactRec, ParticipantData

CONTAINER_KINDS = {"study", "arm", "cohort", "group", "stream", "substudy", "component", "regimen", "sequence", "pathway", "cycle"}
MAX_OCCURRENCES = 400
DEFAULT_SHOW_AHEAD = 3


# ---------------------------------------------------------------------------------------------
@dataclass(frozen=True)
class Instance:
    """One time a rule's trigger happened."""
    rule: str
    time: Moment
    record: Any
    label: str


@dataclass
class Pause:
    target: dict
    instance: Instance
    start: Moment
    end: Moment | Unknown
    mode: str


@dataclass
class Effects:
    activations: dict[str, list[Instance]] = field(default_factory=dict)
    cancels: list[tuple[dict, Instance, str]] = field(default_factory=list)
    pauses: list[Pause] = field(default_factory=list)
    timing_changes: list[tuple[dict, Instance, dict]] = field(default_factory=list)
    interval_changes: list[tuple[dict, Instance, dict, Any]] = field(default_factory=list)
    track_changes: list[tuple[str, str, str, str | None, Instance]] = field(default_factory=list)
    anchors: dict[str, list[tuple[Instance, Any, str]]] = field(default_factory=dict)
    facts: list[FactRec] = field(default_factory=list)
    doses: list[tuple[str, Instance, dict]] = field(default_factory=list)
    substitutions: list[tuple[dict, Instance, str | None, str | None]] = field(default_factory=list)
    combines: list[tuple[dict, dict, Instance, str]] = field(default_factory=list)
    decisions: list[dict] = field(default_factory=list)
    end: tuple[Instance, str, list[str]] | None = None
    applied: list[dict] = field(default_factory=list)
    waiting: list[dict] = field(default_factory=list)
    upcoming: list[dict] = field(default_factory=list)

    def signature(self) -> str:
        def key(inst: Instance) -> str:
            return f"{inst.rule}@{inst.time.iso()}"
        parts = [
            sorted((a, key(i)) for a, insts in self.activations.items() for i in insts),
            sorted((str(t), key(i), r) for t, i, r in self.cancels),
            sorted((str(p.target), key(p.instance), p.start.iso(), p.end.iso() if isinstance(p.end, Moment) else str(p.end), p.mode) for p in self.pauses),
            sorted((t, c, e, str(f), key(i)) for t, c, e, f, i in self.track_changes),
            sorted((a, key(i), v.iso() if isinstance(v, Moment) else str(v), m) for a, lst in self.anchors.items() for i, v, m in lst),
            sorted((f.fact, str(f.value), str(f.main_time)) for f in self.facts),
            sorted((d, key(i), str(a)) for d, i, a in self.doses),
            sorted((str(t), key(i), str(w), str(m)) for t, i, w, m in self.substitutions),
            sorted((str(t), key(i), str(n)) for t, i, n in self.timing_changes),
            sorted((str(t), key(i), str(n)) for t, i, n, _ in self.interval_changes),
            (key(self.end[0]), self.end[1], sorted(self.end[2])) if self.end else None,
        ]
        return repr(parts)


@dataclass(eq=False)
class TrackOcc:
    track: str
    index: int
    episode: int
    start: Moment | Unknown
    end: Moment | Unknown | None
    repeating: bool
    actual_start: Any = None
    actual_end: Any = None
    template: str | None = None
    conditional: Unknown | None = None
    cancelled: str | None = None
    notes: list[str] = field(default_factory=list)


@dataclass(eq=False)
class Occ:
    activity: str
    index: int
    label: str | None
    track_occ: TrackOcc | None
    parent: "Occ | None"
    target: Moment | Unknown | None
    earliest: Moment | Unknown | None = None
    latest: Moment | Unknown | None = None
    earliest_inclusive: bool = True
    latest_inclusive: bool = True
    window_status: str = "unstated"
    base: Moment | None = None              # what a repeat counted from
    status: str = "planned"
    record: Any = None
    actual_start: Any = None
    actual_end: Any = None
    booked: Any = None
    conditional: Unknown | None = None
    cancelled: str | None = None
    on_hold: str | None = None
    modality: str | None = None
    dose_level: str | None = None
    activation: Instance | None = None
    clock: dict | None = None
    paused_in_plan: bool = False
    why: list[str] = field(default_factory=list)
    effects: list[str] = field(default_factory=list)
    conflicts: list[str] = field(default_factory=list)

    def status_is(self, status: str) -> bool:
        if status == "missed":
            return self.status in ("missed", "overdue")
        if status == "planned":
            return self.status in ("planned", "due", "waiting")
        return self.status == status

    def settled(self, asof: Any, cal: M.Calendar) -> bool:
        return self.record is not None or self.status == "overdue"


# ---------------------------------------------------------------------------------------------
class Build(Evaluator):
    def __init__(self, definition: dict, data: ParticipantData, asof: Any, effects: Effects):
        self.definition = definition
        self.data = data
        self.asof = asof
        self.effects = effects
        tz_name = data.participant.get("timezone") or "UTC"
        try:
            self.participant_tz: Any = ZoneInfo(tz_name)
        except Exception:  # noqa: BLE001 - an unknown zone falls back to UTC, and is reported
            self.participant_tz = timezone.utc
        self.problems: list[str] = []
        self._calendars: dict[str | None, M.Calendar] = {}
        default = (definition.get("conventions") or {}).get("defaultCalendar")
        self.cal = self.calendar(default)
        self.facts = data.facts.copy()
        for rec in effects.facts:
            self.facts.add_derived(rec)
        self._memo: dict[Any, Any] = {}
        self._busy: list[Any] = []

    # ---- basics -------------------------------------------------------------------------
    def calendar(self, cal_id: str | None) -> M.Calendar:
        if cal_id in self._calendars:
            return self._calendars[cal_id]
        node = (self.definition.get("calendars") or {}).get(cal_id or "") if cal_id else None
        if node is None and not cal_id:
            default = (self.definition.get("conventions") or {}).get("defaultCalendar")
            node = (self.definition.get("calendars") or {}).get(default or "")
        tz: Any = self.participant_tz
        non_working: set[int] = set()
        holidays: set[date] = set()
        known = True
        if node:
            zone = node.get("timezone")
            if zone not in (None, "participant_local", "site_local"):
                try:
                    tz = ZoneInfo(zone)
                except Exception:  # noqa: BLE001
                    self.problems.append(f"Unknown time zone {zone}; using the participant's.")
            non_working = {M.WEEKDAYS.index(d) for d in node.get("nonWorkingWeekdays", [])}
            holidays = {date.fromisoformat(d) for d in node.get("holidays", [])}
            known = node.get("holidaySource") in ("listed", "none")
        cal = M.Calendar(tz, non_working, holidays, known)
        self._calendars[cal_id] = cal
        return cal

    def label(self, kind: str, item_id: str) -> str:
        item = (self.definition.get(kind) or {}).get(item_id) or {}
        return item.get("label") or item_id

    def base_ctx(self) -> Ctx:
        return Ctx(asof=self.asof)

    def now(self) -> Moment:
        return Moment.at(self.asof)

    def memo(self, key: Any, compute, on_cycle: Any) -> Any:
        if key in self._memo:
            return self._memo[key]
        if key in self._busy:
            path = " -> ".join(str(k[1]) for k in self._busy[self._busy.index(key):] + [key])
            self.problems.append(f"Circular dependency: {path}")
            return on_cycle
        self._busy.append(key)
        try:
            value = compute()
        finally:
            self._busy.pop()
        self._memo[key] = value
        return value

    def numbering_for(self, node: dict) -> dict | None:
        conventions = (self.definition.get("conventions") or {}).get("dayNumbering") or []
        if node.get("kind") == "anchor":
            anchor = self.definition["anchors"].get(node["anchor"]) or {}
            if anchor.get("numbering"):
                return anchor["numbering"]
            return next((d for d in conventions if d.get("anchor") == node["anchor"]), None)
        if node.get("kind") == "track_time":
            return (self.definition["tracks"].get(node["track"]) or {}).get("numberingDays")
        unanchored = [d for d in conventions if not d.get("anchor")]
        return unanchored[0] if len(unanchored) == 1 else None

    # ---- anchors ------------------------------------------------------------------------
    def anchor(self, anchor_id: str) -> Moment | Unknown:
        return self.memo(("anchor", anchor_id), lambda: self._anchor(anchor_id), unknown(f"circular anchor {anchor_id}"))

    def _anchor(self, anchor_id: str) -> Moment | Unknown:
        overrides = sorted(self.effects.anchors.get(anchor_id, []), key=lambda x: M._key(x[0].time.lo, self.cal))
        value: Any = None
        for _, moment, mode in overrides:
            value = None if mode == "restore_original" else moment
        records = self.data.anchors.get(anchor_id, [])
        for rec in records:
            value = None if rec.mode == "restore_original" else (Moment.at(rec.time) if rec.time else value)
        if value is not None:
            return value
        node = (self.definition.get("anchors") or {}).get(anchor_id)
        if node is None:
            return unknown(f"anchor {anchor_id} is not defined")
        return self.time(node["time"], self.base_ctx())

    # ---- tracks -------------------------------------------------------------------------
    def track_def(self, track_id: str) -> dict:
        return (self.definition.get("tracks") or {}).get(track_id) or {}

    def is_template(self, track_id: str) -> str | None:
        for tid, track in (self.definition.get("tracks") or {}).items():
            if track_id in ((track.get("repeat") or {}).get("pattern") or []):
                return tid
        return None

    def study_start(self) -> Moment | Unknown:
        points = [r.main_time for recs in self.facts.by_fact.values() for r in recs if r.origin != "engine"]
        points += [o.actual_start for o in self.data.occurrences.values() if o.actual_start is not None]
        points += [t.entered for recs in self.data.tracks.values() for t in recs if t.entered is not None]
        if not points:
            return unknown("the participant's first recorded date")
        first = min(points, key=lambda p: M._key(p, self.cal))
        return Moment.at(M.to_date(first, self.cal))

    def became_true(self, condition: dict, after: Moment | None, ctx: Ctx | None = None) -> Moment | None | Unknown:
        """The first recorded point (from `after` on) at which the condition held, or None if never."""
        ctx = ctx or self.base_ctx()
        now = self.now()
        points: list[Any] = []
        if after is not None and after.exact:
            points.append(after.lo)
        for point in self.facts.change_times():
            m = Moment.at(point)
            if (after is None or M.compare(m, after, self.cal) != -1) and M.compare(m, now, self.cal) != 1:
                points.append(point)
        points.append(self.asof)
        seen = []
        for point in sorted(set(points), key=lambda p: M._key(p, self.cal)):
            if point in seen:
                continue
            seen.append(point)
            result = self.cond(condition, ctx.but(asof=point))
            if result is True:
                return Moment.at(point)
        final = self.cond(condition, ctx)
        return final if is_unknown(final) else None

    def episodes(self, track_id: str) -> list[TrackOcc]:
        return self.memo(("episodes", track_id), lambda: self._episodes(track_id), [])

    def _episodes(self, track_id: str) -> list[TrackOcc]:
        track = self.track_def(track_id)
        repeating = bool(track.get("repeat"))
        episodes: list[TrackOcc] = []
        for rec in self.data.tracks.get(track_id, []):
            start = Moment.at(rec.entered) if rec.entered else unknown(f"entry date of {self.label('tracks', track_id)}")
            ep = TrackOcc(track_id, rec.episode, rec.episode, start, Moment.at(rec.exited) if rec.exited else None, repeating)
            ep.actual_start, ep.actual_end = rec.entered, rec.exited
            ep.notes.append("recorded")
            episodes.append(ep)
        changes = sorted((c for c in self.effects.track_changes if c[0] == track_id or (c[1] == "switch" and c[3] == track_id)),
                         key=lambda c: M._key(c[4].time.lo, self.cal))
        for target, change, episode, from_track, inst in changes:
            open_ep = next((e for e in episodes if e.end is None), None)
            entering = (change in ("enter", "switch") and target == track_id)
            leaving = change == "exit" and target == track_id or (change == "switch" and from_track == track_id and target != track_id)
            if entering and (open_ep is None or episode == "new"):
                if open_ep is not None:
                    open_ep.end = inst.time
                number = (max((e.episode for e in episodes), default=0) + 1)
                ep = TrackOcc(track_id, number, number, inst.time, None, repeating)
                ep.notes.append(f"entered by rule {inst.rule}")
                episodes.append(ep)
            elif leaving and open_ep is not None:
                open_ep.end = inst.time
                open_ep.notes.append(f"left by rule {inst.rule}")
        if not episodes:
            ep = self._derived_episode(track_id, track, repeating)
            if ep is not None:
                episodes.append(ep)
        self._close_episodes(track_id, track, episodes)
        return episodes

    def _derived_episode(self, track_id: str, track: dict, repeating: bool) -> TrackOcc | None:
        label = self.label("tracks", track_id)
        parent_eps = self.episodes(track["parent"]) if track.get("parent") in (self.definition.get("tracks") or {}) else []
        parent_start: Moment | Unknown | None = parent_eps[0].start if parent_eps else None
        if track.get("parent") and not parent_eps:
            return None
        conditional: Unknown | None = parent_eps[0].conditional if parent_eps else None
        start: Moment | Unknown | None = None
        predecessors = [(tid, nxt) for tid, t in (self.definition.get("tracks") or {}).items()
                        for nxt in t.get("next") or [] if nxt.get("track") == track_id and tid != track_id]
        if track.get("kind") == "study":
            start = self.study_start()
        elif track.get("start"):
            timing = self.timing(track["start"], self.base_ctx())
            start = timing["target"] if timing["target"] is not None else _range(timing, self.cal)
        elif predecessors:
            options = []
            for pred_id, nxt in predecessors:
                for ep in self.episodes(pred_id):
                    if ep.end is None:
                        continue
                    if is_unknown(ep.end):
                        options.append((ep.end, None))
                        continue
                    when = self.cond(nxt["when"], self.base_ctx().but(asof=ep.end.hi)) if nxt.get("when") else True
                    if when is False:
                        continue
                    begin = self.shift(ep.end, self.span(nxt["gap"], self.base_ctx())) if nxt.get("gap") else ep.end
                    options.append((begin, when if is_unknown(when) else None))
            if not options:
                return None
            start, conditional = options[0]
        elif track.get("entry") and not repeating:
            became = self.became_true(track["entry"], parent_start if isinstance(parent_start, Moment) else None)
            if became is None:
                return None
            if is_unknown(became):
                start, conditional = (parent_start if parent_start is not None else self.study_start()), became
            else:
                start = became
        elif track.get("kind") in CONTAINER_KINDS:
            start = parent_start if parent_start is not None else self.study_start()
        else:
            start = unknown(f"when {label} starts is not stated")
        if track.get("availability") and isinstance(start, Moment):
            ok = self.cond(track["availability"], self.base_ctx().but(asof=start.hi))
            if ok is False:
                return None
            if is_unknown(ok):
                conditional = merged(conditional, ok) if conditional is not None else ok
        assert start is not None
        if track.get("concurrency") == "exclusive" and track.get("parent"):
            for sibling_id, sibling in (self.definition.get("tracks") or {}).items():
                if sibling_id == track_id or sibling.get("parent") != track["parent"] or sibling.get("concurrency") != "exclusive":
                    continue
                if any(ep.conditional is None and isinstance(ep.start, Moment) for ep in self.episodes(sibling_id)):
                    return None  # the participant is in a sibling that excludes this one
        ep = TrackOcc(track_id, 1, 1, start, None, repeating, conditional=conditional)
        ep.notes.append("derived from the definition")
        return ep

    def _close_episodes(self, track_id: str, track: dict, episodes: list[TrackOcc]) -> None:
        parent = track.get("parent")
        parent_eps = self.episodes(parent) if parent in (self.definition.get("tracks") or {}) else []
        for ep in episodes:
            if ep.end is not None or is_unknown(ep.start):
                continue
            ends: list[Moment] = []
            if track.get("end"):
                timing = self.timing(track["end"], self.base_ctx())
                if isinstance(timing["target"], Moment):
                    ends.append(timing["target"])
            duration = (track.get("duration") or {}).get("nominal")
            if duration:
                span = self.span(duration, self.base_ctx())
                if not is_unknown(span):
                    moved = self.shift(ep.start, span)
                    if isinstance(moved, Moment):
                        ends.append(moved)
            if track.get("exit") and not track.get("repeat"):
                became = self.became_true(track["exit"], ep.start)
                if isinstance(became, Moment):
                    ends.append(became)
            for pep in parent_eps:
                if isinstance(pep.end, Moment):
                    ends.append(pep.end)
            if self.effects.end is not None:
                keep_tracks = {self.definition["activities"].get(a, {}).get("track") for a in self.effects.end[2]}
                if track_id not in keep_tracks:
                    ends.append(self.effects.end[0].time)
            if ends:
                ep.end = M.earliest(ends, self.cal)

    def track_occs(self, track_id: str) -> list[TrackOcc]:
        return self.memo(("track_occs", track_id), lambda: self._track_occs(track_id), [])

    def _track_occs(self, track_id: str) -> list[TrackOcc]:
        track = self.track_def(track_id)
        episodes = self.episodes(track_id)
        repeat = track.get("repeat")
        if not repeat:
            return episodes
        out: list[TrackOcc] = []
        for ep in episodes:
            index0 = len(out)
            plan = self.expand(
                first=ep.start, repeat=repeat, ctx=self.base_ctx(), start_index=index0 + 1,
                actual_of=lambda k: self.track_actual_start(track_id, k),
                limit_end=ep.end, owner=("tracks", track_id),
                max_occurrences=track.get("maxOccurrences") if isinstance(track.get("maxOccurrences"), int) else None,
                gate=(lambda k, target, notes: self._gate(track_id, track, k, target, notes)) if track.get("entry") else None)
            for item in plan:
                occ = TrackOcc(track_id, item["index"], ep.episode, item["target"], None, True,
                               template=item.get("template"), conditional=ep.conditional)
                occ.actual_start = self.track_actual_start(track_id, item["index"])
                occ.notes.extend(item["notes"])
                if item.get("skip"):
                    occ.cancelled = "skipped by the protocol"
                out.append(occ)
        for i, occ in enumerate(out):
            nxt = out[i + 1] if i + 1 < len(out) else None
            if nxt is not None:
                occ.end = nxt.start
                occ.actual_end = nxt.actual_start
            else:
                ep = next((e for e in episodes if e.episode == occ.episode), None)
                occ.end = ep.end if ep else None
        return out

    def track_actual_start(self, track_id: str, k: int) -> Any:
        """A cycle's actual start is the actual date of the activity that marks its Day 1."""
        for activity_id, activity in (self.definition.get("activities") or {}).items():
            if activity.get("track") != track_id or (activity.get("schedule") or {}).get("kind") != "once":
                continue
            target = activity["schedule"]["timing"].get("target") or {}
            if target.get("kind") == "track_time" and target.get("track") == track_id and target.get("edge") == "start":
                position = _position_in_set(activity.get("occursIn", "all"), k)
                if position is None:
                    continue
                rec = self.data.occurrences.get((activity_id, position))
                if rec is not None and rec.actual_start is not None:
                    return rec.actual_start
        return None

    def _gate(self, track_id: str, track: dict, k: int, target: Moment | Unknown, notes: list[str]) -> Moment | Unknown:
        """Track.entry on a repeating track is checked before every occurrence starts."""
        if not isinstance(target, Moment):
            return target
        if M.compare(target, self.now(), self.cal) == 1:
            notes.append("starts only if its start criteria are met that day")
            return target
        probe = TrackOcc(track_id, k, 1, target, None, True)
        ok = self.cond(track["entry"], self.base_ctx().but(track_occ=probe, candidate_time=target))
        name = f"{self.label('tracks', track_id)} {k}"
        if ok is False:
            return unknown(f"{name} starts when its start criteria are met (not met on {M.to_date(self.asof, self.cal)})")
        if is_unknown(ok):
            return merged(ok, unknown(f"start criteria of {name}"))
        return target

    def track_state(self, track_id: str, at: Moment) -> str | Unknown:
        episodes = self.episodes(track_id)
        if not episodes:
            return "not_entered"
        for ep in episodes:
            if is_unknown(ep.start):
                return ep.start
            started = M.compare(ep.start, at, self.cal)
            if started is None:
                return unknown(f"whether {self.label('tracks', track_id)} has started by then")
            if started == 1:
                continue
            if ep.conditional is not None:
                return ep.conditional
            if ep.end is None:
                return "active"
            if is_unknown(ep.end):
                return ep.end
            ended = M.compare(ep.end, at, self.cal)
            if ended in (1,):
                return "active"
            if ended is None:
                return unknown(f"whether {self.label('tracks', track_id)} has ended by then")
        last = episodes[-1]
        if isinstance(last.end, Moment) and M.compare(last.end, at, self.cal) in (-1, 0):
            return "completed"
        return "not_entered"

    # ---- repeats ------------------------------------------------------------------------
    def expand(self, *, first: Moment | Unknown, repeat: dict, ctx: Ctx, start_index: int, actual_of, limit_end,
               owner: tuple[str, str], max_occurrences: int | None = None, gate=None) -> list[dict]:
        """The planned targets of a repeat, first one included."""
        name = self.label(*owner)
        count = repeat.get("count")
        count_pending = isinstance(count, dict)
        open_ended = repeat.get("openEnded") or count is None or count_pending
        show_ahead = repeat.get("showAhead") or DEFAULT_SHOW_AHEAD
        pattern = repeat.get("pattern") or []
        overrides = repeat.get("overrides") or []
        basis = repeat["basis"]
        pauses = [p for p in self.effects.pauses if p.target.get(owner[0][:-1] if owner[0] != "activities" else "activity") == owner[1]
                  and not p.target.get("components")]
        out: list[dict] = []
        target: Moment | Unknown = first
        grid_anchor, grid_count, grid_step = first, 0, None
        future = 0
        k = 0
        carry_notes: list[str] = []
        carry_hold: str | None = None
        while True:
            k += 1
            index = start_index + k - 1
            actual = actual_of(index)
            if not isinstance(target, Moment) and actual is not None:
                # The plan could not date this one, but it happened: count on from the actual date.
                target = Moment.at(actual)
                if k == 1:
                    first = target
                    grid_anchor = target
            if gate is not None and actual is None:
                target = gate(index, target, item_notes := [])
            else:
                item_notes = []
            item: dict[str, Any] = {"index": index, "target": target, "notes": item_notes + carry_notes, "on_hold": carry_hold,
                                    "template": pattern[(k - 1) % len(pattern)] if pattern else None}
            carry_notes, carry_hold = [], None
            for override in overrides:
                if _position_in_set(override["occurrences"], k) is not None and override.get("skip"):
                    item["skip"] = True
                if _position_in_set(override["occurrences"], k) is not None and override.get("template"):
                    item["template"] = override["template"]
            if count_pending and k == 1:
                item["notes"].append("number of occurrences not stated: " + "; ".join(unknown(f"open item {count.get('issue')}").needs))
            out.append(item)
            if isinstance(target, Moment) and M.compare(target, self.now(), self.cal) == 1:
                future += 1
            if isinstance(count, int) and k >= count:
                break
            if max_occurrences is not None and k >= max_occurrences:
                break
            if k >= MAX_OCCURRENCES:
                self.problems.append(f"{name}: stopped after {MAX_OCCURRENCES} occurrences")
                break
            if open_ended and not isinstance(count, int) and (future >= show_ahead or is_unknown(target)):
                break
            # The gap that starts at occurrence k.
            step_node = repeat["step"]
            for stage in repeat.get("stages") or []:
                if "fromIndex" in stage and stage["fromIndex"] <= k + 1:
                    step_node = stage["step"]
                elif "after" in stage and isinstance(target, Moment):
                    border = self.shift(first, self.span(stage["after"], ctx)) if isinstance(first, Moment) else None
                    if isinstance(border, Moment) and M.compare(target, border, self.cal) != -1:
                        step_node = stage["step"]
                elif "when" in stage and self.cond(stage["when"], ctx.but(candidate_time=target if isinstance(target, Moment) else None)) is True:
                    step_node = stage["step"]
            for override in overrides:
                if override.get("step") and _position_in_set(override["occurrences"], k) is not None:
                    step_node = override["step"]
            for target_spec, inst, new_step, frm in self.effects.interval_changes:
                if target_spec.get(owner[0][:-1] if owner[0] != "activities" else "activity") == owner[1] and isinstance(target, Moment) \
                        and isinstance(frm, Moment) and M.compare(target, frm, self.cal) != -1:
                    step_node = new_step
            step = self.span(step_node, ctx.but(offset_days=None))
            chain_base: Moment | Unknown = target
            if is_unknown(step):
                nxt: Moment | Unknown = step
            elif basis == "fixed_grid":
                if grid_step != step_node:
                    grid_anchor, grid_count, grid_step = target, 0, step_node
                grid_count += 1
                nxt = self.shift(grid_anchor, _times(step, grid_count)) if isinstance(grid_anchor, Moment) else grid_anchor
                chain_base = grid_anchor
            else:
                base: Moment | Unknown = target
                if basis in ("previous_actual", "previous_end"):
                    actual = actual_of(index)
                    if actual is not None:
                        base = Moment.at(actual)
                    elif isinstance(target, Moment):
                        base = Moment(target.lo, target.hi, True, (f"actual date of {name} {index}",))
                nxt = self.shift(base, step) if isinstance(base, Moment) else base
                chain_base = base
                if isinstance(nxt, Moment) and isinstance(base, Moment) and base.provisional:
                    nxt = Moment(nxt.lo, nxt.hi, True, base.basis)
            if repeat.get("align") and isinstance(nxt, Moment):
                aligned = self.time(repeat["align"], ctx.but(candidate_time=nxt))
                nxt = aligned
            delayed = self._delayed(nxt, chain_base, pauses)
            if isinstance(nxt, Moment) and isinstance(delayed, Unknown):
                carry_hold = "on hold: " + "; ".join(delayed.needs)
            elif isinstance(nxt, Moment) and isinstance(delayed, Moment) and delayed != nxt:
                carry_notes = [f"moved {int(round(M.between(nxt.lo, delayed.lo, 'day', self.cal)))} days by a hold"]
            nxt = delayed
            if isinstance(nxt, Moment):
                if repeat.get("stopAt"):
                    stop = self.time(repeat["stopAt"], ctx)
                    if isinstance(stop, Moment) and M.compare(nxt, stop, self.cal) == 1:
                        break
                if repeat.get("maxSpan") and isinstance(first, Moment):
                    border = self.shift(first, self.span(repeat["maxSpan"], ctx))
                    if isinstance(border, Moment) and M.compare(nxt, border, self.cal) == 1:
                        break
                if isinstance(limit_end, Moment) and M.compare(nxt, limit_end, self.cal) in (1, 0):
                    break
            if repeat.get("until"):
                done = self.cond(repeat["until"], ctx.but(candidate_time=nxt if isinstance(nxt, Moment) else None))
                if done is True:
                    break
            target = nxt
        return out

    def _delayed(self, nxt: Moment | Unknown, base: Moment | Unknown, pauses: list[Pause]) -> Moment | Unknown:
        """Push a planned date back by the holds that started after what it counts from."""
        if not isinstance(nxt, Moment) or not isinstance(base, Moment):
            return nxt
        result: Moment | Unknown = nxt
        for pause in sorted(pauses, key=lambda p: M._key(p.start.lo, self.cal)):
            if not isinstance(result, Moment):
                break
            if M.compare(pause.start, base, self.cal) == -1 or M.compare(pause.start, result, self.cal) == 1:
                continue
            if pause.mode in ("skip", "unchanged"):
                continue
            if not isinstance(pause.end, Moment):
                return unknown(f"on hold by rule {pause.instance.rule} until it resumes", *(pause.end.needs if isinstance(pause.end, Unknown) else ()))
            length = M.between(pause.start.lo, pause.end.lo, "day", self.cal)
            result = self.shift(result, ("calendar", int(round(length)), "day", "clamp", None))
        return result

    # ---- timing -------------------------------------------------------------------------
    def timing(self, node: dict, ctx: Ctx, target: Any = "evaluate") -> dict:
        out: dict[str, Any] = {"target": None, "earliest": None, "latest": None, "earliest_inclusive": True,
                               "latest_inclusive": True, "status": node.get("windowStatus", "unstated"),
                               "conflicts": [], "clock": node.get("clock")}
        if target == "evaluate":
            target = self.time(node["target"], ctx) if node.get("target") else None
        offset = ctx.offset_days
        if offset is None and isinstance(node.get("target"), dict) and node["target"].get("kind") == "shift":
            span = self.span(node["target"]["by"], ctx)
            offset = M.span_days(span) if not is_unknown(span) else None
        out["target"] = target
        earliest: Any = None
        latest: Any = None
        if isinstance(target, Moment):
            if node.get("days"):
                target = self._adjust_days(target, node["days"])
                out["target"] = target
            earliest, latest = target, target
            window = node.get("window")
            if window:
                wctx = ctx.but(offset_days=offset)
                early, late = self.span(window["early"], wctx), self.span(window["late"], wctx)
                earliest = self.shift(target, early, -1) if not is_unknown(early) else early
                latest = self.shift(target, late) if not is_unknown(late) else late
                out["earliest_inclusive"] = out["latest_inclusive"] = window.get("inclusive", True)
            elif node.get("windowStatus") in ("unstated", "pending"):
                earliest = latest = None
        elif is_unknown(target):
            earliest = latest = None
        for bound in node.get("bounds") or []:
            if "when" in bound and self.cond(bound["when"], ctx) is not True:
                continue
            at = self.time(bound["at"], ctx)
            if is_unknown(at):
                out["conflicts"].append("a limit depends on: " + "; ".join(at.needs))
                continue
            if bound["side"] == "earliest":
                if not isinstance(earliest, Moment) or M.compare(at, earliest, self.cal) == 1:
                    earliest, out["earliest_inclusive"] = at, bound["inclusive"]
            else:
                if not isinstance(latest, Moment) or M.compare(at, latest, self.cal) == -1:
                    latest, out["latest_inclusive"] = at, bound["inclusive"]
        if node.get("ranges") and target is None:
            starts = [self.time(r["from"], ctx) for r in node["ranges"]]
            ends = [self.time(r["to"], ctx) for r in node["ranges"]]
            known_s = [s for s in starts if isinstance(s, Moment)]
            known_e = [e for e in ends if isinstance(e, Moment)]
            if known_s and known_e:
                earliest, latest = M.earliest(known_s, self.cal), M.latest(known_e, self.cal)
            out["ranges"] = [f"{s.iso() if isinstance(s, Moment) else '?'} to {e.iso() if isinstance(e, Moment) else '?'}" for s, e in zip(starts, ends)]
        for excluded in node.get("exclude") or []:
            a, b = self.time(excluded["from"], ctx), self.time(excluded["to"], ctx)
            if isinstance(target, Moment) and isinstance(a, Moment) and isinstance(b, Moment):
                if M.compare(target, a, self.cal) != -1 and M.compare(target, b, self.cal) != 1:
                    out["conflicts"].append(f"target falls in an excluded period ({excluded.get('label') or a.iso() + ' to ' + b.iso()})")
        if isinstance(earliest, Moment) and isinstance(latest, Moment) and M.compare(earliest, latest, self.cal) == 1:
            out["conflicts"].append("no date satisfies every limit (earliest is after latest)")
        if node.get("windowStatus") == "pending":
            out["conflicts"].append(f"window not stated: open item {node.get('issue')}")
        out["earliest"], out["latest"] = earliest, latest
        return out

    def _adjust_days(self, target: Moment, days: dict) -> Moment:
        cal = self.calendar(days.get("calendar"))
        allowed = {M.WEEKDAYS.index(d) for d in days.get("allowed") or []}

        def ok(d: date) -> bool:
            if allowed and d.weekday() not in allowed:
                return False
            return M.is_working(d, cal) if days.get("workingDaysOnly") else True

        if days.get("adjust") in (None, "none", "pending"):
            return target
        direction = {"next": "on_or_after", "previous": "on_or_before", "nearest": "nearest"}[days["adjust"]]
        return self._align(target, cal, ok, direction)

    # ---- activities ---------------------------------------------------------------------
    def occs(self, activity_id: str) -> list[Occ]:
        return self.memo(("occs", activity_id), lambda: self._occs(activity_id), [])

    def _contexts(self, activity_id: str, activity: dict) -> list[tuple[Ctx, Any]]:
        base = self.base_ctx()
        schedule = activity.get("schedule") or {}
        activities = self.definition.get("activities") or {}
        tracks = self.definition.get("tracks") or {}
        if schedule.get("kind") == "triggered":
            out = []
            for inst in self.effects.activations.get(activity_id, []):
                out.append((base.but(trigger=inst, candidate=inst.record), None))
            return out
        parent = activity.get("parent")
        if parent in activities:
            out = []
            parents = [p for p in self.occs(parent) if not p.cancelled]
            for position, p in enumerate(parents, start=1):
                if _position_in_set(activity.get("occursIn", "all"), position) is None:
                    continue
                out.append((base.but(parent=p, track_occ=p.track_occ), p.conditional))
            return out
        track_id = activity.get("track") or (parent if parent in tracks else None)
        if track_id:
            owner = self.is_template(track_id)
            if tracks.get(track_id, {}).get("repeat") or owner:
                source = owner or track_id
                out = []
                for occ in self.track_occs(source):
                    if occ.cancelled or (owner and occ.template != track_id):
                        continue
                    if _position_in_set(activity.get("occursIn", "all"), occ.index) is None:
                        continue
                    out.append((base.but(track_occ=occ), occ.conditional))
                return out
            return [(base.but(track_occ=ep), ep.conditional) for ep in self.episodes(track_id)]
        return [(base, None)]

    def _occs(self, activity_id: str) -> list[Occ]:
        activity = (self.definition.get("activities") or {}).get(activity_id) or {}
        schedule = activity.get("schedule") or {}
        out: list[Occ] = []
        for ctx, conditional in self._contexts(activity_id, activity):
            for occ in self._generate(activity_id, schedule, ctx, len(out) + 1):
                occ.conditional = conditional
                if ctx.trigger is not None:
                    occ.activation = ctx.trigger
                    occ.why.append(f"started by rule {ctx.trigger.rule} on {ctx.trigger.time.iso()}")
                out.append(occ)
        if activity.get("when"):
            kept = []
            for occ in out:
                ok = self.cond(activity["when"], self.base_ctx().but(candidate=occ, candidate_time=occ.target if isinstance(occ.target, Moment) else None,
                                                                      track_occ=occ.track_occ, parent=occ.parent))
                if ok is False:
                    continue
                if is_unknown(ok) and not (isinstance(occ.target, Unknown) and set(ok.needs) <= set(occ.target.needs)):
                    occ.conditional = merged(occ.conditional, ok) if occ.conditional is not None else ok
                kept.append(occ)
            out = kept
        for i, occ in enumerate(out, start=1):
            occ.index = i
        self._overlay_records(activity_id, out)
        self._apply_effects(activity_id, activity, out)
        for occ in out:
            self._status(occ)
        return out

    def _generate(self, activity_id: str, schedule: dict, ctx: Ctx, start_index: int) -> list[Occ]:
        kind = schedule.get("kind")
        track_occ, parent = ctx.track_occ, ctx.parent
        if kind == "pending":
            occ = Occ(activity_id, start_index, None, track_occ, parent, unknown(f"open item {schedule.get('issue')}"))
            return [occ]
        if kind == "once":
            return [self._make(activity_id, start_index, None, schedule["timing"], ctx)]
        if kind == "series":
            base = self.time(schedule["from"], ctx)
            numbering = None
            occs = []
            labels = schedule.get("labels") or []
            windows = schedule.get("windows") or []
            for i, offset in enumerate(schedule["offsets"]):
                target: Moment | Unknown
                offset_days = None
                if is_unknown(base):
                    target = base
                elif "studyDay" in offset:
                    numbering = numbering or self.numbering_for(schedule["from"])
                    days = day_offset(offset["studyDay"], numbering)
                    target = days if is_unknown(days) else self.shift(base, ("calendar", days, "day", "clamp", None))
                    offset_days = None if is_unknown(days) else float(days)
                else:
                    span = self.span(offset, ctx)
                    target = span if is_unknown(span) else self.shift(base, span)
                    offset_days = M.span_days(span) if not is_unknown(span) else None
                window = windows[i] if i < len(windows) else schedule.get("window")
                node = {"windowStatus": schedule.get("windowStatus", "unstated"), "issue": schedule.get("issue")}
                if window:
                    node["window"] = window
                occ = self._make(activity_id, start_index + i, labels[i] if i < len(labels) else None, node,
                                 ctx.but(offset_days=offset_days), target=target)
                occs.append(occ)
            return occs
        if kind in ("repeat", "triggered"):
            first_node = schedule["first"] if kind == "repeat" else schedule["timing"]
            first = self._make(activity_id, start_index, None, first_node, ctx)
            repeat = schedule.get("repeat")
            if not repeat:
                return [first]
            plan = self.expand(first=first.target if first.target is not None else unknown("first date"), repeat=repeat, ctx=ctx,
                               start_index=start_index, actual_of=lambda idx: self._actual(activity_id, idx),
                               limit_end=track_occ.end if track_occ is not None else None, owner=("activities", activity_id))
            occs = [first]
            step_span = self.span(repeat["step"], ctx)
            step_days = M.span_days(step_span) if not is_unknown(step_span) else None
            for item in plan[1:]:
                override = next((o.get("timing") for o in repeat.get("overrides") or []
                                 if o.get("timing") and _position_in_set(o["occurrences"], item["index"] - start_index + 1) is not None), None)
                node = override or {k: v for k, v in first_node.items() if k not in ("target",)}
                occ = self._make(activity_id, item["index"], None, node, ctx.but(offset_days=step_days, candidate_time=item["target"] if isinstance(item["target"], Moment) else None),
                                 target=item["target"] if not override or not override.get("target") else "evaluate")
                occ.why.extend(n for n in item["notes"] if not n.startswith("moved"))
                occ.effects.extend(n for n in item["notes"] if n.startswith("moved"))
                occ.paused_in_plan = True
                if item.get("on_hold"):
                    occ.on_hold = item["on_hold"]
                if item.get("skip"):
                    occ.cancelled = "skipped by the protocol"
                occs.append(occ)
            return occs
        if kind == "booked":
            occs = []
            for i, rec in enumerate(self.facts.visible(schedule["bookingFact"], None)):
                try:
                    point = M.parse_point(str(rec.value), self.cal)
                except ValueError:
                    continue
                node = {"windowStatus": "exact", "bounds": schedule["bounds"]}
                occ = self._make(activity_id, start_index + i, None, node, ctx, target=Moment.at(point))
                occ.why.append(f"booked on {rec.main_time}")
                occs.append(occ)
            return occs
        return [Occ(activity_id, start_index, None, track_occ, parent, unknown(f"schedule kind {kind}"))]

    def _make(self, activity_id: str, index: int, label: str | None, timing_node: dict, ctx: Ctx, target: Any = "evaluate") -> Occ:
        timing = self.timing(timing_node, ctx, target)
        occ = Occ(activity_id, index, label, ctx.track_occ, ctx.parent, timing["target"], timing["earliest"], timing["latest"],
                  timing["earliest_inclusive"], timing["latest_inclusive"], timing["status"])
        occ.conflicts.extend(timing["conflicts"])
        occ.clock = timing.get("clock")
        if ctx.track_occ is not None and ctx.track_occ.repeating:
            occ.why.append(f"in {self.label('tracks', ctx.track_occ.track)} {ctx.track_occ.index}")
        if timing["target"] is None and timing["earliest"] is None and timing["latest"] is None:
            occ.target = unknown("no date or limits could be worked out")
        if isinstance(occ.target, Moment) and occ.target.provisional and occ.target.basis:
            occ.why.append("estimate until known: " + "; ".join(occ.target.basis))
        return occ

    def recorded(self, activity: str, index: int) -> Any:
        return self.data.occurrences.get((activity, index))

    def _actual(self, activity_id: str, index: int) -> Any:
        rec = self.data.occurrences.get((activity_id, index))
        return rec.actual_start if rec is not None else None

    def _overlay_records(self, activity_id: str, occs: list[Occ]) -> None:
        by_index = {o.index: o for o in occs}
        for (aid, idx), rec in self.data.occurrences.items():
            if aid != activity_id:
                continue
            occ = by_index.get(idx)
            if occ is None:
                occ = Occ(activity_id, idx, None, None, None, None)
                occ.why.append("recorded, not in the plan")
                occs.append(occ)
                by_index[idx] = occ
            occ.record = rec
            occ.actual_start, occ.actual_end, occ.booked = rec.actual_start, rec.actual_end, rec.booked
            occ.modality = rec.modality or occ.modality
            occ.dose_level = rec.dose_level or occ.dose_level
        occs.sort(key=lambda o: o.index)

    def _apply_effects(self, activity_id: str, activity: dict, occs: list[Occ]) -> None:
        component = (activity.get("dose") or {}).get("component")
        track_id = activity.get("track")
        for target, inst, reason in self.effects.cancels:
            for occ in self._targeted(target, inst, occs, activity_id, track_id, component):
                if occ.record is None and not occ.cancelled:
                    occ.cancelled = f"{reason} (rule {inst.rule})"
        for pause in self.effects.pauses:
            hit = (pause.target.get("activity") == activity_id and not any(o.paused_in_plan for o in occs)) or (
                pause.target.get("track") and pause.target.get("components") and component in pause.target["components"]
                and (track_id == pause.target["track"] or self.track_def(track_id or "").get("parent") == pause.target["track"]))
            if not hit:
                continue
            for occ in occs:
                if occ.record is not None or occ.cancelled or not isinstance(occ.target, Moment):
                    continue
                if M.compare(occ.target, pause.start, self.cal) == -1:
                    continue
                inside = not isinstance(pause.end, Moment) or M.compare(occ.target, pause.end, self.cal) == -1
                if pause.mode == "skip" and inside:
                    occ.cancelled = f"skipped while on hold (rule {pause.instance.rule})"
                elif pause.mode == "unchanged" and inside:
                    occ.on_hold = f"on hold (rule {pause.instance.rule})"
                elif pause.mode not in ("skip", "unchanged"):
                    moved = self._delayed(occ.target, pause.start, [pause])
                    if isinstance(moved, Moment):
                        delta = M.between(occ.target.lo, moved.lo, "day", self.cal)
                        occ.target = moved
                        if delta:
                            span = ("calendar", int(round(delta)), "day", "clamp", None)
                            occ.earliest = self.shift(occ.earliest, span) if isinstance(occ.earliest, Moment) else occ.earliest
                            occ.latest = self.shift(occ.latest, span) if isinstance(occ.latest, Moment) else occ.latest
                            occ.effects.append(f"moved {int(delta)} days by a hold (rule {pause.instance.rule})")
                    else:
                        occ.target = moved
                        occ.on_hold = f"on hold (rule {pause.instance.rule})"
        for target, inst, timing_node in self.effects.timing_changes:
            for occ in self._targeted(target, inst, occs, activity_id, track_id, component):
                if occ.record is not None:
                    continue
                timing = self.timing(timing_node, self.base_ctx().but(candidate=occ, trigger=inst, track_occ=occ.track_occ, parent=occ.parent))
                occ.target, occ.earliest, occ.latest = timing["target"], timing["earliest"], timing["latest"]
                occ.effects.append(f"timing changed by rule {inst.rule}")
        for target, inst, with_activity, with_modality in self.effects.substitutions:
            for occ in self._targeted(target, inst, occs, activity_id, track_id, component):
                if with_modality:
                    occ.modality = with_modality
                    occ.effects.append(f"done by {with_modality} instead (rule {inst.rule})")
                elif with_activity:
                    occ.cancelled = f"replaced by {self.label('activities', with_activity)} (rule {inst.rule})"
        for first, second, inst, keep in self.effects.combines:
            for mine, other in ((first, second), (second, first)):
                for occ in self._targeted(mine, inst, occs, activity_id, track_id, component):
                    other_name = self.label("activities", other["activity"]) if other.get("activity") else self.label("tracks", other.get("track", ""))
                    occ.effects.append(f"combined with {other_name} (rule {inst.rule}; time kept from the {keep} one)")
        dose_id = (activity.get("dose") or {}).get("dose")
        if dose_id:
            for occ in occs:
                if occ.cancelled or occ.record is not None or not isinstance(occ.target, Moment):
                    continue
                level = self.dose_level(dose_id, "current", self.base_ctx().but(asof=occ.target.lo, candidate_time=occ.target))
                if isinstance(level, dict):
                    if level.get("stopped"):
                        occ.cancelled = level["stopped"]
                    elif level.get("review"):
                        occ.on_hold = level["review"]
                    else:
                        occ.dose_level = level.get("id")
        if self.effects.end is not None:
            inst, reason, keep = self.effects.end
            if activity_id not in keep:
                for occ in occs:
                    if occ.record is not None or occ.cancelled:
                        continue
                    if not isinstance(occ.target, Moment) or M.compare(occ.target, inst.time, self.cal) == 1:
                        occ.cancelled = f"participation ended: {reason} (rule {inst.rule})"

    def _targeted(self, target: dict, inst: Instance, occs: list[Occ], activity_id: str, track_id: str | None, component: str | None) -> list[Occ]:
        if target.get("activity") == activity_id:
            return select_set(occs, target["occurrences"], inst, self)
        track = target.get("track")
        if track and track_id and (track_id == track or self.track_def(track_id).get("parent") == track):
            if target.get("components") and component not in target["components"]:
                return []
            chosen = select_set([o for o in self.track_occs(track) if not o.cancelled], target["occurrences"], inst, self)
            return [o for o in occs if o.track_occ in chosen or (o.track_occ is not None and any(o.track_occ is c for c in chosen))]
        return []

    def _status(self, occ: Occ) -> None:
        now = self.now()
        if occ.record is not None:
            occ.status = occ.record.status
            return
        parent = occ.parent.record if occ.parent is not None else None
        if parent is not None and not occ.cancelled:
            # Done as part of a recorded visit; sites record the visit, not every procedure in it.
            occ.status = "done_with_visit" if parent.status in ("completed", "partial") else parent.status
            occ.actual_start = occ.actual_start or parent.actual_start
            return
        if occ.cancelled:
            occ.status = "cancelled"
            return
        if occ.on_hold:
            occ.status = "on_hold"
            return
        if occ.target is None or is_unknown(occ.target):
            if isinstance(occ.latest, Moment) and M.compare(occ.latest, now, self.cal) == -1:
                occ.status = "overdue"
            elif isinstance(occ.earliest, Moment) and M.compare(occ.earliest, now, self.cal) in (-1, 0):
                occ.status = "due"
            else:
                occ.status = "waiting"
            return
        close = occ.latest if isinstance(occ.latest, Moment) else occ.target
        if M.compare(close, now, self.cal) == -1 and (_day(close.hi, self.cal) < _day(self.asof, self.cal)):
            occ.status = "overdue"
        elif M.compare(occ.earliest if isinstance(occ.earliest, Moment) else occ.target, now, self.cal) in (-1, 0):
            occ.status = "due"
        else:
            occ.status = "planned"

    # ---- doses --------------------------------------------------------------------------
    def dose_level(self, dose_id: str, which: str, ctx: Any) -> dict | Unknown:
        dose = (self.definition.get("doses") or {}).get(dose_id)
        if dose is None:
            return unknown(f"dose ladder {dose_id}")
        levels = dose["levels"]
        start = dose.get("start")
        if isinstance(start, dict) or start is None:
            recorded = [o.dose_level for o in self.data.occurrences.values() if o.dose_level]
            if not recorded:
                return unknown(f"the starting level of {dose.get('label', dose_id)}")
            start = recorded[0]
        ids = [lv["id"] for lv in levels]
        if start not in ids:
            return unknown(f"dose level {start}")
        position = ids.index(start)
        lower = 1 if dose.get("order") == "highest_first" else -1
        at = ctx.asof if isinstance(ctx, Ctx) else ctx
        history = [(position, None)]
        for d_id, inst, action in sorted((d for d in self.effects.doses if d[0] == dose_id), key=lambda d: M._key(d[1].time.lo, self.cal)):
            if M.compare(inst.time, Moment.at(at), self.cal) == 1:
                continue
            change = action["change"]
            if change == "discontinue":
                return {"stopped": f"{dose.get('label', dose_id)} discontinued (rule {inst.rule})"}
            if change in ("step_down", "step_up"):
                steps = action.get("steps", 1) * (lower if change == "step_down" else -lower)
                if change == "step_up" and dose.get("intraParticipantEscalation") == "prohibited":
                    self.problems.append(f"rule {inst.rule}: escalation for one participant is not allowed by the protocol")
                    continue
                position += steps
                if position >= len(ids) or position < 0:
                    if change == "step_down":
                        policy = dose.get("belowLowest")
                        if policy == "stop":
                            return {"stopped": f"below the lowest level of {dose.get('label', dose_id)}: stop (rule {inst.rule})"}
                        return {"review": f"below the lowest level of {dose.get('label', dose_id)}: {policy} (rule {inst.rule})"}
                    position = max(0, min(position, len(ids) - 1))
            elif change == "set":
                value = self.value(action["value"], Ctx(asof=at, trigger=inst))
                if isinstance(value, str) and value in ids:
                    position = ids.index(value)
                else:  # a level given by its amount ("set to 100 mg")
                    for i, level in enumerate(levels):
                        amount = (level.get("amount") or {}).get("value")
                        if amount is not None and str(amount) == str(value):
                            position = i
            history.append((position, inst))
        if which == "start":
            position = history[0][0]
        elif which == "previous":
            position = history[-2][0] if len(history) > 1 else history[0][0]
        elif which == "lowest":
            position = len(ids) - 1 if dose.get("order") == "highest_first" else 0
        elif which == "highest":
            position = 0 if dose.get("order") == "highest_first" else len(ids) - 1
        level = levels[position]
        amount = self.value(level["amount"], Ctx(asof=at)) if level.get("amount") else None
        return {"id": level["id"], "index": position + 1, "amount": amount if not is_unknown(amount) else None}


# ---------------------------------------------------------------------------------------------
def _times(span: tuple, n: int) -> tuple:
    if span[0] == "elapsed":
        return ("elapsed", span[1] * n)
    if span[0] == "calendar":
        return ("calendar", span[1] * n, span[2], span[3], span[4])
    return ("business", span[1] * n, span[2])


def _day(point: Any, cal: M.Calendar) -> date:
    return M.to_date(point, cal)


def _range(timing: dict, cal: M.Calendar) -> Moment | Unknown:
    lo, hi = timing.get("earliest"), timing.get("latest")
    if isinstance(lo, Moment) and isinstance(hi, Moment):
        return Moment(lo.lo, hi.hi, True, ("booked date",))
    return unknown("a start date or range")


def _position_in_set(spec: Any, k: int) -> int | None:
    """For a static occurrence set: k's position among the selected items (1-based), or None."""
    if spec in (None, "all"):
        return k
    if spec == "first":
        return 1 if k == 1 else None
    if isinstance(spec, dict):
        if "indices" in spec:
            values = sorted(spec["indices"])
            return values.index(k) + 1 if k in values else None
        if "from" in spec:
            lo, hi = spec["from"], spec.get("to")
            return k - lo + 1 if k >= lo and (hi is None or k <= hi) else None
        if "everyNth" in spec:
            n, start = spec["everyNth"], spec["startingAt"]
            return (k - start) // n + 1 if k >= start and (k - start) % n == 0 else None
    return k if spec in ("last", "all_future", "next", "current") else None


def select_set(items: list, spec: Any, inst: Instance | None, build: Build) -> list:
    """Which occurrences an effect reaches, relative to when the rule fired."""
    cal = build.cal
    live = [o for o in items if not getattr(o, "cancelled", None)]

    def target_of(o):
        t = o.target if isinstance(o, Occ) else o.start
        return t if isinstance(t, Moment) else None

    def done(o):
        return isinstance(o, Occ) and o.record is not None

    at = inst.time if inst is not None else build.now()
    future = [o for o in live if not done(o) and (target_of(o) is None or M.compare(target_of(o), at, cal) != -1)]
    if spec == "all":
        return [o for o in live if not done(o)]
    if spec == "all_future":
        return future
    if spec == "next":
        return future[:1]
    if spec == "first":
        return live[:1]
    if spec == "last":
        return live[-1:]
    if spec == "triggering":
        return [o for o in live if inst is not None and o is inst.record]
    if spec == "current":
        current = None
        for o in live:
            t = target_of(o)
            if t is not None and M.compare(t, at, cal) in (-1, 0):
                current = o
        if isinstance(current, TrackOcc) and isinstance(current.end, Moment) and M.compare(current.end, at, cal) in (-1, 0):
            current = None
        return [current] if current is not None else future[:1]
    if isinstance(spec, dict):
        if "nextN" in spec:
            return future[:spec["nextN"]]
        if "until" in spec:
            limit = build.time(spec["until"], build.base_ctx().but(trigger=inst))
            if not isinstance(limit, Moment):
                return []
            return [o for o in future if target_of(o) is not None and M.compare(target_of(o), limit, cal) in ((-1, 0) if spec["inclusive"] else (-1,))]
        if "where" in spec:
            out = []
            for o in live:
                ok = build.cond(spec["where"], build.base_ctx().but(candidate=o, trigger=inst))
                if ok is True:
                    out.append(o)
            return out
        return [o for k, o in enumerate(live, start=1) if _position_in_set(spec, getattr(o, "index", k)) is not None]
    return []
