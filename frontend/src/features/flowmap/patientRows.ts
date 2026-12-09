// The patient app's rows for a flow-map patient, in the shape its dashboard, calendar and visit screens read from
// /visits/mine (as kit/patientRows.ts does for kit patients). The dates are the server follower's; this file only
// picks what a participant goes to and words it. No runtime imports, so it runs under node --test.
import type { Graph, Occurrence } from "./types";

/** What a participant goes to. Reports, checks, decisions and notifications are staff work. */
export const PATIENT_KINDS = new Set(["VISIT", "CONTACT", "DOSE", "PROCEDURE", "SAMPLE", "DISPENSE"]);
const GONE = new Set(["cancelled", "substituted"]);
/** Another arm's or regimen's visits, or a branch that never started: not this participant's, so not listed (they
 * used to show as cancelled appointments). */
const NOT_THEIRS = new Set(["not_applicable", "inactive"]);
const KIND_TEXT: Record<string, string> = {
  CONTACT: "Contact from the study team", DOSE: "Study medicine", PROCEDURE: "Procedure", SAMPLE: "Sample",
  DISPENSE: "Medicine collection",
};

export type FlowmapPatientInput = {
  patient: { trial_id: string }; protocol?: { id?: string | null } | null; graph?: Graph | null;
  schedule: { occurrences?: Occurrence[]; error?: string };
};

/** What is done at each step's visit, from the protocol's schedule table: shown on the patient's visit screen. The
 * protocol rules the map links to a visit are staff reading, so they are not included. */
function visitProcedures(graph?: Graph | null): Record<string, { label: string; description?: string }[]> {
  const out: Record<string, { label: string; description?: string }[]> = {};
  for (const n of graph?.nodes ?? []) {
    if (n.type === "step" && n.activities?.length)
      out[n.id.replace(/^steps\./, "")] = n.activities.map((a) => ({ label: a.name, ...(a.note ? { description: a.note } : {}) }));
  }
  return out;
}

function laneLabels(graph?: Graph | null): Record<string, string> {
  const out: Record<string, string> = {};
  for (const n of graph?.nodes ?? []) if (n.type === "lane") out[n.id.replace(/^lanes\./, "")] = n.label;
  return out;
}

/** Each dated occurrence a participant goes to, numbered in date order. Undated ones (still waiting for something
 * to be recorded) are left out: the patient sees a date or nothing, never a guess. */
export function flowmapVisitRows(view: FlowmapPatientInput) {
  if (view.schedule.error) return [];
  const lanes = laneLabels(view.graph);
  const procedures = visitProcedures(view.graph);
  let n = 0;
  return (view.schedule.occurrences ?? []).flatMap((o) => {
    // Visits cancelled because participation ended are not listed: the participant no longer takes part.
    if (!PATIENT_KINDS.has(o.kind) || NOT_THEIRS.has(o.status) || o.ended) return [];
    const done = o.status === "done";
    if (!done && !o.target) return [];
    const date = o.actual || o.booked || o.target;
    return [{
      flowmap: true, id: o.key, trial_id: view.patient.trial_id, visit_number: ++n, name: o.name || o.step,
      status: done ? "completed" : GONE.has(o.status) ? "cancelled" : "scheduled",
      scheduled_date: date, target_date: o.target, window_start: o.earliest, window_end: o.latest,
      completed_at: o.actual ?? null, protocol_id: view.protocol?.id ?? null,
      phase: (o.lane && lanes[o.lane]) || null, visit_type: KIND_TEXT[o.kind] ?? null,
      projected: !!o.projected && !done, preparation: [] as string[], procedures: procedures[o.step] ?? [],
    }];
  });
}
