import { api } from "@/src/api/client";
import { getMyBrief } from "./api";
import { programVisitRows } from "@/src/features/brief/record";

/** The signed-in protocol-brief patient's rows (worked out by the server), or null when they are not on a brief. */
async function myBriefRows(): Promise<any[] | null> {
  const view = await getMyBrief().catch(() => null);
  return view ? programVisitRows(view) : null;
}

/** One of the signed-in patient's computed visits by its key ("V3#2"), or null when they are not on a brief. */
export async function fetchMyBriefVisit(key: string): Promise<any | null> {
  return (await myBriefRows())?.find((row) => row.id === key) || null;
}

/** The signed-in patient's visit rows: computed for a protocol-brief patient, from /visits/mine for everyone else. */
export async function fetchMyVisits(): Promise<{ data: any[] }> {
  const rows = await myBriefRows();
  return rows ? { data: rows } : api.get("/visits/mine");
}
