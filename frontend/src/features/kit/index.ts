// Typed entry points for the Protocol Visit Scheduler kit engine. The engine files
// beside this one are a mechanical port of the kit and are intentionally untyped.
import { computeSchedule } from "./schedule";
import type { KitBlocker, KitPatternRule } from "./patterns";
export type { KitBlocker, KitPatternRule } from "./patterns";
import { serializeSchedule, condText, timingText, phaseGroup, valText, ruleIfText } from "./describe";

export { condText, timingText, phaseGroup, valText, ruleIfText };

export type KitOption = { value: string; label: string };
export type KitQuestion = {
  id: string; label: string; text: string; help: string; kind: "choice" | "boolean" | "number";
  options: KitOption[]; scope: "participant" | "study" | "decision" | "event"; default?: string | number | null;
};
export type KitReviewQuestion = {
  id: string; text: string; why: string; recommended: string | null; options: KitOption[];
};
/** "required" (default), "if_indicated" (if clinically indicated / per investigator) or "optional". */
export type KitProcedureNeed = "required" | "if_indicated" | "optional";
export type KitProcedure = {
  name: string; if: unknown[]; need?: KitProcedureNeed; reuse_within_days?: number | null; source?: string | null;
  /** This test's own limit before the visit: "pregnancy test within 3 days before dosing", "labs within 72 h". */
  within_before?: { days: number } | { hours: number };
};
export type KitVisitDefinition = {
  id: string; code: string; name: string; phase: string; modality: string; anchor: string; offset_days: number;
  window_before: number; window_after: number; follows: string | null; procedures: KitProcedure[];
  condition: string | null; source?: string | null; repeat: Record<string, any> | null; include_if: unknown[];
  duration_days: number | null; timepoints: unknown[];
  /** false: the protocol states no window for this visit (dates are computed with 0; shown as "not stated"). */
  window_stated?: boolean;
  /** What to do at this visit that depends on a condition; shown only where its conditions hold. */
  instructions?: { text: string; if: unknown[]; kind?: "prep" | "order" | "timing" | "dose" | "other"; source?: string }[];
  /** Check in at least `hours` before the dose at `visit` (same occurrence number): "check in at least 12 h before dosing". */
  arrive_before?: { visit: string; hours: number } | null;
  /** At least `days` after the previous occurrence, or after the latest `after` visit. */
  min_gap?: { days: number; after: string | null } | null;
  prep?: { fasting_hours: number | null; notes: string[] } | null;
  /** A yes/no question asked at every occurrence before it goes ahead ("ANC ≥ 1.0 × 10⁹/L?"). */
  check?: KitVisitCheck | null;
  /** Kept after participation ends but its date had passed by then: due that day ("or as soon as possible"). */
  asap_if_past?: boolean;
  /** Done at another (fixed) visit when an occurrence falls inside its window: listed once, with both sets of assessments. */
  combine_with?: { visit: string; date: "adaptive" | "fixed" }[];
};
/** One input confirmed at an occurrence (a finding, a recommendation, the investigator's choice). */
export type KitObservation = { value: string | number; at?: string; by?: string; id?: string; source?: string };
/**
 * History-based intervals on a repeat (adaptive.ts): from occurrence `decide_from_n` on, the next
 * interval follows from the finding confirmed at the previous one, its history and the limits.
 */
export type KitAdaptiveInterval = {
  decide_from_n: number; basis: "actual" | "target"; start_days: number; min_days: number; max_days: number;
  finding: { id: string; label: string; kind: "count" | "boolean" | "number"; roles: string[] };
  active_if: { op: string; value: number } | { in: string[] } | null;
  steps: { if: { op: string; value: number } | { in: string[] }; last?: "extended" | "not_extended"; add_days?: number; set_days?: number; keep?: boolean; label?: string }[];
  breakpoint: { after_extensions: number; cap_offset_days: number; count_activity_at: "extended_intervals" | "any_interval" } | null;
  recommendation: { id: string; label: string; unit_days: number; roles: string[] } | null;
  precedence: "calculated" | "recommendation" | "recommendation_if_given" | "shorter" | "longer" | "review" | null;
  /** Why the operation cannot run yet; a blocked operation never dates anything. */
  blocked?: string;
  source?: string | null; quote?: string; page?: number | null;
};
/** A participant phase read from recorded facts: started by a date, a recorded visit or a logged event. */
export type KitPhase = {
  id: string; label: string;
  starts: { anchor: string } | { visit: string } | { event: string };
  ends: ({ visit: string } | { event: string } | { anchor: string })[];
};
/** A study-wide event confirmed once by the study team and applied to matching participants by the server. */
export type KitStudyEvent = {
  id: string; label: string; confirm_roles: string[];
  fields: { id: string; label: string; kind: "subject" | "text" | "date" }[];
  actions: {
    id: string; label: string; audience: { phase: string } | { field: string };
    supersede_visits: string[]; add_visit: KitVisitDefinition | null; effect: string | null;
  }[];
  review_phases?: string[];
  blocked?: string;
  source?: string | null; quote?: string; page?: number | null;
};
/** What the server applied to this participant for one confirmed study event. */
export type KitStudyEffect = {
  id: string; event: string; action: string; label?: string; effective: string;
  /** Only "applied" and "review" (a corrected event left a booked visit to review) reach a calendar. */
  state: "applied" | "review" | "withdrawn" | "already_completed" | "ended" | "excluded" | "unresolved" | "to_review" | "unmatched";
  booked?: string | null;
  /** The added visit's key, "se.<confirmation id>.<visit id>#1", as the server stores it. */
  taskKey?: string | null;
};
/**
 * "No" holds the occurrence until a "Yes" (re-checked every `recheck_days`); no "Yes" within
 * `max_wait_days` of the planned date warns, and with `on_timeout` "stop" stops this visit and
 * `stop_visits` from that deadline. Null values are ones the protocol doesn't state.
 */
export type KitVisitCheck = {
  id: string; text: string; help: string | null; recheck_days: number | null; max_wait_days: number | null;
  on_timeout: "stop" | "warn"; stop_visits: string[]; source: string | null;
  /** Values entered at this check; with `limits` the Yes/No is worked out from them. */
  measures?: string[]; limits?: KitLimit[];
  /** Dose level changes when the check is passed and their conditions hold. */
  dose_changes?: KitCheckDoseChange[];
  /** A dosing table, read top to bottom: the first row whose limits hold decides this occurrence. */
  actions?: KitCheckAction[];
};
/**
 * "give" goes ahead; "reduce" goes ahead at `percent` of the dose this time only (of `dose`, or every
 * drug given there when null); "skip" is not given and not made up (later dates stay); "hold" waits as for a No.
 */
export type KitCheckAction = { do: "give" | "reduce" | "skip" | "hold"; if: KitLimit[]; percent?: number; dose?: string | null; note: string | null };
/** A value entered at visit checks (ANC, creatinine, a toxicity grade 0-5). */
export type KitMeasure = {
  id: string; label: string; unit: string | null; kind: "value" | "grade"; worse: "lower" | "higher" | null; baseline: string | null;
};
/**
 * A limit on entered values: a number, or a multiple of the patient's baseline. `of` picks the value
 * entered now ("latest"), the worst entered for this visit ("worst_here") or for the patient ("worst_so_far").
 * `held_days` (only in dose-change conditions) is how many days the visit waited for a Yes.
 */
export type KitLimit =
  /** `for_days`: met by every value entered over at least that many days ("ANC < 500 lasting 7 days or more"). */
  | { measure: string; op: "<" | "<=" | ">" | ">="; value: number; of?: "latest" | "worst_here" | "worst_so_far"; for_days?: number }
  | { measure: string; op: "<" | "<=" | ">" | ">="; baseline_factor: number; of?: "latest" | "worst_here" | "worst_so_far"; for_days?: number }
  | { any: KitLimit[] }
  | { held_days: { op: "<" | "<=" | ">" | ">="; value: number } };
/** One dose-level change: a step (-1 = one level lower), a named level, or stopping the drug. */
export type KitDoseChange = { dose: string; step: number | null; to: string | null; stop: boolean };
export type KitCheckDoseChange = KitDoseChange & {
  if: KitLimit[]; occurrence: number | null; and_later: boolean; note: string | null;
};
/** Dose levels of one drug, highest first; `start` null when the protocol doesn't state it. */
export type KitDose = {
  /** `drop_visits`: at that level these visits of the drug are not given ("second reduction: omit Day 8"). */
  id: string; label: string; levels: { id: string; label: string; drop_visits?: string[] }[]; start: string | null; visits: string[];
  below_lowest: "stop" | "warn"; stop_visits: string[]; source: string | null;
};
/** answer "skip" / "reduce": staff chose that row of the check's dosing table by hand. */
export type KitCheckAnswer = { date: string; answer?: "yes" | "no" | "skip" | "reduce"; values?: Record<string, number> };
export type KitEvent = {
  id: string; label: string; repeatable: boolean; ends_schedule: boolean; note: string | null; sets_anchor?: string | null;
  /** Visits that still happen when this event ends the schedule (safety follow-up after the last dose). */
  keeps_visits?: string[];
  questions: KitQuestion[]; visits: KitVisitDefinition[];
};
/**
 * What happens to the schedule if something happens, as read from the protocol. It acts once its
 * date is known: an anchor's date (entered, or set by its visit) or the first logged event of a type.
 */
export type KitRule = {
  id: string; label: string; when: { anchor: string } | { event: string };
  stop_visits: string[]; stop_all: boolean; same_day: "keep" | "cancel"; starts: string | null; blocks: string[];
  allowed: { relative_to: string | null; min_days: number | null; max_days: number | null; not_on_visit: string | null } | null;
  effect: string; source: string | null;
  /** All must hold for the rule to act; branches of one event are rules told apart by these. */
  if?: KitRuleCondition[];
  /** Answers that change from the rule's date on (crossover to another arm). */
  set_answers?: Record<string, string> | null;
  /** Visits paused from the rule's date until the resume date; "shift" moves later ones, "skip" drops missed ones. */
  pause?: { visits: string[]; resume: string | null; mode: "shift" | "skip" } | null;
  /** With stop_all: visits that still happen. */
  keeps_visits?: string[];
  /** Dose level changes for doses after the rule's date (a grade 3 adverse event: one level lower). */
  dose_changes?: KitDoseChange[];
  /** Assessments no longer done, or added, at visits that still happen from the rule's date on. */
  stop_procedures?: { visits: string[] | "all"; names: string[] }[];
  add_procedures?: { visits: string[] | "all"; procedures: KitProcedure[] }[];
  /** The protocol's own words for the rule and their page; quote_found false = not found in the PDF text. */
  quote?: string; page?: number; quote_found?: boolean;
};
/**
 * Something the reviewer must check against the protocol because the model cannot be trusted on it
 * as it stands: the vocabulary cannot hold it or only approximates it, the protocol leaves it open
 * or contradicts itself, clean-up removed or changed it, or a quoted passage is not in the PDF.
 */
export type KitOpenPoint = {
  id: string; kind: "cannot_represent" | "approximated" | "ambiguous" | "conflict" | "not_stated" | "cleanup" | "unverified";
  text: string; why: string; used: string; quote: string; page: number | null; affects: string[];
  stage: "model" | "tables" | "events" | "cleanup" | "check";
  /** Whether the quote was found in the PDF text (absent: not looked up), and on which page. */
  found?: boolean; found_on?: number;
  /** Ticked by the reviewer in Add Trial. */
  checked?: boolean;
};
/** An answer condition: one of some values, a comparison (age >= 65), or "or" / "not" over others. */
export type KitCondition =
  | { question: string; in: string[] }
  | { question: string; op: "=" | "!=" | "<" | "<=" | ">" | ">="; value: string | number }
  | { any: KitCondition[] }
  | { not: KitCondition }
  /** What has happened by the visit's date: an event logged (before a visit or date, with `before`),
   *  or a visit done / missed / not done. */
  | { event: string; happened: boolean; before?: { visit: string; n: number | null } | { anchor: string } }
  | { visit: string; n: number | null; status: "done" | "missed" | "not_done" };
export type KitRuleCondition =
  | KitCondition
  | { event_question: string; in: string[] }
  | { timing: { anchor?: string; visit?: string; n?: number | null; min_days: number | null; max_days: number | null } }
  | { occurrence: number };
export type KitModel = {
  protocol: { title?: string; number?: string | null; sponsor?: string | null; phase?: string | null;
    indication?: string | null; version?: string | null; date?: string | null; design?: string };
  arms: { id: string; name: string; description: string }[];
  anchors: { id: string; label: string; kind: "start" | "relative" | "ask" | "last_visit"; question?: string | null; optional?: boolean; note?: string | null;
    /** "last_visit": the date of the last of these visits still on the schedule (last dose given). */
    last_of?: string[];
    /** "last_visit" with daily dosing between visits: a logged early stop (a rule ending the schedule) is the last dose. */
    stop_is_last_dose?: boolean;
    /** "last_visit": only occurrences at which one of these assessments is still done count. */
    last_with?: string[];
    /** The protocol gives this date its own day; `range` is only the allowed deviation (it stays a counted date). */
    offset_stated?: boolean;
    relative_to?: string | null; offset_days?: number | null; is_day1?: boolean; set_by_visit?: string | null; scope?: "study";
    date_basis?: "confirmed";
    estimates?: { when?: unknown[]; relative_to: string; offset_days: number }[];
    /** Where the protocol allows this date, in days after another date ("within 28 days before Day 1"). */
    range?: { relative_to: string; min_days: number | null; max_days: number | null } | null }[];
  questions: KitQuestion[];
  visits: KitVisitDefinition[];
  events: KitEvent[];
  rules?: KitRule[];
  measures?: KitMeasure[];
  doses?: KitDose[];
  review_questions: KitReviewQuestion[];
  notes: string[];
  review?: string[] | null;
  /** Points to check against the protocol; absent when there are none (and on models saved before 10 Nov 2026). */
  open_points?: KitOpenPoint[];
  /** Rules no field can hold, by the name of their shape (patterns.ts); `blocked` ones block enrolment. */
  pattern_rules?: KitPatternRule[];
  /** Participant phases, read from recorded facts (who is "in extension" when a study event happens). */
  phases?: KitPhase[];
  /** Study-wide events the study team confirms (the final participant completed Visit 6). */
  study_events?: KitStudyEvent[];
};
export type KitDetails = {
  protocol_number: string; title: string; phase: string; indications: string[]; sponsor: string;
  version: string; date?: string; design: string;
};
export type KitEventEvidence = { page: number | null; quote: string; found: boolean | null; found_on?: number };
export type KitEventCheckItem = {
  id: string; label: string; status: "changes" | "no_schedule_change" | "not_in_protocol";
  summary: string; evidence: KitEventEvidence[]; checklist: string | null;
};
export type KitEventCheck = { ran: boolean; changes: string[]; events: KitEventCheckItem[] };
export type KitAnalysis = {
  baseModel: KitModel; model: KitModel; reviewAnswers: Record<string, string>;
  corrections: string[] | null; warnings: string[]; fileSha256?: string | null;
  /** The events check (backend app/kit/events.py): what logging each event changes, with the
   * protocol passages; `ran` false when it could not run. Also kept on the model as `event_check`. */
  eventCheck?: KitEventCheck | null;
  /** The base model's open points (also on the model). */
  openPoints?: KitOpenPoint[];
  /** Pattern rules the app cannot calculate yet (the trial cannot enrol until they are handled). */
  blockers?: KitBlocker[];
  /** The analysis job, so saving can store the protocol file it read. */
  jobId?: string;
  counts: { review: number; participant: number; decisions: number; events: number; tablePages: number[] };
  details: KitDetails;
};
export type KitParticipant = {
  startAnchor: string; startDate: string; answers: Record<string, string>;
  events?: { key: string; type: string; date: string; answers: Record<string, string> }[];
  actuals?: Record<string, string>; doseTimes?: Record<string, string>;
  bookings?: Record<string, string>;
  /** Answers to visit checks, per occurrence ("c1d1#3"), in date order. */
  checks?: Record<string, KitCheckAnswer[]>;
  /** Baseline values per measure, for limits relative to baseline. */
  baselines?: Record<string, number>;
  /** Dose levels staff set at a dose ("c1d1#3": { drug_x: "-1" }); later doses continue from it. */
  doseLevels?: Record<string, Record<string, string>>;
  /** "Today" for missed-visit conditions; defaults to the device's date. */
  today?: string;
  /** Inputs confirmed at an occurrence: findings, recommendations, the investigator's interval choice. */
  observations?: Record<string, Record<string, KitObservation>>;
  /** Doses not given at a visit that took place, with the reason, by occurrence ("inj#4": "IOP 32 mm Hg"). */
  withheld?: Record<string, string>;
  /** Server-owned: confirmed study-wide events applied to this participant (never sent back). */
  studyEffects?: KitStudyEffect[];
  /** The participant's site calendar: working days ("monday" … "sunday") and holidays (YYYY-MM-DD). Business-day
   * rules use it when the protocol does not name the working days itself; nothing is assumed without it. */
  calendar?: { workingDays?: string[]; holidays?: string[] };
};
/** What a row still needs before it can be dated (a finding, a recommendation, a booking). */
export type KitNeed = { input: string; label: string; kind: string; roles: string[]; at: string; options?: number[] };
/** `date`: the day a time point falls on when it is not the visit's day ("24 h post-dose"). */
export type KitTimepoint = { label: string; at: string; window: string; procedures: string[]; date?: string };
export type KitVisitRow = {
  type: "visit"; key: string; visitId: string; code: string; name: string; phase: string; phaseGroup: string;
  /** "skipped": not given and not made up (the check's dosing table, or staff). */
  modality: string; status: "done" | "waiting" | "scheduled" | "skipped"; date: string | null; planned: string | null;
  actual: string | null; relative: string | null; movesOthers: boolean;
  booked?: string | null;
  /** The booking against the window ("no_window" when the protocol states none); null when not booked. */
  bookingStatus?: "in_window" | "outside_window" | "no_window" | null;
  /** The recorded date fell outside the window. */
  deviation?: "outside_window" | null;
  /** Inputs this row waits for before it can be dated. */
  needs?: KitNeed[];
  /** How a history-based interval was worked out for this occurrence (or what it waits for). */
  adaptive?: {
    from: string; basis: "actual" | "target" | null; pending: boolean; text: string | null; currentDays: number | null;
    intervalDays: number | null; calculatedDays: number | null; recommendedDays: number | null; finding: unknown;
    capDays: number | null; limitedBy: "min" | "max" | null; problem: string | null;
  } | null;
  /** Fixed visits done at this one (each keeps its own target and window). */
  combined?: { key: string; code: string; name: string; planned: string | null; windowStart: string | null; windowEnd: string | null }[];
  /** Dated by a calculation the analysis generated (pattern rule with a program). */
  generated?: { rule: string; label: string; note: string | null } | null;
  /** The dose was not given at this visit, and why. */
  withheld?: string | null;
  /** Added by a confirmed study-wide event. */
  studyEffect?: { id: string; event: string; action: string; label: string; state: string; effective: string; booked: string | null } | null;
  rule: string; windowStart: string | null; windowEnd: string | null; windowDays: [number, number];
  /** false: the protocol states no window for this visit. */
  windowStated?: boolean;
  /** Conditional what-to-do text that applies to this participant at this occurrence. */
  instructions?: { text: string; kind: string | null; conditional: boolean; condition: string | null; source: string | null }[];
  studyDay: number | null; endDay: string | null; weekend: boolean; nearestWeekday: string | null;
  dependsOnDecision: boolean; fromEvent: string | null; openEnded: boolean; until: string | null;
  procedures: {
    name: string; conditional: boolean; condition: string | null; need: KitProcedureNeed; reuseWithinDays: number | null;
    /** Its own limit before the visit, and the first date it may be done (null while the visit date isn't known). */
    withinBefore?: ({ days: number } | { hours: number }) & { from: string | null };
  }[];
  notes: string[]; timepoints: KitTimepoint[]; source: string | null;
  /** Labels of rules that would stop this visit once they happen (their date is not known yet). */
  stopsIf: string[];
  /** The visit's yes/no check for this occurrence: "ask" (no answer yet), "ok" (Yes), "held" (No,
   * waiting for a Yes) or "resumed" (No, then Yes; the Yes date is the visit date). */
  check?: {
    /** Also "skipped" (not given, not made up) and, for a repeat-until check, "again" (not met yet) and "met" (the last one). */
    id: string; text: string; help: string | null; state: "ask" | "ok" | "held" | "resumed" | "skipped" | "again" | "met";
    /** Each recorded answer; `result` is the Yes/No used ("values": worked out from the entered values,
     * "staff": answered by hand, null: values entered but the limits could not be worked out). */
    answers: (KitCheckAnswer & {
      result: "yes" | "no" | "skip" | null; by: "values" | "staff" | null; failed: string[];
      /** Only on checks with a dosing table: which row decided it. */
      outcome?: "give" | "reduce" | "skip" | "hold" | null; outcomeText?: string | null;
    })[];
    /** The dosing table in words, and what it decided here. */
    actions: { do: KitCheckAction["do"]; percent: number | null; text: string }[];
    until: boolean; skip: { date: string; why: string | null; by: string | null } | null;
    reduce: { percent: number; dose: string | null; why: string } | null;
    nextCheck: string | null; deadline: string | null; timedOut: boolean;
    delayDays: number; source: string | null;
    /** Values to enter at this check, and the limits in words ("ANC ≥ 1.0 × 10^9/L"). */
    measures: KitMeasure[]; limits: string[];
    /** Measures whose baseline is needed to work the limits out and is not entered yet. */
    needsBaseline: string[];
  } | null;
  /** The time staff recorded for this visit, and what it is: "checkin" (counts toward the dose that must
   * wait N hours after it) or "dose" (the dose time; PK clock times count from it). null: no time asked. */
  time: string | null;
  timeKind: "checkin" | "dose" | null;
  /** The dose level of each drug given at this occurrence. */
  doses: {
    dose: string; label: string; level: string | null; levelLabel: string | null; levelIndex: number | null;
    /** Why it changed at this dose ("ANC grade 4 during the hold"); "set by staff" for a manual level. */
    changed: string | null; manual: boolean; levels: { id: string; label: string }[];
    /** Below the starting level. */
    reduced: boolean;
    /** Percent of the dose given this time only (the check's dosing table), or null. */
    percent: number | null;
  }[];
};
export type KitDecisionRow = {
  type: "decision"; key: string; questionId: string; text: string; help: string | null; at: string;
  /** "number": answered with a value (eosinophils in × ULN), not from options. */
  kind: "choice" | "boolean" | "number";
  date: string | null; options: KitOption[]; answer: string | null;
};
export type KitSchedule = {
  anchors: { id: string; label: string; kind: string; date: string | null; how: string; setByEvent: string | null }[];
  rows: (KitVisitRow | KitDecisionRow)[];
  skipped: { id: string; code: string; name: string; onlyIf: string | null }[];
  stopped: { visit: string; count: number; at: string; date: string | null }[];
  ended: { event: string; date: string | null; cancelled: number } | null;
  /** Visits each rule cancelled, grouped by rule. */
  stoppedBy: { rule: string; label: string; effect: string | null; date: string | null; visits: { key: string; code: string; date: string | null }[] }[];
  /** A rule's date breaks the protocol's limits, or one rule rules out another. */
  warnings: string[];
  /** The same checks with their kind: "order" means the date is impossible and the rule was not applied. */
  issues: { rule: string; kind: "order" | "window" | "visit_day" | "blocked" | "info"; text: string }[];
  /** When each rule may happen, as dates (null where the protocol sets no limit or a date is not known yet). */
  ruleWindows: { rule: string; label: string; anchor: string | null; event: string | null; from: string | null; to: string | null; notOn: { code: string; date: string | null } | null }[];
};

/** Model + site settings + one participant's answers -> the dated schedule. */
export function computeKitSchedule(
  model: KitModel, siteAnswers: Record<string, string>, participant: KitParticipant,
): KitSchedule {
  const part = { events: [], actuals: {}, doseTimes: {}, ...participant };
  return serializeSchedule(model, computeSchedule(model, siteAnswers, part), part);
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const WEEKDAYS = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];

/** "2026-11-02" -> { day: "02", month: "Nov", weekday: "Mon", year: "2026" }, without Intl. */
export function isoParts(iso: string) {
  const [y, m, d] = iso.split("-").map(Number);
  return {
    day: String(d).padStart(2, "0"), month: MONTHS[m - 1], year: String(y),
    weekday: WEEKDAYS[new Date(Date.UTC(y, m - 1, d)).getUTCDay()],
  };
}

export const isIsoDate = (value: string) => {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(value) || value.startsWith("0000")) return false;
  const date = new Date(value + "T00:00:00Z");
  return Number.isFinite(date.getTime()) && date.toISOString().slice(0, 10) === value;
};

export function todayIso(): string {
  const now = new Date();
  return `${now.getFullYear()}-${String(now.getMonth() + 1).padStart(2, "0")}-${String(now.getDate()).padStart(2, "0")}`;
}
