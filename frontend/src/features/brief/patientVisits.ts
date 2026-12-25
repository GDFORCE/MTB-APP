import { api } from "@/src/api/client";
import { getMyBrief, getPatientBrief } from "./api";
import { programVisitRows, undatedVisits } from "@/src/features/brief/record";

/** The signed-in protocol-brief patient's visits (worked out by the server), or null when they are not on a brief. */
async function myBriefRows(patientId?: string): Promise<{ data: any[]; undated: number } | null> {
  // Only 404 means "not on a brief". Any other failure is passed on: taken as "no brief", it made an open visit say
  // "no longer available" when the server had a problem.
  const view = await (patientId ? getPatientBrief(patientId) : getMyBrief()).catch((error: any) => {
    if (error?.response?.status === 404) return null;
    throw error;
  });
  return view ? { data: programVisitRows(view), undated: undatedVisits(view) } : null;
}

/** One of the signed-in patient's computed visits by its key ("V3#2"), or null when they are not on a brief.
 * `patientId`: their record in the study the visit belongs to; without it, the study the app is showing. */
export async function fetchMyBriefVisit(key: string, patientId?: string): Promise<any | null> {
  return (await myBriefRows(patientId))?.data.find((row) => row.id === key) || null;
}

/** The signed-in patient's visit rows: computed for a protocol-brief patient, from /visits/mine for everyone else.
 * `undated`: visits still to come that have no date yet, so they are not among the rows. */
export async function fetchMyVisits(): Promise<{ data: any[]; undated?: number }> {
  return (await myBriefRows()) ?? api.get("/visits/mine");
}
