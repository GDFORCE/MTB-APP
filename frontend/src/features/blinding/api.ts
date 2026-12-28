import { api } from "@/src/api/client";

export type GroupQuestion = { id: string; name: string; choices: string[] };
export type Blinding = {
  blinded: boolean; canMark: boolean; canName: boolean; unblinded: boolean;
  /** The trial has a schedule from its protocol; only such a trial can be marked. */
  possible: boolean;
  /** What may be the treatment group, with what the schedule would still give away. Only for who may mark the trial. */
  questions?: (GroupQuestion & { picked: boolean; likely: boolean; shows: string[] })[];
  since?: { at: string; by: string } | null;
  /** The own organization's people in this trial. Only for who names the unblinded ones. */
  people?: { id: string; name: string; role: string; unblinded: boolean }[];
};
export type PatientGroup = {
  id: string; subject: string; answers: Record<string, string>; date: string | null; by: string;
  changes: { at: string; name: string; reason: string; from: string }[];
};

export const getBlinding = async (trialId: string): Promise<Blinding> => (await api.get(`/trials/${trialId}/blinding`)).data;
export const setBlinding = async (trialId: string, body: { blinded: boolean; questions?: string[]; reason?: string }) => { await api.put(`/trials/${trialId}/blinding`, body); };
export const setUnblinded = async (trialId: string, people: string[]) => { await api.put(`/trials/${trialId}/blinding/people`, { people }); };
export const getGroups = async (trialId: string): Promise<{ questions: GroupQuestion[]; patients: PatientGroup[] }> => (await api.get(`/trials/${trialId}/groups`)).data;
export const saveGroup = async (patientId: string, body: { answers: Record<string, string>; date: string; reason?: string }) => { await api.put(`/patients/${patientId}/group`, body); };
/** The answer shows the group once; it is written down and the PI and the sponsor are told. */
export const openGroup = async (patientId: string, reason: string): Promise<{ name: string; value: string; date: string | null }[]> =>
  (await api.post(`/patients/${patientId}/group/open`, { reason })).data.answers;
