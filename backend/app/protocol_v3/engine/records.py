"""The participant record (kit-participant-record-v3) as the engine reads it: latest versions only."""

from __future__ import annotations

from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from .moments import Calendar, Point, parse_point, _key

TIME_FIELDS = ("occurred", "ended", "confirmed", "effective", "awareness")


def time_value(value: dict | None, cal: Calendar) -> Point | None:
    if not value:
        return None
    return parse_point(value.get("instant") or value["date"], cal)


def _superseded(records: list[dict]) -> set[str]:
    return {r["supersedes"] for r in records if r.get("supersedes")}


@dataclass
class FactRec:
    record_id: str
    fact: str
    index: int
    state: str
    value: Any
    fields: dict[str, Any]
    times: dict[str, Point]
    estimated: set[str]
    origin: str
    episode: int | None = None

    @property
    def main_time(self) -> Point:
        for name in ("occurred", "effective", "confirmed", "awareness", "recorded"):
            if name in self.times:
                return self.times[name]
        raise ValueError(f"fact record {self.record_id} has no time")

    def time(self, name: str) -> Point | None:
        aliases = {"started": "occurred", "detected": "occurred", "resolved": "ended"}
        return self.times.get(aliases.get(name, name))


class FactStore:
    def __init__(self, records: list[dict], cal: Calendar):
        self.cal = cal
        hidden = _superseded(records)
        by_id = {r["recordId"]: r for r in records}
        self.by_fact: dict[str, list[FactRec]] = {}
        counters: dict[str, int] = {}
        for record in records:
            if record["recordId"] in hidden:
                continue
            index = record.get("index")
            older = by_id.get(record.get("supersedes") or "")
            while index is None and older is not None:
                index = older.get("index")
                older = by_id.get(older.get("supersedes") or "")
            if index is None:
                counters[record["fact"]] = counters.get(record["fact"], 0) + 1
                index = 10_000 + counters[record["fact"]]
            times = {name: time_value(record.get(name), cal) for name in TIME_FIELDS}
            times = {k: v for k, v in times.items() if v is not None}
            times["recorded"] = parse_point(record["recordedAt"], cal)
            estimated = {name for name in TIME_FIELDS if (record.get(name) or {}).get("estimated")}
            self._add(FactRec(record["recordId"], record["fact"], index, record.get("state", "known"),
                              record.get("value"), dict(record.get("fields") or {}), times, estimated,
                              record.get("origin", "manual"), record.get("episode")))
        for recs in self.by_fact.values():
            self._sort(recs)

    def _add(self, rec: FactRec) -> None:
        self.by_fact.setdefault(rec.fact, []).append(rec)

    def _sort(self, recs: list[FactRec]) -> None:
        recs.sort(key=lambda r: (_key(r.main_time, self.cal), r.index))

    def add_derived(self, rec: FactRec) -> None:
        self._add(rec)
        self._sort(self.by_fact[rec.fact])

    def copy(self) -> "FactStore":
        clone = object.__new__(FactStore)
        clone.cal = self.cal
        clone.by_fact = {fact: list(recs) for fact, recs in self.by_fact.items()}
        return clone

    def visible(self, fact: str, asof: Point | None) -> list[FactRec]:
        recs = self.by_fact.get(fact, [])
        if asof is None:
            return list(recs)
        limit = _key(asof, self.cal) if isinstance(asof, datetime) else None
        out = []
        for r in recs:
            t = r.main_time
            if limit is not None:
                if _key(t, self.cal) <= limit:
                    out.append(r)
            else:
                d = t.astimezone(self.cal.tz).date() if isinstance(t, datetime) else t
                if d <= asof:
                    out.append(r)
        return out

    def latest_version(self, fact: str, index: int, asof: Point | None = None) -> FactRec | None:
        """The latest visible record of one occurrence of a fact (an adverse event re-graded later)."""
        same = [r for r in self.visible(fact, asof) if r.index == index]
        return same[-1] if same else None

    def change_times(self) -> list[Point]:
        """Every time something was recorded, in order (to find when a condition became true)."""
        points = {r.main_time for recs in self.by_fact.values() for r in recs}
        return sorted(points, key=lambda p: _key(p, self.cal))


@dataclass
class OccRec:
    record_id: str
    activity: str
    index: int
    status: str
    booked: Point | None
    actual_start: Point | None
    actual_end: Point | None
    modality: str | None
    replaces: tuple[str, int] | None
    dose_level: str | None
    recorded: Point
    estimated: bool = False


def load_occurrences(records: list[dict], cal: Calendar) -> dict[tuple[str, int], OccRec]:
    hidden = _superseded(records)
    out: dict[tuple[str, int], OccRec] = {}
    for r in records:
        if r["recordId"] in hidden:
            continue
        replaces = r.get("replaces")
        out[(r["activity"], r["index"])] = OccRec(
            r["recordId"], r["activity"], r["index"], r["status"], time_value(r.get("booked"), cal),
            time_value(r.get("actualStart"), cal), time_value(r.get("actualEnd"), cal), r.get("modality"),
            (replaces["activity"], replaces["index"]) if replaces else None, r.get("doseLevel"),
            parse_point(r["recordedAt"], cal),
            bool((r.get("actualStart") or {}).get("estimated")))
    return out


@dataclass
class TrackRec:
    track: str
    episode: int
    identifier: str | None
    entered: Point | None
    exited: Point | None
    reason: str | None = None


def load_tracks(records: list[dict], cal: Calendar) -> dict[str, list[TrackRec]]:
    hidden = _superseded(records)
    out: dict[str, list[TrackRec]] = {}
    for r in records:
        if r["recordId"] in hidden:
            continue
        out.setdefault(r["track"], []).append(TrackRec(
            r["track"], r["episode"], r.get("identifier"), time_value(r.get("entered"), cal),
            time_value(r.get("exited"), cal), r.get("exitReason")))
    for recs in out.values():
        recs.sort(key=lambda t: t.episode)
    return out


@dataclass
class AnchorRec:
    anchor: str
    time: Point | None
    mode: str
    recorded: Point


def load_anchors(records: list[dict], cal: Calendar) -> dict[str, list[AnchorRec]]:
    hidden = _superseded(records)
    out: dict[str, list[AnchorRec]] = {}
    for r in records:
        if r["recordId"] in hidden:
            continue
        out.setdefault(r["anchor"], []).append(AnchorRec(r["anchor"], time_value(r.get("time"), cal), r["mode"],
                                                         parse_point(r["recordedAt"], cal)))
    for recs in out.values():
        recs.sort(key=lambda a: _key(a.recorded, cal))
    return out


@dataclass
class ParticipantData:
    facts: FactStore
    occurrences: dict[tuple[str, int], OccRec]
    tracks: dict[str, list[TrackRec]]
    anchors: dict[str, list[AnchorRec]]
    participant: dict[str, Any] = field(default_factory=dict)


def load(record: dict, cal: Calendar) -> ParticipantData:
    return ParticipantData(FactStore(record.get("facts") or [], cal),
                           load_occurrences(record.get("occurrences") or [], cal),
                           load_tracks(record.get("tracks") or [], cal),
                           load_anchors(record.get("anchors") or [], cal),
                           record.get("participant") or {})
