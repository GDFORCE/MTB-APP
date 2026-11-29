// The flow-map schedule laid out like kit's patient timeline: order, sections, dots, tags, banners and wording.
// The dates are the follower's; these tests check only how they are ordered and worded.
import assert from "node:assert/strict";
import test from "node:test";

import { flowTimeline, namesOf, occurrenceLabel, plain, short, visitWork } from "../src/features/flowmap/timeline.ts";
import type { FollowResult, Graph, Occurrence } from "../src/features/flowmap/types.ts";

const GRAPH: Graph = {
  nodes: [
    { id: "lanes.treatment", type: "lane", kind: "CYCLE", label: "Treatment" },
    { id: "lanes.safety", type: "lane", kind: "PERIOD", label: "Safety follow-up" },
    { id: "steps.dose", type: "step", kind: "DOSE", label: "Drug A dose", lane: "lanes.treatment" },
    { id: "steps.sae_report", type: "step", kind: "TASK", label: "Report the SAE" },
    { id: "steps.safety_visit", type: "step", kind: "VISIT", label: "Safety visit", lane: "lanes.safety" },
    { id: "inputs.ae", type: "input", label: "Adverse event" },
    { id: "inputs.tox_assessment", type: "input", label: "Toxicity grade at reassessment" },
  ],
  edges: [{ id: "arrows.a_hold", from: "inputs.ae", to: "lanes.treatment", kind: "PAUSE", label: "pause if grade at least 3",
            source: { page: 4, quote: "hold Drug A until recovery" } }],
  questions: [], conventions: {},
};

const occ = (o: Partial<Occurrence> & { key: string }): Occurrence => ({
  step: o.key.split("#")[0], kind: "DOSE", target: null, earliest: null, latest: null, status: "upcoming", projected: false, ...o,
});

function result(occurrences: Occurrence[], extra: Partial<FollowResult> = {}): FollowResult {
  return { asOf: "2026-03-05", occurrences, lanes: [], holds: [], reviewerQuestions: [], pendingApprovals: [],
           clarifications: [], corrections: [], notes: [], ...extra };
}

const RESUMED = result([
  occ({ key: "dose#c1", lane: "treatment", name: "Drug A dose", target: "2026-01-05", actual: "2026-01-05", status: "done", dose: "100 mg" }),
  occ({ key: "dose#c2", lane: "treatment", name: "Drug A dose", target: "2026-02-24", actual: "2026-02-25", status: "done", dose: "75 mg",
        because: [{ arrow: "a_hold", effect: "delayed from 2026-02-17 to 2026-02-24 (held, then resumed)", page: 4, quote: "hold Drug A" }] }),
  occ({ key: "sae_report#e:sae1", kind: "TASK", name: "Report the SAE", target: "2026-02-12T09:30+00:00",
        earliest: "2026-02-11T09:30+00:00", latest: "2026-02-12T09:30+00:00", actual: "2026-02-11T15:00+00:00", status: "done" }),
  occ({ key: "dose#c3", lane: "treatment", name: "Drug A dose", target: "2026-03-18", earliest: "2026-03-16", latest: "2026-03-20", dose: "75 mg" }),
  occ({ key: "safety_visit#1", kind: "VISIT", lane: "safety", name: "Safety visit", target: "2026-05-29", earliest: "2026-05-22",
        latest: "2026-06-05", projected: true }),
], { holds: [{ arrow: "a_hold", from: "2026-02-10", resumed: "2026-02-24", outcome: "resumed", deadline: "2026-03-03" }] });

test("rows run in date order; an event or task with no lane stays in the section it happened in", () => {
  const t = flowTimeline(RESUMED, GRAPH);
  assert.deepEqual(t.sections.map((s) => s.label), ["Treatment", "Safety follow-up"]);
  assert.deepEqual(t.sections[0].rows.map((r) => r.key),
    ["dose#c1", "hold:a_hold:2026-02-10", "sae_report#e:sae1", "dose#c2", "dose#c3"]);
  assert.equal(t.sections[0].rows[0].year, "2026");
  assert.equal(t.sections[0].rows[1].year, null);
  assert.equal(t.sections[0].range, "Jan 2026 – Mar 2026 · 3/4 done");
});

test("the next open item is marked, done ones keep their actual date, a dose level change is tagged", () => {
  const t = flowTimeline(RESUMED, GRAPH);
  const rows = Object.fromEntries(t.sections.flatMap((s) => s.rows).map((r) => [r.key, r]));
  assert.equal(rows["dose#c3"].dot, "next");
  assert.equal(t.next?.key, "dose#c3");
  assert.equal(t.heading, "Next: Drug A dose on 18 Mar");
  assert.equal(t.sub, "3 of 5 done");
  assert.equal(rows["dose#c2"].meta, "Cycle 2 · Done 25 Feb · planned 24 Feb");
  assert.equal(rows["dose#c2"].why, "Delayed from 17 Feb to 24 Feb (held, then resumed)");
  assert.deepEqual(rows["dose#c2"].tags, [{ text: "Dose now 75 mg", tone: "amber" }]);
  assert.deepEqual(rows["dose#c3"].tags, [{ text: "75 mg", tone: "grey" }]);
  assert.equal(rows["sae_report#e:sae1"].meta, "Done 11 Feb, 15:00 · due by 12 Feb, 09:30");
  assert.equal(rows["dose#c3"].meta, "Cycle 3 · Window 16 Mar – 20 Mar");
  assert.deepEqual(rows["safety_visit#1"].tags, [{ text: "Projected", tone: "grey" }]);
  assert.equal(rows["hold:a_hold:2026-02-10"].name, "Paused after adverse event");
  assert.equal(rows["hold:a_hold:2026-02-10"].meta, "Resumed 24 Feb");
  assert.equal(rows["hold:a_hold:2026-02-10"].dot, "event");
  assert.deepEqual(rows["hold:a_hold:2026-02-10"].quote, { page: 4, quote: "hold Drug A until recovery" });
});

test("a hold still waiting leads the heading; held items say what they wait for in plain words", () => {
  const held = { needs: ["tox_assessment meeting the resume condition", "by 2026-03-22, or treatment stops"],
                 because: [{ arrow: "a_hold", effect: "on hold since 2026-03-01" }] };
  const t = flowTimeline(result([
    occ({ key: "dose#c1", lane: "treatment", target: "2026-02-09", actual: "2026-02-09", status: "done" }),
    occ({ key: "dose#c2", lane: "treatment", target: "2026-03-02", status: "on_hold", ...held }),
    occ({ key: "dose#c3", lane: "treatment", target: "2026-03-23", status: "on_hold", ...held }),
  ], { holds: [{ arrow: "a_hold", from: "2026-03-01", resumed: null, outcome: "waiting", deadline: "2026-03-22" }] }), GRAPH);
  assert.equal(t.heading, "On hold since 1 Mar");
  const row = t.sections[0].rows.find((r) => r.key === "dose#c2")!;
  assert.equal(row.dot, "wait");
  // The input id becomes its name; the lane id "treatment" is an ordinary word and stays one.
  assert.equal(row.why, "Waits for toxicity grade at reassessment meeting the resume condition, by 22 Mar, or treatment stops");
  assert.deepEqual(t.banners[0], { tone: "amber", title: "2 planned items on hold.",
    text: "They wait for toxicity grade at reassessment meeting the resume condition, by 22 Mar, or treatment stops." });
});

test("a cancelled item is struck through; a stopped hold and open questions become banners", () => {
  const t = flowTimeline(result([
    occ({ key: "dose#c1", lane: "treatment", target: "2026-01-05", actual: "2026-01-05", status: "done" }),
    occ({ key: "dose#c2", lane: "treatment", target: "2026-02-17", status: "cancelled" }),
    occ({ key: "safety_visit#1", kind: "VISIT", lane: "safety", target: "2026-02-26", earliest: "2026-02-19", latest: "2026-03-05", status: "due" }),
  ], {
    holds: [{ arrow: "a_hold", from: "2026-02-10", resumed: null, outcome: "exceeded", deadline: "2026-03-03" }],
    reviewerQuestions: [{ id: "Q1", text: "Window?", where: ["steps.safety_visit.timing.window"], affectsThisSchedule: true }],
  }), GRAPH);
  const rows = Object.fromEntries(t.sections.flatMap((s) => s.rows).map((r) => [r.key, r]));
  assert.equal(rows["dose#c2"].kind, "cancelled");
  assert.equal(rows["dose#c2"].dot, "struck");
  assert.equal(rows["dose#c2"].meta, "Cycle 2 · Was planned 17 Feb");
  assert.equal(t.heading, "Due now: Safety visit");
  assert.equal(t.sub, "1 of 2 done");
  assert.deepEqual(t.banners.map((b) => [b.tone, b.title]), [
    ["red", "Not resumed by 3 Mar."], ["violet", "1 open question about this protocol."]]);
  assert.equal(t.banners[1].action, "questions");
});

test("undated items go last under their own heading with what they wait for", () => {
  const t = flowTimeline(result([
    occ({ key: "safety_visit#1", kind: "VISIT", lane: "safety", needs: ["the date of the last dose"] }),
    occ({ key: "dose#c1", lane: "treatment", target: "2026-01-05" }),
  ]), GRAPH);
  assert.deepEqual(t.sections.map((s) => [s.label, s.range]), [["Treatment", "Jan 2026 · 1 planned"], ["Dates still to come", "Waits for a date · 1 planned"]]);
  const row = t.sections[1].rows[0];
  assert.equal(row.day, "—");
  assert.equal(row.meta, "No date yet");
  assert.equal(row.why, "Waits for the date of the last dose");
});

test("wording helpers", () => {
  assert.equal(short("2026-03-05"), "5 Mar");
  assert.equal(short("2026-02-12T09:30+00:00"), "12 Feb, 09:30");
  const names = namesOf(GRAPH);
  assert.equal(plain("tox_assessment by 2026-03-22", names), "Toxicity grade at reassessment by 22 Mar");
  assert.equal(plain("starts after safety_visit; treatment stops", names), "starts after safety visit; treatment stops");
  assert.equal(occurrenceLabel(occ({ key: "dose#c4" }), 6), "Cycle 4");
  assert.equal(occurrenceLabel(occ({ key: "call#2" }), 4), "No. 2");
  assert.equal(occurrenceLabel(occ({ key: "visit#1" }), 1), "");
  assert.equal(occurrenceLabel(occ({ key: "x#ep2" }), 2), "Episode 2");
});

test("another arm's or regimen's visits are left out, not listed as Not applicable among the participant's own", () => {
  const t = flowTimeline(result([
    occ({ key: "dose#c1", lane: "treatment", name: "Drug A dose", target: "2026-03-10" }),
    occ({ key: "other_dose#c1", lane: "treatment", name: "Regimen 7 dose", target: "2026-03-10", status: "not_applicable" }),
    occ({ key: "dose#c2", lane: "treatment", name: "Drug A dose", target: "2026-03-31", status: "cancelled" }),
  ]), GRAPH);
  const keys = t.sections.flatMap((s) => s.rows.map((r) => r.key));
  assert.deepEqual(keys, ["dose#c1", "dose#c2"]); // a cancelled item still shows; a branch that never applied does not
});

test("tapping a visit finds what to do there (schedule table) and the protocol rules linked to it", () => {
  const graph: Graph = { ...GRAPH, nodes: [...GRAPH.nodes.filter((n) => n.id !== "steps.safety_visit"),
    { id: "steps.safety_visit", type: "step", kind: "VISIT", label: "Safety visit", lane: "lanes.safety",
      activities: [{ name: "Physical Examination", note: "only if not done within 30 days", page: 22, column: "F1" },
                   { name: "CT scan", page: 22, column: "F1" }],
      requirements: [{ id: "C004.A01", text: "Report any SAE within 24 hours." }] }] };
  const work = visitWork(graph, "safety_visit");
  assert.deepEqual(work.activities.map((a) => a.name), ["Physical Examination", "CT scan"]);
  assert.equal(work.requirements[0].text, "Report any SAE within 24 hours.");
  assert.deepEqual(visitWork(graph, "dose"), { activities: [], requirements: [] }); // nothing listed: no section
  assert.deepEqual(visitWork(null, "dose"), { activities: [], requirements: [] });
});
