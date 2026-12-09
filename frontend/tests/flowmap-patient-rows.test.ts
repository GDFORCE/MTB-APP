// The patient app's rows for a flow-map patient: what a participant goes to, in the /visits/mine shape.
// The dates are the server follower's; these tests check only what is kept and how it is worded.
import assert from "node:assert/strict";
import test from "node:test";

import { flowmapVisitRows } from "../src/features/flowmap/patientRows.ts";
import type { Graph, Occurrence } from "../src/features/flowmap/types.ts";

const GRAPH: Graph = {
  nodes: [{ id: "lanes.treatment", type: "lane", kind: "CYCLE", label: "Treatment" }],
  edges: [], questions: [], conventions: {},
};

const occ = (o: Partial<Occurrence>): Occurrence => ({
  key: "dose#c1", step: "dose", name: "Drug A", kind: "DOSE", lane: "treatment", target: "2026-01-05",
  earliest: "2026-01-03", latest: "2026-01-07", status: "upcoming", projected: false, ...o,
});

test("a participant sees their visits, doses and calls in date order, numbered, with windows", () => {
  const rows = flowmapVisitRows({
    patient: { trial_id: "T1" }, protocol: { id: "P-1" }, graph: GRAPH,
    schedule: { occurrences: [
      occ({ status: "done", actual: "2026-01-06T09:15" }),
      occ({ key: "sae_report#e:a1", step: "sae_report", name: "Report the SAE", kind: "TASK", lane: null }),
      occ({ key: "dose#c2", target: "2026-01-26", earliest: "2026-01-24", latest: "2026-01-28", booked: "2026-01-27" }),
      occ({ key: "call#1", step: "call", name: "Follow-up call", kind: "CONTACT", lane: null, target: null, status: "waiting" }),
      occ({ key: "dose#c3", target: "2026-02-16", status: "cancelled" }),
      occ({ key: "visit#1", step: "visit", name: "Safety visit", kind: "VISIT", lane: null, target: "2026-05-20", projected: true }),
    ] },
  });
  assert.deepEqual(rows.map((r) => [r.id, r.visit_number, r.status, r.scheduled_date]), [
    ["dose#c1", 1, "completed", "2026-01-06T09:15"],
    ["dose#c2", 2, "scheduled", "2026-01-27"], // the booked appointment is the date shown
    ["dose#c3", 3, "cancelled", "2026-02-16"],
    ["visit#1", 4, "scheduled", "2026-05-20"],
  ]);
  assert.equal(rows[0].phase, "Treatment");
  assert.equal(rows[0].visit_type, "Study medicine");
  assert.equal(rows[1].window_start, "2026-01-24");
  assert.equal(rows[3].projected, true);
  assert.equal(rows[0].protocol_id, "P-1");
});

test("staff work and undated items are never shown to the participant, and an error shows nothing", () => {
  const rows = flowmapVisitRows({ patient: { trial_id: "T1" }, schedule: { occurrences: [
    occ({ kind: "CHECK" }), occ({ kind: "NOTIFY" }), occ({ kind: "DECISION" }), occ({ target: null, status: "waiting" }),
  ] } });
  assert.deepEqual(rows, []);
  assert.deepEqual(flowmapVisitRows({ patient: { trial_id: "T1" }, schedule: { error: "x", occurrences: [occ({})] } }), []);
});

test("visits of another arm or regimen are not shown to the participant as cancelled appointments", () => {
  const rows = flowmapVisitRows({
    patient: { trial_id: "T1" }, graph: GRAPH,
    schedule: { occurrences: [
      occ({ key: "dose#c1" }),
      occ({ key: "r7_dose#c1", step: "r7_dose", name: "Regimen 7 dose", status: "not_applicable" }),
      occ({ key: "late#1", step: "late", name: "Optional visit", kind: "VISIT", status: "inactive" }),
      occ({ key: "dose#c2", target: "2026-01-26", status: "cancelled" }),
    ] },
  });
  assert.deepEqual(rows.map((r) => [r.id, r.status]), [["dose#c1", "scheduled"], ["dose#c2", "cancelled"]]);
});

test("a participant's visit lists what will be done there, from the protocol's schedule table", () => {
  const graph: Graph = { ...GRAPH, nodes: [...GRAPH.nodes, { id: "steps.dose", type: "step", kind: "DOSE", label: "Drug A",
    activities: [{ name: "Blood test (CBC)" }, { name: "Physical Examination", note: "only if not done within 30 days" }],
    requirements: [{ text: "Notify the sponsor of any SAE." }] }] };
  const rows = flowmapVisitRows({ patient: { trial_id: "T1" }, graph, schedule: { occurrences: [occ({ key: "dose#c1" })] } });
  assert.deepEqual(rows[0].procedures, [
    { label: "Blood test (CBC)" },
    { label: "Physical Examination", description: "only if not done within 30 days" },
  ]); // staff rules are not shown to the participant
});

test("after participation ends, the cancelled visits are not listed to the participant", () => {
  const rows = flowmapVisitRows({
    patient: { trial_id: "T1" }, graph: GRAPH,
    schedule: { occurrences: [
      occ({ key: "dose#c1", status: "done", actual: "2026-01-05" }),
      occ({ key: "dose#c2", target: "2026-01-26", status: "cancelled", ended: true }),
      occ({ key: "et#1", step: "et", name: "Early termination visit", kind: "VISIT", lane: null, target: "2026-02-10" }),
    ] },
  });
  assert.deepEqual(rows.map((r) => [r.id, r.status]), [["dose#c1", "completed"], ["et#1", "scheduled"]]);
});
