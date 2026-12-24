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
