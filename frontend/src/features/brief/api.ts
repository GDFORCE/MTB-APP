// Calls to the protocol-brief routes (backend/brief_routes.py). A patient's record and schedule have the same shapes as
// the schedule program's, so the program's forms, schedule list and patient-app rows are reused for brief trials.
import { Platform } from "react-native";
import { api } from "@/src/api/client";
import { deviceToday, type MyProgram, type ProgramPatient } from "@/src/features/brief/recordApi";
import type { ProgramEnrolment, ProgramRecord, ProgramResult } from "@/src/features/brief/record";
import type { BOutline } from "./timeline";
import { briefJobStopped } from "./versionWords";

export type BriefQuestion = {
  id: string; question: string; issue?: string; allow_custom: boolean;
  options: { index: number; text: string; recommended: boolean }[];
  side_a: { pages: number[]; summary: string; protocol_text: string } | null;
  side_b: { pages: number[]; summary: string; protocol_text: string } | null;
};
/** What could not be read clearly in the uploaded file (job status "confirm"). */
export type BriefConfirm = { protocolId: string; sponsor: string; version: string; versionDate: string;
  ask: string[]; dateSays: string; dateOptions: string[] };
export type BriefProtocol = { protocolId: string; sponsor: string; version: string; versionDate: string; none: string[] };
/** This protocol is saved already ("match"), or another version of it is ("different"). The version is the uploaded file's. */
export type BriefMatch = { protocolId: string; title?: string; version: string; versionDate: string;
  different?: { what: string; yours: string; saved: string }[] };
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
export type BriefView = {
  ready: boolean; fileSha256: string;
  protocol: { id: string; title: string; version?: string | null; versionDate?: string | null; sponsor?: string | null; design?: string | null; max_duration_weeks?: number | null };
  timeConvention: { anchor_visit: string; day_zero_exists: boolean; week_to_day: string; target_date: string; targets_from: string };
  schedules: { id: string; name: string; who: string; selected_by: string | null }[];
  periods: { id: string; name: string; from_visit: string; to_visit: string }[];
  visits: BriefVisit[];
  activities: { activity: string; variant: string | null; visits: string[]; condition: string | null }[];
  inputs: BriefInput[]; events: BriefEvent[]; decisions: BriefDecision[];
  conflicts: { id: string; question: string; assumption: string; needs_human: boolean; answer: string | null }[];
  dropped: { id: string; reason: string }[];
  /** The protocol's own words behind a visit or event, by its id. */
  words?: Record<string, { page: number; text: string; table?: boolean }[]>;
  /** Where the protocol says two things, and what the schedule uses. */
  differences?: BriefDifference[];
  /** null: the protocol was read, but the schedule itself was never written. */
  template: { written: boolean } | null;
};
export type BriefDifference = { id: string; title: string; sides: { text: string; pages: number[] }[]; used: string };
/** Simple visit names for patients, by visit id. */
export type VisitWords = Record<string, { name: string; what: string }>;
export type ScheduleChanges = { trial: string; version: number; before: number; saved: boolean; patients: string; /** The reader is a PI who has not confirmed this version yet. */ confirm?: boolean;
  rows: { kind: "changed" | "added" | "removed"; name: string; text: string }[] };
/** One step of the analysis as the Add Trial screen shows it. */
export type BriefStage = { id: string; label: string; status: "wait" | "run" | "done"; detail: string };
export type BriefJob = {
  job_id: string; status: "running" | "confirm" | "match" | "different" | "questions" | "done" | "failed"; stages: BriefStage[]; file_name: string;
  fileSha256: string; questions?: BriefQuestion[]; /** Questions answered already, with the answers given. */ asked?: (BriefQuestion & { answer: BriefAnswer })[]; confirm?: BriefConfirm; match?: BriefMatch; /** Copied from a saved schedule. */ fromSaved?: boolean; result?: BriefView; error?: { code: string; message: string };
};
export type SavedBrief = {
  version: number; status: "ready" | "template_missing"; fileSha256: string; savedAt: string; view: BriefView;
  /** Who approved this version by saving it, and when. */
  approved?: { name: string; at: string };
  /** A schedule from before approvals: only who saved it. */
  saved?: { name: string; at: string };
  /** false when the trial is only shared with the reader (view only). */
  canEdit?: boolean;
  /** A schedule that was never written can be finished only by the person who uploaded the protocol. */
  canFinish?: boolean;
  /** The sponsor whose trial this is, when only they change its schedule. */
  onlyChangedBy?: string;
  visitWords?: VisitWords;
};
export type BriefAnswer = { option?: number; text?: string };
export type BriefEnrolment = ProgramEnrolment & { brief?: BOutline | null; blinded?: boolean };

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
    if (job.status === "failed") throw new BriefAnalysisError(job.error?.message || "The protocol could not be read.", job.error?.code || "internal");
    if (briefJobStopped(job)) return job;
    await new Promise((resolve) => setTimeout(resolve, intervalMs));
  }
}

export async function answerBriefQuestions(jobId: string, answers: Record<string, BriefAnswer>): Promise<BriefJob> {
  return (await api.post(`/brief/jobs/${jobId}/answers`, { answers }, { timeout: 120000 })).data;
}

/** A reading that stopped goes on where it stopped; one that still runs (the connection was lost) is only followed. Paid: only on a press. */
export async function readBriefAgain(jobId: string): Promise<BriefJob> {
  const now = await getBriefJob(jobId);
  return now.status === "failed" ? (await api.post(`/brief/jobs/${jobId}/again`)).data : now;
}

export async function confirmBriefProtocol(jobId: string, protocol: BriefProtocol): Promise<BriefJob> {
  return (await api.post(`/brief/jobs/${jobId}/protocol`, protocol)).data;
}

export async function chooseSavedSchedule(jobId: string, choice: "saved" | "again" | "read"): Promise<BriefJob> {
  return (await api.post(`/brief/jobs/${jobId}/choice`, { choice }, { timeout: 120000 })).data;
}

/** Finish a schedule that was never written. It starts a paid reading: only ever on a press. */
export async function finishSchedule(jobId: string): Promise<BriefJob> {
  return (await api.post(`/brief/jobs/${jobId}/template`)).data;
}

export async function finishScheduleOfFile(sha: string): Promise<BriefJob> {
  return (await api.post(`/brief/analyses/${sha}/template`)).data;
}

/** Only from the button "Approve and save": who presses it approves the schedule by name. */
export async function saveTrialBrief(trialId: string, fileSha256: string, expectedVersion: number): Promise<SavedBrief> {
  return (await api.put(`/trials/${trialId}/brief`, { fileSha256, expectedVersion, approved: true })).data;
}

export async function getTrialBrief(trialId: string): Promise<SavedBrief> {
  return (await api.get(`/trials/${trialId}/brief`)).data;
}

/** What the newest version changed, or what `file` (a reading not saved yet) would change. */
export async function getScheduleChanges(trialId: string, file?: string): Promise<ScheduleChanges> {
  return (await api.get(`/trials/${trialId}/brief/changes`, { params: file ? { file } : {} })).data;
}

export async function confirmSchedule(trialId: string, version: number): Promise<void> {
  await api.post(`/trials/${trialId}/brief/confirm`, { version });
}

export async function saveVisitWords(trialId: string, body: { visit: string; name: string; what: string }): Promise<VisitWords> {
  return (await api.put(`/trials/${trialId}/visit-words`, body)).data.visitWords;
}

export async function getBriefEnrolment(trialId: string): Promise<BriefEnrolment> {
  return (await api.get(`/trials/${trialId}/brief/enrolment`)).data;
}

/** `patientId`: whose record it is; in a blinded trial the server adds the group, which the page does not have. */
export async function previewBrief(trialId: string, record: ProgramRecord, patientId?: string): Promise<{ version: number; schedule: ProgramResult }> {
  return (await api.post(`/trials/${trialId}/brief/preview`, { record, asOf: deviceToday(), patientId })).data;
}

export async function getPatientBrief(patientId: string): Promise<ProgramPatient & { brief?: BOutline | null }> {
  return (await api.get(`/patients/${patientId}/brief`, { params: { asOf: deviceToday() } })).data;
}

/** `reason`: why something saved is changed, outside its days or missed; "" first, then the words (useReason). */
export async function savePatientBrief(patientId: string, record: ProgramRecord, revision: number, reason: string): Promise<ProgramPatient & { brief?: BOutline | null }> {
  return (await api.put(`/patients/${patientId}/brief`, { record, revision, reason }, { params: { asOf: deviceToday() } })).data;
}

export async function getMyBrief(): Promise<MyProgram> {
  return (await api.get("/me/brief", { params: { asOf: deviceToday() } })).data;
}

/** A protocol read for Add Trial but not saved as a trial yet (kept per user on the server until saved or discarded). */
export type TrialDraft = {
  fileSha256: string; jobId: string | null; fileName: string; title: string; protocolId: string;
  status: "questions" | "done" | string; details: Record<string, any> | null; source: string | null; updatedAt: string;
  /** The trial already made from it that still waits for its schedule. */
  trialId?: string | null;
  /** The PIs and coordinators chosen for it (hospital and SMO administrators). */
  team?: string[];
  /** Picked or typed under the open questions, and not sent yet. */
  answers?: Record<string, BriefAnswer>;
};

export async function listTrialDrafts(): Promise<TrialDraft[]> {
  return (await api.get("/brief/drafts")).data?.drafts ?? [];
}

export async function updateTrialDraft(sha: string, body: { details?: Record<string, any>; protocolId?: string; source?: string; trialId?: string; team?: string[]; answers?: Record<string, BriefAnswer> }): Promise<void> {
  await api.put(`/brief/drafts/${sha}`, body);
}

export async function discardTrialDraft(sha: string): Promise<void> {
  await api.delete(`/brief/drafts/${sha}`);
}

export async function getBriefJob(jobId: string): Promise<BriefJob> {
  return (await api.get(`/brief/jobs/${jobId}`)).data;
}
