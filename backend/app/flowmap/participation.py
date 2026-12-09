"""The end of a participant's participation: built into every flow map, not drawn from the protocol.

A participant can always stop taking part: they die, withdraw consent, are lost to follow-up, or the investigator or
sponsor ends their participation. That is true of every trial, whether or not the protocol describes it. So no map has
to draw it, and none may leave it out. Before this, a map that did not draw it gave staff no way to record it, and a
participant who had died kept getting follow-up calls.

**The built-in input** `participation_ended` is added to every map when it is expanded (`library.expand`). It is an
event with its date, a `reason` from `REASONS` (required) and optional `details`, recorded by the PI or CRC, once per
participant. A wrong entry is corrected like any other entry, with a reason.

**What it does** (`Follower._end_participation`). From its date, every occurrence that is not recorded yet is
cancelled, and so is every occurrence still waiting for a date. Recorded occurrences keep their status, and so do
occurrences dated before the end. A visit missed before the end stays overdue until staff record it.

**What the protocol says about the end** is drawn as ordinary rules that read this input. Examples: an
early-termination visit within 30 days of withdrawal, or vital status from registries for participants lost to
follow-up. They are arrows from `participation_ended` (with a condition on `reason`), steps started by each entry of
it, or lanes that start at it. What those rules start is kept. Nothing else is assumed: the end is not inferred from
anything else, and nothing is kept unless the protocol says so.
"""

from __future__ import annotations

import copy
from typing import Any

END_INPUT = "participation_ended"

#: Why participation ended. "other" needs details.
REASONS = ["death", "consent_withdrawn", "lost_to_follow_up", "investigator_decision", "sponsor_or_study_stopped",
           "screen_failure", "other"]
REASON_TEXT = {
    "death": "death", "consent_withdrawn": "consent withdrawn", "lost_to_follow_up": "lost to follow-up",
    "investigator_decision": "the investigator's decision", "sponsor_or_study_stopped": "stopped by the sponsor or study",
    "screen_failure": "screen failure", "other": "another reason",
}

_INPUT = {
    "id": END_INPUT, "kind": "INPUT-EVENT", "name": "Participation ended", "dates": ["effective"],
    "fields": {"reason": {"valueType": "choice", "choices": REASONS, "required": True},
               "details": {"valueType": "text"}},
    "recordedBy": ["pi", "crc"], "repeatable": False, "builtIn": True,
    "source": {"builtIn": "Every participant may stop taking part at any time: death, withdrawal of consent, loss to "
                          "follow-up, or a decision by the investigator or sponsor. Built into every flow map."},
}


def builtin_input() -> dict[str, Any]:
    return copy.deepcopy(_INPUT)


def add_builtins(expanded: dict[str, Any]) -> None:
    """Add the built-in input to an expanded map, in place. A map that defines its own `participation_ended` keeps it
    here, and the checker blocks it (`reserved_input`), so the built-in meaning is never silently replaced."""
    inputs = expanded.setdefault("inputs", [])
    if isinstance(inputs, list) and not any(isinstance(i, dict) and i.get("id") == END_INPUT for i in inputs):
        inputs.append(builtin_input())


def started_by_end(m: dict[str, Any]) -> set[str]:
    """The steps the map starts because participation ended: added by an arrow from the built-in input, started by
    each entry of it, or in a lane that starts at it (directly or through such an arrow). They are kept when the rest
    of the schedule is cancelled."""
    arrows = {a.get("id") for a in m.get("arrows", [])
              if isinstance(a, dict) and (a.get("from") or {}).get("input") == END_INPUT}
    keep = {((a.get("to") or {}).get("step")) for a in m.get("arrows", [])
            if isinstance(a, dict) and a.get("id") in arrows and a.get("kind") == "ADD"}
    lanes = set()
    for lane in m.get("lanes", []):
        start = lane.get("start") or {}
        if start.get("input") == END_INPUT or (start.get("kind") == "ANCHOR-ARROW" and start.get("arrow") in arrows):
            lanes.add(lane.get("id"))
    for step in m.get("steps", []):
        anchor = (step.get("timing") or {}).get("anchor") or {}
        if anchor.get("input") == END_INPUT or step.get("lane") in lanes:
            keep.add(step.get("id"))
    return {k for k in keep if isinstance(k, str)}
