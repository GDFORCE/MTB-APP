// What the coordinator's Home and its "See all" page list. No React here, so it is tested on its own.
import type { ClinicalDashboardTask, ClinicalDashboardVisit } from "./dashboard";

const OVER = ["completed", "missed", "screen_fail", "withdrawn", "dropout", "cancelled"];
export const isOpen = (visit: { status?: string }) => !OVER.includes(visit.status || "");
const dayOf = (visit: ClinicalDashboardVisit) => (visit.scheduled_date || "").slice(0, 10);

/** Not recorded, and the last day it was allowed has passed. */
export const isLate = (visit: ClinicalDashboardVisit, today: string) =>
  isOpen(visit) && (visit.status === "overdue" || (visit.window_end || visit.scheduled_date || today).slice(0, 10) < today);

/** The open visits, today's first and then the next ones; a recorded visit is not here any more. */
export function nextVisits(today: ClinicalDashboardVisit[], upcoming: ClinicalDashboardVisit[], shown = 4): ClinicalDashboardVisit[] {
  const seen = new Set<string>();
  return [...today, ...[...upcoming].sort((a, b) => dayOf(a).localeCompare(dayOf(b)))]
    .filter((visit) => isOpen(visit) && !seen.has(visit.id) && !!seen.add(visit.id)).slice(0, shown);
}

/** "See all": what is still to do (late first, then by day) and what was recorded (the newest first). */
export function visitLists(visits: ClinicalDashboardVisit[], today: string) {
  const open = visits.filter(isOpen).sort((a, b) =>
    Number(isLate(b, today)) - Number(isLate(a, today)) || dayOf(a).localeCompare(dayOf(b)));
  const done = visits.filter((visit) => !isOpen(visit) && visit.status !== "cancelled").sort((a, b) => dayOf(b).localeCompare(dayOf(a)));
  return { open, done };
}

/** What a result that ends the study also does; "" for the others. */
export function endsStudy(status: string | null | undefined): string {
  const as = { withdrawn: "withdrawn", dropout: "a dropout", screen_fail: "a screen failure" }[status || ""];
  return as ? `All later visits are cancelled and the patient is counted as ${as}.` : "";
}
