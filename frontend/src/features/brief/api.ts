// Calls to the protocol-brief routes (backend/brief_routes.py). A patient's record and schedule have the same shapes as
// the schedule program's, so the program's forms, schedule list and patient-app rows are reused for brief trials.
import { Platform } from "react-native";
import { api } from "@/src/api/client";
import { deviceToday, type MyProgram, type ProgramPatient } from "@/src/features/brief/recordApi";
import type { ProgramEnrolment, ProgramRecord, ProgramResult } from "@/src/features/brief/record";
import type { BOutline } from "./timeline";

export type BriefQuestion = {
  id: string; question: string; issue?: string; allow_custom: boolean;
  options: { index: number; text: string; recommended: boolean }[];
  side_a: { pages: number[]; summary: string; protocol_text: string } | null;
  side_b: { pages: number[]; summary: string; protocol_text: string } | null;
};
export type BriefVisit = {
  id: string; name: string; period: string; week: string | null; day: number | null; day_from: number | null;
  day_to: number | null; window_before: number | null; window_after: number | null; mode: string; note: string | null;
  pages: number[];
};
export type BriefInput = { id: string; type: string; stage: string; choices: string[] | null; triggers: string[]; note: string | null };
export type BriefEvent = {
  id: string; name: string; trigger: string; changes_dates: boolean; effects: { case: string; effect: string }[]; pages: number[];
};
export type BriefDecision = { id: string; what: string; at: string; values: string[]; changes_dates: boolean; effect: string };
/** The template check: every protocol rule must take effect for some example patient and be shown at every visit it
 * concerns. Informational: it never blocks using the template. */
export type RuleCheck = { passed: boolean | null; report: string[];
  rules: { total?: number; acting?: number; notActing?: string[]; atVisits?: number; unshown?: Record<string, string[]>;
    /** Where the template follows the text over the brief's JSON, each with its protocol quote (2026-12-09). */
    disagreements?: BriefDisagreement[];
    /** Logic the brief's JSON fields could not hold, kept in full (records' `more`). */
    more?: { kind: string; id: string; what?: string | null; text?: string | null; pages?: number[] }[] } };
export type BriefDisagreement = { item?: string | null; json_says?: unknown; text_says?: unknown; page?: number | string | null;
  quote?: string | null; used?: string | null; quote_found?: boolean | null };
export type TemplateMetadata = { notes?: string | null; check?: RuleCheck };
export type BriefView = {
  ready: boolean; fileSha256: string; warnings: string[];
  protocol: { id: string; title: string; version?: string | null; sponsor?: string | null; design?: string | null; max_duration_weeks?: number | null };
  timeConvention: { anchor_visit: string; day_zero_exists: boolean; week_to_day: string; target_date: string; targets_from: string };
  schedules: { id: string; name: string; who: string; selected_by: string | null }[];
  periods: { id: string; name: string; from_visit: string; to_visit: string }[];
  visits: BriefVisit[];
  activities: { activity: string; variant: string | null; visits: string[]; condition: string | null }[];
  inputs: BriefInput[]; events: BriefEvent[]; decisions: BriefDecision[];
  conflicts: { id: string; question: string; assumption: string; needs_human: boolean; answer: string | null }[];
  dropped: { id: string; reason: string }[];
  report: string; openErrors: number; template: TemplateMetadata | null; cost?: number | null;
};
/** One step of the analysis as the Add Trial screen shows it. */
export type BriefStage = { id: string; label: string; status: "wait" | "run" | "done"; detail: string };
export type BriefJob = {
  job_id: string; status: "running" | "questions" | "done" | "failed"; stages: BriefStage[]; file_name: string;
  fileSha256: string; questions?: BriefQuestion[]; result?: BriefView; error?: { code: string; message: string };
};
export type SavedBrief = {
  version: number; status: "ready" | "template_missing"; fileSha256: string; savedAt: string; view: BriefView;
  briefMd: string; template: TemplateMetadata | null;
  /** false when the trial is only shared with the reader (view only). */
  canEdit?: boolean;
};
export type BriefAnswer = { option?: number; text?: string };
export type BriefEnrolment = ProgramEnrolment & { brief?: BOutline | null };

export class BriefAnalysisError extends Error {
  constructor(message: string, readonly code: string) { super(message); }
}

export async function getBriefReadiness(): Promise<{ ready: boolean; checks: { id: string; ok: boolean; blocking: boolean; detail: string }[] }> {
  return (await api.get("/brief/readiness")).data;
}

export async function startBriefAnalysis(asset: any, expectedProtocolId: string): Promise<BriefJob> {
  const form = new FormData();
  if (expectedProtocolId) form.append("expected_protocol_id", expectedProtocolId);
  if (Platform.OS === "web") {
    const file = asset.file || await (await fetch(asset.uri)).blob();
    form.append("file", file, asset.name || "protocol.pdf");
  } else {
    form.append("file", { uri: asset.uri, name: asset.name || "protocol.pdf", type: asset.mimeType || "application/pdf" } as any);
  }
  return (await api.post("/brief/analyze", form, { timeout: 120000 })).data;
}

/** Poll until the job needs answers, is done or failed. A real run takes many minutes; dropped connections are retried. */
export async function waitForBriefJob(jobId: string, onUpdate?: (job: BriefJob) => void, intervalMs = 3000): Promise<BriefJob> {
  let misses = 0;
  for (;;) {
    let job: BriefJob;
    try {
      job = (await api.get(`/brief/jobs/${jobId}`)).data;
      misses = 0;
    } catch (e: any) {
      const status = e?.response?.status;
      if ((status && status < 500) || ++misses > 20) throw e;
      await new Promise((resolve) => setTimeout(resolve, intervalMs * 2));
      continue;
    }
    onUpdate?.(job);
    if (job.status === "failed") throw new BriefAnalysisError(job.error?.message || "The protocol brief could not be built.", job.error?.code || "internal");
    if (job.status === "questions" || (job.status === "done" && job.result)) return job;
    await new Promise((resolve) => setTimeout(resolve, intervalMs));
  }
}

export async function answerBriefQuestions(jobId: string, answers: Record<string, BriefAnswer>): Promise<BriefJob> {
  return (await api.post(`/brief/jobs/${jobId}/answers`, { answers }, { timeout: 120000 })).data;
}

export async function rewriteTemplate(jobId: string): Promise<BriefJob> {
  return (await api.post(`/brief/jobs/${jobId}/template`)).data;
}

export async function rewriteTemplateForFile(sha: string): Promise<BriefJob> {
  return (await api.post(`/brief/analyses/${sha}/template`)).data;
}

export async function saveTrialBrief(trialId: string, fileSha256: string, expectedVersion: number): Promise<SavedBrief> {
  return (await api.put(`/trials/${trialId}/brief`, { fileSha256, expectedVersion })).data;
}

export async function getTrialBrief(trialId: string): Promise<SavedBrief> {
  return (await api.get(`/trials/${trialId}/brief`)).data;
}

export async function getBriefEnrolment(trialId: string): Promise<BriefEnrolment> {
  return (await api.get(`/trials/${trialId}/brief/enrolment`)).data;
}

export async function previewBrief(trialId: string, record: ProgramRecord): Promise<{ version: number; schedule: ProgramResult }> {
  return (await api.post(`/trials/${trialId}/brief/preview`, { record, asOf: deviceToday() })).data;
}

export async function getPatientBrief(patientId: string): Promise<ProgramPatient & { brief?: BOutline | null }> {
  return (await api.get(`/patients/${patientId}/brief`, { params: { asOf: deviceToday() } })).data;
}

export async function savePatientBrief(patientId: string, record: ProgramRecord, revision: number): Promise<ProgramPatient & { brief?: BOutline | null }> {
  return (await api.put(`/patients/${patientId}/brief`, { record, revision }, { params: { asOf: deviceToday() } })).data;
}

export async function getMyBrief(): Promise<MyProgram> {
  return (await api.get("/me/brief", { params: { asOf: deviceToday() } })).data;
}

/** A protocol read for Add Trial but not saved as a trial yet (kept per user on the server until saved or discarded). */
export type TrialDraft = {
  fileSha256: string; jobId: string | null; fileName: string; title: string; protocolId: string;
  status: "questions" | "done" | string; details: Record<string, any> | null; source: string | null; updatedAt: string;
};

export async function listTrialDrafts(): Promise<TrialDraft[]> {
  return (await api.get("/brief/drafts")).data?.drafts ?? [];
}

export async function updateTrialDraft(sha: string, body: { details?: Record<string, any>; protocolId?: string; source?: string }): Promise<void> {
  await api.put(`/brief/drafts/${sha}`, body);
}

export async function discardTrialDraft(sha: string): Promise<void> {
  await api.delete(`/brief/drafts/${sha}`);
}

export async function getBriefJob(jobId: string): Promise<BriefJob> {
  return (await api.get(`/brief/jobs/${jobId}`)).data;
}
