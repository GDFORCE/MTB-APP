import { api } from "@/src/api/client";

export type MyTrial = { trial_id: string; patient_id: string; title: string; protocol_id: string; active: boolean;
  /** The patient, when a parent, guardian or helper uses the app for them. */ for_name?: string };
export type TrialInvitation = { id: string; trial_id: string; title: string; protocol_id: string; hospital: string; invited_by: string; for_name?: string };
/** `new_phone`: the study team entered another phone number, and the person has not confirmed it yet. */
export type MyTrials = { trials: MyTrial[]; invitations: TrialInvitation[]; new_phone?: string };

/** The trials the signed-in patient takes part in, and the invitations waiting for them. */
export async function fetchMyTrials(): Promise<MyTrials> {
  const { data } = await api.get("/me/trials");
  return { trials: data?.trials ?? [], invitations: data?.invitations ?? [], new_phone: data?.new_phone || "" };
}

/** The trial the patient app is showing now. */
export const activeTrialId = (mine: MyTrials | null) => mine?.trials.find((trial) => trial.active)?.trial_id;

export const showTrial = (patientId: string) => api.put(`/me/trials/${patientId}/active`);
/** Before a notice opens one of the patient's screens: show the study the notice is about, also in the screens around it. */
export async function showNoticeTrial(pathname: string, params?: Record<string, string>): Promise<void> {
  if (!params?.patient || !/\/patient\//.test(pathname)) return;
  // Without internet the screen still opens after 3 seconds; an opened visit asks for its own study anyway.
  await Promise.race([showTrial(params.patient).catch(() => undefined), new Promise((done) => setTimeout(done, 3000))]);
}
export const joinTrial = (invitationId: string) => api.post(`/me/trials/invitations/${invitationId}/accept`);
