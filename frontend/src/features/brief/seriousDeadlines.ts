// The two deadlines of a serious adverse event, in words (backend serious_events.py counts them the same way).
// No runtime imports, so it runs under node --test.

export type SeriousEvent = {
  id: string; happened: string; event?: string | null; by: string; heard: string;
  first: { due: string; reported: string | null }; full: { due: string; reported: string | null };
};
export type Heard = { day: string; time: string };          // DD/MM/YYYY and HH:MM, as typed

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const two = (n: number) => String(n).padStart(2, "0");

/** The protocol's own event for it, by its name. */
export const isSerious = (name?: string | null) => { const text = String(name ?? "").replace(/_/g, " "); return /\bserious adverse\b/i.test(text) || /\bSAEs?\b/.test(text); };

/** "915" -> "9:15", "0915" -> "09:15" while it is typed. */
export function timeAsTyped(text: string): string {
  const digits = text.replace(/\D/g, "").slice(0, 4);
  return digits.length > 2 ? `${digits.slice(0, -2)}:${digits.slice(-2)}` : digits;
}
/** "09:15", or "" while it is not a time. */
export function timeOf(text: string): string {
  const m = /^(\d{1,2}):(\d{2})$/.exec(text.trim());
  return m && Number(m[1]) < 24 && Number(m[2]) < 60 ? `${two(Number(m[1]))}:${m[2]}` : "";
}

/** "28 Dec, 09:15", or "10 Jan 2027" for a day without a time. */
export function dueWords(at: string): string {
  const [, y, m, d, time] = /^(\d{4})-(\d{2})-(\d{2})(?:T(\d{2}:\d{2}))?/.exec(at) ?? [];
  return !y ? "" : time ? `${Number(d)} ${MONTHS[Number(m) - 1]}, ${time}` : `${Number(d)} ${MONTHS[Number(m) - 1]} ${y}`;
}

/** Both deadlines for the day (ISO) and time somebody heard of it; null while one is missing. */
export function deadlinesOf(day: string | null, time: string): { first: string; full: string } | null {
  if (!day || !time) return null;
  const [y, m, d] = day.split("-").map(Number), [h, min] = time.split(":").map(Number);
  const first = new Date(y, m - 1, d, h + 24, min), full = new Date(y, m - 1, d + 14);
  const iso = (x: Date) => `${x.getFullYear()}-${two(x.getMonth() + 1)}-${two(x.getDate())}`;
  return { first: `${iso(first)}T${two(first.getHours())}:${two(first.getMinutes())}`, full: iso(full) };
}

/** What is wrong with the two days, or "". ``now``: "2026-12-27T09:15" on this phone. */
export function seriousProblem(happened: string | null, day: string | null, time: string, now: string): string {
  if (happened && happened > now.slice(0, 10)) return "The day it happened is still to come.";
  if (day && time && `${day}T${time}` > now) return "The time you heard of it is still to come.";
  if (happened && day && happened > day) return "It cannot have happened after you heard of it.";
  return "";
}

export const nowHere = (d: Date) => `${d.getFullYear()}-${two(d.getMonth() + 1)}-${two(d.getDate())}T${two(d.getHours())}:${two(d.getMinutes())}`;
