// Pure logic behind the flow map screens: which control each input needs, validating what staff type, and building
// the participant record. There is no date arithmetic here. The backend follower computes every date.
import type { AskSpec, Entry, FieldSpec, FlowMap, FlowRecord, InputSpec, Occurrence } from "./types";

export type Control = "switch" | "choices" | "number" | "date" | "datetime" | "text";

export const WEEKDAYS = ["mon", "tue", "wed", "thu", "fri", "sat", "sun"] as const;

export function controlFor(valueType?: string | null): Control {
  switch (valueType) {
    case "boolean": return "switch";
    case "choice": return "choices";
    case "number": case "quantity": return "number";
    case "date": return "date";
    case "time": case "instant": return "datetime";
    default: return "text";
  }
}

export function isDate(s: string): boolean {
  if (!/^\d{4}-\d{2}-\d{2}$/.test(s)) return false;
  const [y, m, d] = s.split("-").map(Number);
  const t = new Date(Date.UTC(y, m - 1, d));
  return t.getUTCFullYear() === y && t.getUTCMonth() === m - 1 && t.getUTCDate() === d;
}

export function isDateTime(s: string): boolean {
  const [day, clock] = s.split("T");
  return !!clock && isDate(day) && /^([01]\d|2[0-3]):[0-5]\d$/.test(clock);
}

export type Parsed = { ok: true; value: unknown } | { ok: false; error: string };

/** What staff typed, as the value the record stores. Nothing is filled in or rounded. */
export function parseValue(raw: string, spec: FieldSpec): Parsed {
  const text = raw.trim();
  if (text === "") return { ok: false, error: "required" };
  switch (controlFor(spec.valueType)) {
    case "switch":
      if (text === "yes" || text === "true") return { ok: true, value: true };
      if (text === "no" || text === "false") return { ok: true, value: false };
      return { ok: false, error: "choose yes or no" };
    case "choices":
      return spec.choices && !spec.choices.includes(text)
        ? { ok: false, error: `choose one of ${spec.choices.join(", ")}` } : { ok: true, value: text };
    case "number": {
      const n = Number(text);
      return Number.isFinite(n) ? { ok: true, value: n } : { ok: false, error: "enter a number" };
    }
    case "date":
      return isDate(text) ? { ok: true, value: text } : { ok: false, error: "use YYYY-MM-DD" };
    case "datetime":
      return isDateTime(text) ? { ok: true, value: text } : { ok: false, error: "use YYYY-MM-DDTHH:MM" };
    default:
      return { ok: true, value: text };
  }
}

/** The value fields of an input: its named fields, or one "value" for a plain INPUT-VALUE. */
export function valueFields(spec: InputSpec): [string, FieldSpec][] {
  if (spec.fields && Object.keys(spec.fields).length) return Object.entries(spec.fields);
  if (spec.kind !== "INPUT-EVENT" && spec.valueType)
    return [["value", { valueType: spec.valueType, choices: spec.choices ?? undefined, unit: spec.unit ?? undefined }]];
  return [];
}

/** The first date is required. A date that hours are counted from needs its clock time too. */
export function dateFields(spec: InputSpec): { role: string; required: boolean; withTime: boolean }[] {
  return spec.dates.map((role, i) => ({ role, required: i === 0, withTime: spec.timeDates.includes(role) }));
}

export type Built = { ok: true; entry: Entry } | { ok: false; errors: Record<string, string> };

export function buildEntry(spec: InputSpec, form: Record<string, string>, id: string): Built {
  const errors: Record<string, string> = {};
  const dates: Record<string, string> = {};
  for (const d of dateFields(spec)) {
    const raw = (form[`date:${d.role}`] ?? "").trim();
    if (!raw) { if (d.required) errors[`date:${d.role}`] = "required"; continue; }
    const ok = d.withTime ? isDateTime(raw) : isDate(raw) || isDateTime(raw);
    if (!ok) errors[`date:${d.role}`] = d.withTime ? "this date needs its time: YYYY-MM-DDTHH:MM" : "use YYYY-MM-DD";
    else dates[d.role] = raw;
  }
  const fields: Record<string, unknown> = {};
  for (const [name, fs] of valueFields(spec)) {
    const parsed = parseValue(form[`field:${name}`] ?? "", fs);
    if (parsed.ok) fields[name] = parsed.value; else errors[`field:${name}`] = parsed.error;
  }
  if (Object.keys(errors).length) return { ok: false, errors };
  return { ok: true, entry: { id, input: spec.id, dates, fields } };
}

export type AnswerBuilt = { ok: true; answer: FlowRecord["answers"][number] } | { ok: false; error: string };

/** An answer to an ask: only the listed roles may answer. An ask is never for a date (the checker blocks those). */
export function buildAnswer(ask: AskSpec, raw: string, date: string, role: string): AnswerBuilt {
  if (ask.roles?.length && !ask.roles.includes(role)) return { ok: false, error: `only ${ask.roles.join(", ")} may answer` };
  if (!isDate(date) && !isDateTime(date)) return { ok: false, error: "the answer's date: use YYYY-MM-DD" };
  const spec = ask.answer ?? { valueType: "text" };
  if (controlFor(spec.valueType) === "date" || controlFor(spec.valueType) === "datetime")
    return { ok: false, error: "an ask is for a judgment or a doubt, not a date" };
  const parsed = parseValue(raw, spec);
  return parsed.ok ? { ok: true, answer: { ask: ask.id, value: parsed.value, date, by: role } } : { ok: false, error: parsed.error };
}

export const EMPTY_RECORD: FlowRecord = { entries: [], steps: [], answers: [], bookings: [] };

export function addEntry(record: FlowRecord, entry: Entry): FlowRecord {
  return { ...record, entries: [...record.entries.filter((e) => e.id !== entry.id), entry] };
}

/** A correction keeps the original: a new entry that supersedes it, with a reason. */
export function correctEntry(record: FlowRecord, original: string, entry: Entry, reason: string): FlowRecord {
  return { ...record, entries: [...record.entries, { ...entry, supersedes: original, reason }] };
}

export function setStepStatus(record: FlowRecord, key: string, status: string, date?: string): FlowRecord {
  const steps = record.steps.filter((s) => s.key !== key);
  return { ...record, steps: [...steps, date ? { key, status, date } : { key, status }] };
}

export function addAnswer(record: FlowRecord, answer: FlowRecord["answers"][number]): FlowRecord {
  return { ...record, answers: [...record.answers, answer] };
}

export function setBooking(record: FlowRecord, key: string, date: string): FlowRecord {
  return { ...record, bookings: [...record.bookings.filter((b) => b.key !== key), { key, date }] };
}

/** One tap: the staff member confirms a rule created at runtime. */
export function confirmRule(map: FlowMap, id: string): FlowMap {
  const mark = (items: any[] | undefined) => (items ?? []).map((x) => (x.id === id ? { ...x, confirmed: true } : x));
  return { ...map, arrows: mark(map.arrows), steps: mark(map.steps) };
}

// ── questions ──────────────────────────────────────────────────────────
// Questions are only for doubts: what the protocol does not state (reviewer questions), a calculation that could
// not finish for a participant (clarifications), and anything staff want to raise about a rule. Never a date.

export type Answer = { text: string; by: string; date: string };
export type Answers = Record<string, Answer>;

/** Record an answer; the drawing stage applies it to the map in its next correction (answers.json). */
export function answerQuestion(answers: Answers, id: string, text: string, by: string, date: string):
  { ok: true; answers: Answers } | { ok: false; error: string } {
  const t = text.trim();
  if (!t) return { ok: false, error: "write the answer" };
  if (!isDate(date)) return { ok: false, error: "the answer's date: use YYYY-MM-DD" };
  return { ok: true, answers: { ...answers, [id]: { text: t, by, date } } };
}

/** Staff raise a question about a step (a visit, call, task …): it goes to the reviewer with the map. */
export function raiseQuestion(map: FlowMap, text: string, about: string, raisedBy: string, date: string):
  { ok: true; map: FlowMap } | { ok: false; error: string } {
  const t = text.trim();
  if (!t) return { ok: false, error: "write the question" };
  const existing = (map.questions ?? []) as { id: string }[];
  let n = existing.length + 1;
  while (existing.some((q) => q.id === `S${n}`)) n++;
  return { ok: true, map: { ...map, questions: [...existing, { id: `S${n}`, text: t, about, raisedBy, date }] } };
}

export type QuestionRow = {
  id: string; text: string; kind: "reviewer" | "staff" | "clarification"; about?: string; raisedBy?: string;
  where?: string[]; affects?: boolean; answer?: Answer;
};

/** Every open question in one list: the reviewer's, staff's and the participant's clarifications. */
export function questionRows(map: FlowMap, answers: Answers, result?: { reviewerQuestions?: any[]; clarifications?: any[] }): QuestionRow[] {
  const affects = new Map((result?.reviewerQuestions ?? []).map((q: any) => [q.id, q]));
  const rows: QuestionRow[] = ((map.questions ?? []) as any[]).map((q) => ({
    id: q.id, text: q.text, kind: q.raisedBy ? "staff" : "reviewer", about: q.about, raisedBy: q.raisedBy,
    where: affects.get(q.id)?.where, affects: affects.get(q.id)?.affectsThisSchedule, answer: answers[q.id] ?? q.answer,
  }));
  for (const c of result?.clarifications ?? []) {
    const id = `clarify:${c.about}`;
    rows.push({ id, text: c.question, kind: "clarification", about: c.about, answer: answers[id] });
  }
  return rows;
}

export type Tone = "neutral" | "good" | "due" | "late" | "hold" | "off" | "bad";

export const STATUS: Record<string, { label: string; tone: Tone }> = {
  done: { label: "Done", tone: "good" }, upcoming: { label: "Upcoming", tone: "neutral" },
  due: { label: "Due now", tone: "due" }, overdue: { label: "Overdue", tone: "late" },
  waiting: { label: "Waiting", tone: "hold" }, on_hold: { label: "On hold", tone: "hold" },
  cancelled: { label: "Cancelled", tone: "off" }, substituted: { label: "Replaced", tone: "off" },
  not_applicable: { label: "Not applicable", tone: "off" }, missed: { label: "Missed", tone: "late" },
  not_done: { label: "Not done", tone: "late" }, blocked: { label: "Blocked by a check", tone: "bad" },
  conflict: { label: "Conflict", tone: "bad" }, passed: { label: "Passed", tone: "good" },
  failed: { label: "Failed", tone: "bad" }, inactive: { label: "Not started", tone: "off" },
};

export function statusInfo(status: string): { label: string; tone: Tone } {
  return STATUS[status] ?? { label: status, tone: "neutral" };
}

/** Occurrences by lane, in date order (the follower already sorts them); event and arrow steps go under "Events". */
export function byLane(occurrences: Occurrence[]): { lane: string; items: Occurrence[] }[] {
  const groups = new Map<string, Occurrence[]>();
  for (const o of occurrences) {
    const lane = o.lane ?? "Events and tasks";
    groups.set(lane, [...(groups.get(lane) ?? []), o]);
  }
  return [...groups.entries()].map(([lane, items]) => ({ lane, items }));
}

/** The occurrences staff can record a status for: not done yet and not cancelled. */
export function recordable(occurrences: Occurrence[], step: string): Occurrence[] {
  return occurrences.filter((o) => o.step === step && !["done", "cancelled", "substituted", "not_applicable"].includes(o.status));
}

export function windowText(o: Occurrence): string {
  if (o.allowed?.length) return o.allowed.map(([a, b]) => (a === b ? a : `${a} to ${b}`)).join("; ");
  if (o.windowPending) return `window not stated (${o.windowPending})`;
  if (o.earliest && o.latest && (o.earliest !== o.target || o.latest !== o.target)) return `${o.earliest} to ${o.latest}`;
  return "";
}

/** Questions raised on the review screen that the drawn map does not have yet: they are sent with the save. */
export function raisedSince(drawn: FlowMap, current: FlowMap): Record<string, unknown>[] {
  const known = new Set(((drawn.questions ?? []) as any[]).map((q) => q.id));
  return ((current.questions ?? []) as any[]).filter((q) => q.raisedBy && !known.has(q.id));
}

/** Answers to the drawn map's own questions that it does not carry yet. Redrawing with them lets the AI apply them
 * (questions raised on the review screen are not in the drawn map; their answers are saved with the trial). */
export function unapplied(drawn: FlowMap, answers: Answers): Answers {
  const carried = new Map(((drawn.questions ?? []) as any[]).map((q) => [q.id, q.answer?.text as string | undefined]));
  return Object.fromEntries(Object.entries(answers).filter(([id, a]) => carried.has(id) && carried.get(id) !== a.text));
}
