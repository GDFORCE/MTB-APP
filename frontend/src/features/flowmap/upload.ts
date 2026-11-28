// Add Trial with the flow map (backend/flowmap_trial_routes.py). Used only when the server says the upload uses the
// flow map (FLOWMAP_UPLOAD=1); otherwise Add Trial uses kit's upload exactly as before.
import { Platform } from "react-native";
import { api } from "@/src/api/client";
import type { KitStage } from "../kit/api";
import type { Answers } from "./model";
import type { CheckResult, FlowMap } from "./types";

export type FlowmapAnalysis = {
  fileSha256: string; fileName: string; map: FlowMap; check: CheckResult;
  details: { protocol_number: string; title: string }; warnings: string[];
};
export type FlowmapJob = {
  job_id: string; status: "running" | "done" | "failed"; stages: KitStage[]; result?: FlowmapAnalysis;
  error?: { code: string; message: string };
};
export type SavedFlowmap = FlowmapAnalysis & {
  version: number; status: "draft" | "approved"; answers: Answers; savedAt?: string; approvedAt?: string | null;
};

export class FlowmapAnalysisError extends Error {
  constructor(message: string, readonly code: string) { super(message); }
}

/** Whether Add Trial's upload builds a flow map (true) or a kit model (false). */
export async function getUploadMode(): Promise<boolean> {
  return !!(await api.get("/flowmap/upload-mode")).data?.flowmap;
}

export async function startFlowmapAnalysis(asset: any, expectedProtocolId: string): Promise<{ job_id: string; stages: KitStage[]; fileSha256: string }> {
  const form = new FormData();
  if (expectedProtocolId) form.append("expected_protocol_id", expectedProtocolId);
  if (Platform.OS === "web") {
    const file = asset.file || await (await fetch(asset.uri)).blob();
    form.append("file", file, asset.name || "protocol.pdf");
  } else {
    form.append("file", { uri: asset.uri, name: asset.name || "protocol.pdf", type: asset.mimeType || "application/pdf" } as any);
  }
  return (await api.post("/flowmap/analyze", form, { timeout: 120000 })).data;
}

/** Poll a job until it finishes, reporting every stage change. Rejects with a message that is safe to show. A real
 * run takes many minutes, so a dropped connection or a busy server is retried (up to 20 times in a row) instead of
 * being reported as a failed analysis: the job keeps running on the server either way. */
export async function waitForFlowmapJob(jobId: string, onUpdate: (job: FlowmapJob) => void, intervalMs = 3000): Promise<FlowmapAnalysis> {
  let misses = 0;
  for (;;) {
    let job: FlowmapJob;
    try {
      job = (await api.get(`/flowmap/jobs/${jobId}`)).data;
      misses = 0;
    } catch (e: any) {
      const status = e?.response?.status;
      if ((status && status < 500) || ++misses > 20) throw e;
      await new Promise((resolve) => setTimeout(resolve, intervalMs * 2));
      continue;
    }
    onUpdate(job);
    if (job.status === "done" && job.result) return job.result;
    if (job.status === "failed") throw new FlowmapAnalysisError(job.error?.message || "The flow map could not be built.", job.error?.code || "internal");
    await new Promise((resolve) => setTimeout(resolve, intervalMs));
  }
}

/** Save the reviewer's answers with the file and redraw the map: the AI applies them, quoting the protocol. */
export async function redrawWithAnswers(fileSha256: string, answers: Answers): Promise<{ job_id: string; stages: KitStage[] }> {
  return (await api.post(`/flowmap/files/${fileSha256}/answers`, { answers })).data;
}

export async function saveTrialFlowmap(trialId: string, body: {
  fileSha256: string; action: "draft" | "approve"; answers: Answers; raisedQuestions: Record<string, unknown>[];
  expectedVersion: number;
}): Promise<{ version: number; status: "draft" | "approved"; check: CheckResult }> {
  return (await api.put(`/trials/${trialId}/flowmap`, body)).data;
}

export async function getTrialFlowmap(trialId: string): Promise<SavedFlowmap> {
  return (await api.get(`/trials/${trialId}/flowmap`)).data;
}
