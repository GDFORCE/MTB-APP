import { colors } from "@/src/theme/tokens";

/** The word and colour a patient sees for one of their visits. Done and Missed are what the study team recorded; a
 * visit is Due from the first day it may take place until they record it. */
export function visitStatus(visit: { status?: string; due?: boolean }): { label: string; color: string } {
  switch (visit.status) {
    case "completed": return { label: "Done", color: colors.accent };
    case "missed": return { label: "Missed", color: colors.destructive };
    case "cancelled": return { label: "Cancelled", color: colors.mutedFg };
    case "overdue": return { label: "Overdue", color: colors.destructive };
    case "upcoming": return { label: "Next", color: colors.warning };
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
export function daysUntil(iso?: string | null, today = new Date()): number | null {
  const day = /^(\d{4})-(\d{2})-(\d{2})/.exec(iso || "");
  if (!day) return null;
  return Math.round((Date.UTC(+day[1], +day[2] - 1, +day[3]) - Date.UTC(today.getFullYear(), today.getMonth(), today.getDate())) / 86_400_000);
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** The days a visit still to come may take place, in a patient's words, or "" when there is no choice of days. */
export function visitDays(visit: { status?: string; window_start?: string | null; window_end?: string | null }): string {
  if (["completed", "missed", "cancelled"].includes(visit.status || "")) return "";
  const part = (iso?: string | null) => /^\d{4}-(\d{2})-(\d{2})/.exec(iso || "")?.slice(1).map(Number);
  const from = part(visit.window_start), to = part(visit.window_end);
  const day = ([month, date]: number[]) => `${date} ${MONTHS[month - 1]}`;
  if (!to) return from ? `You can visit from ${day(from)}` : "";
  if (!from) return `You can visit until ${day(to)}`;
  if (visit.window_start!.slice(0, 10) === visit.window_end!.slice(0, 10)) return "";
  return `You can visit from ${from[0] === to[0] && visit.window_start!.slice(0, 4) === visit.window_end!.slice(0, 4) ? from[1] : day(from)} to ${day(to)}`;
}
