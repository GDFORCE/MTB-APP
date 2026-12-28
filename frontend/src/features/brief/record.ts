// The protocol as code (backend program_routes.py): the shapes the server returns, how a participant's record is
// edited before it is sent, and the patient app's rows. Every date is worked out on the server by the trial's
// approved schedule program; nothing here computes a date. No runtime imports, so it runs under node --test.

export type ProgramEntry = {
  visit: string; n?: number; name?: string; status: string; date?: string | null; earliest?: string | null;
  latest?: string | null; time?: string | null; waiting?: string | null; because?: string; rules?: string[];
  activities?: string[]; tests?: string[];
  /** The simple name for the patient, and what happens at the visit in plain words. */
  plain?: string; what?: string;
  /** Where, as the protocol says: onsite, telephone, home, remote or other. */
  mode?: string | null;
};
export type ProgramResult = {
  asOf: string; visits: ProgramEntry[]; ended?: { date?: string | null; why?: string; rules?: string[] } | null;
  notes?: string[]; error?: string; problems?: string[];
};
export type InputSpec = {
  id: string; name?: string | null; type?: string | null; choices?: string[] | null; unit?: string | null;
  when?: Record<string, unknown> | null; by?: string | null;
  /** Its answer decides which schedule / visits the patient has (a protocol brief input with triggers). */
  drives?: boolean;
};
export type InputEntry = { value: unknown; date: string; time?: string };
export type VisitOccurrence = { n: number; date: string; status: "done" | "missed"; time?: string };
/** How the patient left the study, as the PI or CRC chose it; `event` = the protocol's own event saved with it. */
export type LeftStudy = { how: "screen_fail" | "withdrawn" | "dropout"; date: string; event?: string;
  /** The event's own answers as they were before, so that an undo puts them back exactly. */
  before?: Record<string, InputEntry[]> };
/** A screening the server put aside because the patient is screened again; only the server writes it. */
export type EarlierScreening = { event: string; date: string; failed?: string; inputs: Record<string, InputEntry[]>;
  visits: Record<string, VisitOccurrence[]>; left?: LeftStudy };
export type ProgramRecord = { inputs: Record<string, InputEntry[]>; visits: Record<string, VisitOccurrence[]>; left?: LeftStudy;
  again?: EarlierScreening[] };
export type Setting = { name: string; question?: string; choices?: unknown[] | null; why?: string; rules?: string[]; ask?: string };
export type ReviewState = {
  complete: boolean; readyForUse: boolean; blockers: string[]; warnings: string[];
  tests: { passed: number; of: number; hidden: { passed: number; of: number }; written: number; rejected: number;
           unusable: number; onHold: number };
  failuresLeft: string[]; rulesNotExercised: string[];
  settings: { declared: Setting[]; answers: Record<string, unknown>; unanswered: string[] };
  onHold: { test: string; about?: string; question?: string }[];
  verdicts: { test?: string; verdict?: string; why?: string }[]; ruleBookWrong: unknown[];
  missingFromRuleBook: { text?: string; verified?: boolean }[];
  typical: { id: string; about?: string; result: ProgramResult }[];
};
export type RuleBookSummary = {
  visits: { id: string; name?: string; when: string; forEveryone: boolean; activities: string[]; page?: number | null }[];
  inputs: InputSpec[];
  rules: { id: string; name?: string; text?: string; page?: number | null }[];
  questions: { id?: string; question?: string; why?: string }[];
  excluded: { text?: string; why?: string }[];
  problems: { code?: string; level?: string; message?: string }[];
  counts: Record<string, number>;
  document: { partial?: boolean; note?: string };
  paths?: { id: string; visits: string[]; ending?: string | null }[];
  decisions?: {
    id: string; name: string; at?: string | null;
    options: { id: string; label: string; condition?: string | null; ends: boolean;
               adds: string[]; removes: string[]; keeps: string[]; effects: string[] }[];
  }[];
};

type VisitTreeNode = {
  visit: string;
  children: VisitTreeNode[];
  endings: { id: string; label: string }[];
};

/** Merge only shared visit prefixes. A visit reached after different branches stays on each route. */
export function visitPathTree(paths: NonNullable<RuleBookSummary["paths"]>) {
  const root: VisitTreeNode = { visit: "", children: [], endings: [] };
  for (const path of paths) {
    let parent = root;
    for (const visit of path.visits) {
      let node = parent.children.find((child) => child.visit === visit);
      if (!node) {
        node = { visit, children: [], endings: [] };
        parent.children.push(node);
      }
      parent = node;
    }
    if (path.ending) parent.endings.push({ id: path.id, label: path.ending });
  }
  return root;
}
export type ProgramReview = { state: ReviewState; ruleBook: RuleBookSummary };
export type ProgramEnrolment = {
  version: number; status: string; problem: string | null;
  entryVisits: { id: string; name?: string }[]; startInputs: InputSpec[]; inputs: InputSpec[];
  /** The entry visit is this patient's first visit in the worked-out schedule (protocol brief trials), not entryVisits. */
  entryFromSchedule?: boolean;
  visits: { id: string; name?: string }[];
};

export const EMPTY_RECORD: ProgramRecord = { inputs: {}, visits: {} };

/** The kind of answer an input takes, from the type the rule book gives it (its own words are kept there). */
export function inputKind(spec: InputSpec): "date" | "choice" | "yes_no" | "number" | "text" {
  const type = String(spec.type || "").trim().toLowerCase();
  if (["date", "date_time", "datetime"].includes(type)) return "date";
  if (spec.choices?.length || ["choice", "choices", "select", "option", "options", "category", "categorical"].includes(type)) return "choice";
  if (["yes_no", "yesno", "boolean", "bool"].includes(type)) return "yes_no";
  if (["number", "numeric", "integer", "quantity", "value"].includes(type)) return "number";
  return "text";
}

/** DD/MM/YYYY (what staff type) to YYYY-MM-DD, or null when it is not a real date. */
export function dmyToIso(text: string): string | null {
  const m = /^(\d{1,2})\/(\d{1,2})\/(\d{4})$/.exec(text.trim());
  if (!m) return null;
  const iso = `${m[3]}-${m[2].padStart(2, "0")}-${m[1].padStart(2, "0")}`;
  const d = new Date(`${iso}T00:00:00Z`);
  return !Number.isNaN(d.getTime()) && d.toISOString().slice(0, 10) === iso ? iso : null;
}

/** YYYY-MM-DD as "4 Jan 2027". */
export function short(iso?: string | null): string {
  if (!iso) return "";
  const d = new Date(`${iso.slice(0, 10)}T00:00:00Z`);
  if (Number.isNaN(d.getTime())) return iso;
  return d.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
}

/** A visit that took place (or was missed): a new occurrence, numbered after the last one entered. */
export function addVisit(record: ProgramRecord, visit: string, date: string, status: "done" | "missed", n?: number): ProgramRecord {
  const have = record.visits[visit] ?? [];
  const number = n ?? (have.reduce((m, o) => Math.max(m, o.n), 0) + 1);
  const next = [...have.filter((o) => o.n !== number), { n: number, date, status }].sort((a, b) => a.n - b.n);
  return { ...record, visits: { ...record.visits, [visit]: next } };
}

/** The visit date Add Patient asks for: the patient's own first visit. With `entryFromSchedule` it is the first visit
 * of the worked-out schedule that is on this patient's path, and none until every start question that decides the
 * schedule is answered (several schedules can each start with their own visit). Otherwise the enrolment's list. */
export function entryVisitsFor(enrolment: ProgramEnrolment, record: ProgramRecord, preview: ProgramResult | null):
  { visits: { id: string; name?: string }[]; waitingFor: InputSpec[] } {
  if (!enrolment.entryFromSchedule) return { visits: enrolment.entryVisits, waitingFor: [] };
  const waitingFor = enrolment.startInputs.filter((i) => i.drives && !(record.inputs[i.id]?.length));
  if (waitingFor.length || !preview || preview.error) return { visits: [], waitingFor };
  const first = preview.visits.find((v) => (v.n ?? 1) === 1 && v.status !== "not_applicable" && v.status !== "cancelled");
  return { visits: first ? [{ id: first.visit, name: first.name }] : [], waitingFor };
}

/** Visits recorded at enrolment that the worked-out schedule says are not on this patient's path (another
 * substudy's first visit, entered before the substudy was chosen). */
export function offPathVisits(record: ProgramRecord, preview: ProgramResult | null): string[] {
  if (!preview || preview.error) return [];
  const off = new Set(preview.visits.filter((v) => v.status === "not_applicable").map((v) => v.visit));
  return Object.keys(record.visits).filter((v) => off.has(v));
}

export function removeVisit(record: ProgramRecord, visit: string, n: number): ProgramRecord {
  const left = (record.visits[visit] ?? []).filter((o) => o.n !== n);
  const visits = { ...record.visits };
  if (left.length) visits[visit] = left; else delete visits[visit];
  return { ...record, visits };
}

/** An answer with its day, for people: a date answer is said once, in words ("24 Oct 2026"). */
export function answerText(value: unknown, date?: string | null): string {
  const text = String(value ?? "").replace(/_/g, " ");
  if (!/^\d{4}-\d{2}-\d{2}$/.test(String(value))) return date ? `${text} (${short(date)})` : text;
  return date && date.slice(0, 10) !== value ? `${short(String(value))} (entered ${short(date)})` : short(String(value));
}

/** The one answer given at enrolment: it replaces the earlier one; none takes it out. */
export function setInput(record: ProgramRecord, input: string, answer: { value: unknown; date: string } | null): ProgramRecord {
  const inputs = { ...record.inputs };
  if (answer) inputs[input] = [answer]; else delete inputs[input];
  return { ...record, inputs };
}

/** Something the site enters (a date, a decision, an answer, a value), on the day it happened or was decided. */
export function addInput(record: ProgramRecord, input: string, value: unknown, date: string): ProgramRecord {
  return { ...record, inputs: { ...record.inputs, [input]: [...(record.inputs[input] ?? []), { value, date }] } };
}

/** When an input is asked: `once` (one answer for the whole study), at several `visits` or with each `event` logged
 * (their days, oldest first), or `open` (asked again, but nothing says when). */
export type Asked = { kind: "once" | "visits" | "events" | "open"; days: string[] };

/** The entry the schedule reads: the one with the latest day, and of one day the last saved (as the server does). */
export function currentInput(record: ProgramRecord, input: string): InputEntry | null {
  return (record.inputs[input] ?? []).reduce<InputEntry | null>((best, e) => (!best || (e.date || "") >= (best.date || "") ? e : best), null);
}

/** An answer saved from a question's card, first or changed. It takes the place of the answer it corrects, so a
 * correction to an earlier day counts too; the server reads the latest day, so adding it beside the wrong one had no
 * effect. An answer given at another visit, or with another time the event happened, stays. */
export function changeInput(record: ProgramRecord, input: string, value: unknown, date: string, asked: Asked): ProgramRecord {
  const have = record.inputs[input] ?? [];
  const day = (iso: string) => Date.parse(`${iso.slice(0, 10)}T00:00:00Z`);
  // The visit nearest to a day (the later one when two are as near); the event that happened on or last before it.
  const place = (iso: string) => asked.kind === "events"
    ? Math.max(0, asked.days.filter((d) => d <= iso).length - 1)
    : asked.days.reduce((best, d, i) => (Math.abs(day(d) - day(iso)) <= Math.abs(day(asked.days[best]) - day(iso)) ? i : best), 0);
  const keep = asked.kind === "once" ? []
    : asked.kind === "open" ? have.filter((e) => e.date < date)   // a later day adds an answer, an earlier one corrects
    : have.filter((e) => place(e.date) !== place(date));
  return { ...record, inputs: { ...record.inputs, [input]: [...keep, { value, date }] } };
}

export function removeInput(record: ProgramRecord, input: string, index: number): ProgramRecord {
  const left = (record.inputs[input] ?? []).filter((_, i) => i !== index);
  const inputs = { ...record.inputs };
  if (left.length) inputs[input] = left; else delete inputs[input];
  return { ...record, inputs };
}

type Named = { visits: { id: string; name: string }[]; events: { id: string; name: string }[] };
/** One thing entered for a patient, as "Check the dates entered" lists it. */
export type Entered = { key: string; kind: "visit" | "date" | "answer"; name: string; text: string; remove: (r: ProgramRecord) => ProgramRecord };

const inWords = (id: string) => { const t = id.replace(/_/g, " ").replace(/\b(day|week|month|visit|cycle)(\d)/gi, "$1 $2").trim(); return t.charAt(0).toUpperCase() + t.slice(1); };
const isDay = (v: unknown) => /^\d{4}-\d{2}-\d{2}$/.test(String(v));

/** Everything entered, with the names people know: the visits first, by day, then the dates and the answers. */
export function enteredList(o: Named | null, result: Pick<ProgramResult, "visits"> | null, record: ProgramRecord): Entered[] {
  const visitName = (id: string, n: number) => (result?.visits?.find((v) => v.visit === id && (v.n ?? 1) === n)?.name
    || o?.visits.find((v) => v.id === id)?.name || id) + (n > 1 ? ` (${n})` : "");
  const visits = Object.entries(record.visits).flatMap(([id, rows]) => rows.map((x) => ({ id, ...x }))).sort((a, b) => a.date.localeCompare(b.date))
    .map((x): Entered => ({ key: `${x.id}-${x.n}`, kind: "visit", name: visitName(x.id, x.n), text: `${x.status === "missed" ? "Missed" : "Done"} on ${short(x.date)}`,
      remove: (r) => removeVisit(r, x.id, x.n) }));
  const inputs = Object.entries(record.inputs).flatMap(([id, rows]) => rows.map((e, i): Entered => ({ key: `${id}-${i}`, kind: isDay(e.value) ? "date" : "answer",
    name: o?.events.find((x) => x.id === id)?.name || inWords(id), text: answerText(e.value, e.date), remove: (r) => removeInput(r, id, i) })));
  return [...visits, ...inputs];
}

/** "2 visits, 2 dates and 1 answer". */
export function enteredCount(list: readonly Entered[]): string {
  const parts = (["visit", "date", "answer"] as const).map((kind) => { const n = list.filter((x) => x.kind === kind).length; return n ? `${n} ${kind}${n === 1 ? "" : "s"}` : ""; }).filter(Boolean);
  return parts.length ? parts.join(", ").replace(/, ([^,]*)$/, " and $1") : "Nothing entered yet";
}

/** The patient left (screen failure, withdrew or dropped out), with what the protocol's event asks. */
export function markLeft(record: ProgramRecord, left: LeftStudy, entries: { id: string; value: unknown; date: string }[] = [],
  eventInputs: readonly string[] = []): ProgramRecord {
  // Every question of the event, also one left empty now: it may still be answered before the undo.
  const ids = left.event ? [...new Set([left.event, ...eventInputs, ...entries.map((e) => e.id)])] : [];
  const before = ids.length ? { before: Object.fromEntries(ids.map((id) => [id, record.inputs[id] ?? []])) } : {};
  return { ...entries.reduce((r, e) => addInput(r, e.id, e.value, e.date), record), left: { ...left, ...before } };
}

/** Undo a wrong Screen failure, Withdrawn or Dropout: the event saved with it goes and its questions are as they were
 * before. Records saved before 2026-12-27 do not hold that: there the answers of the same day go. */
export function undoLeft(record: ProgramRecord, eventInputs: readonly string[] = []): ProgramRecord {
  const { left, ...rest } = record;
  if (!left?.event) return rest;
  const inputs = { ...record.inputs };
  for (const [id, was] of Object.entries(left.before ?? {})) if (was.length) inputs[id] = was; else delete inputs[id];
  if (!left.before) for (const id of [left.event, ...eventInputs]) {
    const keep = (inputs[id] ?? []).filter((e) => e.date !== left.date);
    if (keep.length) inputs[id] = keep; else delete inputs[id];
  }
  return { ...rest, inputs };
}

const STATUS_TEXT: Record<string, string> = {
  done: "Done", planned: "Planned", waiting: "Waiting", cancelled: "Cancelled", not_applicable: "Not for this patient",
  missed: "Missed",
};
export function statusText(status: string): string {
  return STATUS_TEXT[status] ?? status;
}

/** When an entry happens, in plain words: its date, its window, or what it waits for. */
export function whenText(e: ProgramEntry): string {
  if (e.date && (e.earliest || e.latest)) return `${short(e.date)} (${short(e.earliest) || "…"} – ${short(e.latest) || "…"})`;
  if (e.date) return short(e.date);
  if (e.earliest || e.latest) return `between ${short(e.earliest) || "…"} and ${short(e.latest) || "…"}`;
  return e.waiting ? `waiting for ${e.waiting}` : "";
}

/** The entries a person reads: this participant's (another route's visits are left out), in date order, undated ones
 * last in the program's order. */
export function scheduleRows(result: ProgramResult | null | undefined): ProgramEntry[] {
  const rows = (result?.visits ?? []).filter((e) => e.status !== "not_applicable");
  const day = (e: ProgramEntry) => e.date || e.earliest || e.latest || "";
  return rows.map((e, i) => ({ e, i }))
    .sort((a, b) => (day(a.e) && day(b.e) ? day(a.e).localeCompare(day(b.e)) || a.i - b.i : day(a.e) ? -1 : day(b.e) ? 1 : a.i - b.i))
    .map(({ e }) => e);
}

export type ProgramPatientInput = {
  patient: { trial_id: string }; protocol?: { id?: string | null } | null; schedule: ProgramResult;
};

/** Visits still to come that have no date yet: they are not listed, but the patient's progress must not read 100%. */
export function undatedVisits(view: ProgramPatientInput): number {
  if (view.schedule.error || view.schedule.ended) return 0;
  return view.schedule.visits.filter((e) => e.status === "waiting" && !e.date && !e.earliest).length;
}

/** The patient app's rows, in the shape its dashboard, calendar and visit screens read from /visits/mine. Only what
 * has a date (or a window): the patient sees a date or nothing, never a guess. Visits cancelled because participation
 * ended are left out: the participant no longer takes part. */
export function programVisitRows(view: ProgramPatientInput) {
  if (view.schedule.error) return [];
  const ended = view.schedule.ended?.date || null;
  let n = 0;
  return scheduleRows(view.schedule).flatMap((e) => {
    const date = e.date || e.earliest || null;
    if (!date) return [];
    if (e.status === "cancelled" && ended && date >= ended) return [];
    const done = e.status === "done";
    // late as on the staff's pages: planned, and its last allowed day has passed without the site recording it
    const late = e.status === "planned" && (e.latest || e.date || view.schedule.asOf) < view.schedule.asOf;
    return [{
      program: true, id: `${e.visit}#${e.n ?? 1}`, trial_id: view.patient.trial_id, visit_number: ++n,
      name: (e.plain || e.name || e.visit) + ((e.n ?? 1) > 1 ? ` (${e.n})` : ""), what: e.what || "",
      status: done ? "completed" : e.status === "cancelled" ? "cancelled" : e.status === "missed" ? "missed" : late ? "overdue" : "scheduled",
      // from the first day it may take place until its last one, while the site has not recorded it
      due: e.status === "planned" && !late && (e.earliest || date) <= view.schedule.asOf,
      scheduled_date: date, target_date: e.date ?? null, window_start: e.earliest ?? null, window_end: e.latest ?? null,
      completed_at: done ? e.date ?? null : null, protocol_id: view.protocol?.id ?? null, phase: null, visit_type: null, mode: e.mode ?? null,
      projected: false, preparation: [] as string[],
      procedures: (e.activities ?? []).map((label) => ({ label })),
    }];
  });
}
