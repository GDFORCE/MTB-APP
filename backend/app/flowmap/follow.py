"""Follow a flow map for one participant.

The map says what should happen; the record says what has happened (entries, step statuses, answers, bookings).
`follow` recomputes everything from scratch, so the same map, record and date always give the same result, and a
late or corrected entry is taken into account automatically.

Nothing is guessed. A date that depends on something not yet recorded is either:
- shown as **projected** from the planned date, and labelled as such; or
- returned as **waiting**, with what it needs.

Every change carries the arrows that made it (`because`), with their page quotes. Counting rules come only from the
protocol's conventions and the site's settings (`timing.py`).
"""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime, time, timedelta
from typing import Any

from . import timing as T
from .conditions import ConditionMixin
from .keywords import DUE_BY_STEPS
from .library import expand
from .participation import END_INPUT, REASON_TEXT, started_by_end
from .pieces import Pieces
from .timing import Point, Unknown, is_unknown, merge_unknown, unknown

SHOW_AHEAD = 6
MAX_OCCURRENCES = 500
MAX_RANGE_DAYS = 400
NOT_HAPPENING = {"cancelled", "not_applicable", "substituted", "blocked", "missed", "not_done", "inactive"}
RECORDED = {"done", "missed", "not_done", "not_applicable"}
DID_NOT_HAPPEN = {"cancelled", "substituted", "missed", "not_done"}
GONE_NEED = "did not take place, so a date counted from it cannot be worked out"


@dataclass
class Entry:
    id: str
    input: str
    dates: dict[str, Point]
    fields: dict[str, Any]
    state: str | None = None
    scope: str = "participant"


@dataclass
class Ctx:
    """Where an occurrence sits: in a lane run (a cycle or episode), for one recorded event, or after an arrow."""
    key: str = ""
    run: "Run | None" = None
    entry: Entry | None = None
    trigger: Point | None = None


@dataclass
class Run:
    lane: str
    k: int
    start: Point | Unknown
    projected: bool = False
    status: str = "active"  # active | on_hold | cancelled | not_applicable | waiting | inactive
    because: list[dict] = field(default_factory=list)
    needs: tuple[str, ...] = ()
    ends: Point | None = None  # an episode ends when the next one starts


@dataclass
class Hold:
    arrow: dict
    target: dict
    start: Point
    resume: Point | None
    outcome: str  # resumed | exceeded | waiting
    deadline: Point | None
    entry: Entry | None
    basis: str | None = None


@dataclass
class Stop:
    target: dict
    at: Point
    arrow: dict
    same_day: str
    basis: str | None = None
    via: str | None = None


@dataclass
class Change:
    """A MOVE, SUBSTITUTE or CHANGE-INTERVAL that fired."""
    arrow: dict
    at: Point


@dataclass
class Occ:
    key: str
    step: dict
    run: Run | None
    n: int
    target: Point | Unknown
    projected: bool
    earliest: Point | None = None
    latest: Point | None = None
    window_pending: str | None = None
    status: str = "upcoming"
    needs: tuple[str, ...] = ()
    because: list[dict] = field(default_factory=list)
    actual: Point | None = None
    dose: str | None = None
    warnings: list[str] = field(default_factory=list)
    allowed: list[tuple[Point, Point]] | None = None
    booked: Point | None = None
    checks: list[dict] = field(default_factory=list)
    to_confirm: list[str] = field(default_factory=list)
    not_before: Point | None = None
    substituted_by: str | None = None
    ended: bool = False  # cancelled because participation ended


class Circular(Exception):
    pass


def _selects(selector: dict | None, i: int) -> bool:
    """An occurrence selector: {"indices": [...]}, {"every": k, "from": m}, or {"from": a, "to": b}."""
    if not selector:
        return True
    if "indices" in selector:
        return i in selector["indices"]
    start = selector.get("from", 1)
    if "every" in selector:
        return i >= start and (i - start) % selector["every"] == 0
    end = selector.get("to")
    return i >= start and (end is None or i <= end)


def _span_days(span: dict) -> int | None:
    if span.get("kind") == "OFFSET-DAYS":
        return span.get("days", 0) + 7 * span.get("weeks", 0)
    return None


class Follower(ConditionMixin):
    def __init__(self, fmap: dict, record: dict, as_of: str | date, site: dict | None = None,
                 study: dict | None = None, library: dict | None = None):
        self.m, self.expand_problems = expand(fmap, library)
        self.cal = T.Calendar.build(self.m.get("conventions"), site if site is not None else record.get("site"))
        self.as_of = as_of if isinstance(as_of, date) else date.fromisoformat(as_of)
        m = self.m
        self.inputs = {i["id"]: i for i in m.get("inputs", [])}
        self.asks = {a["id"]: a for a in m.get("asks", [])}
        self.lanes = {lane["id"]: lane for lane in m.get("lanes", [])}
        self.steps = {s["id"]: s for s in m.get("steps", [])}
        self.arrows = list(m.get("arrows", []))
        self.doses = {d["id"]: d for d in m.get("doses", [])}
        self.anchors = {a["id"]: a for a in m.get("anchors", [])}
        self.questions = {q["id"]: q for q in m.get("questions", [])}
        self.precedence = list(m.get("precedence", []))
        self.notes: list[str] = []
        self.corrections: list[dict] = []
        self.clarifications: list[dict] = []
        self.version_error = self._version_error(record)
        self.entries = self._entries(record) + self._entries(study or {}, scope="study")
        self.statuses = {s["key"]: s for s in record.get("steps", [])}
        self.bookings = {b["key"]: T.parse_point(b["date"], self.cal) for b in record.get("bookings", [])}
        self.pieces = Pieces(self)
        self._runs: dict[str, list[Run]] = {}
        self._occs: dict[str, list[Occ]] = {}
        self._busy: set[str] = set()
        self._next_used: set[tuple[str, str]] = set()
        self.fired: dict[str, list[Point]] = {}
        self.pending_approvals: list[dict] = []
        self.holds: list[Hold] = []
        self.stops: list[Stop] = []
        self.adds: list[tuple[dict, Point, Entry | None]] = []
        self.dose_changes: list[tuple[str, Point, int, dict]] = []
        self.moves: list[Change] = []
        self.substitutes: list[Change] = []
        self.intervals: list[Change] = []
        self.anchor_sets: list[Change] = []
        self.reentries: list[Change] = []
        self._fire_arrows()
        self._end_steps()

    def empty_ctx(self, entry: Entry | None = None) -> Ctx:
        return Ctx(entry=entry)

    def clarify(self, about: str, question: str, reason: str, source: dict | None = None) -> None:
        """A doubt for the study team, phrased as a question (never a request for a schedule value)."""
        if any(c["about"] == about and c["reason"] == reason for c in self.clarifications):
            return
        source = source or {}
        self.clarifications.append({"about": about, "question": question, "reason": reason,
                                    "quote": source.get("quote"), "page": source.get("page")})

    # ----- record -----

    def _version_error(self, record: dict) -> str | None:
        """RECORD-VERSION: a participant is followed only on the protocol version they are on."""
        mine = record.get("protocolVersion")
        version = (self.m.get("protocol") or {}).get("version")
        if mine and version and str(mine) != str(version):
            return f"the participant follows protocol version {mine}; this map is version {version}"
        return None

    def _entries(self, record: dict, scope: str = "participant") -> list[Entry]:
        raw = list(record.get("entries", []))
        for i, answer in enumerate(record.get("answers", [])):
            raw.append({"id": answer.get("id", f"answer{i + 1}"), "input": answer["ask"],
                        "dates": {"answered": answer["date"]},
                        "fields": {"value": answer.get("value"), "by": answer.get("by")}})
        superseded = {e["supersedes"]: e for e in raw if e.get("supersedes")}
        entries = []
        for i, e in enumerate(raw):
            eid = e.get("id", f"{scope}-entry{i + 1}")
            if eid in superseded:
                self.corrections.append({"entry": eid, "replacedBy": superseded[eid].get("id"),
                                         "reason": superseded[eid].get("reason")})
                continue
            dates = {role: T.parse_point(text, self.cal) for role, text in (e.get("dates") or {}).items() if text}
            entries.append(Entry(eid, e["input"], dates, dict(e.get("fields") or {}), e.get("state"), scope))
        return entries

    def _roles(self, input_id: str) -> list[str]:
        if input_id in self.asks:
            return ["answered"]
        return list(self.inputs.get(input_id, {}).get("dates") or ["effective"])

    def entry_time(self, entry: Entry, role: str | None = None) -> Point | Unknown:
        role = role or self._roles(entry.input)[0]
        point = entry.dates.get(role)
        return point if point is not None else unknown(f"{entry.input} {role} date")

    def entries_of(self, input_id: str, role: str | None = None) -> list[tuple[Point, Entry]]:
        found = []
        for e in self.entries:
            if e.input == input_id:
                t = self.entry_time(e, role)
                if is_unknown(t):
                    self.notes.append(f"Entry {e.id} ({input_id}) has no {role or self._roles(input_id)[0]} date.")
                    continue
                found.append((t, e))
        found.sort(key=lambda pair: (T.as_date(pair[0], self.cal), pair[1].id))
        return found

    # ----- spans -----

    def shift_span(self, point: Point, span: dict, ctx: Ctx | None = None, times: int = 1) -> tuple[Point | Unknown, bool]:
        """A point moved by a span: (point or Unknown, projected?). Handles the spans that need the record."""
        if "pending" in span:
            return unknown(f"reviewer question {span['pending']}"), False
        kind = span.get("kind")
        if kind == "OFFSET-COMPUTED":
            pid = span.get("formula") or span.get("code")
            n = self.pieces.value(pid, "number", {"anchor": T.as_date(point, self.cal)})
            if is_unknown(n):
                return n, False
            if n != int(n):
                return unknown(f"{pid} gave a part day ({n})"), False
            unit = span.get("unit", "days")
            if unit == "months":
                return T.add_months(point, int(n) * times, self.cal.month_end, self.cal), False
            return T.add_days(point, int(n) * (7 if unit == "weeks" else 1) * times), False
        if kind == "COUNTED-DAYS":
            need = span["days"]
            count = span.get("count") or {}
            start = T.as_date(point, self.cal)
            days = sorted({T.as_date(t, self.cal) for t, e in self.entries_of(count.get("input", ""), count.get("date"))
                           if T.as_date(t, self.cal) >= start and self.cond(count.get("where"), e, t) is True})
            if len(days) >= need:
                return days[need - 1], False
            last = days[-1] if days else start - timedelta(days=1)
            return last + timedelta(days=need - len(days)), True
        return T.shift(point, span, self.cal, times), False

    # ----- arrows -----

    def _sources(self, arrow: dict) -> list[tuple[Point, Entry | None]]:
        src = arrow.get("from") or {}
        input_id = src.get("input") or src.get("ask")
        if input_id:
            return [(t, e) for t, e in self.entries_of(input_id, src.get("date"))]
        if src.get("step"):  # fired by a recorded step status, e.g. a missed visit
            found = []
            for key, status in self.statuses.items():
                if key.startswith(src["step"] + "#") and status.get("status") == src.get("status", "missed"):
                    if not status.get("date"):
                        self.notes.append(f"{key} is recorded {status.get('status')} without a date.")
                        continue
                    t = T.parse_point(status["date"], self.cal)
                    found.append((t, Entry(key, src["step"], {"effective": t}, {"status": status.get("status")})))
            found.sort(key=lambda pair: (T.as_date(pair[0], self.cal), pair[1].id))
            return found
        return []

    def _approved(self, arrow: dict, t: Point, e: Entry | None) -> Point | None:
        """NEEDS-APPROVAL: when the action takes effect, or None while it is not (yet) approved."""
        need = arrow.get("needsApproval")
        if not need:
            return t
        approve = need.get("approve", ["yes", True, "approved"])
        for at, answer in self.entries_of(need["ask"]):
            if T.compare(at, t, self.cal) < 0:
                continue
            if answer.fields.get("value") in approve:
                return at if need.get("effective", "approval") == "approval" else t
            self.notes.append(f"{arrow['id']} was not approved ({need['ask']} on {T.iso(at)}).")
            return None
        self.pending_approvals.append({"arrow": arrow["id"], "event": e.id if e else None, "since": T.iso(t),
                                       "ask": need["ask"], "text": self.asks.get(need["ask"], {}).get("text")})
        return None

    def _fire_arrows(self) -> None:
        for arrow in self.arrows:
            for t, e in self._sources(arrow):
                ok = self.cond(arrow.get("condition"), e, t)
                if isinstance(ok, Unknown):
                    self.notes.append(f"Arrow {arrow['id']} waits on entry {e.id if e else '?'}: {', '.join(ok.needs)}.")
                    continue
                if not ok:
                    continue
                spec = arrow
                if arrow["kind"] == "STUDY-WIDE":
                    applies = self.cond(arrow.get("appliesTo"), None, t)
                    if applies is not True:
                        if is_unknown(applies):
                            self.notes.append(f"{arrow['id']}: does it apply to this participant? "
                                              + ", ".join(applies.needs))
                        continue
                    spec = {**arrow["then"], "id": arrow["id"], "source": arrow.get("source"),
                            "origin": arrow.get("origin"), "confirmed": arrow.get("confirmed")}
                at = self._approved(arrow, t, e)
                if at is None:
                    continue
                self.fired.setdefault(arrow["id"], []).append(at)
                self._apply_firing(spec, at, e)
                if arrow.get("once"):
                    break

    def _apply_firing(self, spec: dict, at: Point, e: Entry | None) -> None:
        kind = spec["kind"]
        if kind == "STOP":
            self.stops.append(Stop(spec["to"], at, spec, spec.get("sameDay", "cancel")))
        elif kind == "ADD":
            self.adds.append((spec, at, e))
        elif kind == "PAUSE":
            hold = self._hold(spec, at, e)
            self.holds.append(hold)
            if hold.outcome == "exceeded" and spec.get("onExceed") and hold.deadline is not None:
                then = spec["onExceed"]
                self.stops.append(Stop(then.get("to", spec["to"]), hold.deadline, spec, then.get("sameDay", "cancel"),
                                       hold.basis, "pause exceeded"))
            if hold.outcome == "resumed" and hold.resume is not None:
                for then in spec.get("onResumeThen", []):
                    if then.get("kind") == "DOSE-STEP":
                        self.dose_changes.append((then["dose"], hold.resume, then.get("by", 1), spec))
        elif kind == "SWITCH":
            self.stops.append(Stop(spec["leave"], at, spec, spec.get("sameDay", "cancel"), via="switch"))
        elif kind == "MOVE":
            self.moves.append(Change(spec, at))
        elif kind == "SUBSTITUTE":
            self.substitutes.append(Change(spec, at))
        elif kind == "CHANGE-INTERVAL":
            self.intervals.append(Change(spec, at))
        elif kind == "SET-ANCHOR":
            self.anchor_sets.append(Change(spec, at))
        elif kind == "RE-ENTER":
            self.reentries.append(Change(spec, at))
        elif kind == "DOSE-STEP":
            self.dose_changes.append((spec["dose"], at, spec.get("by", 1), spec))
        else:
            self.notes.append(f"Arrow kind {kind} is not built.")

    def _hold(self, arrow: dict, t0: Point, entry: Entry | None) -> Hold:
        rw = arrow.get("resumeWhen") or {}
        resume = None
        if rw and "pending" not in rw:
            for t, e in self.entries_of(rw["input"], rw.get("date")):
                if (entry is not None and e.id == entry.id) or T.compare(t, t0, self.cal) < 0:
                    continue
                if self.cond(rw.get("where"), e, t) is True:
                    resume = t
                    break
        deadline = T.shift(t0, arrow["maxPause"], self.cal) if arrow.get("maxPause") else None
        if is_unknown(deadline):
            deadline = None
        if resume is not None:
            if deadline is not None and T.compare(resume, deadline, self.cal) > 0:
                return Hold(arrow, arrow["to"], t0, None, "exceeded", deadline, entry, "recovery recorded after the limit")
            return Hold(arrow, arrow["to"], t0, resume, "resumed", deadline, entry)
        if deadline is not None and T.compare(self.as_of, deadline, self.cal) > 0:
            return Hold(arrow, arrow["to"], t0, None, "exceeded", deadline, entry,
                        f"no qualifying {rw.get('input', 'record')} recorded by {T.iso(deadline)}")
        return Hold(arrow, arrow["to"], t0, None, "waiting", deadline, entry)

    def _end_steps(self) -> None:
        """END steps stop every lane except the ones they keep, from the END's date."""
        for step in self.steps.values():
            if step.get("kind") != "END":
                continue
            timing = step.get("timing") or {}
            anchor = timing.get("anchor") or {}
            contexts: list[Ctx] = []
            if step.get("activation") == "arrow":
                contexts = [Ctx(trigger=t, entry=e) for a, t, e in self.adds if (a.get("to") or {}).get("step") == step["id"]]
            elif anchor.get("kind") in ("ANCHOR-EVENT", "ANCHOR-STUDY") and anchor.get("occurrence") == "each":
                contexts = [Ctx(entry=e) for _, e in self.entries_of(anchor["input"], anchor.get("date"))]
            ends = step.get("ends", "all")
            lanes = list(self.lanes) if ends == "all" else list(ends)
            keeps = set(step.get("keeps", []))
            owner = {"id": step["id"], "kind": "END", "source": step.get("source"), "origin": step.get("origin"),
                     "confirmed": step.get("confirmed")}
            for ctx in contexts:
                point, _ = self.resolve(anchor, ctx)
                if not is_unknown(point) and timing.get("offset"):
                    point, _ = self.shift_span(point, timing["offset"], ctx)
                if is_unknown(point):
                    continue
                for lane in lanes:
                    if lane not in keeps:
                        self.stops.append(Stop({"lane": lane}, point, owner, step.get("sameDay", "cancel"), via="end"))

    def _because(self, arrow: dict, effect: str, **extra) -> dict:
        source = arrow.get("source") or {}
        item = {"arrow": arrow["id"], "effect": effect, "quote": source.get("quote"), "page": source.get("page")}
        if arrow.get("fromPiece"):
            item["fromPiece"] = arrow["fromPiece"]
        if arrow.get("origin") == "runtime" and not arrow.get("confirmed"):
            item["newRule"] = True
        item.update({k: v for k, v in extra.items() if v is not None})
        return item

    def _holds_for(self, target: dict) -> list[Hold]:
        return [h for h in self.holds if h.target == target]

    def _stops_for(self, target: dict) -> list[Stop]:
        return sorted((s for s in self.stops if s.target == target), key=lambda s: T.as_date(s.at, self.cal))

    def _stopped(self, when: Point, stop: Stop) -> bool:
        c = T.compare(when, stop.at, self.cal)
        return c > 0 or (c == 0 and stop.same_day == "cancel")

    @staticmethod
    def _delays(hold: Hold) -> bool:
        """A hold that ended with a resume and delays what it held (the protocol's onResume is "delay")."""
        return hold.outcome == "resumed" and hold.resume is not None and hold.arrow.get("onResume") == "delay"

    def _hold_touches(self, start: Point, hold: Hold) -> bool:
        if T.compare(start, hold.start, self.cal) < 0:
            return False
        return not (hold.outcome == "resumed" and hold.resume is not None
                    and T.compare(start, hold.resume, self.cal) >= 0)

    def _apply_hold(self, item: Run | Occ, start: Point, hold: Hold) -> Point:
        """Apply a hold that touches this run start or occurrence. Returns the (possibly delayed) date."""
        arrow = hold.arrow
        if hold.outcome == "exceeded":
            item.status = "cancelled"
            item.because.append(self._because(arrow, f"held from {T.iso(hold.start)}; not resumed by "
                                                     f"{T.iso(hold.deadline)}, so stopped", basis=hold.basis))
            return start
        if hold.outcome == "waiting" or hold.resume is None:
            item.status = "on_hold"
            item.projected = True
            needs = [f"{arrow.get('resumeWhen', {}).get('input', 'resume condition')} meeting the resume condition"]
            if hold.deadline is not None:
                needs.append(f"by {T.iso(hold.deadline)}, or treatment stops")
            item.needs = tuple(needs)
            item.because.append(self._because(arrow, f"on hold since {T.iso(hold.start)}"))
            return start
        resume = hold.resume
        policy = arrow.get("onResume")
        if isinstance(policy, dict) and "pending" in policy:
            item.status = "on_hold"
            item.needs = (f"reviewer question {policy['pending']}",)
            item.because.append(self._because(arrow, f"held {T.iso(hold.start)} to {T.iso(resume)}; what "
                                                     "happens to held items is not stated"))
            return start
        if policy == "skip":
            item.status = "cancelled"
            item.because.append(self._because(arrow, f"skipped: held {T.iso(hold.start)} to {T.iso(resume)}"))
            return start
        item.because.append(self._because(arrow, f"delayed from {T.iso(start)} to {T.iso(resume)} "
                                                 "(held, then resumed)"))
        return resume

    def _precedence(self, touching: list[tuple[str, Any]], item: Run | Occ) -> list[tuple[str, Any]]:
        """PRECEDENCE: when two arrows change the same item, the stated winner applies. An unstated order that the
        protocol leaves open is a reviewer question; with no statement at all both apply, with a warning."""
        ids = {self._arrow_id(e) for _, e in touching}
        if len(ids) < 2:
            return touching
        drop: set[str] = set()
        covered = False
        for rule in self.precedence:
            if "pending" in rule:
                between = set(rule.get("between", []))
                if len(between & ids) >= 2:
                    covered = True
                    item.status = "conflict"
                    item.needs = tuple(item.needs) + (f"reviewer question {rule['pending']}",)
            elif rule.get("winner") in ids:
                losers = set(rule.get("over", [])) & ids
                if losers:
                    covered = True
                    drop |= losers
        if not covered and isinstance(item, Occ):
            item.warnings.append(f"{', '.join(sorted(ids))} all change this; the protocol states no precedence")
        kept = []
        for kind, effect in touching:
            arrow_id = self._arrow_id(effect)
            if arrow_id in drop:
                winner = next(r["winner"] for r in self.precedence if arrow_id in r.get("over", []))
                item.because.append({"arrow": arrow_id, "effect": f"not applied: {winner} takes precedence"})
            else:
                kept.append((kind, effect))
        return kept

    @staticmethod
    def _arrow_id(effect: Any) -> str:
        return effect.arrow["id"]

    def _uses_next(self, change: Change, step_id: str) -> bool:
        """For targets "next": only the first occurrence on or after the arrow's time."""
        if change.arrow.get("targets", "all_future") != "next":
            return True
        key = (change.arrow["id"], f"{T.iso(change.at)}:{step_id}")
        if key in self._next_used:
            return False
        self._next_used.add(key)
        return True

    # ----- time references -----

    def resolve(self, ref: dict | None, ctx: Ctx) -> tuple[Point | Unknown, bool]:
        """A time reference as (point or Unknown, projected?)."""
        if ref is None:
            return unknown("anchor"), False
        if "pending" in ref:
            return unknown(f"reviewer question {ref['pending']}"), False
        kind = ref.get("kind")
        if kind == "ANCHOR":
            return self._anchor(ref.get("id"), ctx)
        if kind == "ANCHOR-PREVIOUS":
            return self.resolve(ref.get("first"), ctx)
        if kind in ("ANCHOR-EVENT", "ANCHOR-STUDY"):
            if ref.get("occurrence") == "each" and ctx.entry is not None:
                return self.entry_time(ctx.entry, ref.get("date")), False
            found = self.entries_of(ref["input"], ref.get("date"))
            if not found:
                return unknown(f"{ref['input']} not recorded yet"), False
            return (found[-1] if ref.get("occurrence") == "last" else found[0])[0], False
        if kind == "ANCHOR-TRIGGER":
            return (ctx.trigger, False) if ctx.trigger is not None else (unknown("trigger time"), False)
        if kind == "ANCHOR-ARROW":
            times = self.fired.get(ref["arrow"])
            if not times:
                return unknown(f"{ref['arrow']} has not happened"), False
            return (times[-1] if ref.get("occurrence") == "last" else times[0]), False
        if kind == "ANCHOR-LANE-START":
            if ctx.run is not None and ctx.run.lane == ref["lane"]:
                return ctx.run.start, ctx.run.projected
            runs = self.lane_runs(ref["lane"])
            return runs[0].start, runs[0].projected
        if kind == "ANCHOR-LANE-END":
            return self.lane_end(ref["lane"])
        if kind == "JOIN":
            ends = [{"kind": "ANCHOR-LANE-END", "lane": lane} for lane in ref.get("lanes", [])]
            joined = {"kind": "ANCHOR-LAST-OF" if ref.get("when", "all") == "all" else "ANCHOR-FIRST-OF", "of": ends,
                      "missing": "wait" if ref.get("when", "all") == "all" else "use_known"}
            return self.resolve(joined, ctx)
        if kind == "ANCHOR-SEQUENCE":
            return self._sequence_start(ref, ctx)
        if kind in ("ANCHOR-ACTUAL", "ANCHOR-PLANNED"):
            return self._step_time(ref, kind == "ANCHOR-ACTUAL")
        if kind in ("ANCHOR-FIRST-OF", "ANCHOR-LAST-OF"):
            values = [self.resolve(r, ctx) for r in ref.get("of", [])]
            known = [(p, pr) for p, pr in values if not is_unknown(p)]
            missing = [p for p, _ in values if is_unknown(p)]
            if missing and (ref.get("missing", "wait") == "wait" or not known):
                return merge_unknown(*missing), False
            pick = T.earliest if kind == "ANCHOR-FIRST-OF" else T.latest
            point = pick([p for p, _ in known], self.cal)
            return point, any(pr for p, pr in known if p == point)
        if kind == "CLOCK-TIME":
            base, projected = self.resolve(ref.get("of"), ctx)
            if is_unknown(base):
                return base, False
            if ref.get("time"):
                clock = time.fromisoformat(ref["time"])
            else:
                other, _ = self.resolve(ref.get("sameTimeAs"), ctx)
                if is_unknown(other) or not isinstance(other, datetime):
                    return unknown("the clock time to copy"), False
                clock = other.timetz().replace(tzinfo=None)
            day = T.as_date(base, self.cal)
            return datetime.combine(day, clock, tzinfo=self.cal.tz), projected
        if kind in ("FORMULA", "CODE"):
            return self.pieces.value(ref["id"], "date"), False
        return unknown(f"anchor {kind!r} is not built"), False

    def _anchor(self, anchor_id: Any, ctx: Ctx) -> tuple[Point | Unknown, bool]:
        """A named anchor; SET-ANCHOR arrows set it, or replace it, from the time they fire."""
        anchor = self.anchors.get(anchor_id)
        value: tuple[Point | Unknown, bool] = (self.resolve(anchor["ref"], ctx) if anchor and anchor.get("ref")
                                               else (unknown(f"anchor {anchor_id}"), False))
        for change in sorted((c for c in self.anchor_sets if c.arrow.get("anchor") == anchor_id),
                             key=lambda c: T.as_date(c.at, self.cal)):
            if change.arrow.get("mode", "replace") == "replace" or is_unknown(value[0]):
                value = (change.at, False)
        return value

    def _sequence_start(self, ref: dict, ctx: Ctx) -> tuple[Point | Unknown, bool]:
        """A lane inside a SEQUENCE starts when the lane before it in the participant's order ends, plus the gap."""
        position = self._sequence_position(ref)
        if isinstance(position, Unknown):
            return position, False
        seq = self.lanes[ref["sequence"]]
        index, order = position
        if index == 0:
            return self.resolve(seq.get("start"), ctx)
        prev_end, projected = self.lane_end(order[index - 1])
        if is_unknown(prev_end) or not seq.get("gap"):
            return prev_end, projected
        point, proj = self.shift_span(prev_end, seq["gap"], ctx)
        return point, projected or proj

    def _sequence_position(self, ref: dict) -> tuple[int, list[str]] | Unknown:
        seq = self.lanes.get(ref["sequence"], {})
        assignment = seq.get("assignment") or {}
        found = self.entries_of(assignment.get("input", ""))
        if not found:
            return unknown(f"{assignment.get('input', 'sequence assignment')} not recorded yet")
        value = found[-1][1].fields.get(assignment.get("field", "value"))
        order = (seq.get("orders") or {}).get(str(value))
        if not order:
            return unknown(f"sequence {ref['sequence']} has no order {value!r}")
        if ref["lane"] not in order:
            return unknown(f"not in this participant's sequence ({value})")
        return order.index(ref["lane"]), order

    def _step_time(self, ref: dict, actual: bool) -> tuple[Point | Unknown, bool]:
        everything = self.step_occurrences(ref["step"])
        occs = [o for o in everything if o.status not in NOT_HAPPENING or o.actual is not None]
        occs = [o for o in occs if not (o.status in ("missed", "not_done") and o.actual is None)]
        if not occs:
            if any(o.status in DID_NOT_HAPPEN for o in everything):
                # Stopped, replaced or missed: whatever counts from it would wait forever without saying why.
                return unknown(f"{ref['step']} {GONE_NEED}"), False
            return unknown(f"no remaining {ref['step']}"), False
        which = ref.get("occurrence", "first")
        if which == "last":
            occ = occs[-1]
        elif which == "first":
            occ = occs[0]
        else:
            match = [o for o in occs if o.n == which or o.key.endswith(f"#{which}")]
            if not match:
                return unknown(f"{ref['step']} occurrence {which}"), False
            occ = match[0]
        if actual:
            if occ.actual is not None:
                return occ.actual, False
            if ref.get("strict"):
                return unknown(f"actual date of {occ.key}"), False
        if is_unknown(occ.target):
            return occ.target, False
        return occ.target, True if actual else occ.projected

    # ----- lanes -----

    def lane_runs(self, lane_id: str) -> list[Run]:
        if lane_id in self._runs:
            return self._runs[lane_id]
        guard = f"lane:{lane_id}"
        if guard in self._busy:
            raise Circular(lane_id)
        self._busy.add(guard)
        try:
            runs = self._build_runs(self.lanes[lane_id])
        finally:
            self._busy.discard(guard)
        self._runs[lane_id] = runs
        return runs

    def _build_runs(self, lane: dict) -> list[Run]:
        if lane.get("kind") == "EPISODE":
            return self._episode_runs(lane)
        start_ref = lane.get("start") or {}
        if start_ref.get("kind") == "ANCHOR-SEQUENCE":
            position = self._sequence_position(start_ref)
            if isinstance(position, Unknown) and position.needs and position.needs[0].startswith("not in this"):
                return [Run(lane["id"], 1, position, False, "not_applicable", needs=position.needs)]
        applies = self.cond(lane.get("appliesTo"), at=self.as_of)
        start, projected = self.resolve(start_ref, Ctx())
        if applies is False:
            return [Run(lane["id"], 1, start, projected, "not_applicable")]
        if is_unknown(start) and start_ref.get("kind") == "ANCHOR-ARROW":
            return [Run(lane["id"], 1, start, False, "inactive", needs=start.needs)]
        rep = lane.get("repeat")
        until = self._until(rep) if rep else None
        holds = self._holds_for({"lane": lane["id"]})
        stops = self._stops_for({"lane": lane["id"]})
        runs: list[Run] = []
        k = 1
        while True:
            run = Run(lane["id"], k, start, projected)
            if isinstance(applies, Unknown):
                run.status, run.needs = "waiting", applies.needs
            if isinstance(start, Unknown):
                run.status, run.needs = "waiting", start.needs
            done = self._run_done(lane, k)
            if not is_unknown(run.start) and run.status in ("active", "waiting") and done is not None:
                # Already given: a hold that was resumed and delayed it still moves its plan (the plan is kept apart
                # from what happened); nothing else changes a cycle that took place.
                for h in holds:
                    if self._delays(h) and self._hold_touches(run.start, h):
                        run.start = self._apply_hold(run, run.start, h)
            elif not is_unknown(run.start) and run.status in ("active", "waiting"):
                touching: list[tuple[str, Any]] = [("hold", h) for h in holds if self._hold_touches(run.start, h)]
                touching += [("stop", s) for s in stops if self._stopped(run.start, s)]
                for kind, effect in self._precedence(touching, run):
                    if kind == "hold" and run.status in ("active", "waiting"):
                        run.start = self._apply_hold(run, run.start, effect)
                    elif kind == "stop" and run.status in ("active", "waiting", "on_hold"):
                        run.status = "cancelled"
                        run.because.append(self._because(effect.arrow, f"stopped on {T.iso(effect.at)}",
                                                         basis=effect.basis))
            # repeat.until: no further cycle starts after the recorded end event (a cycle given anyway is kept).
            if (until is not None and done is None and not is_unknown(run.start)
                    and T.compare(run.start, until, self.cal) > 0):
                break
            runs.append(run)
            if not rep or run.status == "cancelled" or is_unknown(run.start):
                break
            count = rep.get("count")
            if isinstance(count, int) and k >= count:
                break
            if not isinstance(count, int):
                # Open-ended: show a few cycles AHEAD of what was given. Counting every cycle here capped the whole
                # treatment at showAhead cycles, so cycle 6 never appeared once cycles 1-5 were done.
                ahead = [r for r in runs if r.status in ("active", "waiting", "on_hold")
                         and self._run_done(lane, r.k) is None]
                if len(ahead) >= lane.get("showAhead", rep.get("showAhead", SHOW_AHEAD)):
                    break
            if k >= MAX_OCCURRENCES:
                break
            base = done if (done is not None and rep.get("basis", "previous_actual") == "previous_actual") else run.start
            if is_unknown(base):
                start, projected = base, False
            else:
                start, proj = self.shift_span(base, rep["every"])
                projected = run.projected or done is None or proj
            k += 1
        return runs

    def _episode_runs(self, lane: dict) -> list[Run]:
        """EPISODE: one run per recorded start (e.g. each screening attempt) and per RE-ENTER arrow, at most `max`."""
        starts: list[tuple[Point, list[dict]]] = []
        if lane.get("start"):
            point, _ = self.resolve(lane["start"], Ctx())
            if not is_unknown(point):
                starts.append((point, []))
        each = lane.get("startEach")
        if each:
            for t, e in self.entries_of(each["input"], each.get("date")):
                if self.cond(each.get("where"), e, t) is True:
                    starts.append((t, []))
        for change in self.reentries:
            if (change.arrow.get("to") or {}).get("lane") == lane["id"]:
                starts.append((change.at, [self._because(change.arrow, f"re-entered on {T.iso(change.at)}")]))
        if not starts:
            return [Run(lane["id"], 1, unknown(f"no {lane['id']} has started"), False, "inactive")]
        starts.sort(key=lambda s: T.as_date(s[0], self.cal))
        limit = lane.get("max")
        if isinstance(limit, int) and len(starts) > limit:
            self.notes.append(f"{lane['id']}: {len(starts)} starts recorded but the protocol allows {limit}; "
                              f"only the first {limit} are scheduled.")
            starts = starts[:limit]
        runs = [Run(lane["id"], k, point, False, because=list(because)) for k, (point, because) in enumerate(starts, 1)]
        for this, nxt in zip(runs, runs[1:]):
            this.ends = nxt.start if not is_unknown(nxt.start) else None
        for stop in self._stops_for({"lane": lane["id"]}):
            for run in runs:
                if not is_unknown(run.start) and self._stopped(run.start, stop):
                    run.status = "cancelled"
                    run.because.append(self._because(stop.arrow, f"stopped on {T.iso(stop.at)}"))
        return runs

    def _run_done(self, lane: dict, k: int) -> Point | None:
        step = lane.get("startStep")
        if not step:
            return None
        status = self.statuses.get(f"{step}#c{k}")
        if status and status.get("status") == "done" and status.get("date"):
            return T.parse_point(status["date"], self.cal)
        return None

    def lane_end(self, lane_id: str) -> tuple[Point | Unknown, bool]:
        lane = self.lanes[lane_id]
        runs = self.lane_runs(lane_id)
        stops = self._stops_for({"lane": lane_id})
        natural: tuple[Point | Unknown, bool] = (unknown(f"the end of lane {lane_id} is not stated"), False)
        rep = lane.get("repeat")
        if lane.get("end"):
            natural = self.resolve(lane["end"], Ctx())
        elif lane.get("duration") and not is_unknown(runs[0].start):
            point, proj = self.shift_span(runs[0].start, lane["duration"])
            natural = (point, runs[0].projected or proj)
        elif rep and isinstance(rep.get("count"), int):
            last = [r for r in runs if r.status != "cancelled"]
            if last and not is_unknown(last[-1].start):
                point, proj = self.shift_span(last[-1].start, rep["every"])
                natural = (point, last[-1].projected or self._run_done(lane, last[-1].k) is None or proj)
        elif rep and rep.get("until"):
            if "pending" in rep["until"]:
                natural = (unknown(f"reviewer question {rep['until']['pending']}"), False)
            else:
                point = self._until(rep)
                natural = (point, False) if point is not None else \
                    (unknown(f"{rep['until']['input']} not recorded yet"), False)
        if runs and runs[0].status in ("inactive", "not_applicable"):
            return unknown(f"{lane_id} is {runs[0].status.replace('_', ' ')}"), False
        if stops:
            stop_at = stops[0].at
            if not is_unknown(natural[0]) and T.compare(natural[0], stop_at, self.cal) < 0:
                return natural
            return stop_at, False
        return natural

    # ----- steps -----

    def step_occurrences(self, step_id: str) -> list[Occ]:
        if step_id in self._occs:
            return self._occs[step_id]
        guard = f"step:{step_id}"
        if guard in self._busy:
            raise Circular(step_id)
        self._busy.add(guard)
        try:
            step = self.steps[step_id]
            occs = self._check_occurrences(step) if step.get("kind") == "CHECK" else self._build_occurrences(step)
        finally:
            self._busy.discard(guard)
        self._occs[step_id] = occs
        return occs

    def _contexts(self, step: dict) -> list[Ctx]:
        timing = step.get("timing") or {}
        anchor = timing.get("anchor") or {}
        lane = self.lanes.get(step.get("lane"))
        if anchor.get("kind") in ("ANCHOR-EVENT", "ANCHOR-STUDY") and anchor.get("occurrence") == "each":
            contexts = []
            for _, e in self.entries_of(anchor["input"], anchor.get("date")):
                if self.cond(step.get("when"), e) is True:
                    contexts.append(Ctx(key=f"e:{e.id}", entry=e))
            for e in self.entries:
                if e.input == anchor["input"] and not any(c.entry is e for c in contexts) \
                        and is_unknown(self.entry_time(e, anchor.get("date"))):
                    contexts.append(Ctx(key=f"e:{e.id}", entry=e))
            return contexts
        if step.get("activation") == "arrow":
            contexts = [Ctx(key=f"a:{a['id']}:{e.id if e else 'x'}", trigger=t, entry=e)
                        for a, t, e in self.adds if (a.get("to") or {}).get("step") == step["id"]]
            for change in self.substitutes:
                if (change.arrow.get("with") or {}).get("step") == step["id"]:
                    for occ in self.step_occurrences(change.arrow["to"]["step"]):
                        if occ.substituted_by == change.arrow["id"] and not is_unknown(occ.target):
                            contexts.append(Ctx(key=f"s:{change.arrow['id']}:{occ.key.split('#', 1)[1]}",
                                                trigger=occ.target))
            return contexts
        if lane:
            runs = [r for r in self.lane_runs(lane["id"]) if r.status != "inactive"]
            if lane.get("repeat"):
                return [Ctx(key=f"c{r.k}", run=r) for r in runs]
            if lane.get("kind") == "EPISODE":
                return [Ctx(key=f"ep{r.k}", run=r) for r in runs]
            return [Ctx(run=runs[0])] if runs else []
        return [Ctx()]

    def _build_occurrences(self, step: dict) -> list[Occ]:
        occs: list[Occ] = []
        for ctx in self._contexts(step):
            occs.extend(self._occurrences_in(step, ctx))
        occs.sort(key=lambda o: (0, T.as_date(o.target, self.cal), o.key) if not is_unknown(o.target)
                  else (1, date.max, o.key))
        return occs

    def _occurrences_in(self, step: dict, ctx: Ctx) -> list[Occ]:
        timing = step.get("timing") or {}
        lane = self.lanes.get(step.get("lane")) or {}
        if ctx.run is not None and (lane.get("repeat") or lane.get("kind") == "EPISODE") \
                and not _selects(step.get("onlyIn"), ctx.run.k):
            return []
        anchor_point, projected = self.resolve(timing.get("anchor"), ctx)
        rep = timing.get("repeat") or {}
        stages = rep.get("stages") if rep.get("kind") == "REPEAT-STAGES" else None
        series = timing.get("series")
        if series:
            count: int | None = len(series)
        elif stages:
            counts = [s.get("count") for s in stages]
            count = sum(counts) if all(isinstance(c, int) for c in counts) else None
        else:
            count = rep.get("count") if isinstance(rep.get("count"), int) else None
        until = self._until(stages[-1] if stages else rep)
        open_ended = bool(rep) and count is None
        lane_stops = self._stops_for({"lane": step.get("lane")}) if step.get("lane") else []
        stops = self._stops_for({"step": step["id"]}) + lane_stops
        holds = self._holds_for({"step": step["id"]})
        per_cycle = ctx.run is None or not (lane.get("repeat") or lane.get("kind") == "EPISODE")
        occs: list[Occ] = []
        previous: Occ | None = None
        raw_first: Point | Unknown | None = None
        raw_prev: Point | Unknown | None = None
        n = 0
        while True:
            n += 1
            key = self._key(step["id"], ctx.key, n, multi=bool(series or rep))
            interval_because: list[dict] = []
            if series:
                raw, proj = (anchor_point, projected) if is_unknown(anchor_point) else \
                    self.shift_span(anchor_point, series[n - 1], ctx)
                proj = proj or projected
            elif previous is None:
                offset = timing.get("offset")
                raw, proj = (anchor_point, projected) if (is_unknown(anchor_point) or not offset) else \
                    self.shift_span(anchor_point, offset, ctx)
                proj = proj or projected
            else:
                every = self._stage_every(rep, stages, n)
                basis = rep.get("basis", "grid")
                if (timing.get("anchor") or {}).get("kind") == "ANCHOR-PREVIOUS":
                    basis = "previous_actual"
                # A fixed grid counts from the first date (n - 1 intervals, so months never drift); with stages or
                # interval changes each interval is added to the previous planned date instead.
                chained = basis == "previous_actual" or bool(stages) or self._has_interval_change(step["id"])
                if basis == "previous_actual":
                    base = previous.actual if previous.actual is not None else previous.target
                    proj = previous.projected or previous.actual is None
                elif chained:
                    base, proj = raw_prev, previous.projected
                else:
                    base, proj = raw_first, occs[0].projected if occs else projected
                if base is None or is_unknown(base) or every is None:
                    raw = base if is_unknown(base) else unknown("repeat interval")
                else:
                    every, interval_because = self._interval(step["id"], every, base)
                    raw, p2 = self.shift_span(base, every, ctx, 1 if chained else n - 1)
                    proj = proj or p2
            if n == 1:
                raw_first = raw
            raw_prev = raw
            if not series and not _selects(step.get("onlyIn"), n) and per_cycle:
                if count is not None and n >= count:
                    break
                if n >= MAX_OCCURRENCES:
                    break
                continue
            target = raw
            override = next((o for o in timing.get("overrides", []) if _selects(o.get("occurrences"), n)), None)
            occ = Occ(key, step, ctx.run, n, target, bool(proj))
            occ.because.extend(interval_because)
            if override:
                if override.get("skip"):
                    if count is not None and n >= count:
                        break
                    continue
                if override.get("shift") and not is_unknown(occ.target):
                    occ.target, _ = self.shift_span(occ.target, override["shift"], ctx)
                    occ.because.append({"arrow": None, "effect": f"occurrence {n} differs (protocol override)",
                                        "quote": (override.get("source") or {}).get("quote"),
                                        "page": (override.get("source") or {}).get("page")})
            if timing.get("align") and not is_unknown(occ.target):
                occ.target = T.align(occ.target, timing["align"], self.cal)
            self._constraints(occ, timing.get("constraints", []), ctx)
            self._finish(occ, step, ctx, stops, holds, (override or {}).get("window"))
            if until is not None and not is_unknown(occ.target) and T.compare(occ.target, until, self.cal) > 0:
                break
            occs.append(occ)
            previous = occ
            if count is not None and n >= count:
                break
            if not series and not rep:
                break
            if occ.status in ("cancelled", "substituted") and any(
                    str(b.get("effect", "")).startswith("stopped") for b in occ.because):
                break
            if is_unknown(occ.target):
                break
            if open_ended:
                ahead = [o for o in occs if o.status in ("upcoming", "due", "on_hold", "waiting")]
                if len(ahead) >= step.get("showAhead", rep.get("showAhead", SHOW_AHEAD)):
                    break
            if n >= MAX_OCCURRENCES:
                break
        return occs

    def _stage_every(self, rep: dict, stages: list | None, n: int) -> dict | None:
        """REPEAT-STAGES: the interval before occurrence n comes from the stage occurrence n belongs to."""
        if not stages:
            return rep.get("every")
        seen = 0
        for stage in stages:
            c = stage.get("count")
            if not isinstance(c, int) or n <= seen + c:
                return stage.get("every")
            seen += c
        return None

    def _has_interval_change(self, step_id: str) -> bool:
        return any((c.arrow.get("to") or {}).get("step") == step_id for c in self.intervals)

    def _interval(self, step_id: str, every: dict, base: Point) -> tuple[dict, list[dict]]:
        """CHANGE-INTERVAL: arrows recorded on or before the base date change the interval to the next occurrence."""
        because: list[dict] = []
        for change in sorted((c for c in self.intervals if (c.arrow.get("to") or {}).get("step") == step_id),
                             key=lambda c: T.as_date(c.at, self.cal)):
            if T.compare(change.at, base, self.cal) > 0:
                continue
            spec = change.arrow
            if spec.get("every"):
                every = spec["every"]
            else:
                days = _span_days(every)
                by = _span_days(spec.get("extendBy") or spec.get("shortenBy") or {})
                if days is None or by is None:
                    because.append(self._because(spec, "interval change needs day-based intervals; not applied"))
                    continue
                days = days + by if spec.get("extendBy") else days - by
                lo = _span_days(spec["min"]) if spec.get("min") else None
                hi = _span_days(spec["max"]) if spec.get("max") else None
                days = max(days, lo) if lo is not None else days
                days = min(days, hi) if hi is not None else days
                every = {"kind": "OFFSET-DAYS", "days": days}
            because.append(self._because(spec, f"interval changed on {T.iso(change.at)}"))
        return every, because[-1:] if because else []

    def _until(self, rep: dict) -> Point | None:
        until = rep.get("until")
        if not until or "pending" in until:
            return None
        found = self.entries_of(until["input"], until.get("date"))
        matching = [t for t, e in found if self.cond(until.get("where"), e, t) is True]
        return matching[0] if matching else None

    def _constraints(self, occ: Occ, constraints: list[dict], ctx: Ctx) -> None:
        """MIN-GAP: at least a stated time after (or before) another date; the target moves if it is too early."""
        for c in constraints:
            if c.get("kind") != "MIN-GAP" or is_unknown(occ.target):
                continue
            ref_key = "after" if c.get("after") else "before"
            point, proj = self.resolve(c.get(ref_key), ctx)
            if is_unknown(point):
                occ.needs = tuple(occ.needs) + point.needs
                occ.projected = True
                continue
            if ref_key == "after":
                need, _ = self.shift_span(point, c["atLeast"], ctx)
                if not is_unknown(need) and T.compare(occ.target, need, self.cal) < 0:
                    occ.because.append({"arrow": None, "effect": f"moved from {T.iso(occ.target)} to {T.iso(need)}: "
                                                                 f"at least the stated gap after {T.iso(point)}",
                                        "fromPiece": c.get("fromPiece")})
                    occ.target = need
                    occ.projected = occ.projected or proj
                if not is_unknown(need):
                    occ.not_before = need
            else:
                limit, _ = self.shift_span(point, c["atLeast"], ctx, -1)
                if not is_unknown(limit) and T.compare(occ.target, limit, self.cal) > 0:
                    occ.warnings.append(f"must be at least the stated gap before {T.iso(point)} (by {T.iso(limit)})")

    @staticmethod
    def _key(step_id: str, ctx_key: str, n: int, multi: bool) -> str:
        if ctx_key:
            return f"{step_id}#{ctx_key}" + (f".{n}" if multi else "")
        return f"{step_id}#{n}"

    def _finish(self, occ: Occ, step: dict, ctx: Ctx, stops: list[Stop], holds: list[Hold],
                window_override: dict | None = None) -> None:
        recorded = self.statuses.get(occ.key)
        if recorded and recorded.get("date"):
            occ.actual = T.parse_point(recorded["date"], self.cal)
        done = recorded is not None and recorded.get("status") in RECORDED
        if occ.key in self.bookings:
            occ.booked = self.bookings[occ.key]
        if step.get("origin") == "runtime" and not step.get("confirmed"):
            occ.to_confirm.append(step["id"])
        if ctx.run is not None:
            occ.because.extend(ctx.run.because)
            if ctx.run.status in ("cancelled", "not_applicable", "on_hold", "waiting"):
                occ.status = ctx.run.status
                occ.needs = tuple(occ.needs) + tuple(ctx.run.needs)
                occ.projected = occ.projected or ctx.run.projected
        if step.get("appliesTo") is not None and occ.status not in NOT_HAPPENING:
            # A visit only some participants have ("only for women of childbearing potential", "if the centre does
            # the optional tests"), read like a lane's appliesTo. Unknown is waiting, never a guess.
            applies = self.cond(step["appliesTo"], ctx.entry, self.as_of)
            if applies is False:
                occ.status = "not_applicable"
            elif is_unknown(applies):
                occ.status, occ.needs = "waiting", tuple(occ.needs) + tuple(applies.needs)
        if is_unknown(occ.target):
            if occ.status == "upcoming":
                occ.status, occ.needs = "waiting", tuple(occ.needs) + occ.target.needs
            gone = [n for n in occ.target.needs if n.endswith(GONE_NEED)]
            if gone and occ.status == "waiting":
                anchor = gone[0][: -len(GONE_NEED) - 1]
                name = step.get("name") or step["id"]
                self.clarify(step["id"], f"{name} counts from {anchor}, which did not take place for this participant. "
                             f"Does {name} still happen, and from which date?", "anchor_did_not_happen",
                             step.get("source"))
        elif not done and occ.status in ("upcoming", "on_hold", "waiting"):
            self._effects(occ, step, stops, holds)
        elif done:
            for h in holds:  # its plan still moves with a resumed, delaying hold; what happened is kept apart
                current = occ.target
                if not is_unknown(current) and self._delays(h) and self._hold_touches(current, h):
                    occ.target = self._apply_hold(occ, current, h)
        if not is_unknown(occ.target):
            self._window(occ, step, ctx, window_override)
        if step.get("dose") and not is_unknown(occ.target):
            # The level of a dose that was given follows the date it was given; otherwise the planned date.
            occ.dose = self._dose_level(step["dose"], occ.actual if occ.actual is not None else occ.target)
        if ctx.run is not None and ctx.run.ends is not None and not done and not is_unknown(occ.target) \
                and occ.status in ("upcoming", "waiting") and T.compare(occ.target, ctx.run.ends, self.cal) >= 0:
            occ.status = "cancelled"
            occ.because.append({"arrow": None, "effect": f"episode {ctx.run.k} ended when the next one started "
                                                         f"on {T.iso(ctx.run.ends)}"})
        for b in occ.because:
            if b.get("newRule") and b.get("arrow") and b["arrow"] not in occ.to_confirm:
                occ.to_confirm.append(b["arrow"])
        if occ.booked is not None and occ.earliest is not None and occ.latest is not None and \
                (T.compare(occ.booked, occ.earliest, self.cal) < 0 or T.compare(occ.booked, occ.latest, self.cal) > 0):
            occ.warnings.append(f"booked on {T.iso(occ.booked)}, outside the window")
        if recorded:
            occ.status = recorded.get("status", "done")
            return
        if occ.status == "upcoming" and not is_unknown(occ.target):
            occ.status = self._date_status(occ)

    def _effects(self, occ: Occ, step: dict, stops: list[Stop], holds: list[Hold]) -> None:
        """Holds, moves, substitutions and stops that touch this occurrence, after precedence."""
        target = occ.target
        assert not is_unknown(target)
        sid = step["id"]
        touching: list[tuple[str, Any]] = [("hold", h) for h in holds if self._hold_touches(target, h)]
        touching += [("move", c) for c in self.moves if (c.arrow.get("to") or {}).get("step") == sid
                     and T.compare(target, c.at, self.cal) >= 0 and self._uses_next(c, sid)]
        touching += [("substitute", c) for c in self.substitutes if (c.arrow.get("to") or {}).get("step") == sid
                     and T.compare(target, c.at, self.cal) >= 0 and self._uses_next(c, sid)]
        touching += [("stop", s) for s in stops if self._stopped(target, s)]
        for kind, effect in self._precedence(touching, occ):
            current = occ.target
            if occ.status not in ("upcoming", "on_hold", "waiting", "conflict") or is_unknown(current):
                break
            if kind == "hold" and occ.status == "upcoming":
                occ.target = self._apply_hold(occ, current, effect)
            elif kind == "move":
                moved, _ = self.shift_span(current, effect.arrow["by"])
                occ.because.append(self._because(effect.arrow, f"moved from {T.iso(current)} to {T.iso(moved)}"))
                occ.target = moved
            elif kind == "substitute":
                occ.status = "substituted"
                occ.substituted_by = effect.arrow["id"]
                occ.because.append(self._because(effect.arrow, f"replaced by {effect.arrow['with']['step']} from "
                                                               f"{T.iso(effect.at)}"))
            elif kind == "stop" and not is_unknown(occ.target) and self._stopped(occ.target, effect):
                occ.status = "cancelled"
                occ.because.append(self._because(effect.arrow, f"stopped on {T.iso(effect.at)}", basis=effect.basis))

    def _window(self, occ: Occ, step: dict, ctx: Ctx, override: dict | None) -> None:
        target = occ.target
        assert not is_unknown(target)
        spec: dict = override or (step.get("timing") or {}).get("window") or {}
        kind = spec.get("kind")
        if step["kind"] in DUE_BY_STEPS:
            anchor_point, _ = self.resolve((step.get("timing") or {}).get("anchor"), ctx)
            occ.earliest = None if is_unknown(anchor_point) else anchor_point
            occ.latest = target
            return
        if kind == "WINDOW-BETWEEN":
            lo, _ = self.resolve(spec.get("after"), ctx)
            hi, _ = self.resolve(spec.get("before"), ctx)
            if is_unknown(lo) or is_unknown(hi):
                occ.needs = tuple(occ.needs) + merge_unknown(lo, hi).needs
                return
            if not spec.get("afterInclusive", True):
                lo = T.add_days(lo, 1)
            if not spec.get("beforeInclusive", True):
                hi = T.add_days(hi, -1)
            occ.earliest, occ.latest = lo, hi
            if T.compare(lo, hi, self.cal) > 0:
                occ.status = "conflict"
                occ.needs = tuple(occ.needs) + (f"the allowed range is empty: after {T.iso(lo)} and before "
                                                f"{T.iso(hi)}",)
            elif T.compare(target, lo, self.cal) < 0 or T.compare(target, hi, self.cal) > 0:
                occ.warnings.append(f"the target {T.iso(target)} is outside the allowed range")
            return
        if kind == "ALLOWED-TIMES":
            occ.allowed = self._allowed(target, spec, ctx, occ)
            if occ.allowed:
                occ.earliest, occ.latest = occ.allowed[0][0], occ.allowed[-1][1]
            elif occ.status == "upcoming":
                occ.status = "conflict"
                occ.needs = tuple(occ.needs) + ("no allowed day is left in the window",)
            return
        lo, hi, pending = T.window(target, spec, self.cal)
        occ.earliest = None if is_unknown(lo) else lo
        occ.latest = None if is_unknown(hi) else hi
        if is_unknown(lo) or is_unknown(hi):
            occ.needs = tuple(occ.needs) + merge_unknown(lo, hi).needs
        occ.window_pending = pending

    def _allowed(self, target: Point, spec: dict, ctx: Ctx, occ: Occ) -> list[tuple[Point, Point]]:
        """ALLOWED-TIMES: several ranges around the target, minus excluded weekdays and periods."""
        ranges = spec.get("ranges") or [{}]
        excluded_days = {T.WEEKDAYS.index(d) for d in spec.get("excludeWeekdays", [])}
        excluded: list[tuple[date, date]] = []
        for ex in spec.get("exclude", []):
            lo, _ = self.resolve(ex.get("from"), ctx)
            hi, _ = self.resolve(ex.get("to"), ctx)
            if is_unknown(lo) or is_unknown(hi):
                occ.needs = tuple(occ.needs) + merge_unknown(lo, hi).needs
                continue
            excluded.append((T.as_date(lo, self.cal), T.as_date(hi, self.cal)))
        days: set[date] = set()
        for r in ranges:
            before = _span_days({"kind": "OFFSET-DAYS", **(r.get("before") or {})}) or 0
            after = _span_days({"kind": "OFFSET-DAYS", **(r.get("after") or {})}) or 0
            lo = T.as_date(T.add_days(target, -before), self.cal)
            hi = T.as_date(T.add_days(target, after), self.cal)
            if r.get("from") is not None:
                lo = T.as_date(T.add_days(target, r["from"]), self.cal)
            if r.get("to") is not None:
                hi = T.as_date(T.add_days(target, r["to"]), self.cal)
            d = lo
            while d <= hi and (d - lo).days <= MAX_RANGE_DAYS:
                if d.weekday() not in excluded_days and not any(a <= d <= b for a, b in excluded):
                    days.add(d)
                d += timedelta(days=1)
        segments: list[tuple[Point, Point]] = []
        for d in sorted(days):
            if segments and (d - segments[-1][1]).days == 1:  # type: ignore[operator]
                segments[-1] = (segments[-1][0], d)
            else:
                segments.append((d, d))
        return segments

    def _date_status(self, occ: Occ) -> str:
        if occ.allowed is not None:
            if any(T.compare(self.as_of, lo, self.cal) >= 0 and T.compare(self.as_of, hi, self.cal) <= 0
                   for lo, hi in occ.allowed):
                return "due"
            last = occ.allowed[-1][1] if occ.allowed else occ.target
            if is_unknown(last):
                return "waiting"
            return "overdue" if T.compare(self.as_of, last, self.cal) > 0 else "upcoming"
        target = occ.target
        assert not is_unknown(target)
        last = occ.latest if occ.latest is not None else target
        first = occ.earliest if occ.earliest is not None else target
        if T.compare(self.as_of, last, self.cal) > 0:
            return "overdue"
        if T.compare(self.as_of, first, self.cal) >= 0:
            return "due"
        return "upcoming"

    def _dose_level(self, dose_id: str, when: Point) -> str | None:
        dose = self.doses.get(dose_id)
        if not dose:
            return None
        levels = dose.get("levels", [])
        index = dose.get("start", 0)
        if isinstance(index, dict):
            return None
        for did, at, by, _ in sorted(self.dose_changes, key=lambda c: T.as_date(c[1], self.cal)):
            if did == dose_id and T.compare(at, when, self.cal) <= 0:
                index += by
        if 0 <= index < len(levels):
            return levels[index]
        return "below the lowest level"

    # ----- checks and order (worked out after the steps they look at) -----

    def _check_occurrences(self, check: dict) -> list[Occ]:
        """CHECK: one check per occurrence of the step it guards, decided at that occurrence's date."""
        occs = []
        for guarded in self.step_occurrences(check["guards"]):
            if guarded.status in ("cancelled", "not_applicable", "substituted", "inactive"):
                continue
            occ = Occ(f"{check['id']}#for:{guarded.key}", check, guarded.run, guarded.n, guarded.target,
                      guarded.projected)
            at = None if is_unknown(guarded.target) else guarded.target
            result = self.cond(check.get("condition"), None, at)
            if result is True:
                occ.status = "passed"
            elif result is False:
                occ.status = "failed"
            else:
                occ.status = "waiting"
                occ.needs = result.needs
            occs.append(occ)
        return occs

    def _apply_checks_and_order(self) -> None:
        for check in (s for s in self.steps.values() if s.get("kind") == "CHECK"):
            for occ in self.step_occurrences(check["id"]):
                guarded_key = occ.key.split("#for:", 1)[1]
                guarded = next((g for g in self.step_occurrences(check["guards"]) if g.key == guarded_key), None)
                if guarded is None:
                    continue
                guarded.checks.append({"check": check["id"], "status": occ.status, "needs": list(occ.needs)})
                if occ.status == "failed" and guarded.status in ("upcoming", "due", "overdue", "waiting"):
                    if check.get("onFail", "block") == "block":
                        guarded.status = "blocked"
                        guarded.because.append(self._because(check, check.get("text") or "a required check failed"))
                    else:
                        guarded.warnings.append(check.get("text") or f"check {check['id']} failed")
        for step in self.steps.values():
            order = step.get("order")
            if not order or order.get("kind") != "ORDER":
                continue
            before = {o.key.split("#", 1)[1]: o for o in self.step_occurrences(order["after"])}
            for occ in self.step_occurrences(step["id"]):
                first = before.get(occ.key.split("#", 1)[1])
                if first is None or first.actual is None:
                    continue
                need = first.actual
                if order.get("gap"):
                    need, _ = self.shift_span(first.actual, order["gap"])
                if is_unknown(need):
                    continue
                if occ.actual is not None:
                    if T.compare(occ.actual, need, self.cal) < 0:
                        occ.warnings.append(f"recorded at {T.iso(occ.actual)}, before {order['after']} "
                                            f"(+ gap) allows ({T.iso(need)})")
                elif occ.not_before is None or T.compare(need, occ.not_before, self.cal) > 0:
                    occ.not_before = need

    # ----- result -----

    def result(self) -> dict:
        if self.version_error:
            return {"asOf": self.as_of.isoformat(), "error": self.version_error}
        try:
            occs = [o for s in self.steps for o in self.step_occurrences(s)]
            self._apply_checks_and_order()
        except Circular as exc:
            return {"asOf": self.as_of.isoformat(), "error": f"circular time reference through {exc}"}
        participation = self._end_participation(occs)
        occs.sort(key=lambda o: (is_unknown(o.target), T.as_date(o.target, self.cal) if not is_unknown(o.target)
                                 else date.max, o.key))
        from .check import _scan_map  # imported here: check imports follow for its engine smoke test

        affects = {n.split()[-1] for o in occs for n in o.needs if n.startswith("reviewer question")}
        affects |= {o.window_pending for o in occs if o.window_pending}
        for o in occs:
            until = ((o.step.get("timing") or {}).get("repeat") or {}).get("until") or {}
            if "pending" in until:
                affects.add(until["pending"])
        where: dict[str, list[str]] = {}
        for qid, path in _scan_map(self.m).pending:
            where.setdefault(qid, []).append(path)
        return {
            "asOf": self.as_of.isoformat(),
            "occurrences": [self._occ_out(o) for o in occs],
            "lanes": [{"lane": r.lane, "run": r.k, "start": T.iso(r.start), "projected": r.projected,
                       "status": r.status, "needs": list(r.needs), "because": r.because}
                      for lane_id in self.lanes for r in self.lane_runs(lane_id)],
            "holds": [{"arrow": h.arrow["id"], "from": T.iso(h.start), "resumed": T.iso(h.resume),
                       "outcome": h.outcome, "deadline": T.iso(h.deadline), "basis": h.basis} for h in self.holds],
            "reviewerQuestions": [{"id": qid, "text": q.get("text"), "where": where.get(qid, []),
                                   "affectsThisSchedule": qid in affects}
                                  for qid, q in self.questions.items()],
            "pendingApprovals": self.pending_approvals,
            "clarifications": self.clarifications,
            "corrections": self.corrections,
            "expandProblems": self.expand_problems,
            "notes": list(dict.fromkeys(self.notes)),
            **({"participation": participation} if participation else {}),
        }

    def _end_participation(self, occs: list[Occ]) -> dict | None:
        """The built-in end of participation (participation.py). From its date, what is not recorded is cancelled,
        and so is anything still waiting for a date. Once that date has come, an open occurrence dated before it is
        cancelled too: it cannot happen any more. If it took place before the end, staff record it. An overdue one is
        left as it is. Recorded occurrences, and what the map starts because participation ended, are kept."""
        live = [(t, e) for t, e in self.entries_of(END_INPUT) if e.state != "invalid"]
        if not live:
            return None
        at, entry = live[0]
        reason = entry.fields.get("reason")
        effect = f"Participation ended on {T.iso(at)}" + (f" ({REASON_TEXT.get(reason, reason)})" if reason else "")
        kept = started_by_end(self.m)
        reached = T.compare(self.as_of, at, self.cal) >= 0
        ended_steps: set[str] = set()
        for o in occs:
            if o.step["id"] in kept or o.key in self.statuses or o.actual is not None or o.status in NOT_HAPPENING:
                continue
            after = is_unknown(o.target) or T.compare(o.target, at, self.cal) >= 0
            if after or (reached and o.status in ("upcoming", "due", "on_hold", "waiting", "conflict")):
                o.status, o.needs, o.ended = "cancelled", (), True
                o.because.append({"arrow": None, "effect": effect, "participationEnded": True})
                ended_steps.add(o.step["id"])
        still_open = {o.step["id"] for o in occs if o.status not in NOT_HAPPENING}
        self.clarifications = [c for c in self.clarifications
                               if not (c.get("about") in ended_steps and c.get("about") not in still_open)]
        return {"ended": T.iso(at), "reason": reason, "details": entry.fields.get("details"), "entry": entry.id}

    def _occ_out(self, o: Occ) -> dict:
        out = {
            "key": o.key, "step": o.step["id"], "name": o.step.get("name"), "kind": o.step["kind"],
            "lane": o.step.get("lane"), "target": T.iso(o.target), "earliest": T.iso(o.earliest),
            "latest": T.iso(o.latest), "status": o.status, "projected": o.projected,
        }
        optional = {
            "windowPending": o.window_pending, "actual": T.iso(o.actual), "dose": o.dose,
            "needs": list(o.needs) or None, "because": o.because or None, "warnings": o.warnings or None,
            "allowed": [[T.iso(a), T.iso(b)] for a, b in o.allowed] if o.allowed is not None else None,
            "clock": (o.step.get("timing") or {}).get("window", {}).get("clock") if o.allowed is not None else None,
            "booked": T.iso(o.booked), "checks": o.checks or None, "toConfirm": o.to_confirm or None,
            "notBefore": T.iso(o.not_before), "substitutedBy": o.substituted_by,
            "fromPiece": o.step.get("fromPiece"), "ended": True if o.ended else None,
        }
        out.update({k: v for k, v in optional.items() if v is not None})
        return out


def follow(fmap: dict, record: dict, as_of: str | date, site: dict | None = None, study: dict | None = None,
           library: dict | None = None) -> dict:
    """The participant's schedule on `as_of`: every occurrence with its date, window, status and reasons.

    - `site`: the site's settings (`timezone`, `workingDays`, `holidays`). The record's own `site` is used if this is
      not given.
    - `study`: the study-level record (`entries` of inputs with `scope: "study"`), shared by every participant.
    - `library`: the shared piece library; by default `library/*.json`."""
    return Follower(fmap, record, as_of, site, study, library).result()
