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


def _old_skeleton(data, **lists):
    """Skeletons saved before 2026-12-15 have no answers / cases / inputs: they load with empty lists."""
    if isinstance(data, dict):
        for k, v in lists.items():
            data.setdefault(k, v)
    return data


class AnswerStub(BaseModel):
    value: str                 # a possible answer of the decision, as the protocol words it: "dose", "delay", "PD"
    meaning: str               # what it means / when it applies ("ANC >= 1.5 x 10^9/L and platelets >= 100")
    blocks: list[str]          # where the protocol states it


class CaseStub(BaseModel):
    case: str                  # one way the event can play out: "removed_from_study", "continues", "counts_low"
    effect: str                # what the protocol says changes in that case, one line
    blocks: list[str]


class InputStub(BaseModel):
    """Something the site enters for the schedule to be computed (2026-12-15: read with the skeleton, so the merge
    can no longer lose one; PICN's brief lost the screening and planned Day 1 dates)."""
    id: str                    # snake_case: screening_date, day1_date, anc_value, d3_answer, e4_date
    what: str                  # what is entered, in plain words
    type: str                  # date | bool | choice | number | text
    choices: list[str]         # for a choice: the allowed answers; else []
    asked: str                 # initial (when the patient is added) | <visit id> | with <event id> | ongoing | any
    decides: list[str]         # decision / event ids this entry settles or records
    blocks: list[str]          # where the protocol shows it is needed


class DecisionStub(BaseModel):
    id: str                    # D1 ...
    what: str
    at_visit: Optional[str]
    answers: list[AnswerStub]  # every possible answer the protocol gives

    @model_validator(mode="before")
    @classmethod
    def _old(cls, data):
        return _old_skeleton(data, answers=[])


class EventStub(BaseModel):
    id: str                    # E1 ...
    name: str
    trigger: str
    cases: list[CaseStub]      # every way the protocol says it can play out ([one] when it has a single effect)

    @model_validator(mode="before")
    @classmethod
    def _old(cls, data):
        return _old_skeleton(data, cases=[])


class Skeleton(BaseModel):
    protocol: ProtocolInfo
    time_convention_hint: str
    schedules: list[ScheduleStub]
    periods: list[PeriodStub]
    visits: list[VisitStub]
    decisions: list[DecisionStub]
    events: list[EventStub]
    inputs: list[InputStub]    # everything the site enters, and when it is asked
    schedule_table_ids: list[str]

    @model_validator(mode="before")
    @classmethod
    def _old(cls, data):
        return _old_skeleton(data, inputs=[])


# Split skeleton (2026-12-19, BRIEF_SKELETON=split, the default). From 2026-12-15 the one skeleton call also wrote every
# decision answer, event case and site input; on T5 (150 pages, gpt-6.2-sol) it then ran past the 600 s request limit
# twice per upload, where the earlier skeleton took 56-74 s on 50-100 pages. Now the first call returns only the ids
# (SkeletonCore) and a second call (SkeletonDetails), run beside the table and sweep calls, adds the rest; code joins
# them into the same Skeleton as before, so every later step is unchanged.
class CoreDecision(BaseModel):
    id: str
    what: str
    at_visit: Optional[str]


class CoreEvent(BaseModel):
    id: str
    name: str
    trigger: str


class SkeletonCore(BaseModel):
    protocol: ProtocolInfo
    time_convention_hint: str
    schedules: list[ScheduleStub]
    periods: list[PeriodStub]
    visits: list[VisitStub]
    decisions: list[CoreDecision]
    events: list[CoreEvent]
    schedule_table_ids: list[str]


class DecisionAnswers(BaseModel):
    id: str                    # a decision id of the skeleton
    answers: list[AnswerStub]


class EventCases(BaseModel):
    id: str                    # an event id of the skeleton
    cases: list[CaseStub]


class SkeletonDetails(BaseModel):
    decisions: list[DecisionAnswers]
    events: list[EventCases]
    inputs: list[InputStub]


def core_skeleton(core: SkeletonCore) -> Skeleton:
    """The core alone as a Skeleton (no answers, cases or inputs): what the table and sweep calls read."""
    return Skeleton(**core.model_dump(exclude={"decisions", "events"}),
                    decisions=[DecisionStub(**d.model_dump(), answers=[]) for d in core.decisions],
                    events=[EventStub(**e.model_dump(), cases=[]) for e in core.events], inputs=[])


def join_skeleton(core: SkeletonCore, det: SkeletonDetails) -> tuple[Skeleton, list[str]]:
    """Core + details -> the full Skeleton. Returns the detail ids the core does not have (reported, not added: the
    core owns the ids). A core id the details skip keeps an empty list, which checks.skeleton_issues reports."""
    # NCT05856331 (2026-12-19, first paid split run): the details call wrote every block id as shown in the document,
    # "[p65_b4]", so all 471 citations failed the id check. Ids are kept without the brackets.
    det = det.model_copy(deep=True)
    for x in [a for d in det.decisions for a in d.answers] + [c for e in det.events for c in e.cases] + det.inputs:
        x.blocks = [b.strip().strip("[]").strip() for b in x.blocks]
    answers = {d.id: d.answers for d in det.decisions}
    cases = {e.id: e.cases for e in det.events}
    sk = core_skeleton(core)
    for d in sk.decisions:
        d.answers = answers.get(d.id, [])
    for e in sk.events:
        e.cases = cases.get(e.id, [])
    sk.inputs = list(det.inputs)
    # Split details (2026-12-22): an input that is simply a decision's answer (or picks an event's case) comes with no
    # choices, and code copies them, so the two calls can never word the same answer differently.
    values = {**{d.id: [a.value for a in d.answers] for d in sk.decisions},
              **{e.id: [c.case for c in e.cases] for e in sk.events}}
    for i in sk.inputs:
        if i.type == "choice" and not i.choices and len(i.decides) == 1:
            i.choices = list(values.get(i.decides[0], []))
    unknown = sorted((set(answers) - {d.id for d in core.decisions}) | (set(cases) - {e.id for e in core.events}))
    return sk, unknown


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


class ScreenAgain(BaseModel):
    """The protocol screens or tests a patient again who did not pass (2026-12-27): the app offers it right after "not
    eligible". Only what the protocol says; -1 = not stated."""
    after_days: int            # days from the failed screening or test to the new one, only when the protocol fixes it
    times: int                 # how often it is allowed


def _no_screen_again(data):
    return {**data, "screen_again": None} if isinstance(data, dict) and "screen_again" not in data else data


class Event(_Open):
    id: str
    name: str
    trigger: str
    inputs: list[str]
    effects: list[EffectCase]
    changes_dates: bool
    screen_again: Optional[ScreenAgain]
    note: Optional[str]
    src: Src
    more: list[More]

    @model_validator(mode="before")
    @classmethod
    def _saved_before(cls, data):
        return _no_screen_again(data)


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


class LogicItem(BaseModel):
    """One scheduling rule of the single-call coder brief (BRIEF_MERGE=single), written once. `rule` is in whatever form
    fits it best (WHEN/THEN prose, compact JSON, a formula, pseudocode); `sources` are sweep rule ids, from which code
    works out pages and blocks."""
    id: str                    # L1, L2 ...
    applies_to: list[str]      # visit / decision / event / input / period / schedule / arm ids it concerns
    case: str                  # the decision value or event case it is for ("" = every case)
    rule: str
    inputs: list[str]          # input ids it reads
    if_missing: str            # what happens while an input it needs is not entered ("" = needs none)
    changes_dates: bool
    sources: list[str]


class Structure(BaseModel):
    """A protocol-wide representation the model chose (decision table, state machine, cycle definition, formula set...):
    `form` is its own name for it, `content` JSON or text."""
    id: str                    # X1 ...
    about: list[str]
    form: str
    content: str
    sources: list[str]


class PathItem(BaseModel):
    id: str                    # P1 ...
    text: str                  # trigger, ordered visits, timing, end
    logic: list[str]           # LogicItem ids the path follows


class Brief(BriefA, BriefB):
    # Only the single-call merge (BRIEF_MERGE=single) fills these; the staged merge leaves them empty.
    logic: list[LogicItem] = []
    structures: list[Structure] = []
    paths: list[PathItem] = []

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


# ------------------------------------------------------------------ single-call merge (BRIEF_MERGE=single)
# The model's answer. Code builds everything the extraction already holds (protocol, schedules, visits' table timing,
# activities, every src) and converts this into a Brief. No Optional fields: Claude's strict schemas allow few unions.
class SConvention(BaseModel):
    anchor_visit: str
    day_zero_exists: bool
    week_to_day: str
    target_date: str
    targets_from: str
    sources: list[str]


class SScheduleChoice(BaseModel):
    schedule: str
    selected_by: str           # input/decision id; "" when there is one schedule


class SPeriod(BaseModel):
    id: str
    from_visit: str
    to_visit: str
    max_weeks: float           # -1 = not stated
    extendable_by: str         # event id, "" = none
    sources: list[str]


class SArm(BaseModel):
    id: str
    at_visit: str
    ratio: str
    arms: list[str]
    rule: str
    changes_dates: bool
    sources: list[str]


class SDosing(BaseModel):
    route: str
    every: str
    total_doses: int           # -1 = not stated
    at_visits: list[str]
    rules: list[str]
    sources: list[str]


class SVisit(BaseModel):
    id: str
    anchor: str
    dose: int                  # dose number at this visit, -1 = none
    last_dose: bool
    set_json: str              # JSON object of visit fields that differ from the table or that no table gives, "{}"
    sources: list[str]


class SInput(BaseModel):
    id: str
    type: Literal["date", "bool", "choice", "number", "text", "map"]
    stage: str
    choices: list[str]
    triggers: list[str]
    asked_at: str              # where and when it is asked on each schedule/arm/path
    note: str


class SDecision(BaseModel):
    id: str
    what: str
    at: str
    values: list[str]
    changes_dates: bool
    sources: list[str]


class SEvent(BaseModel):
    id: str
    name: str
    trigger: str
    inputs: list[str]
    cases: list[str]
    changes_dates: bool
    screen_again: Optional[ScreenAgain]
    note: str
    sources: list[str]

    @model_validator(mode="before")
    @classmethod
    def _saved_before(cls, data):
        return _no_screen_again(data)


class SRelation(BaseModel):
    frm: str
    to: str
    rule: str
    sources: list[str]


class OptionPatch(BaseModel):
    option: int                # index into the conflict's options
    edits: list[Edit]          # what the brief must change when the reviewer picks it (empty for the assumption)


class SConflict(BaseModel):
    id: str
    issue: str
    side_a: str
    side_a_sources: list[str]
    side_b: str
    side_b_sources: list[str]
    assumption: str
    needs_human: bool
    question: str
    options: list[str]
    patches: list[OptionPatch]


class Accounted(BaseModel):
    rule_id: str
    how: Literal["table", "not_scheduling"]
    where: str                 # table: the table / activity / visit id holding it; not_scheduling: the reason


class SingleBrief(BaseModel):
    time_convention: SConvention
    schedules: list[SScheduleChoice]
    periods: list[SPeriod]
    arms: list[SArm]
    dosing: SDosing
    visits: list[SVisit]
    inputs: list[SInput]
    decisions: list[SDecision]
    events: list[SEvent]
    relations: list[SRelation]
    logic: list[LogicItem]
    structures: list[Structure]
    paths: list[PathItem]
    conflicts: list[SConflict]
    accounted: list[Accounted]
    dropped: list[Dropped]


class MeaningProblem(BaseModel):
    rule_id: str
    item: str                  # the brief item that carries the rule (L3, relation, D4 ...), "" when nothing does
    problem: str
    severity: Literal["error", "warn"]


class VerifyOut(BaseModel):
    problems: list[MeaningProblem]


class ProtocolQuote(BaseModel):
    page: int
    quote: str                 # words copied from that page (an ellipsis may join two parts of it)


class QuestionCheck(BaseModel):
    """The meaning check's verdict on one reviewer question (2026-12-16, owner: ask only what the protocol leaves open
    or contradicts AND changes the schedule; never what it already answers)."""
    conflict_id: str
    verdict: Literal["answered", "app_handled", "needs_human"]
    option: int                # answered/app_handled: the option the protocol gives (0 = the brief's assumption);
                               # -1 when the protocol's answer is none of the options
    answer: str                # the protocol's answer in one line ("" for needs_human)
    quotes: list[ProtocolQuote]  # answered: the passage(s) that settle it; needs_human: the passages behind each reading
    why: str


class QuestionCheckOut(BaseModel):
    checks: list[QuestionCheck]


# ------------------------------------------------------------------ parallel focused merge (BRIEF_MERGE=parallel)
class Part(BaseModel):
    """One focused call's answer. Every call gets the same shape; its role says which lists it owns (the others stay
    empty). time_convention and dosing are lists (0 or 1) so a role that does not own them can leave them out."""
    time_convention: list[SConvention]
    schedules: list[SScheduleChoice]
    periods: list[SPeriod]
    arms: list[SArm]
    dosing: list[SDosing]
    visits: list[SVisit]
    inputs: list[SInput]
    decisions: list[SDecision]
    events: list[SEvent]
    relations: list[SRelation]
    logic: list[LogicItem]
    structures: list[Structure]
    paths: list[PathItem]
    conflicts: list[SConflict]
    accounted: list[Accounted]
    dropped: list[Dropped]


class ReviewOut(BaseModel):
    """The global consistency review: only additions and corrections, never the brief again."""
    edits: list[Edit]
    conflicts: list[SConflict]
    accounted: list[Accounted]


class Ack(BaseModel):
    ok: bool
