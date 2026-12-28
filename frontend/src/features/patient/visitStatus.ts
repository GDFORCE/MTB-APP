import { colors } from "@/src/theme/tokens";
import { today as thisDay } from "../../lib/today.ts";

/** The word and colour a patient sees for one of their visits, on every page (owner, 2026-12-28, no. 319: "upcoming" is
 * "Scheduled" too). Done and Missed are what the study team recorded; a
 * visit is Due from the first day it may take place to the last one, and Overdue after that until they record it. */
export function visitStatus(visit: { status?: string; due?: boolean }): { label: string; color: string } {
  switch (visit.status) {
    case "completed": return { label: "Done", color: colors.accent };
    case "missed": return { label: "Missed", color: colors.destructive };
    case "cancelled": return { label: "Cancelled", color: colors.mutedFg };
    case "overdue": return { label: "Overdue", color: colors.destructive };
    default: return visit.due ? { label: "Due", color: colors.warning } : { label: "Scheduled", color: colors.info };
  }
}

/** How far a patient is. `undated`: visits to come without a date yet. They are not on the list, so the words say that
 * more is coming instead of "1 of 1 visits done". A cancelled visit no longer counts. */
export function journey(visits: { status?: string }[], undated = 0): { pct: number; text: string } {
  const done = visits.filter((v) => v.status === "completed").length;
  const listed = visits.filter((v) => v.status !== "cancelled").length;
  const all = listed + undated;
  const word = (n: number) => (n === 1 ? "visit" : "visits");
  return {
    pct: all ? Math.round((done / all) * 100) : 0,
    text: !all ? "" : undated ? `${done} ${word(done)} done · more to come` : `${done} of ${listed} ${word(listed)} done`,
  };
}

/** Whole days from today (this phone's date) to a visit's day, or null without a day. Counted between calendar days:
 * counting hours from now gave one day too many between midnight and 05:30 in India. */
export function daysUntil(iso?: string | null, today = thisDay()): number | null {
  const day = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso || "");
  if (!day) return null;
  return Math.round((Date.UTC(+day[1], +day[2] - 1, +day[3]) - Date.UTC(today.getFullYear(), today.getMonth(), today.getDate())) / 86_400_000);
}

type Dated = { status?: string; scheduled_date?: string | null; window_end?: string | null };

/** For Home: the visits whose last allowed day has passed (first one first) and the visit that really comes next. */
export function lateAndNext<V extends Dated>(visits: V[]): { late: V[]; next: V | null } {
  const dated = visits.filter((v) => daysUntil(v.scheduled_date) !== null)
    .sort((a, b) => String(a.scheduled_date).localeCompare(String(b.scheduled_date)));
  return {
    late: dated.filter((v) => v.status === "overdue"),
    next: dated.find((v) => v.status === "upcoming" || v.status === "scheduled") ?? null,
  };
}

/** When the next visit is. After its planned day it can still take place until its last allowed day: never "today". */
export function whenNext(visit: Dated, today = thisDay()): { words: string; open: boolean } {
  const days = daysUntil(visit.scheduled_date, today) ?? 0;
  if (days > 1) return { words: `In ${days} days`, open: false };
  if (days >= 0) return { words: days ? "Tomorrow" : "Today", open: false };
  const left = daysUntil(visit.window_end, today);
  const last = /^\d{4}-(\d{2})-(\d{2})/.exec(visit.window_end || "");
  return { words: left === 0 ? "Last day today" : left !== null && left > 0 && last ? `Come by ${+last[2]} ${MONTHS[+last[1] - 1]}` : "Due now", open: true };
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** The days a visit may take place, in a patient's words ("The allowed days were …" once they are over), or "" when
 * there is no choice of days. */
export function visitDays(visit: { status?: string; window_start?: string | null; window_end?: string | null }): string {
  if (["completed", "missed", "cancelled"].includes(visit.status || "")) return "";
  const part = (iso?: string | null) => /^\d{4}-(\d{2})-(\d{2})/.exec(iso || "")?.slice(1).map(Number);
  const from = part(visit.window_start), to = part(visit.window_end);
  const day = ([month, date]: number[]) => `${date} ${MONTHS[month - 1]}`;
  const late = visit.status === "overdue";
  if (!to) return from ? `You can visit from ${day(from)}` : "";
  if (!from) return late ? `The last allowed day was ${day(to)}` : `You can visit until ${day(to)}`;
  if (visit.window_start!.slice(0, 10) === visit.window_end!.slice(0, 10)) return "";
  return `${late ? "The allowed days were" : "You can visit from"} ${from[0] === to[0] && visit.window_start!.slice(0, 4) === visit.window_end!.slice(0, 4) ? from[1] : day(from)} to ${day(to)}`;
}
