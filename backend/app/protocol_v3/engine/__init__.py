"""Step 3: a v3 definition + one participant's record -> that participant's dated schedule.

    compute_schedule(definition, record, as_of="2028-03-10")

The engine is deterministic: the same definition, record and as-of date always give the same
schedule. It never guesses: a date that depends on something not recorded or not stated is shown
as waiting, with what it waits for. Every date carries the reasons behind it.

Order of work (see docs/kit-catalogue-schema-v3-2026-11-25.md, "Step 3"):
  1. load the definition and the latest version of each record
  2. work out the participant's arms, periods, cycles and episodes
  3. resolve anchors and reference dates (a loop is reported)
  4. generate the planned occurrences (series, repeats, conditions)
  5. apply rules in date order; rebuild until nothing changes
  6. work out windows and limits; flag dates that cannot satisfy them
  7. lay the recorded visits over the plan
  8. give each occurrence a status and its reasons
"""

from __future__ import annotations

from datetime import date, datetime
from typing import Any

from .. import checks
from . import moments as M
from .build import Build, Effects, Occ, TrackOcc
from .moments import Moment, Unknown
from .records import load
from .rules import collect_effects

MAX_ROUNDS = 12


class DefinitionNotReady(Exception):
    def __init__(self, reasons: list[str]):
        super().__init__("; ".join(reasons))
        self.reasons = reasons


def compute_schedule(definition: dict, record: dict, as_of: str | date | datetime, *, require_approved: bool = True) -> dict:
    reasons = []
    errors = checks.document_errors(definition)
    if errors:
        reasons.append(f"the definition does not match schema v3 ({len(errors)} problems, first: {errors[0]})")
    missing = checks.missing_references(definition)
    if missing:
        reasons.append(f"the definition uses ids it does not define ({len(missing)}, first: {missing[0][2]})")
    blocking = [oid for oid, item in (definition.get("openItems") or {}).items() if item.get("blocking")]
    if require_approved:
        if (definition.get("revision") or {}).get("state") != "approved":
            reasons.append("the definition has not been approved (revision.state is not 'approved')")
        if blocking:
            reasons.append(f"{len(blocking)} blocking open items: {', '.join(blocking[:5])}")
    if reasons and (errors or missing or require_approved):
        raise DefinitionNotReady(reasons)

    tz_cal = M.Calendar(_tz(record), set(), set())
    data = load(record, tz_cal)
    asof = as_of if isinstance(as_of, (date, datetime)) else M.parse_point(str(as_of), tz_cal)

    effects = Effects()
    build = Build(definition, data, asof, effects)
    settled = False
    for _ in range(MAX_ROUNDS):
        build = Build(definition, data, asof, effects)
        new = collect_effects(build)
        if new.signature() == effects.signature():
            effects = new
            settled = True
            break
        effects = new
    if not settled:
        build = Build(definition, data, asof, effects)
        build.problems.append(f"The rules did not settle after {MAX_ROUNDS} rounds; the last round is shown.")
    return render(build, effects, blocking)


def _tz(record: dict):
    from zoneinfo import ZoneInfo

    try:
        return ZoneInfo((record.get("participant") or {}).get("timezone") or "UTC")
    except Exception:  # noqa: BLE001
        return ZoneInfo("UTC")


def _iso(value: Any) -> str | None:
    if isinstance(value, Moment):
        return value.iso()
    if isinstance(value, (date, datetime)):
        return value.isoformat(timespec="minutes") if isinstance(value, datetime) else value.isoformat()
    return None


def _needs(value: Any) -> list[str]:
    return list(value.needs) if isinstance(value, Unknown) else []


def _sort_key(occ: dict) -> tuple:
    when = occ.get("actualStart") or occ.get("target") or occ.get("earliest") or occ.get("latest")
    return (when is None, (when or "")[:16], occ["activity"], occ["index"])


def render(build: Build, effects: Effects, blocking: list[str] | None = None) -> dict:
    definition = build.definition
    occurrences = []
    for activity_id, activity in (definition.get("activities") or {}).items():
        for occ in build.occs(activity_id):
            occurrences.append(_occ(build, activity_id, activity, occ))
    occurrences.sort(key=_sort_key)
    tracks = []
    for track_id in definition.get("tracks") or {}:
        for t in build.track_occs(track_id):
            tracks.append(_track(build, track_id, t))
    anchors = {}
    for anchor_id in definition.get("anchors") or {}:
        value = build.anchor(anchor_id)
        anchors[anchor_id] = {"date": _iso(value), "waitingFor": _needs(value),
                              "provisional": bool(isinstance(value, Moment) and value.provisional)}
    statuses: dict[str, int] = {}
    for occ in occurrences:
        statuses[occ["status"]] = statuses.get(occ["status"], 0) + 1
    return {
        "asOf": _iso(build.asof),
        "participant": build.data.participant.get("id"),
        "protocol": (definition.get("protocol") or {}).get("identifier"),
        "revision": (definition.get("revision") or {}).get("number"),
        "summary": statuses,
        "occurrences": occurrences,
        "tracks": tracks,
        "anchors": anchors,
        "rulesApplied": effects.applied,
        "decisionsNeeded": effects.decisions,
        "rulesWaiting": effects.waiting,
        "upcomingChecks": effects.upcoming,
        "blockingOpenItems": blocking or [],
        "problems": list(dict.fromkeys(build.problems)),
    }


def _occ(build: Build, activity_id: str, activity: dict, occ: Occ) -> dict:
    track = occ.track_occ
    out = {
        "activity": activity_id,
        "label": activity.get("label", activity_id),
        "visit": occ.label,
        "index": occ.index,
        "kind": activity.get("kind"),
        "status": occ.status,
        "target": _iso(occ.target),
        "earliest": _iso(occ.earliest),
        "latest": _iso(occ.latest),
        "windowExclusive": [s for s, inc in (("earliest", occ.earliest_inclusive), ("latest", occ.latest_inclusive)) if not inc],
        "provisional": bool(isinstance(occ.target, Moment) and occ.target.provisional),
        "actualStart": _iso(occ.actual_start),
        "actualEnd": _iso(occ.actual_end),
        "booked": _iso(occ.booked),
        "waitingFor": _needs(occ.target) if occ.record is None and not occ.cancelled else [],
        "onlyIf": _needs(occ.conditional) if occ.conditional is not None else [],
        "in": f"{build.label('tracks', track.track)}" + (f" {track.index}" if track.repeating else "") if track else None,
        "why": occ.why,
        "changedBy": occ.effects,
        "cancelled": occ.cancelled,
        "onHold": occ.on_hold,
        "conflicts": occ.conflicts,
        "modality": occ.modality or activity.get("modality"),
        "doseLevel": occ.dose_level,
        "clock": occ.clock,
    }
    return {k: v for k, v in out.items() if v not in (None, [], False) or k in ("status", "index", "activity")}


def _track(build: Build, track_id: str, t: TrackOcc) -> dict:
    out = {
        "track": track_id,
        "label": build.label("tracks", track_id),
        "index": t.index,
        "start": _iso(t.start),
        "end": _iso(t.end),
        "actualStart": _iso(t.actual_start),
        "waitingFor": _needs(t.start),
        "onlyIf": _needs(t.conditional) if t.conditional is not None else [],
        "cancelled": t.cancelled,
        "notes": t.notes,
    }
    return {k: v for k, v in out.items() if v not in (None, [], False) or k in ("track", "index")}
