// Calls to the protocol-as-code routes (backend/program_routes.py).
import { Platform } from "react-native";
import { api } from "@/src/api/client";
import type { KitStage } from "../kit/api";
import type { ProgramEnrolment, ProgramRecord, ProgramResult, ProgramReview, ReviewState, RuleBookSummary } from "./model";

export type ProgramAnalysis = ProgramReview & {
  fileSha256: string; fileName: string; warnings: string[]; details: { protocol_number: string; title: string };
};
export type ProgramJob = {
  job_id: string; status: "running" | "done" | "failed"; stages: KitStage[]; result?: ProgramAnalysis;
  error?: { code: string; message: string };
};
export type SavedProgram = {
  state: ReviewState; ruleBook: RuleBookSummary; version: number; status: "draft" | "approved";
  answers: Record<string, unknown>; fileSha256?: string; savedAt?: string; approvedAt?: string | null;
};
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
export type ProgramReadiness = {
  ready: boolean; checks: { id: string; ok: boolean; blocking: boolean; detail: string }[]; model: string;
  engine: "brief" | "program" | "flowmap";
};

export class ProgramAnalysisError extends Error {
  constructor(message: string, readonly code: string) { super(message); }
}

/** The device's date: a schedule is worked out for the day the person is looking at it. */
export function deviceToday(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

export async function getProgramReadiness(): Promise<ProgramReadiness> {
  return (await api.get("/program/readiness")).data;
}

export async function startProgramAnalysis(asset: any, expectedProtocolId: string): Promise<{ job_id: string; stages: KitStage[]; fileSha256: string }> {
  const form = new FormData();
  if (expectedProtocolId) form.append("expected_protocol_id", expectedProtocolId);
  if (Platform.OS === "web") {
    const file = asset.file || await (await fetch(asset.uri)).blob();
    form.append("file", file, asset.name || "protocol.pdf");
  } else {
    form.append("file", { uri: asset.uri, name: asset.name || "protocol.pdf", type: asset.mimeType || "application/pdf" } as any);
  }
  return (await api.post("/program/analyze", form, { timeout: 120000 })).data;
}

/** Poll a job until it finishes. A real run takes many minutes, so a dropped connection or a busy server is retried
 * (up to 20 times in a row): the job keeps running on the server either way. */
export async function waitForProgramJob(jobId: string, onUpdate: (job: ProgramJob) => void, intervalMs = 3000): Promise<ProgramAnalysis> {
  let misses = 0;
  for (;;) {
    let job: ProgramJob;
    try {
      job = (await api.get(`/program/jobs/${jobId}`)).data;
      misses = 0;
    } catch (e: any) {
      const status = e?.response?.status;
      if ((status && status < 500) || ++misses > 20) throw e;
      await new Promise((resolve) => setTimeout(resolve, intervalMs * 2));
      continue;
    }
    onUpdate(job);
    if (job.status === "done" && job.result) return job.result;
    if (job.status === "failed") throw new ProgramAnalysisError(job.error?.message || "The schedule program could not be built.", job.error?.code || "internal");
    await new Promise((resolve) => setTimeout(resolve, intervalMs));
  }
}

export async function saveTrialProgram(trialId: string, body: {
  fileSha256: string; action: "draft" | "approve"; answers: Record<string, unknown>; expectedVersion: number;
}): Promise<SavedProgram> {
  return (await api.put(`/trials/${trialId}/program`, body)).data;
}

export async function getTrialProgram(trialId: string): Promise<SavedProgram> {
  return (await api.get(`/trials/${trialId}/program`)).data;
}

export async function getAnalyzedRuleBook(sha: string): Promise<RuleBookSummary> {
  return (await api.get(`/program/analyses/${sha}/rule-book`)).data;
}

export async function answerTrialProgram(trialId: string, answers: Record<string, unknown>, expectedVersion: number): Promise<SavedProgram> {
  return (await api.post(`/trials/${trialId}/program/answers`, { answers, expectedVersion })).data;
}

export async function approveTrialProgram(trialId: string, expectedVersion: number): Promise<SavedProgram> {
  return (await api.post(`/trials/${trialId}/program/approve`, { expectedVersion })).data;
}

export async function getProgramEnrolment(trialId: string): Promise<ProgramEnrolment> {
  return (await api.get(`/trials/${trialId}/program/enrolment`)).data;
}

export async function previewProgram(trialId: string, record: ProgramRecord): Promise<{ version: number; schedule: ProgramResult }> {
  return (await api.post(`/trials/${trialId}/program/preview`, { record, asOf: deviceToday() })).data;
}

export async function getPatientProgram(patientId: string): Promise<ProgramPatient> {
  return (await api.get(`/patients/${patientId}/program`, { params: { asOf: deviceToday() } })).data;
}

export async function savePatientProgram(patientId: string, record: ProgramRecord, revision: number): Promise<ProgramPatient> {
  return (await api.put(`/patients/${patientId}/program`, { record, revision }, { params: { asOf: deviceToday() } })).data;
}

export async function getMyProgram(): Promise<MyProgram> {
  return (await api.get("/me/program", { params: { asOf: deviceToday() } })).data;
}

/** A server message that is safe to show, or the fallback. */
export function errorText(e: any, fallback: string): string {
  const detail = e?.response?.data?.detail;
  if (typeof detail === "string") return detail;
  if (detail?.message) return [detail.message, ...(detail.blockers ?? [])].join(" ");
  return fallback;
}
