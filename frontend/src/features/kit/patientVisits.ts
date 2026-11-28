import { api } from "@/src/api/client";
import { getMyKit } from "./api";
import { kitVisitRows } from "./patientRows";
import { getMyFlowmap } from "../flowmap/patients";
import { flowmapVisitRows } from "../flowmap/patientRows";

export { kitVisitRows };

/** The signed-in flow-map patient's rows (worked out by the server), or null when they are not on a flow map. */
async function myFlowmapRows(): Promise<any[] | null> {
  const view = await getMyFlowmap().catch(() => null);
  return view ? flowmapVisitRows(view) : null;
}

/** One of the signed-in patient's computed visits by its key ("c1d1#2", "dose#c3"), or null when they are on
 * neither a kit model nor a flow map. */
export async function fetchMyKitVisit(key: string): Promise<any | null> {
  const record = await getMyKit().catch(() => null);
  if (record) return kitVisitRows(record).find((row) => row.id === key) || null;
  return (await myFlowmapRows())?.find((row) => row.id === key) || null;
}

/** The signed-in patient's visit rows: computed for a kit or flow-map patient, from /visits/mine for everyone else. */
export async function fetchMyVisits(): Promise<{ data: any[] }> {
  const record = await getMyKit().catch(() => null);
  if (record) return { data: kitVisitRows(record) };
  const flow = await myFlowmapRows();
  return flow ? { data: flow } : api.get("/visits/mine");
}
