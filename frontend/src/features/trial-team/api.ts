import { api } from "@/src/api/client";
import type { Candidates } from "./words";

export type InviteOptions = {
  organization: string; smo: boolean; trials: { id: string; protocol_id: string; title: string }[];
  /** The administrator's name; "" when there is none. */
  administrator: string; can_send: boolean; hospitals: string[];
};
export type TeamRequest = {
  id: string; full_name: string; role: "pi" | "crc"; designation?: string; email: string; phone?: string; site?: string;
  asked_by: string; asked_by_name: string; status: "waiting" | "sending" | "sent" | "declined" | "cancelled";
  answered_by_name?: string; reason?: string; problem?: string; can_answer: boolean; created_at?: string;
  trials: { id: string; protocol_id?: string; title?: string }[];
};
type Known = { name: string; id: string | null } | null;

export const candidates = (trialId?: string) =>
  api.get<Candidates>(trialId ? `/trials/${trialId}/team/candidates` : "/trial-team/candidates").then((r) => r.data);
export const addToTeam = (trialId: string, body: { people: string[]; invitations: string[] }) =>
  api.post<{ added: string[] }>(`/trials/${trialId}/team`, body).then((r) => r.data.added);
export const takeOffTeam = (trialId: string, personId: string) => api.delete(`/trials/${trialId}/team/${personId}`);
export const inviteOptions = () => api.get<InviteOptions>("/trial-team/invite-options").then((r) => r.data);
export const personWithEmail = (email: string, trialId?: string) =>
  api.get<{ works_here: Known; invited: Known }>("/trial-team/person", { params: { email, trial_id: trialId || undefined } }).then((r) => r.data);
export const askAdministrator = (body: {
  role: string; full_name: string; designation?: string; email: string; phone?: string; sites?: string[]; trials: string[];
}) => api.post<{ id: string }>("/trial-team/requests", body).then((r) => r.data);
export const teamRequest = (id: string) => api.get<TeamRequest>(`/trial-team/requests/${id}`).then((r) => r.data);
export const takeBackRequest = (id: string) => api.post(`/trial-team/requests/${id}/cancel`);
export const declineRequest = (id: string, reason: string) => api.post(`/trial-team/requests/${id}/decline`, { reason });
export const sendRequest = (id: string) => api.post<{ email: string }>(`/trial-team/requests/${id}/send`).then((r) => r.data);
