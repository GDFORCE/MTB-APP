"""Data contracts for step 2 (PDF text -> Protocol Brief).

LLM-facing models avoid defaults and free-form dict keys so they work with
OpenAI strict structured outputs. Optional = nullable but always present.
"""
from __future__ import annotations

from typing import Literal, Optional

from pydantic import BaseModel, model_validator


class Src(BaseModel):
    pages: list[int]
    blocks: list[str]          # block ids from doc.json, e.g. "p38_b12"
    rules: list[str]           # rule ids from the sweep, e.g. "r_p38_1"


# ------------------------------------------------------------------ stage 1
class ProtocolInfo(BaseModel):
    id: str
    title: str
    version: Optional[str]
    sponsor: Optional[str]
    design: Optional[str]
    max_duration_weeks: Optional[float]


class PeriodStub(BaseModel):
    id: str                    # SCR, TP1, FU ...
    name: str
    description: str


class ScheduleStub(BaseModel):
    id: str                    # "main" when the protocol has one schedule; else SSA, SS1, ARM_A, PART1 ...
    name: str                  # "Substudy 2 - Induction"
    table_ids: list[str]       # schedule table block ids, e.g. ["p174_b2"]
    who: str                   # who follows it: "subjects entering Substudy 2"


class VisitStub(BaseModel):
    id: str                    # V1, V2 ... use the protocol's own numbering when it has one
    name: str
    schedule: str              # ScheduleStub.id
    timing_text: str           # "Week 2 / Day 15, +/-3" as written


class DecisionStub(BaseModel):
    id: str                    # D1 ...
    what: str
    at_visit: Optional[str]


class EventStub(BaseModel):
    id: str                    # E1 ...
    name: str
    trigger: str


class Skeleton(BaseModel):
    protocol: ProtocolInfo
    time_convention_hint: str
    schedules: list[ScheduleStub]
    periods: list[PeriodStub]
    visits: list[VisitStub]
    decisions: list[DecisionStub]
    events: list[EventStub]
    schedule_table_ids: list[str]


# ------------------------------------------------------------------ stage 2
class TableVisit(BaseModel):
    id: str
    name: str
    period: Optional[str]
    week: Optional[str]        # "2", "-1", "<=-4"
    day: Optional[int]
    day_from: Optional[int]
    day_to: Optional[int]
    window_before: Optional[int]
    window_after: Optional[int]
    mode: Literal["onsite", "telephone", "home", "remote", "other"]


class ActivityRow(BaseModel):
    schedule: str              # schedule id this row belongs to ("main" if only one)
    activity: str              # snake_case
    variant: Optional[str]     # e.g. "full" / "abbreviated", "serum" / "urine"
    visits: list[str]
    condition: Optional[str]
    note: Optional[str]


class TableResult(BaseModel):
    table_id: str
    schedule: str              # which schedule this table is (skeleton schedule id)
    visits: list[TableVisit]
    activities: list[ActivityRow]
    footnotes_used: list[str]  # footnote letters that were applied
    notes: list[str]           # table-level notes that are rules


# ------------------------------------------------------------------ stage 3
RuleKind = Literal[
    "timing", "window", "condition", "repeat", "stop", "event_effect", "dosing",
    "activity", "screening", "eligibility_timing", "period", "conflict_hint",
]


class RuleOut(BaseModel):
    blocks: list[str]
    kind: RuleKind
    applies_to: list[str]      # skeleton ids; may be empty
    when: str
    then: str
    changes_dates: Literal["yes", "no", "unknown"]
    new_entity: Optional[str]  # something the skeleton is missing


class SweepOut(BaseModel):
    rules: list[RuleOut]


class RuleRecord(RuleOut):     # code adds id + pages after the call
    rule_id: str
    pages: list[int]


# ------------------------------------------------------------------ brief
class More(BaseModel):
    """Something about a record that none of its fields can hold, kept in full (2026-12-09, owner: brief.json is an
    index and never the limit). `what` is the AI's own name for it (no closed list), `text` the full statement in the
    protocol's terms, `pages` where it is stated."""
    what: str
    text: str
    pages: list[int]


class _Open(BaseModel):
    """Every brief record carries `more` (required in the model's schema, so strict structured outputs ask for it);
    records saved before it existed load with an empty list."""
    @model_validator(mode="before")
    @classmethod
    def _no_more_yet(cls, data):
        if isinstance(data, dict) and "more" not in data:
            data = {**data, "more": []}
        return data


class TimeConvention(_Open):
    anchor_visit: str
    day_zero_exists: bool
    week_to_day: str
    target_date: str
    targets_from: str
    src: Src
    more: list[More]


class Schedule(_Open):
    id: str                    # "main" if only one
    name: str
    table_ids: list[str]
    who: str                   # who follows this schedule
    selected_by: Optional[str] # input/decision id that puts a patient on it (null if only one)
    src: Src
    more: list[More]


class Period(_Open):
    id: str
    name: str
    from_visit: str
    to_visit: str
    max_weeks: Optional[float]
    extendable_by: Optional[str]
    src: Src
    more: list[More]


class Arm(_Open):
    id: str                    # randomization, rerandomization ...
    at_visit: str
    ratio: Optional[str]
    arms: list[str]
    rule: Optional[str]
    changes_dates: bool
    src: Src
    more: list[More]


class Dosing(_Open):
    route: Optional[str]
    every: Optional[str]
    total_doses: Optional[int]
    at_visits: list[str]
    rules: list[str]
    src: Src
    more: list[More]


class Visit(_Open):
    id: str
    name: str
    schedule: str
    period: str
    week: Optional[str]
    day: Optional[int]
    day_from: Optional[int]
    day_to: Optional[int]
    window_before: Optional[int]
    window_after: Optional[int]
    anchor: str
    mode: str
    dose: Optional[int]
    last_dose: bool
    note: Optional[str]
    src: Src
    more: list[More]


class Activity(ActivityRow, _Open):
    src: Src
    more: list[More]


class Relation(_Open):
    frm: str
    to: str
    rule: str
    src: Src
    more: list[More]


class Decision(_Open):
    id: str
    what: str
    at: str                    # first visit id where it is asked, or "any" if it can happen at any time (event-triggered)
    values: list[str]
    changes_dates: bool
    effect: str
    src: Src
    more: list[More]


class EffectCase(BaseModel):
    case: str                  # "dosing", "before_rerandomization", "default" ...
    effect: str


class Event(_Open):
    id: str
    name: str
    trigger: str
    inputs: list[str]
    effects: list[EffectCase]
    changes_dates: bool
    note: Optional[str]
    src: Src
    more: list[More]


class InputField(_Open):
    id: str
    type: Literal["date", "bool", "choice", "number", "text", "map"]
    stage: str                 # initial | <visit id> | any | ongoing
    choices: Optional[list[str]]
    triggers: list[str]
    note: Optional[str]
    more: list[More]


class Side(BaseModel):
    text: str
    src: Src


class Conflict(BaseModel):
    id: str
    issue: str
    side_a: Optional[Side]
    side_b: Optional[Side]
    assumption: str
    needs_human: bool
    question: str              # plain question shown to the reviewer in the UI
    options: list[str]         # 2-4 concrete, mutually exclusive answers; options[0] = the assumption (recommended)
    answer: Optional[str]      # filled by the human (resolve.py / UI); null from the LLM
    resolved_by: Optional[str] # "human" once answered; null from the LLM


class NotScheduling(BaseModel):
    rule_id: str
    reason: str


class BriefA(BaseModel):       # merge call 1: structure
    protocol: ProtocolInfo
    time_convention: TimeConvention
    schedules: list[Schedule]
    periods: list[Period]
    arms: list[Arm]
    dosing: Dosing
    visits: list[Visit]
    activities: list[Activity]


class BriefAVisitPlan(BaseModel):
    protocol: ProtocolInfo
    time_convention: TimeConvention
    schedules: list[Schedule]
    visits: list[Visit]


class BriefADetails(BaseModel):
    periods: list[Period]
    arms: list[Arm]
    dosing: Dosing
    activities: list[Activity]


class Dropped(BaseModel):
    """A skeleton event/decision id deliberately left out of the brief (e.g. reporting-only)."""
    id: str
    reason: str


class BriefB1(BaseModel):      # merge call 2: logic
    relations: list[Relation]
    decisions: list[Decision]
    events: list[Event]
    inputs: list[InputField]


class BriefB2(BaseModel):      # merge call 3: conflicts + accounting
    conflicts: list[Conflict]
    not_scheduling: list[NotScheduling]
    dropped: list[Dropped]


class BriefB(BaseModel):       # logic half = B1 + B2
    relations: list[Relation]
    decisions: list[Decision]
    events: list[Event]
    inputs: list[InputField]
    conflicts: list[Conflict]
    not_scheduling: list[NotScheduling]
    dropped: list[Dropped]


class Brief(BriefA, BriefB):
    @model_validator(mode="before")
    @classmethod
    def _old_files(cls, data):
        """Briefs written before `dropped` existed (old runs, gold) still load."""
        if isinstance(data, dict) and "dropped" not in data:
            data = {**data, "dropped": []}
        return data


class Narrative(BaseModel):
    markdown: str


# ------------------------------------------------------------------ apply reviewer decisions
class Edit(BaseModel):
    """One targeted change to the brief so it matches a reviewer answer.
    path examples:
      time_convention.day_zero_exists
      visits[id=V2].day_to
      events[id=E17].effects            (whole list replaced)
      activities[activity=pregnancy_test,variant=urine].note
      relations[+]                      (append; value = a full Relation object)
      decisions[id=D9]                  (replace the whole object; value null = remove it)"""
    path: str
    value_json: str            # the new value, JSON-encoded ("false", "-1", "\"text\"", "{...}", "null")
    decision: str              # what requires it: conflict id (apply step, e.g. "C1") or issue ref (fix-up, e.g. "r_p38_1")
    reason: str


class Edits(BaseModel):
    edits: list[Edit]
