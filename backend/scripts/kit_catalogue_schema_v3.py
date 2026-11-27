"""Map every schedule-catalogue entry to the parts of kit schema v3 that hold it.

Usage:
    python -X utf8 backend/scripts/kit_catalogue_schema_v3.py <shared-chat.html | messages.json> <out.csv>

The catalogue text comes from the shared ChatGPT conversation (19 Level 3 batches, 10,942 entries),
read with kit_catalogue_audit.read_messages/inventory. Each entry gets:
  - the constructs of its Level 2 family (hand-mapped below, one line per family), plus
  - constructs for each requirement found in its own title, description and example (ATOMS), and
  - the layers it touches: definition (protocol schema), record (participant record schema),
    engine (behaviour computed from the two, nothing stored), external (decided outside MTB),
    calculation (protocol-specific program or open item).
The script fails if a construct named here does not exist in the schemas, or if a worked example
in docs/schemas/examples/v3 does not validate.
"""

import argparse
from collections import Counter, defaultdict
import csv
import json
from pathlib import Path
import re
import sys

from jsonschema import Draft202012Validator
from referencing import Registry, Resource

ROOT = Path(__file__).resolve().parents[2]
sys.path.insert(0, str(Path(__file__).resolve().parent))
sys.path.insert(0, str(ROOT / "backend"))
import kit_catalogue_audit as audit  # noqa: E402
from app.protocol_v3.checks import missing_references  # noqa: E402

SCHEMAS = {
    "protocol": ROOT / "docs/schemas/kit-protocol-schedule-v3.schema.json",
    "record": ROOT / "docs/schemas/kit-participant-record-v3.schema.json",
}
FRAGMENTS = ROOT / "docs/schemas/examples/v3/catalogue-fragments.json"
SHOWCASE = ROOT / "docs/schemas/examples/v3/showcase-protocol.json"
SHOWCASE_RECORD = ROOT / "docs/schemas/examples/v3/showcase-participant-record.json"

# ---------------------------------------------------------------------------------------------
# Level 2 family -> (name, constructs). Constructs are "Def", "Def.property" or "Def:kind" in the
# protocol schema, or "record/Def..." in the participant record schema. One line per family.
FAMILIES = {
    "G1.01": ("Fixed-Day Schedule", "Schedule:series Time:study_day Conventions.dayNumbering"),
    "G1.02": ("Fixed-Week Schedule", "Schedule:series Span:calendar DayNumbering.anchorWeek"),
    "G1.03": ("Fixed-Month Schedule", "Schedule:series Span:calendar"),
    "G1.04": ("Mixed Day/Week/Month Schedule", "Schedule:series Span:calendar"),
    "G1.05": ("Equal-Interval Schedule", "Schedule:repeat Repeat.step"),
    "G1.06": ("Unequal-Interval Schedule", "Schedule:series"),
    "G1.07": ("Screening-Anchored Schedule", "Anchor Time:anchor Time:shift"),
    "G1.08": ("Randomization-Anchored Schedule", "Anchor Time:anchor Time:shift"),
    "G1.09": ("Treatment-Start-Anchored Schedule", "Anchor Time:occurrence_time Time:shift"),
    "G1.10": ("Symmetrical Visit Window", "Timing.window Window"),
    "G1.11": ("Asymmetrical Visit Window", "Timing.window Window"),
    "G1.12": ("Variable Visit Windows", "Timing.window Schedule:series Repeat.overrides"),
    "G1.13": ("One-Sided Visit Window", "Timing.bounds Bound"),
    "G1.14": ("Same-Day/Multi-Assessment Schedule", "Activity.parent Activity.order"),
    "G1.15": ("Fixed Calendar-Date Schedule", "Time:date Time:calendar_date Time:weekday_in_month Repeat.align Timing.days"),
    "G1.16": ("Fixed Schedule With Optional Visits", "Activity.requirement Schedule:triggered"),
    "G2.01": ("Fixed-Length Cycle Schedule", "Track.repeat Repeat.step"),
    "G2.02": ("Variable-Length Cycle Schedule", "Repeat.stages Repeat.overrides"),
    "G2.03": ("Fixed Number of Cycles", "Repeat.count Track.maxOccurrences"),
    "G2.04": ("Indefinite Cycle Schedule", "Repeat.openEnded Repeat.until Repeat.showAhead"),
    "G2.05": ("Different Visits Within a Cycle", "Time:track_time Activity.track"),
    "G2.06": ("Cycle-Specific Activities", "Activity.occursIn OccurrenceSet"),
    "G2.07": ("First-Cycle Special Schedule", "Repeat.overrides Activity.occursIn"),
    "G2.08": ("Last-Cycle Special Schedule", "Activity.occursIn Trigger:track_event"),
    "G2.09": ("Alternating Cycle Schedule", "Repeat.pattern"),
    "G2.10": ("Nested Repeating Schedule", "Schedule:repeat Time:track_time Repeat.count"),
    "G2.11": ("Changing Visit Frequency", "Repeat.stages"),
    "G2.12": ("Fixed Long-Term Repetition", "Repeat.count Repeat.maxSpan"),
    "G2.13": ("Repeating Until Clinical Event", "Repeat.until Condition:event_presence"),
    "G2.14": ("Repeating Until Maximum Duration", "Repeat.maxSpan Repeat.stopAt Trigger:first_of"),
    "G2.15": ("Cycle-Start-Anchored Schedule", "Time:track_time"),
    "G2.16": ("Previous-Cycle-Anchored Schedule", "Repeat.basis"),
    "G2.17": ("Cycle With Visit Windows", "Timing.window Repeat.overrides"),
    "G2.18": ("Cycle With Scheduled Rest Period", "Track.duration Repeat.count"),
    "G2.19": ("Cycle With Delayed Restart", "Track.entry Action:pause Condition:holds_for"),
    "G2.20": ("Independent Repeating Assessments", "Activity.track Schedule:repeat Track.concurrency"),
    "G3.01": ("Two-Period Schedule", "Track.order Track.next Track.duration"),
    "G3.02": ("Three-Period Schedule", "Track.order Track.next Track.duration"),
    "G3.03": ("Multiple-Period Schedule", "Track.order Track.next Track.duration"),
    "G3.04": ("Two-Treatment Crossover", "Track.sequences Track.sequenceFact"),
    "G3.05": ("Multiple-Treatment Crossover", "Track.sequences Track.sequenceFact"),
    "G3.06": ("Replicate Crossover", "Track.sequences Track.sequenceFact"),
    "G3.07": ("Fixed Washout Period", "Track.duration"),
    "G3.08": ("Variable Washout Period", "Track.duration"),
    "G3.09": ("Minimum Washout Period", "Track.duration Bound Activity.order"),
    "G3.10": ("Condition-Based Washout", "Track.exit Condition:all"),
    "G3.11": ("Run-in Period Schedule", "Track.next Track.duration"),
    "G3.12": ("Placebo Run-in Schedule", "Track.next Track.visibility"),
    "G3.13": ("Active-Treatment Run-in", "Track.next Activity.dose"),
    "G3.14": ("Dose-Titration Period", "Dose Action:dose_plan Repeat.stages"),
    "G3.15": ("Stabilization Period", "Track.exit Condition:holds_for"),
    "G3.16": ("Treatment-to-Maintenance Transition", "Track.next Trigger:track_event"),
    "G3.17": ("Induction/Consolidation Schedule", "Track.next Track.order"),
    "G3.18": ("Treatment-to-Follow-up Transition", "Track.next Time:occurrence_time"),
    "G3.19": ("Open-Label Extension", "Track.next Track.entry"),
    "G3.20": ("Period-Specific Visit Schedules", "Activity.track Schedule:repeat"),
    "G3.21": ("Period Transition Based on Fixed Time", "Track.start Time:study_day"),
    "G3.22": ("Period Transition Based on Actual Event", "Track.start Time:fact_time"),
    "G3.23": ("Conditional Period Transition", "Track.next Track.entry"),
    "G3.24": ("Re-Screening/Re-Entry Schedule", "Track.maxOccurrences Track.numbering Action:track_transition"),
    "G4.01": ("Single-Arm Single-Pathway", "Track Track.entry"),
    "G4.02": ("Two-Arm Identical Schedule", "Track.entry Fact"),
    "G4.03": ("Two-Arm Different Schedule", "Activity.track Track.entry"),
    "G4.04": ("Multiple-Arm Identical Schedule", "Activity.track Track.entry"),
    "G4.05": ("Multiple-Arm Different Schedules", "Activity.track Track.entry"),
    "G4.06": ("Randomization-Based Pathway", "Design.allocation Fact Track.entry"),
    "G4.07": ("Investigator-Selected Treatment", "Fact.captureRoles Track.entry"),
    "G4.08": ("Assessment-Based Treatment Selection", "Condition:in Value:case Track.entry"),
    "G4.09": ("Biomarker-Stratified Pathway", "Fact.choices Track.entry"),
    "G4.10": ("Disease-Severity-Based Pathway", "Fact.choices Track.entry"),
    "G4.11": ("Cohort-Specific Schedule", "Track.entry Track.availability"),
    "G4.12": ("Dose-Level-Specific Schedule", "Dose Dose.levels Track.entry"),
    "G4.13": ("Age-Group-Specific Schedule", "Value:duration Track.entry"),
    "G4.14": ("Treatment Switching", "Track.next Action:track_transition"),
    "G4.15": ("Rescue-Treatment Pathway", "Track.next Rule Action:track_transition"),
    "G4.16": ("Re-Treatment Pathway", "Track.maxOccurrences Track.numbering"),
    "G4.17": ("Treatment Escalation Pathway", "Track.next Rule"),
    "G4.18": ("Treatment De-escalation Pathway", "Track.next Action:dose_plan"),
    "G4.19": ("Response-Based Pathway", "Track.next Fact"),
    "G4.20": ("Multiple Regimens Within One Arm", "Track.parent Fact.captureRoles"),
    "G4.21": ("Substudy/Nested-Study Pathway", "Track.concurrency Track.entry"),
    "G4.22": ("Platform-Trial Pathway", "Track.availability Rule.appliesTo Design.masterProtocol"),
    "G4.23": ("Basket/Umbrella Subgroup Pathway", "Track.entry Design.masterProtocol"),
    "G4.24": ("Participant Reassignment Pathway", "Action:track_transition Calculation:external"),
    "G4.25": ("Multiple Simultaneous Pathways", "Track.concurrency"),
    "G5.01": ("Eligibility-Dependent", "Track.entry Condition:all"),
    "G5.02": ("Screening Result-Dependent", "Rule Action:activate"),
    "G5.03": ("Laboratory Result-Dependent", "Condition:compare Value:fact_value"),
    "G5.04": ("Safety Assessment-Dependent", "Rule Action:activate"),
    "G5.05": ("Toxicity-Grade-Dependent", "Fact.fields Rule Action:pause"),
    "G5.06": ("Treatment Response-Dependent", "Fact Condition:in Value:math"),
    "G5.07": ("Disease Progression-Dependent", "Trigger:fact_recorded Action:track_transition"),
    "G5.08": ("Dose Hold-Dependent", "Action:pause Action:dose_plan"),
    "G5.09": ("Dose Reduction-Dependent", "Action:dose_plan Dose.levels Rule.maxApplications"),
    "G5.10": ("Dose Escalation-Dependent", "Action:dose_plan Dose.intraParticipantEscalation"),
    "G5.11": ("Dose Delay-Dependent", "Action:pause Action:change_timing"),
    "G5.12": ("Missed Visit-Dependent", "Trigger:activity_status Repeat.basis Action:substitute Value:metric"),
    "G5.13": ("Missed Dose-Dependent", "Condition:occurrence_status Activity.when"),
    "G5.14": ("Treatment Compliance-Dependent", "Value:metric Fact"),
    "G5.15": ("Pregnancy-Dependent", "Fact.subject Trigger:fact_recorded Action:activate"),
    "G5.16": ("Adverse Event-Dependent", "Fact.fields Rule"),
    "G5.17": ("Serious Adverse Event-Dependent", "Fact.fields Rule Activity.attempts"),
    "G5.18": ("Investigator Decision-Dependent", "Fact Activity.requirement"),
    "G5.19": ("Sponsor/Medical Monitor Decision", "Rule.authorization"),
    "G5.20": ("Independent Committee Decision", "Rule.authorization Fact.scope"),
    "G5.21": ("Participant Withdrawal-Dependent", "Action:end_participation Fact"),
    "G5.22": ("Treatment Discontinuation-Dependent", "Action:track_transition Trigger:fact_recorded"),
    "G5.23": ("Study Discontinuation-Dependent", "Action:end_participation"),
    "G5.24": ("Disease Relapse-Dependent", "Trigger:fact_recorded Action:track_transition"),
    "G5.25": ("Hospitalization-Dependent", "Fact Action:pause Activity.modality"),
    "G5.26": ("Concomitant Medication-Dependent", "Fact Condition:event_presence"),
    "G5.27": ("Conditional Optional Procedure", "Activity.requirement Activity.when"),
    "G5.28": ("Multiple Combined Conditions", "Condition:all"),
    "G5.29": ("Alternative Condition (OR)", "Condition:any Condition:at_least"),
    "G5.30": ("Nested Conditions", "Condition:all Rule.condition"),
    "G5.31": ("Conditional Repetition", "Repeat.until Condition:holds_for"),
    "G5.32": ("Conditional Omission", "Activity.when Action:cancel"),
    "G5.33": ("Conditional Rescheduling", "Action:change_timing Action:pause"),
    "G5.34": ("Conditional Pathway Termination", "Action:cancel Action:track_transition Trigger:first_of"),
    "G5.35": ("Conditional Re-Entry", "Track.next Action:resume"),
    "G6.01": ("Screening Event-Anchored", "Time:fact_time Time:occurrence_time"),
    "G6.02": ("Randomization Event-Anchored", "Time:fact_time"),
    "G6.03": ("First-Dose-Anchored", "Time:occurrence_time"),
    "G6.04": ("Last-Dose-Anchored", "Time:occurrence_time Time:estimate"),
    "G6.05": ("Actual-Dose-Anchored", "Time:occurrence_time"),
    "G6.06": ("Previous-Visit-Anchored", "Time:occurrence_time Repeat.basis"),
    "G6.07": ("Previous-Procedure-Anchored", "Time:occurrence_time"),
    "G6.08": ("Surgery-Anchored", "Fact Time:fact_time Anchor.numbering"),
    "G6.09": ("Transplant-Anchored", "Fact Time:fact_time Anchor.numbering"),
    "G6.10": ("Infusion-Anchored", "Time:occurrence_time Schedule:series"),
    "G6.11": ("Vaccination-Anchored", "Time:occurrence_time"),
    "G6.12": ("Device Implantation-Anchored", "Time:fact_time"),
    "G6.13": ("Device Removal-Anchored", "Time:fact_time"),
    "G6.14": ("Clinical Event-Anchored", "Time:fact_time"),
    "G6.15": ("Adverse Event-Anchored", "Time:fact_time Schedule:triggered"),
    "G6.16": ("Hospital Admission-Anchored", "Time:fact_time"),
    "G6.17": ("Hospital Discharge-Anchored", "Time:fact_time"),
    "G6.18": ("Treatment Discontinuation-Anchored", "Time:fact_time"),
    "G6.19": ("Disease Progression-Anchored", "Time:fact_time"),
    "G6.20": ("Response Confirmation-Anchored", "Time:fact_time"),
    "G6.21": ("Event With Fixed Offset", "Time:shift Span:elapsed"),
    "G6.22": ("Event With Time Window", "Timing.bounds Bound"),
    "G6.23": ("Event With Minimum Interval", "Bound"),
    "G6.24": ("Multiple-Event-Anchored", "Anchor Time:fact_time"),
    "G6.25": ("Earliest-Event-Anchored", "Time:choose"),
    "G6.26": ("Latest-Event-Anchored", "Time:choose"),
    "G6.27": ("Event-Triggered Repetition", "Schedule:triggered Repeat.until Action:activate"),
    "G6.28": ("Event-Triggered Schedule Reset", "Action:set_anchor"),
    "G6.29": ("Event-Triggered Schedule Termination", "Action:cancel Trigger:fact_recorded"),
    "G6.30": ("Unscheduled Event-Triggered Visit", "Schedule:triggered Activity.requirement"),
    "G6.31": ("Time-of-Day-Based Schedule", "Time:local_clock Calendar.timezone Timing.clock"),
    "G6.32": ("Relative-to-Procedure Sampling", "Schedule:series Time:occurrence_time"),
    "G6.33": ("Actual-Time-Dependent Schedule", "Span:elapsed Time:occurrence_time Fact.precision"),
    "G7.01": ("Fixed + Window-Based", "Timing.window Timing.bounds"),
    "G7.02": ("Cycle + Window-Based", "Time:track_time Timing.window Repeat.overrides"),
    "G7.03": ("Cycle + Conditional", "Track.entry Rule Repeat.until"),
    "G7.04": ("Cycle + Event-Based", "Schedule:triggered Rule"),
    "G7.05": ("Cycle + Multiple Anchors", "Anchor Time:track_time"),
    "G7.06": ("Period + Conditional", "Track.next"),
    "G7.07": ("Period + Event-Based", "Track.start Time:fact_time"),
    "G7.08": ("Multi-Arm + Different Cycles", "Track.repeat Track.entry"),
    "G7.09": ("Multi-Arm + Conditional", "Rule.appliesWhen Condition:track_state"),
    "G7.10": ("Multi-Arm + Event-Based", "Rule.appliesWhen Schedule:triggered"),
    "G7.11": ("Multi-Arm + Treatment Switching", "Track.next Action:track_transition"),
    "G7.12": ("Multi-Arm + Regimen Selection", "Fact Track.entry"),
    "G7.13": ("Multi-Arm + Response Assessment", "Track.next Fact"),
    "G7.14": ("Cycle + Dose Modification", "Action:dose_plan Dose"),
    "G7.15": ("Cycle + Dose Delay + Recalculation", "Action:pause Repeat.basis"),
    "G7.16": ("Cycle + Treatment Interruption", "Action:pause Action:resume"),
    "G7.17": ("Response-Adaptive Treatment Pathway", "Track.next Rule"),
    "G7.18": ("Adaptive Randomization Schedule", "Calculation:external Design.allocation"),
    "G7.19": ("Dose-Escalation Cohort Schedule", "Dose Rule.authorization Rule.appliesTo Fact.scope"),
    "G7.20": ("Dose De-escalation/Re-escalation", "Action:dose_plan Dose.levels"),
    "G7.21": ("Basket Trial Schedule", "Track.entry Track.availability"),
    "G7.22": ("Umbrella Trial Schedule", "Track.entry"),
    "G7.23": ("Platform Trial Schedule", "Track.availability Rule.appliesTo"),
    "G7.24": ("Master Protocol With Substudies", "Track.concurrency Track.entry"),
    "G7.25": ("Multiple Simultaneous Schedules", "Track.concurrency Activity.combine"),
    "G7.26": ("Treatment + Safety Follow-up Overlap", "Track.concurrency Action:end_participation"),
    "G7.27": ("Treatment + Survival Follow-up", "Track.next Schedule:repeat"),
    "G7.28": ("Treatment Switching + Follow-up", "Track.next Rule"),
    "G7.29": ("Nested Conditional Pathways", "Condition:all Rule.condition"),
    "G7.30": ("Multiple Independent Repetitions", "Schedule:repeat Activity.track"),
    "G7.31": ("Dynamic Anchor Recalculation", "Action:set_anchor"),
    "G7.32": ("Complex Visit Window Interaction", "Timing.bounds Timing.ranges Timing.exclude Precedence Activity.order"),
    "G7.33": ("Conditional Repetition + Termination", "Repeat.until Trigger:first_of"),
    "G7.34": ("Re-Screening + Re-Randomization", "Track.maxOccurrences Action:track_transition"),
    "G7.35": ("Re-Treatment After Discontinuation", "Track.maxOccurrences Track.numbering"),
    "G7.36": ("Multiple Treatment Sequences", "Track.sequences Track.next"),
    "G7.37": ("Event-Driven Branching + Cycles", "Rule Action:track_transition Track.repeat"),
    "G7.38": ("Multiple Interacting Complexities", "Precedence Rule"),
    "G7.39": ("Unclassified/New Scheduling Pattern", "Calculation:calc_v1 OpenItem"),
}

# ---------------------------------------------------------------------------------------------
# Requirements found in an entry's own text. (id, layer, regex, constructs)
D, R, E, X, C = "definition", "record", "engine", "external", "calculation"
N = r"(?:\d+|one|two|three|four|five|six|seven|eight|ten|twelve|fourteen|twenty|thirty|forty|sixty|ninety)"
ATOMS = [
    # time arithmetic
    ("subday_span", D, r"\b(?:hours?|hourly|minutes?|seconds?)\b|\bmin\b|\b\d+(?:\.\d+)?\s?h\b|intraday", "Span:elapsed"),
    ("calendar_month", D, r"calendar[- ]month|month[- ]end|same day of (?:the|each) month|leap[- ](?:day|year)|29 february|end of (?:the )?month", "Span:calendar"),
    ("business_day", D, r"business[- ]days?|working[- ]days?|non[- ]working|weekend|holiday", "Span:business Calendar.holidays Timing.days"),
    ("weekday", D, r"\b(?:mondays?|tuesdays?|wednesdays?|thursdays?|fridays?|saturdays?|sundays?)\b|weekday", "Time:align_weekday Time:weekday_in_month Timing.days"),
    ("calendar_date", D, r"\b\d{1,2} (?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]*\b|\b(?:jan|feb|mar|apr|jun|jul|aug|sep|oct|nov|dec)[a-z]* \d{1,2}\b|calendar[- ](?:date|year)|season|campaign|\d+(?:st|nd|rd|th) of (?:every|each) month", "Time:date Time:calendar_date"),
    ("clock_time", D, r"\b\d{1,2}(?::\d\d)?\s?(?:am|pm)\b|clock[- ]time|time[- ]of[- ]day|morning|afternoon|evening|bedtime|awaken|midnight|night-time|\b\d{1,2}:\d\d\b", "Time:local_clock Timing.clock"),
    ("timezone_dst", D, r"time[- ]zones?|daylight|\bdst\b|\butc\b|local (?:time|clock)|clock change", "Calendar.timezone Calendar.nonexistentTime Span:elapsed"),
    ("day_numbering", D, r"day 0\b|day zero|day[ -]1 (?:schedule|based)|negative (?:study[- ])?day|day −|day -\d|designated day|numbering convention|counting convention|week 0|week-1|overall study day|study[- ]day numbering", "DayNumbering Anchor.numbering"),
    ("custom_counting", D, r"count(?:s|ing)? (?:only )?(?:qualifying|treatment|exposure|dosing|received)|treatment days only|received-dose count|exposure count|active-duration", "Time:counted_days Value:metric"),
    ("percent_tolerance", D, r"±\s?\d+\s?% |% of (?:the )?(?:elapsed|interval|nominal)|percentage-based tolerance", "Span:percent_of_offset"),
    ("computed_span", D, r"participant-specific (?:minimum|interval|window|duration)|by (?:clearance|weight|age|bsa) (?:category|group)|gestational|corrected age|postmenstrual|weight-based|body-surface|\bbsa\b|per kg", "Span:computed Value:case"),
    # references
    ("actual_reference", D, r"\bactual\b|recorded (?:date|time)|first actual|last actual", "Time:occurrence_time Time:fact_time"),
    ("previous_occurrence", D, r"previous (?:actual )?(?:visit|cycle|dose|administration|occurrence|assessment|scan|period|course|contact)|preceding|prior (?:visit|cycle|dose)", "Selection Repeat.basis"),
    ("nth_occurrence", D, r"\bnth\b|(?:first|second|third|fourth|fifth|sixth|\d+(?:st|nd|rd|th)) (?:dose|injection|infusion|occurrence|administration|qualifying|assessment|cycle|episode)|selected (?:infusion|dose|occurrence)s?|every (?:infusion|injection|dose|occurrence)", "Selection OccurrenceSet"),
    ("procedure_edge", D, r"(?:infusion|procedure|surgery|administration|dialysis) (?:start|end|completion)|end[- ]of[- ]infusion|start of infusion|post-?(?:infusion|operative|procedure|transplant)|completion timestamp", "Time:occurrence_time"),
    ("earliest_latest", D, r"earli(?:er|est) of|lat(?:er|est) of|whichever (?:occurs |comes |is )?(?:first|last|earlier|later)|earliest[- ]event|latest[- ]event|max\(|min\(", "Time:choose"),
    ("first_of_triggers", D, r"\bor (?:death|progression|toxicity|discharge|withdrawal|\d+ (?:months|years|weeks|days)|day \d+|cycle \d+)|(?:progression|toxicity|recovery|discharge) or ", "Trigger:first_of Repeat.until"),
    ("anchor_reset", D, r"\breset\b|new (?:treatment |cycle |local )?anchor|re-?anchor|re-?baseline|new reference|restart(?:s)? (?:the )?(?:cycle|schedule|count)|anchor replacement|restore planned", "Action:set_anchor"),
    ("anchor_retained", D, r"retain(?:s|ed)? (?:the )?(?:original|initial|randomization)|original (?:anchor|reference|calendar|schedule|target) (?:retained|remains|unchanged|preserved)|remains? based on|unchanged anchor|independent anchor", "Anchor Repeat.basis"),
    ("provisional", D, r"provisional|projected|estimated (?:date|delivery)|planned infusion|planned dose|until (?:actual|known)", "Time:estimate Time:choose"),
    ("pending_fact", D, r"pending|await|unresolved|not yet (?:known|available|performed|occurred)|unknown|unavailable|partial availability", "Condition:fact_state Pending"),
    # windows and constraints
    ("symmetric_window", D, r"±|\+/-|symmetric", "Window"),
    ("asymmetric_window", D, r"−\s?\d+\s*/\s*\+\s?\d+|-\s?\d+\s*/\s*\+\s?\d+|asymmetr", "Window"),
    ("one_sided", D, r"no later than|no earlier than|not before|on or before|at least|at most|within " + N + r"|early[- ]only|late[- ]only|one-sided|deadline|before (?:the )?next", "Timing.bounds Bound"),
    ("exclusive_bound", D, r"exclusive|inclusiv|more than \d+|less than \d+|strictly|undefined inclusivity", "Bound.inclusive"),
    ("range_no_target", D, r"no (?:nominal )?target|any (?:permitted )?(?:day|date|time)|between day|\b\d+[–-]\d+ (?:days|weeks|hours|months|minutes)|from day \d+ to|no specified tolerance", "Timing.bounds Timing.ranges"),
    ("disjoint_exclude", D, r"disjoint|excluded dates?|no administration during|blackout|nonoverlapping|allowed weekdays", "Timing.ranges Timing.exclude Timing.days"),
    ("window_intersection", D, r"intersect|interacting|multiple (?:timing |window )?constraints|several timing|overlapping windows|both windows|identical windows|nested windows|constrain", "Timing.bounds Timing.onConflict Precedence"),
    ("min_max_gap", D, r"minimum (?:interval|gap|separation|duration|time|delay)|maximum (?:interval|gap|separation|delay|wait)|at least \S+ (?:days|weeks|hours|months)|no more than|cannot exceed|not exceed|separation", "Bound Activity.order Track.duration"),
    ("visit_order", D, r"cannot precede|required sequence|visit-order|must follow|after v\d|sequential (?:procedure|prerequisite)|collection → processing", "Activity.order"),
    ("window_override", D, r"override|visit-specific (?:override|window)|special window|specific versus general", "Repeat.overrides Precedence"),
    ("validity", D, r"validit|valid for|reuse|re-use|shared assessment|within \S+ (?:days|hours) (?:before|prior)|expired|common cbc", "Activity.validity"),
    ("clock_matching", D, r"same (?:clock )?time as|clock-time matching|within one hour of baseline", "Time:local_clock"),
    # repetition and cycles
    ("repeat_interval", D, r"every \S+|\bq\d+w\b|weekly|monthly|daily|quarterly|annually|fortnightly|hourly|twice[- ]daily|three-times-daily", "Schedule:repeat Repeat.step"),
    ("repeat_count", D, N + r" (?:cycles|doses|courses|administrations|visits|times|repetitions|occurrences|injections|infusions|attempts|repeats)|maximum (?:three|two|\d+) (?:repeats|cycles|courses)|cycle count|number of cycles", "Repeat.count Track.maxOccurrences"),
    ("repeat_until", D, r"\buntil\b|continues? while|stopping (?:rule|criterion|criteria|boundary)|as long as", "Repeat.until Repeat.stopAt"),
    ("max_duration", D, r"maximum (?:duration|treatment|exposure|period|hold|of)|up to \S+ (?:months|years|weeks|days)|time cap|exposure cap|duration cap|treatment cap", "Repeat.maxSpan Bound"),
    ("open_ended", D, r"indefinite|open[- ]ended|no (?:predefined )?(?:final|end|maximum)|without (?:a )?(?:fixed|predefined) (?:end|number)", "Repeat.openEnded Repeat.showAhead"),
    ("stages", D, r"then (?:every|monthly|quarterly|weekly|annually|daily|fortnightly|hourly)|→ ?(?:monthly|quarterly|weekly|annually|daily|fortnightly|every|hourly)|frequency (?:changes|decreases|increases)|changing (?:visit |monitoring )?frequency|less frequent|more frequent|tapering|decreasing (?:intraday )?intervals|increasing (?:intraday )?intervals", "Repeat.stages"),
    ("chain_basis", D, r"previous[- ]cycle[- ]anchored|from (?:the )?(?:previous|prior|preceding) (?:actual )?(?:cycle|dose|visit|administration|contact|review)|actual (?:c\d+d\d+|cycle start)|rolling", "Repeat.basis"),
    ("cycle_day", D, r"\bc\d+d\d+\b|cycle day|\bd\d+\b|within[- ]cycle|mid-cycle", "Time:track_time"),
    ("cycle_selection", D, r"cycle[- ]specific|cycles? \d+(?: and| or|,|–|-)\s?\d+|odd|even[- ]numbered|every (?:other|second|third|fourth|nth) cycle|first cycle|cycle 1\b|\bc1\b|final[- ]cycle|last cycle|later cycles|subsequent cycles|through cycle \d+", "Activity.occursIn OccurrenceSet Repeat.overrides"),
    ("alternating", D, r"alternat(?!ive)|\b(?:a-b-a|abab|a-a-b-b|a-b-c)|rotating|interleav", "Repeat.pattern"),
    ("rest_period", D, r"\brest\b|off[- ]treatment|treatment[- ]free|drug holiday|\bdays? off\b|on/off", "Track.duration Repeat.count"),
    ("restart_mode", D, r"remaining (?:cycle )?days|repeat cycle \d+ from day 1|discontinue remaining|make[- ]up|replacement (?:dose|visit|administration)|do not make up|catch[- ]up|omitted[- ]dose handling", "Action:pause Action:substitute"),
    ("skip_occurrence", D, r"\bskip|omit|omission|not administered|not given|withheld|without (?:the )?(?:visit|dose)", "Action:cancel Activity.when"),
    # structure
    ("crossover", D, r"crossover|\b(?:ab|ba|abc|bca|cab|abcd|trtr|rtrt|trr|rtr|rrt|ttrr)\b|replicate|latin square|williams", "Track.sequences"),
    ("washout", D, r"washout|wash-out", "Track.duration Track.exit"),
    ("phases", D, r"run[- ]in|lead[- ]in|induction|maintenance|consolidation|stabili[sz]ation|titration|extension|\bole\b|follow[- ]?up|survival|surveillance", "Track Track.next"),
    ("arms_cohorts", D, r"\barms?\b|cohorts?|regimen|treatment group|placebo|comparator|dose level|age group|subgroup|stratum", "Track Track.entry"),
    ("substudy_master", D, r"substud|sub-study|nested study|basket|umbrella|platform|master protocol", "Track.concurrency Design.masterProtocol"),
    ("parallel_streams", D, r"parallel|simultaneous|concurrent|independent(?:ly)?|coexist|streams?|overlap", "Track.concurrency Anchor"),
    ("convergence", D, r"converge|rejoin|merge|common (?:follow-up|pathway|rescue)|shared (?:follow-up|rescue)", "Track.next"),
    ("episodes", D, r"re-?screen|re-?treat|re-?entry|re-?enrol|re-?randomi|re-?consent|re-?challenge|another course|second course|new course|course \d|attempt|episode|re-?initiat", "Track.maxOccurrences Track.numbering Action:track_transition"),
    ("switching", D, r"switch|crossover to|reassign|one-way|→ ?(?:arm|b\b)", "Track.next Action:track_transition"),
    ("components", D, r"component|drug [a-c]\b|combination|each drug|several drugs|multiple drugs|double-dummy|background (?:treatment|therapy)", "Track EffectTarget.components"),
    ("optional", D, r"optional|if required|if needed|as needed|clinically indicated|discretion|where applicable|elective", "Activity.requirement"),
    ("unscheduled", D, r"unscheduled|unplanned|ad hoc|additional (?:visit|encounter)|extra visit|supplementary", "Schedule:triggered Action:activate"),
    ("modality", D, r"telephone|phone|remote|home|tele-?(?:health|medicine|visit)|virtual|video|on-?site|in-person|local laborator|local lab|inpatient|outpatient|email", "Activity.modality Activity.alternatives Action:substitute"),
    ("timepoints", D, r"pre-?dose|post-?dose|time ?points?|serial (?:sampling|samples|pk|pd|ecg|bp)|trough|peak|predialysis|postdialysis|pk profile", "Schedule:series"),
    ("observation", D, r"observ(?:e|ation)|monitored for|overnight|confinement|inpatient (?:stay|duration|monitoring)|admission duration", "Activity.duration Activity.kind"),
    ("prep_meal", D, r"fast(?:ing|ed)\b|\bfed\b|meal|breakfast|lunch|dinner|postprandial|premeal|premedicat|hydrat", "Activity.prep"),
    ("contact_attempts", D, r"contact attempts?|attempts?\b.*contact|maximum contact|repeated contact|unable to (?:establish )?contact", "Activity.attempts"),
    ("obligation", D, r"report(?:ing)? (?:within|deadline)|report after|expedited|awareness|notify within|notification deadline|safety reporting", "Activity.kind Trigger:fact_recorded"),
    ("blinding", D, r"blind|unblind|mask|kit [a-z]\b", "Visibility Design.blinding"),
    ("subject_other", D, r"partner|infant|neonat|newborn|offspring|caregiver|donor|maternal|postpartum|delivery outcome|pregnancy outcome", "Fact.subject Activity.subject"),
    # facts
    ("assignment", D, r"randomi[sz]|assign|allocat|stratif|sequence assignment", "Fact Track.entry"),
    ("attribute", D, r"\bage\b|weight|\bbmi\b|body surface|\bsex\b|creatinine clearance|\bcrcl\b|egfr|childbearing|ecog|performance status|country|region|site-specific", "Fact Value:fact_value"),
    ("category_value", D, r"biomarker|mutation|genotype|amplif|ihc|ctdna|expression|positive|negative|category|severity|mild|moderate|severe|subtype|resistan|sensitiv", "Fact.choices Condition:in"),
    ("measured_value", D, r"laborator|\blabs?\b|\banc\b|neutrophil|platelet|ha?emoglobin|creatinine|\balt\b|\bast\b|bilirubin|\blft\b|\bcbc\b|\buln\b|potassium|glucose|hba1c|\binr\b|viral load|\bcd4\b|qtc|lvef|blood pressure|oxygen saturation|threshold|numerical|range", "Fact.unit Condition:compare Condition:between Value:fact_value"),
    ("baseline_relative", D, r"baseline|change[- ]from|percentage|percent|% |return to|nadir|best (?:response|value)|×\s?uln|x\s?uln", "Value:math Value:fact_value"),
    ("grade", D, r"grade|ctcae|dlt|dose-limiting", "Fact.fields Condition:compare"),
    ("response", D, r"response|responder|remission|\bcr\b|\bpr\b|\bsd\b|\bpd\b|recist|iupd|icpd|stable disease|\bmrd\b|nonrespon", "Fact.choices Condition:in"),
    ("clinical_event", D, r"progress|relapse|recurrence|adverse|\baes?\b|serious|\bsaes?\b|susar|aesi|pregnan|hospital|admission|discharge|\bicu\b|surgery|transplant|implant|explant|device|vaccin|death|infection|symptom|engraftment|fracture|stroke", "Fact Trigger:fact_recorded Time:fact_time"),
    ("ae_attributes", D, r"causal|relatedness|expectedness|seriousness|outcome of (?:the )?(?:ae|event)|ae outcome|updated causality", "Fact.fields"),
    ("conmed", D, r"concomitant|conmed|prohibited medication|restricted (?:medication|supplement|otc)|rescue medication|medication use|prophyla|herbal|\botc\b|steroid|inhibitor|inducer", "Fact Condition:event_presence"),
    ("compliance", D, r"complian|adheren|diary|pill count|returned medication|questionnaire completion|dose completion", "Value:metric Fact"),
    ("dose_record", D, r"dose (?:given|received|administered|withheld|missed|held|refused)|refusal|actual (?:dose|administration|exposure)|partial dose|incomplete (?:dose|infusion)|infusion (?:rate|interrupt|pause)", "Condition:occurrence_status record/OccurrenceRecord.status"),
    ("dose_levels", D, r"dose[- ]level|escalat|de-?escalat|re-?escalat|reduc|titrat|level \d|\bmtd\b|rp2d|loading dose|weight-based dose|percentage of initial dose", "Dose Action:dose_plan"),
    ("decision_investigator", D, r"investigator|\bpi\b|physician|clinician|clinical(?:ly)? (?:judg|indicat|decision|confirm)", "Fact Activity.requirement Rule.authorization"),
    ("decision_sponsor", D, r"sponsor|medical monitor", "Rule.authorization"),
    ("decision_committee", D, r"committee|dsmb|idmc|\bdmc\b|\bsrc\b|safety review|review board|adjudicat|central review", "Rule.authorization Fact.scope"),
    ("decision_participant", D, r"participant (?:choice|preference|elects|chooses|declines|request|availability)|patient (?:choice|preference)|\belects?\b|opts? (?:in|out)|declin|refus|consent", "Fact Activity.requirement"),
    ("decision_regulatory", D, r"regulator|health authority|ethics|\birb\b|\biec\b|\bec\b authorization|competent authority", "Rule.authorization Fact.scope"),
    ("result_availability", D, r"result (?:pending|available|availability)|central (?:lab|laborator|assay|read|review|result)|turnaround|inadequate|insufficient|unevaluable|indeterminate|not evaluable|hemoly|invalid sample|repeat invalid", "Condition:fact_state"),
    ("study_level", D, r"study[- ]wide|study[- ]level|cohort[- ]level|site[- ]level|arm closure|arm (?:removed|closed|added|reopened)|closes|closure|recruitment|enrol(?:l)?ment (?:closed|paused|suspended|target)|all (?:active )?participants|new participants|existing participants|sentinel|stagger|first participant|last participant|linked participants|cross-participant|across (?:participants|cohorts|sites)", "Fact.scope Rule.scope Rule.appliesTo"),
    ("amendment_version", D, r"amendment|protocol version|version \d|version change|versioned", "Rule.appliesWhen Fact"),
    # conditions
    ("and_logic", D, r"\band\b.*\b(?:both|all)\b|\bboth\b|all (?:required|applicable|criteria|conditions)|multiple (?:combined|mandatory)|combined|composite| and (?:bilirubin|platelets|ecg|clinical|recovered|approval|recovery)", "Condition:all"),
    ("or_logic", D, r"\bor\b|either|any one|any of|alternative", "Condition:any"),
    ("k_of_n", D, r"any two|at least two of|exactly (?:two|\d)|\btwo of (?:three|four|five)|majority", "Condition:at_least"),
    ("not_logic", D, r"\bnot\b|absence|without|no (?:evidence|exclusion|progression|toxicity|prohibited|alternative|intervening|further)|unless|except", "Condition:not"),
    ("history_count", D, r"consecutive(?![- ](?:study[- ])?(?:days?|weeks?|months?|periods?|visits? (?:occur|schedule)|calendar))|cumulative|successive|repeated|number of (?:episodes|events|occurrences|delays|reductions|misses)|count|total (?:number|exposure|dose)|rolling|trend|multi-visit", "Value:metric"),
    ("sustained", D, r"sustained|persist(?:ent|s)?|durable|maintained for|stable for|stability|for \S+ (?:weeks|days|hours) (?:after|before)?|two (?:acceptable|normal|qualifying|consecutive)", "Condition:holds_for"),
    ("confirmed", D, r"confirm(?:ed|ation|atory)|suspected|unconfirmed|initial (?:progression|iupd)", "Trigger:fact_recorded Time:fact_time"),
    ("time_relation", D, r"during (?:the )?(?:first|cycle|treatment|period|dlt|safety|survival|follow-up|hold|interruption|washout)|after (?:week|day|month|cycle) \d|before (?:week|day|month|cycle) \d|late[- ]onset|early (?:onset|relapse)|onset (?:during|after|before)|after (?:final|last) dose|time since", "Condition:time_compare Condition:event_presence"),
    ("visit_status", D, r"missed|not attended|no-show|completed late|late (?:actual )?(?:visit|completion|start)|early (?:actual )?(?:visit|completion)|not performed|incomplete|cancelled|failed", "Condition:occurrence_status Trigger:activity_status"),
    # rule semantics
    ("scope_single", D, r"(?:this|current|that|triggering) (?:visit|cycle|dose|occurrence|administration) only|only (?:the )?(?:next|current|affected|triggering|that) (?:visit|cycle|dose|occurrence)|single (?:occurrence|cycle|dose)|selected-future|c\d revised; c\d retained", "EffectTarget.occurrences OccurrenceSet"),
    ("scope_future", D, r"all (?:subsequent|future|remaining)|subsequent (?:visits|cycles|doses)|future (?:visits|cycles|doses|appointments)|remaining (?:visits|cycles|doses)|thereafter|from (?:the )?next|from c\d", "EffectTarget.occurrences OccurrenceSet"),
    ("others_unchanged", D, r"retain(?:ed|s)?|unchanged|unaffected|continue(?:s|d)? (?:unchanged|independently|imaging|survival)|other (?:streams?|components?|activities) (?:continue|retained)|remain(?:s)? (?:on schedule|unchanged|active)", "EffectTarget Rule"),
    ("precedence", D, r"precedence|priority|prevail|supersede|tie-breaker|conflict|competing|take(?:s)? priority|specific versus general|table and footnote", "Precedence"),
    ("max_applications", D, r"maximum (?:permitted )?(?:number of )?(?:reductions?|delays?|holds?|attempts?|re-?screen\w*|courses?|episodes?|repeats?|times|reduction count)|only once|once only|at most (?:one|two|once|twice)|maximum (?:one|two|three) (?:total )?(?:attempts|re-?screens?)", "Rule.maxApplications Track.maxOccurrences"),
    ("authorization", D, r"approv|authori[sz]|clearance|sign-?off|permitted by|confirms next", "Rule.authorization Fact.approvalRoles"),
    ("deadline_timer", D, r"deadline|within \S+ (?:days|hours) of|time limit|by day \d+|expire", "Trigger:time_reached Bound"),
    # participant record
    ("correction", R, r"correct(?:ed|ion)|revised (?:date|recovery|actual|gestational|onset|window|boundary|entry)|amended date|retrospective|reclassif|reversed|changed qualification|status corrected|becomes nonevaluable", "record/FactRecord.supersedes record/OccurrenceRecord.supersedes"),
    ("history_audit", R, r"audit|traceab|lifecycle|complete (?:[\w-]+ ){0,6}history|history (?:record|trail)|historical (?:preservation|record)|evidence trail|full (?:scheduling|timing|schedule) (?:evidence|record|revision|history)|original (?:visit \d+ )?and replacement", "record/FactRecord.recordedAt record/OccurrenceRecord.supersedes"),
    ("time_precision", R, r"date-only|partial precision|time unknown|time missing|unknown (?:event |actual )?(?:precision|time)|estimated timestamp|approximate|hour known|date recorded only|collection date recorded", "record/TimeValue.precision record/TimeValue.estimated Fact.precision"),
    ("record_source", R, r"device source|electronic (?:administration )?record|manual (?:clinical )?entry|conflicting source|crc enters|nursing versus", "record/FactRecord.origin"),
    ("booking", R, r"appointment|booked|booking|available dates|participant availability", "record/OccurrenceRecord.booked Schedule:booked"),
    ("deviation", R, r"deviation|out[- ]of[- ]window|outside (?:the )?(?:early|late) boundary|violation|instead of day", "record/Deviation"),
    ("identifiers", R, r"identifier|screening id|\bs00\d\b|same participant, new attempt", "record/$root.participant Track.numbering"),
    ("contact_log", R, r"contact attempt|attempts? (?:to contact|at contact)|unable to contact|lost[- ]to[- ]follow", "record/ContactAttempt"),
    # engine behaviour (computed, nothing stored)
    ("recalculation", E, r"recalculat|cascad|propagat|realign|dependency[- ]order|circular|dependent recalculation|revised future|realignment", "Time Repeat.basis"),
    ("notification", E, r"notification|reminder|alert\b|cancel obsolete", "Activity"),
    ("calendar_view", E, r"unified (?:participant )?calendar|consolidated|crc view|calendar view|dynamic workflow creation|dynamic entity generation", "Activity"),
    ("infeasible", E, r"no feasible|infeasible|no common date|earliest (?:start )?(?:later|after) (?:than )?(?:the )?(?:latest|maximum)|newly identified timing conflict|empty intersection", "Timing.onConflict"),
    ("duplicate_prevention", E, r"duplicate|one eot visit|single eot|prevent(?:s)? (?:a )?second", "Rule.once"),
    # decided outside MTB
    ("allocation_algorithm", X, r"adaptive randomi|response-adaptive|allocation (?:ratio|probabilit|algorithm|changes)|randomi[sz]ation (?:ratio|probabilit|algorithm)|bayesian|play-the-winner|minimi[sz]ation|posterior|\bcrm\b|boin|tite|model-based|validated (?:clinical )?algorithm|external validated|interim (?:analysis|allocation)", "Calculation:external Design.allocationCalculation"),
    # protocol-specific program or open item
    ("custom_logic", C, r"\bcustom\b|protocol-specific (?:formula|calculation|algorithm|calendar|rule|logic|condition|dependency|comparison|biological)|new (?:time-counting|calendar|calculation|longitudinal|scheduling)|dynamic (?:constraint|entity|workflow)|linked participant groups|unusual", "Calculation:calc_v1 OpenItem"),
]
ATOM_RULES = [(a, layer, re.compile(rx, re.IGNORECASE), cons.split()) for a, layer, rx, cons in ATOMS]


# ---------------------------------------------------------------------------------------------
def schema_index(schema):
    """Def -> (properties, kinds) across oneOf/anyOf branches, plus root properties under $root."""
    index = {"$root": (set(schema.get("properties", {})), set())}
    defs = schema["$defs"]

    def walk(node, props, kinds, seen):
        if not isinstance(node, dict):
            return
        props.update(node.get("properties", {}))
        kind = node.get("properties", {}).get("kind", {})
        if "const" in kind:
            kinds.add(kind["const"])
        for key in ("oneOf", "anyOf", "allOf"):
            for branch in node.get(key, []):
                if "$ref" in branch:
                    name = branch["$ref"].rsplit("/", 1)[-1]
                    if name not in seen and name != "Pending":
                        seen.add(name)
                        walk(defs[name], props, kinds, seen)
                else:
                    walk(branch, props, kinds, seen)

    for name, node in defs.items():
        props, kinds = set(), set()
        walk(node, props, kinds, {name})
        index[name] = (props, kinds)
    return index


def check_construct(construct, indexes):
    schema, _, path = construct.rpartition("/")
    index = indexes[schema or "protocol"]
    name, sep, rest = _split(path)
    if name not in index:
        return False
    props, kinds = index[name]
    if sep == ".":
        return rest.split(".")[0] in props
    if sep == ":":
        return rest in kinds
    return True


def _split(path):
    match = re.match(r"^([$A-Za-z]+)(?:([.:])(.+))?$", path)
    if match is None:
        raise SystemExit(f"Bad construct path: {path}")
    return match[1], match[2] or "", match[3] or ""


def validate_examples(schemas):
    protocol = schemas["protocol"]
    registry = Registry().with_resource(protocol["$id"], Resource.from_contents(protocol))
    fragments = json.loads(FRAGMENTS.read_text(encoding="utf-8"))["fragments"]
    failures = []
    record = schemas["record"]
    registry = registry.with_resource(record["$id"], Resource.from_contents(record))
    for fragment in fragments:
        base = record["$id"] if fragment.get("schema") == "record" else protocol["$id"]
        validator = Draft202012Validator({"$ref": f"{base}#/$defs/{fragment['def']}"}, registry=registry)
        errors = list(validator.iter_errors(fragment["value"]))
        if errors:
            failures.append((fragment["ids"], fragment["def"], errors[0].message[:200]))
    whole = []
    for path, schema in ((SHOWCASE, protocol), (SHOWCASE_RECORD, schemas["record"])):
        if path.is_file():
            document = json.loads(path.read_text(encoding="utf-8"))
            errors = list(Draft202012Validator(schema, format_checker=Draft202012Validator.FORMAT_CHECKER).iter_errors(document))
            whole.append((path.name, [e.message[:200] for e in errors[:5]]))
    return fragments, failures, whole


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("source", type=Path, help="saved shared-chat HTML or extracted role/text message JSON")
    parser.add_argument("output", type=Path, help="CSV path")
    args = parser.parse_args()

    schemas = {name: json.loads(path.read_text(encoding="utf-8")) for name, path in SCHEMAS.items()}
    for schema in schemas.values():
        Draft202012Validator.check_schema(schema)
    indexes = {name: schema_index(schema) for name, schema in schemas.items()}

    constructs = set()
    for _, value in FAMILIES.values():
        constructs.update(value.split())
    for _, _, _, cons in ATOM_RULES:
        constructs.update(cons)
    unknown = sorted(c for c in constructs if not check_construct(c, indexes))
    if unknown:
        raise SystemExit(f"Constructs missing from the schemas: {unknown}")

    fragments, failures, whole = validate_examples(schemas)
    if failures:
        raise SystemExit(f"Examples that do not validate: {failures}")
    for name, errors in whole:
        if errors:
            raise SystemExit(f"{name} does not validate: {errors}")
    if SHOWCASE.is_file():
        missing = [f"{c}.{i} -> {ref}" for c, i, ref, _ in missing_references(json.loads(SHOWCASE.read_text(encoding="utf-8")))]
        if missing:
            raise SystemExit(f"showcase-protocol.json uses undefined ids: {missing[:20]}")

    entries, _ = audit.inventory(audit.read_messages(args.source))
    if len(FAMILIES) != 192 or set(FAMILIES) != {e.code.rsplit(".", 1)[0] for e in entries}:
        raise SystemExit("FAMILIES must list every Level 2 family exactly once")
    example_ids = defaultdict(list)
    for i, fragment in enumerate(fragments, 1):
        for code in fragment["ids"]:
            example_ids[code].append(f"{i}:{fragment['def']}")

    rows, layer_counts, atom_counts, construct_counts, group_layers = [], Counter(), Counter(), Counter(), defaultdict(Counter)
    for entry in entries:
        family = entry.code.rsplit(".", 1)[0]
        text = f"{entry.title} | {entry.description} | {entry.example}"
        found = [(a, layer, cons) for a, layer, rx, cons in ATOM_RULES if rx.search(text)]
        cons = list(dict.fromkeys(FAMILIES[family][1].split() + [c for _, _, cs in found for c in cs]))
        extra = {layer for _, layer, _ in found} - {"definition"}
        extra |= {"G7.39": {"calculation"}, "G7.18": {"external"}}.get(family, set())
        layers = ["definition"] + sorted(extra)
        layer_counts.update(layers)
        group_layers[entry.code[:2]].update(layers)
        atom_counts.update(a for a, _, _ in found)
        construct_counts.update(cons)
        rows.append({
            "catalogue_id": entry.code, "title": entry.title, "subcategory": family, "subcategory_name": FAMILIES[family][0],
            "description": entry.description, "example": entry.example,
            "layers": " | ".join(layers), "requirements": " | ".join(a for a, _, _ in found),
            "schema_constructs": " | ".join(cons), "worked_example": " | ".join(example_ids.get(entry.code, [])),
            "source_batch": entry.batch, "source_line": entry.line,
        })
    with args.output.open("w", encoding="utf-8-sig", newline="") as handle:
        writer = csv.DictWriter(handle, fieldnames=list(rows[0]))
        writer.writeheader()
        writer.writerows(rows)

    atoms_with_examples = set()
    for fragment in fragments:
        text = " | ".join(f"{e.title} | {e.description} | {e.example}" for e in entries if e.code in fragment["ids"])
        atoms_with_examples.update(a for a, _, rx, _ in ATOM_RULES if rx.search(text))
    summary = {
        "entries": len(rows), "families": len(FAMILIES), "constructs_checked": len(constructs),
        "fragments": len(fragments), "catalogue_ids_with_worked_example": len(example_ids),
        "layers": dict(layer_counts), "layers_by_group": {g: dict(c) for g, c in sorted(group_layers.items())},
        "entries_with_no_entry_level_requirement": sum(1 for r in rows if not r["requirements"]),
        "requirements": dict(atom_counts.most_common()),
        "requirements_without_worked_example": sorted({a for a, *_ in ATOM_RULES} - atoms_with_examples),
        "most_used_constructs": dict(construct_counts.most_common(40)),
        "constructs_never_used": sorted(constructs - set(construct_counts)),
    }
    print(json.dumps(summary, indent=2))


if __name__ == "__main__":
    main()
