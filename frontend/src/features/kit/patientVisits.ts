import { api } from "@/src/api/client";
import { getMyKit } from "./api";
import { kitVisitRows } from "./patientRows";
import { getMyFlowmap } from "../flowmap/patients";
import { flowmapVisitRows } from "../flowmap/patientRows";
import { getMyProgram } from "../program/api";
import { getMyBrief } from "../brief/api";
import { programVisitRows } from "../program/model";

export { kitVisitRows };

/** The signed-in flow-map patient's rows (worked out by the server), or null when they are not on a flow map. */
async function myFlowmapRows(): Promise<any[] | null> {
  const view = await getMyFlowmap().catch(() => null);
  return view ? flowmapVisitRows(view) : null;
}

/** The signed-in schedule-program patient's rows (worked out by the server), or null when they are not on one. */
async function myProgramRows(): Promise<any[] | null> {
  // A schedule program, or else a protocol brief: both are worked out on the server and come back in the same shape.
  const view = await getMyProgram().catch(() => null) ?? await getMyBrief().catch(() => null);
  return view ? programVisitRows(view) : null;
}

/** One of the signed-in patient's computed visits by its key ("c1d1#2", "dose#c3"), or null when they are on
 * neither a kit model nor a flow map. */
export async function fetchMyKitVisit(key: string): Promise<any | null> {
  const record = await getMyKit().catch(() => null);
  if (record) return kitVisitRows(record).find((row) => row.id === key) || null;
  const flow = await myFlowmapRows();
  if (flow) return flow.find((row) => row.id === key) || null;
  return (await myProgramRows())?.find((row) => row.id === key) || null;
}

/** The signed-in patient's visit rows: computed for a kit or flow-map patient, from /visits/mine for everyone else. */
export async function fetchMyVisits(): Promise<{ data: any[] }> {
  const record = await getMyKit().catch(() => null);
  if (record) return { data: kitVisitRows(record) };
  const flow = await myFlowmapRows();
  if (flow) return { data: flow };
  const program = await myProgramRows();
  return program ? { data: program } : api.get("/visits/mine");
}
