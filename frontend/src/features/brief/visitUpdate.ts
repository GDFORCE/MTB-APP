// The rules behind the visit update sheet (VisitSheet): labels, day counts and what an event saves.
// No runtime imports, so it runs under node --test.
import type { BAgainAnswer, BAgainEvent, BInput, BOutline, BResult } from "./timeline";
import type { ProgramRecord } from "./record";

const DAY = 86400000;
const utc = (iso: string) => Date.parse(`${iso.slice(0, 10)}T00:00:00Z`);
export const daysBetween = (from: string, to: string) => Math.round((utc(to) - utc(from)) / DAY);
export const days = (n: number) => `${n} day${n === 1 ? "" : "s"}`;

export type VisitDates = { date?: string | null; earliest?: string | null; latest?: string | null };

/** How urgent a visit is on `today`: overdue, the last allowed day, due today, only its window is open, or not due yet. */
export function visitTiming(v: VisitDates, today: string): { kind: "overdue" | "last" | "today" | "open" | "future"; label: string; late: number } {
  const close = (v.latest || v.date || "").slice(0, 10);
  if (close && close < today) { const late = daysBetween(close, today); return { kind: "overdue", label: `${days(late)} late`, late }; }
  if (v.latest && close === today) return { kind: "last", label: "Last day today", late: 0 };
  if ((v.date || "").slice(0, 10) === today) return { kind: "today", label: "Today", late: 0 };
  const first = (v.earliest || v.date || "").slice(0, 10);
  if (first > today) return { kind: "future", label: `In ${days(daysBetween(today, (v.date || first).slice(0, 10)))}`, late: 0 };
  return { kind: "open", label: "Window open", late: 0 };
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const dayMonth = (iso: string) => `${+iso.slice(8, 10)} ${MONTHS[+iso.slice(5, 7) - 1]}`;
const full = (iso: string) => `${dayMonth(iso)} ${iso.slice(0, 4)}`;

/** The days the protocol allows for a visit, shown above its date box; "" when it has no date yet. */
export function allowedDates(v: VisitDates): string {
  const first = (v.earliest || "").slice(0, 10), last = (v.latest || "").slice(0, 10), day = (v.date || "").slice(0, 10);
  if (first && last && first === last) return `Allowed date: ${full(first)}`;
  if (first && last) return `Allowed dates: ${first.slice(0, 4) === last.slice(0, 4) ? dayMonth(first) : full(first)} – ${full(last)}`;
  if (first) return `Allowed from ${full(first)}`;
  if (last) return `Allowed until ${full(last)}`;
  return day ? `Planned for ${full(day)}` : "";
}

/** Why a day cannot be saved for a visit: it is still to come. "" for today and before. */
export function stillToCome(day: string, today: string): string {
  return day > today ? `${full(day)} is still to come. Enter the day the visit really took place.` : "";
}

/** An answer typed in the visit sheet; `day` only when staff changed it, else it follows the visit's own date. */
export type AnswerDraft = { value: string; day?: string };

/** The answers typed in the sheet, ready to save with the visit; `incomplete` when one has no date or no real number. */
export function typedAnswers(questions: readonly BInput[], drafts: Readonly<Record<string, AnswerDraft>>, visitDay: string):
  { answers: { input: BInput; value: unknown; date: string }[]; incomplete: boolean } {
  const typed = questions.filter((q) => (drafts[q.id]?.value ?? "").trim());
  const answers = typed.map((q) => {
    const value = drafts[q.id].value.trim();
    return { input: q, value: q.type === "number" ? Number(value) : value, date: q.type === "date" ? value : drafts[q.id].day ?? visitDay };
  });
  return { answers, incomplete: answers.some((a) => !a.date || (a.input.type === "number" && !Number.isFinite(a.value))) };
}

/** The visit the patient may have come for on the day they left: still open, and planned for that day or with that day
 * inside its window. None when a visit is already recorded on that day. `first` (the visit the sheet was opened for)
 * goes before the others, then a visit planned for exactly that day. */
export function visitOnDay(result: Pick<BResult, "visits"> | null | undefined, record: ProgramRecord, day: string,
  first?: { visit?: string; n?: number }): { visit: string; n: number; name: string } | null {
  if (!day || Object.values(record.visits).some((rows) => rows.some((x) => x.date === day))) return null;
  const fits = (result?.visits ?? []).filter((v) => ["planned", "waiting"].includes(v.status)
    && !(record.visits[v.visit] ?? []).some((x) => x.n === (v.n ?? 1))
    && (v.date?.slice(0, 10) === day || (!!v.earliest && !!v.latest && v.earliest.slice(0, 10) <= day && day <= v.latest.slice(0, 10))));
  const v = fits.find((x) => x.visit === first?.visit && (x.n ?? 1) === (first?.n ?? 1)) ?? fits.find((x) => x.date?.slice(0, 10) === day) ?? fits[0];
  return v ? { visit: v.visit, n: v.n ?? 1, name: `${v.name || v.visit}${(v.n ?? 1) > 1 ? ` (${v.n})` : ""}` } : null;
}

/** A line when the day the patient left is before a visit that is recorded as done; null when it is not. */
export function leftTooEarly(result: Pick<BResult, "visits"> | null | undefined, record: ProgramRecord, day: string): string | null {
  const later = Object.entries(record.visits).flatMap(([visit, rows]) => rows.map((x) => ({ visit, ...x })))
    .filter((x) => x.status === "done" && !!day && x.date > day).sort((a, b) => a.date.localeCompare(b.date))[0];
  if (!later) return null;
  const name = result?.visits.find((v) => v.visit === later.visit && (v.n ?? 1) === later.n)?.name || later.visit;
  return `${name} is recorded as done on ${dayMonth(later.date)}, after this day. Check the date.`;
}

/** The brief patient, visit and occurrence in a calendar row's id ("brief:<patient>:<visit>:<n>"); null for other rows. */
export function briefVisitOf(id: string): { patientId: string; visit: string; n: number } | null {
  const m = /^brief:([^:]+):(.+):(\d+)$/.exec(id);
  return m ? { patientId: m[1], visit: m[2], n: Number(m[3]) } : null;
}

/** The protocol's own events for "Withdrawn": the ones named as leaving the study first, all others after them.
 * The names only order the list; staff always see and choose the protocol's event, and none is hidden. */
export function leavingEvents(o: Pick<BOutline, "events">): { likely: string[]; other: string[] } {
  const leaves = /withdr|discontinu|terminat|lost to follow|\bdeath\b|\bdied\b|removal|left the study/i;
  const first = (name: string) => (/withdr/i.test(name) ? 0 : 1);
  const likely = o.events.filter((e) => leaves.test(e.name)).sort((a, b) => first(a.name) - first(b.name)).map((e) => e.id);
  return { likely, other: o.events.map((e) => e.id).filter((id) => !likely.includes(id)) };
}

export type Leaving = "screen_fail" | "withdrawn" | "dropout";
/** What each way of leaving the study means, in plain words: the same everywhere they are offered. */
export const LEAVING: Record<Leaving, { name: string; about: string }> = {
  screen_fail: { name: "Screen failure", about: "The patient did not pass screening" },
  withdrawn: { name: "Withdrawn", about: "The patient chose to leave the study" },
  dropout: { name: "Dropout", about: "The patient stopped coming" },
};

/** The protocol's events for the way the patient left: `fits` are named so, then the other ways of leaving, then every
 * other event. `pick` is filled in only when exactly one fits; otherwise staff choose, or say none of them applies.
 * For a screen failure the other ways of leaving are not listed first: they are different things. */
export function leavingChoices(o: Pick<BOutline, "events">, how: Leaving): { likely: string[]; other: string[]; pick: string } {
  const own = how === "screen_fail" ? /screen(ing)?[ -]?fail|fail(ed|ure)?( of| at)? screening/i : how === "withdrawn" ? /withdr/i : /lost to follow|drop(ped)?[ -]?out|stop(ped|s)? coming/i;
  const { likely, other } = leavingEvents(o);
  const fits = o.events.filter((e) => own.test(e.name)).map((e) => e.id);
  const rest = likely.filter((id) => !fits.includes(id)), others = other.filter((id) => !fits.includes(id));
  return { likely: how === "screen_fail" ? fits : [...fits, ...rest], other: how === "screen_fail" ? [...rest, ...others] : others,
    pick: fits.length === 1 ? fits[0] : "" };
}

/** What logging an event saves: the event itself, then its questions. The date that is the event's own day is that
 * day; any other date keeps its own; empty answers are left out (they are listed as still to enter). */
export function eventEntries(eventId: string, day: string, questions: BInput[], isEventDay: (id: string) => boolean,
  answers: Readonly<Record<string, string>>, toIso: (v: string) => string | null): { id: string; value: unknown; date: string }[] {
  const out: { id: string; value: unknown; date: string }[] = [{ id: eventId, value: day, date: day }];
  for (const q of questions) {
    const given = (answers[q.id] ?? "").trim();
    if (q.type === "date" && isEventDay(q.id)) out.push({ id: q.id, value: day, date: day });
    else if (q.type === "date") { const d = toIso(given); if (d) out.push({ id: q.id, value: d, date: d }); }
    else if (given) out.push({ id: q.id, value: q.type === "number" ? Number(given) : given, date: day });
  }
  return out;
}

/** The weeks of a month for the date picker, Monday first; null for the empty cells. */
export function monthDays(year: number, month: number): (string | null)[] {
  const lead = (new Date(Date.UTC(year, month, 1)).getUTCDay() + 6) % 7;
  const count = new Date(Date.UTC(year, month + 1, 0)).getUTCDate();
  const iso = (d: number) => `${year}-${String(month + 1).padStart(2, "0")}-${String(d).padStart(2, "0")}`;
  return [...Array<null>(lead).fill(null), ...Array.from({ length: count }, (_, i) => iso(i + 1))];
}

// ---- Not eligible: what the protocol allows, before the patient leaves the study (2026-12-27, owner) ----

/** The protocol's own ways to go on after "not eligible" for this patient: `open` can be chosen, `used` were chosen as
 * often as the protocol allows. The answers leave out the one just given. */
export function againChoices(o: Pick<BOutline, "screeningAgain">, record: ProgramRecord, input?: string):
  { open: BAgainEvent[]; used: BAgainEvent[]; answers: BAgainAnswer[] } {
  const events = o.screeningAgain?.events ?? [];
  const times = (e: BAgainEvent) => (record.again ?? []).filter((x) => x.event === e.event).length;
  const usedUp = (e: BAgainEvent) => e.times != null && times(e) >= e.times;
  return { open: events.filter((e) => !usedUp(e)), used: events.filter(usedUp),
    answers: (o.screeningAgain?.answers ?? []).filter((a) => !a.event && (!input || a.input === input)) };
}

/** The protocol's event that says the same as this answer ("rescreen"): its new day is asked before anything is saved. */
export function againByAnswer(o: Pick<BOutline, "screeningAgain">, input: string, value: unknown): string | null {
  return o.screeningAgain?.answers.find((a) => a.event && a.input === input && a.value === value)?.event ?? null;
}

/** The day of the new screening when the protocol gives the number of days, else "" (staff enter it; never a guess). */
export function againDay(e: Pick<BAgainEvent, "afterDays">, failed: string): string {
  return e.afterDays == null || !failed ? "" : new Date(utc(failed) + e.afterDays * DAY).toISOString().slice(0, 10);
}

/** How often the protocol allows it, in words; "" when it does not say. */
export const timesText = (n: number | null) => (n == null ? "" : n === 1 ? "Allowed once" : n === 2 ? "Allowed twice" : `Allowed ${n} times`);

/** The record with the new screening planned on `day`: the protocol's event and its date question. With `from` (the day
 * it was planned for) that one is moved; the server keeps the first screening in both cases. */
export function screenAgain(record: ProgramRecord, e: Pick<BAgainEvent, "event" | "dateInput">, day: string, from?: string): ProgramRecord {
  const base = from ? undoAgain(record, e, from) : record;
  const inputs = { ...base.inputs };
  for (const id of [e.event, e.dateInput]) if (id) inputs[id] = [...(inputs[id] ?? []), { value: day, date: day }];
  return { ...base, inputs };
}

/** The new screening planned on `day` taken out again: the server then puts the first result back. */
export function undoAgain(record: ProgramRecord, e: Pick<BAgainEvent, "event" | "dateInput">, day: string): ProgramRecord {
  const inputs = { ...record.inputs };
  for (const id of [e.event, e.dateInput]) {
    const keep = (id && inputs[id] ? inputs[id] : []).filter((x) => String(x.value).slice(0, 10) !== day);
    if (id && keep.length) inputs[id] = keep; else if (id) delete inputs[id];
  }
  return { ...record, inputs };
}

/** Another answer in the place of the one just given ("retest lab" instead of "not eligible"), on the same day. */
export function answerInstead(record: ProgramRecord, input: string, value: string): ProgramRecord {
  const have = record.inputs[input] ?? [];
  const at = have.reduce((best, e, i) => (best < 0 || (e.date || "") >= (have[best].date || "") ? i : best), -1);
  return { ...record, inputs: { ...record.inputs, [input]: have.map((e, i) => (i === at ? { ...e, value } : e)) } };
}

/** The questions whose answer decides the new screening and that are still open: those that ended the first one, and
 * the event's own (a repeated test's result). Empty when the new screening is decided. */
export function againQuestions(o: Pick<BOutline, "inputs" | "events">, record: ProgramRecord): BInput[] {
  const last = record.again?.[record.again.length - 1];
  if (!last) return [];
  const own = o.events.find((e) => e.id === last.event)?.inputs ?? [];
  const asks = (i: BInput) => i.type === "bool" || i.type === "choice" || !!i.choices?.length;
  return o.inputs.filter((i) => asks(i) && !record.inputs[i.id]?.length
    && (own.includes(i.id) || (last.inputs[i.id] ?? []).some((e) => !last.failed || e.date === last.failed)));
}

/** Does this answer end the study while the patient is still being screened? Then what happens next is asked first. */
export function endsScreening(before: Pick<BResult, "ended"> | null | undefined, after: BResult): boolean {
  return !before?.ended && !after.error && !!after.ended && !!after.endedAtScreening && !after.left && !after.completedOn;
}

/** "Not eligible" when the answer is about that; any other answer that ends the study gets plain words. */
export function endTitle(input: { id: string } | null | undefined, why?: string | null): string {
  return /eligib|criteria|screen/i.test(`${input?.id ?? ""} ${why ?? ""}`) ? "Not eligible" : "This answer ends the study";
}
