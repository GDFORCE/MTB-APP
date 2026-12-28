// The patient-record shapes and small helpers the brief screens share (from the retired schedule-program engine).
import { today } from "@/src/lib/today";
import type { Reason } from "./reasons";
import type { ProgramEnrolment, ProgramRecord, ProgramResult } from "./record";

export type ProgramPatient = {
  patient: { id: string; full_name?: string; subject_id?: string; trial_id: string; avatar_initials?: string };
  version: number; revision: number; latest: { version: number; status: string } | null;
  enrolment: Omit<ProgramEnrolment, "version" | "status" | "problem"> | null; record: ProgramRecord;
  schedule: ProgramResult;
  /** The PI this patient is seen by; sent to a coordinator only. */
  pi?: string;
  /** Why visits were changed, late or missed; only the patient's PI and CRC get them. */
  reasons?: Reason[];
  /** A blinded trial: the treatment group is not in this record. */
  blinded?: { entered: boolean; opened: { name: string; at: string }[] } | null;
};
export type MyProgram = {
  patient: { id: string; full_name?: string; subject_id?: string; trial_id: string };
  protocol: { id?: string | null; title?: string | null }; version: number; schedule: ProgramResult;
};
/** The day on this phone's calendar (never toISOString: that is the UTC day, yesterday until 5:30 am in India). */
export function deviceToday(d = today()): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/** Somebody else saved this patient first: the newest record has to be read before saving again. */
export const changedMeanwhile = (e: any) => e?.response?.status === 409 && /^Someone else saved/.test(String(e?.response?.data?.detail ?? ""));
/** Said when that newest record is already on screen. */
export const LOADED_NEW = "Somebody else changed this record. We loaded the new one: check it, then save again.";

export function errorText(e: any, fallback: string): string {
  const detail = e?.response?.data?.detail;
  if (typeof detail === "string") return detail;
  if (detail?.message) return [detail.message, ...(detail.blockers ?? [])].join(" ");
  return fallback;
}
