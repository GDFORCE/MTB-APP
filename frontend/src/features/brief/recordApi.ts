// The patient-record shapes and small helpers the brief screens share (from the retired schedule-program engine).
import type { ProgramEnrolment, ProgramRecord, ProgramResult } from "./record";

export type ProgramPatient = {
  patient: { id: string; full_name?: string; subject_id?: string; trial_id: string; avatar_initials?: string };
  version: number; revision: number; latest: { version: number; status: string } | null;
  enrolment: Omit<ProgramEnrolment, "version" | "status" | "problem"> | null; record: ProgramRecord;
  schedule: ProgramResult;
};
export type MyProgram = {
  patient: { id: string; full_name?: string; subject_id?: string; trial_id: string };
  protocol: { id?: string | null; title?: string | null }; version: number; schedule: ProgramResult;
};
/** The device's date: a schedule is worked out for the day the person is looking at it. */
/** The day on this phone's calendar (never toISOString: that is the UTC day, yesterday until 5:30 am in India). */
export function deviceToday(d = new Date()): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

export function errorText(e: any, fallback: string): string {
  const detail = e?.response?.data?.detail;
  if (typeof detail === "string") return detail;
  if (detail?.message) return [detail.message, ...(detail.blockers ?? [])].join(" ");
  return fallback;
}
