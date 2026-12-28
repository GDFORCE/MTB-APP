// The words of the coordinator's page "PIs": who they are and what is shared with each. No React here, so it is tested.
import { studyState } from "../patient/studyState.ts";
import { lateAndNext, type ListVisit } from "./lateAndNext.ts";
import type { FilterTrial } from "./trialFilters.ts";
import { shortDay } from "./weekStrip.ts";

export type PiPatient = {
  id: string; subject_id?: string | null; full_name?: string | null; protocol_id: string; status: string; brief: boolean; /** By the own organization: nothing is planned there. */ archived?: boolean;
  next_visit: ListVisit | null; overdue_visit: ListVisit | null; overdue_count: number;
};
export type MyPi = {
  id: string; name: string; works_here: boolean; designation: string; hospital: string; email: string; phone: string;
  trials: (FilterTrial & { id: string })[]; patients: PiPatient[];
};

/** "4 Jan" stays on one line. */
const dayWords = (day: string, today: string) => shortDay(day, today).replace(/ /g, "\u00a0");
const many = (n: number, word: string) => `${n} ${word}${n === 1 ? "" : "s"}`;

/** "3 PIs · 12 patients" */
export const totals = (pis: MyPi[]) => `${many(pis.length, "PI")} · ${many(pis.reduce((sum, pi) => sum + pi.patients.length, 0), "patient")}`;
/** Under the name: what the person is, and the hospital inside an SMO. */
export const about = (pi: MyPi) => [pi.designation || "Principal Investigator", pi.hospital].filter(Boolean).join(" · ");
/** "2 late visits", "" when nothing is late. */
export function lateWords(pi: MyPi): string {
  const late = pi.patients.reduce((sum, patient) => sum + patient.overdue_count, 0);
  return late ? many(late, "late visit") : "";
}
/** What comes next for a patient: the late visit first, then the next one, else where they stand in the study. */
export function visitWords(patient: PiPatient, today: string): { text: string; late: boolean } {
  const { late, more, next } = lateAndNext(patient);
  if (late) return { late: true, text: [`Late: ${late.name}`, dayWords(late.scheduled_date, today), more && more.replace("overdue", "late")].filter(Boolean).join(" · ") };
  if (next) return { late: false, text: [`Next: ${next.name}`, dayWords(next.scheduled_date, today)].filter(Boolean).join(" · ") };
  const open: Record<string, string> = { no_visits: "No visits yet", active: patient.archived ? "Trial archived" : "No visit planned", last_missed: "Last visit missed", completed: "Study completed" };
  return { late: false, text: open[patient.status] || studyState(patient.status).label };
}
/** The PI's name, a trial, or a patient's number or name. */
export function findPis(pis: MyPi[], query: string): MyPi[] {
  const needle = query.trim().toLowerCase();
  return !needle ? pis : pis.filter((pi) => [pi.name, pi.hospital, ...pi.trials.flatMap((t) => [t.protocol_id, t.title]),
    ...pi.patients.flatMap((p) => [p.subject_id, p.full_name])].some((text) => (text || "").toLowerCase().includes(needle)));
}
export const initialsOf = (name: string) => name.replace(/^(dr|prof|mr|mrs|ms)\.?\s+/i, "").split(/\s+/).filter(Boolean).slice(0, 2).map((word) => word[0]).join("").toUpperCase() || "PI";
