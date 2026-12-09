"""The keyword registry: every piece a flow map may use, where it may appear, and whether the follower runs it.

Source: docs/flow-map-keywords-v0-2026-11-28.md (87 keywords; paired ones split here), plus the keywords the
follower needs to join the pieces together:
- `ANCHOR-LANE-START`, `ANCHOR-LANE-END`, `ANCHOR-TRIGGER`, `ANCHOR-ARROW` and `ANCHOR-SEQUENCE`;
- `ANSWER`;
- `FORMULA` and `CODE` (keyword creation steps 3 and 5);
- `USE` (a library piece: steps 1 and 2; expanded before checking).

`roles` says where a keyword may appear. `implemented` is False only for a keyword that is part of the vocabulary but
not run: the checker blocks a map that uses one, so nothing is silently ignored.
"""

from __future__ import annotations

from dataclasses import dataclass


@dataclass(frozen=True)
class Keyword:
    name: str
    group: str
    roles: tuple[str, ...]
    implemented: bool = True
    note: str = ""

    @property
    def role(self) -> str:
        return self.roles[0]


def _k(group: str, roles: str | tuple[str, ...], *names: str, note: str = "", implemented: bool = True) -> list[Keyword]:
    roles = (roles,) if isinstance(roles, str) else roles
    return [Keyword(n, group, roles, implemented, note) for n in names]


_ALL: list[Keyword] = [
    # 1. Anchors
    *_k("anchors", "anchor", "ANCHOR", "ANCHOR-ACTUAL", "ANCHOR-PLANNED", "ANCHOR-FIRST-OF", "ANCHOR-LAST-OF",
        "ANCHOR-EVENT", "ANCHOR-LANE-START", "ANCHOR-LANE-END", "ANCHOR-TRIGGER", "ANCHOR-ARROW",
        "ANCHOR-SEQUENCE", "CLOCK-TIME"),
    *_k("anchors", "anchor", "ANCHOR-PREVIOUS", note="the same as a repeat with basis previous_actual"),
    *_k("anchors", "anchor", "ANCHOR-STUDY", note="reads the study-level record passed to follow(..., study=)"),
    # 2. Offsets
    *_k("offsets", "span", "OFFSET-DAYS", "OFFSET-MONTHS", "OFFSET-ELAPSED", "OFFSET-BUSINESS", "STUDY-DAY",
        "COUNTED-DAYS"),
    *_k("offsets", "span", "OFFSET-COMPUTED", note="a number of days, weeks or months from a FORMULA or CODE piece"),
    # 3. Windows
    *_k("windows", "window", "WINDOW", "WINDOW-ONE-SIDED", "WINDOW-BETWEEN", "ALLOWED-TIMES"),
    *_k("windows", "step", "DEADLINE", note="TASK and NOTIFY steps are due by their date"),
    *_k("windows", ("constraint", "condition"), "MIN-GAP", note="in timing.constraints, or as a condition"),
    *_k("windows", "condition", "LOOKBACK"),
    # 4. Repeats
    *_k("repeats", "repeat", "SERIES", "REPEAT-EVERY", "REPEAT-BASIS", "REPEAT-UNTIL", "REPEAT-STAGES"),
    *_k("repeats", "override", "OCCURRENCE-OVERRIDE", note="timing.overrides and step onlyIn"),
    *_k("repeats", "align", "ALIGN"),
    # 5. Steps
    *_k("steps", "step", "VISIT", "CONTACT", "PROCEDURE", "SAMPLE", "DOSE", "DISPENSE", "TASK", "DECISION", "CHECK",
        "END"),
    *_k("steps", "step", "NOTIFY", note="dated and shown; nothing sends a notification yet (stage D)"),
    # 6. Lanes
    *_k("lanes", "lane", "PERIOD", "CYCLE", "PARALLEL", "ARM", "COHORT", "SUBSTUDY", "EPISODE", "SEQUENCE"),
    # 7. Arrows
    *_k("arrows", "arrow", "STOP", "PAUSE", "ADD", "SUBSTITUTE", "MOVE", "CHANGE-INTERVAL", "SWITCH",
        "RE-ENTER", "SET-ANCHOR", "STUDY-WIDE", "DOSE-STEP"),
    *_k("arrows", "arrow", "BRANCH", note="one fork, several cases: branches [{id, condition, then: <arrow>}] and "
                                          "otherwise; each case becomes its own arrow"),
    *_k("arrows", "arrow", "RESUME", note="part of a PAUSE arrow (resumeWhen, onResume)"),
    *_k("arrows", "arrow", "NEXT", "FORK", note="drawn from a lane's start; no separate arrow is needed"),
    *_k("arrows", "anchor", "JOIN", note="a lane start: when all (or any) of several lanes have ended"),
    *_k("arrows", "order", "ORDER", note="a step's order: {kind: ORDER, after: <step>, gap}"),
    # 8. Conditions
    *_k("conditions", "condition", "COMPARE", "ALL", "ANY", "NOT", "K-OF-N", "TIMES-NORMAL", "WITHIN-PERIOD",
        "STEP-STATUS", "ANSWER", "COUNT-IN-PERIOD", "IN-A-ROW", "SUSTAINED", "CHANGE-FROM-BASELINE",
        "VALUE-STATE"),
    # 9. Asks
    *_k("asks", "ask", "ASK-JUDGMENT", "ASK-CLASSIFY", "ASK-PARTICIPANT", "ASK-COMMITTEE", "ASK-CONFIRM"),
    # 10. Inputs and records
    *_k("inputs", "input", "INPUT-VALUE", "INPUT-EVENT", "INPUT-EXTERNAL"),
    *_k("records", "record", "RECORD-STATUS", "RECORD-CORRECTION", "RECORD-VERSION", "RECORD-BOOKING"),
    # 11. Rule behaviour
    *_k("rules", "rule", "APPLIES-TO", "REPEATS", "PENDING", "PRECEDENCE", "NEEDS-APPROVAL"),
    # Creating keywords: formulas (step 3), code tools (step 5), library pieces (steps 1-2)
    *_k("creation", ("anchor", "condition"), "FORMULA", "CODE"),
    *_k("creation", ("anchor", "span", "window", "condition", "arrow", "step", "lane", "constraint"), "USE",
        note="replaced by the library piece before checking"),
]

KEYWORDS: dict[str, Keyword] = {k.name: k for k in _ALL}

STEP_KINDS = {k.name for k in KEYWORDS.values() if "step" in k.roles and k.name not in ("DEADLINE", "USE")}
LANE_KINDS = {k.name for k in KEYWORDS.values() if "lane" in k.roles and k.name != "USE"}
DUE_BY_STEPS = {"TASK", "NOTIFY"}
#: The arrow kinds the follower fires (`Follower._apply_firing`; a STUDY-WIDE arrow fires its `then`, a BRANCH is
#: expanded into these first). The checker blocks any other kind used as an arrow (NEXT, FORK, JOIN, RESUME, ...), so a
#: path is never accepted and then silently ignored.
FIRED_ARROWS = {"STOP", "ADD", "PAUSE", "SWITCH", "MOVE", "SUBSTITUTE", "CHANGE-INTERVAL", "SET-ANCHOR", "RE-ENTER",
                "DOSE-STEP"}
#: An arrow changes one step or one lane: the follower matches `to` as exactly {"step": id} or {"lane": id}.
TARGET_KEYS = ({"step"}, {"lane"})


def lookup(name: str) -> Keyword | None:
    return KEYWORDS.get(name)
