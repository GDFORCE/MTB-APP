// The rules behind the visit update sheet (VisitSheet): labels, day counts and what an event saves.
// No runtime imports, so it runs under node --test.
import type { BInput, BOutline } from "./timeline";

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

/** A note when the day entered is outside the visit's allowed dates; null when it is inside or there are none. */
export function outsideWindow(v: VisitDates, day: string): string | null {
  const first = (v.earliest || v.date || "").slice(0, 10), last = (v.latest || v.date || "").slice(0, 10);
  const dates = v.earliest || v.latest ? "allowed dates" : "planned date";
  if (last && day > last) return `This is ${days(daysBetween(last, day))} after the ${dates}.`;
  if (first && day < first) return `This is ${days(daysBetween(day, first))} before the ${dates}.`;
  return null;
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
