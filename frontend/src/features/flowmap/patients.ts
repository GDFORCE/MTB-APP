// Patients on a flow-map trial (backend/flowmap_patient_routes.py) and the trial-level actions after Add Trial
// (backend/flowmap_trial_routes.py). Every date comes from the server's follower; nothing is worked out here.
import { api } from "@/src/api/client";
import type { KitStage } from "../kit/api";
import type { Answers } from "./model";
import type { CheckResult, FlowMap, FlowRecord, FollowResult, Graph, InputSpec, RequiredInputs, SiteSettings } from "./types";

/** Today on this device, as the day the schedule is worked out for (the server's date may differ near midnight). */
export function deviceToday(): string {
  const d = new Date();
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

export type FlowmapEnrolment = {
  version: number; status: "draft" | "approved"; problem: string | null;
  protocol: { id?: string; title?: string; version?: string }; requiredInputs: RequiredInputs; graph: Graph;
};

export type FlowmapPatientRecord = {
  patient: { id: string; full_name?: string; subject_id?: string; trial_id: string; avatar_initials?: string };
  version: number; revision: number; latest: { version: number; status: string } | null;
  map: FlowMap; graph: Graph | null; requiredInputs: RequiredInputs | null;
  record: FlowRecord & { protocolVersion?: string }; site: SiteSettings; study: { entries: FlowRecord["entries"] };
  schedule: FollowResult;
};

export type MyFlowmap = {
  patient: { id: string; full_name?: string; subject_id?: string; trial_id: string };
  protocol: { id?: string; title?: string }; version: number; graph: Graph | null; schedule: FollowResult;
};

export type FlowmapSummary = {
  status: "active" | "overdue" | "completed" | "no_visits" | "ended";
  next_visit: { id: string; name: string; seq: number; scheduled_date: string; status: string } | null;
};

export async function getEnrolment(trialId: string): Promise<FlowmapEnrolment> {
  return (await api.get(`/trials/${trialId}/flowmap/enrolment`)).data;
}

export async function previewEnrolment(trialId: string, record: FlowRecord, site: SiteSettings): Promise<{ version: number; schedule: FollowResult }> {
  return (await api.post(`/trials/${trialId}/flowmap/preview`, { record, site, asOf: deviceToday() })).data;
}

export async function getPatientFlowmap(patientId: string): Promise<FlowmapPatientRecord> {
  return (await api.get(`/patients/${patientId}/flowmap`, { params: { asOf: deviceToday() } })).data;
}

export async function savePatientFlowmap(patientId: string, record: FlowRecord, site: SiteSettings, revision: number): Promise<FlowmapPatientRecord> {
  return (await api.put(`/patients/${patientId}/flowmap`, { record, site, revision }, { params: { asOf: deviceToday() } })).data;
}

export async function getMyFlowmap(): Promise<MyFlowmap> {
  return (await api.get("/me/flowmap", { params: { asOf: deviceToday() } })).data;
}

export async function patientSummaries(ids: string[]): Promise<Record<string, FlowmapSummary>> {
  if (!ids.length) return {};
  return (await api.post("/flowmap/patients/summary", { ids, asOf: deviceToday() })).data;
}

export async function getStudyRecord(trialId: string): Promise<{ record: { entries: FlowRecord["entries"] }; revision: number; studyInputs: InputSpec[] }> {
  return (await api.get(`/trials/${trialId}/flowmap/study`)).data;
}

export async function saveStudyRecord(trialId: string, record: { entries: FlowRecord["entries"] }, revision: number): Promise<{ record: { entries: FlowRecord["entries"] }; revision: number }> {
  return (await api.put(`/trials/${trialId}/flowmap/study`, { record, revision })).data;
}

export async function confirmRuntimeRule(trialId: string, ruleId: string, version: number): Promise<void> {
  await api.post(`/trials/${trialId}/flowmap/rules/${encodeURIComponent(ruleId)}/confirm`, { version });
}

export async function redrawTrialFlowmap(trialId: string, answers: Answers): Promise<{ job_id: string; stages: KitStage[]; fileSha256: string }> {
  return (await api.post(`/trials/${trialId}/flowmap/redraw`, { answers })).data;
}

export async function approveTrialFlowmap(trialId: string, expectedVersion: number): Promise<{ version: number; status: string; check: CheckResult }> {
  return (await api.post(`/trials/${trialId}/flowmap/approve`, { expectedVersion })).data;
}

export type ReadinessCheck = { id: string; ok: boolean; blocking: boolean; detail: string };

export async function getReadiness(): Promise<{ ready: boolean; checks: ReadinessCheck[]; model: string }> {
  return (await api.get("/flowmap/readiness")).data;
}

/** A server error's message, whether it is a string or an object with a message (and problems). */
export function errorText(e: any, fallback: string): string {
  const detail = e?.response?.data?.detail;
  if (typeof detail === "string" && detail) return detail;
  if (detail && typeof detail.message === "string") return detail.message;
  return fallback;
}
