import { api } from "@/src/api/client";

export type MyTrial = { trial_id: string; patient_id: string; title: string; protocol_id: string; active: boolean };
export type TrialInvitation = { id: string; trial_id: string; title: string; protocol_id: string; hospital: string; invited_by: string };
export type MyTrials = { trials: MyTrial[]; invitations: TrialInvitation[] };

/** The trials the signed-in patient takes part in, and the invitations waiting for them. */
export async function fetchMyTrials(): Promise<MyTrials> {
  const { data } = await api.get("/me/trials");
  return { trials: data?.trials ?? [], invitations: data?.invitations ?? [] };
}

/** The trial the patient app is showing now. */
export const activeTrialId = (mine: MyTrials | null) => mine?.trials.find((trial) => trial.active)?.trial_id;

export const showTrial = (patientId: string) => api.put(`/me/trials/${patientId}/active`);
export const joinTrial = (invitationId: string) => api.post(`/me/trials/invitations/${invitationId}/accept`);
