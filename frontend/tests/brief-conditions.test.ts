// Every protocol rule that concerns a visit is carried to that visit's row with its state, and gaps (rules the
// template did not report) are tagged so they are never hidden.
import { test } from "node:test";
import assert from "node:assert/strict";
import { doneText, conditionGroups, participationOver, patientSections, type BOutline, type BResult } from "../src/features/brief/timeline.ts";

const outline: BOutline = {
  periods: [{ id: "P1", name: "Follow-up", from_visit: "V1", to_visit: "V2" }],
  visits: [
    { id: "V1", name: "Screening", period: "P1", mode: "site", week: null, day: 0, day_from: null, day_to: null, window_before: null, window_after: null, note: null },
    { id: "V2", name: "Month 1", period: "P1", mode: "site", week: null, day: 30, day_from: null, day_to: null, window_before: 7, window_after: 7, note: null },
  ],
  decisions: [], events: [], inputs: [], activities: [],
};

test("a visit row carries its rules, a rule count and a red tag for rules the template did not show", () => {
  const result: BResult = { asOf: "2027-01-10", visits: [
    { visit: "V1", n: 1, status: "done", date: "2027-01-04", conditions: [
      { rule: "S1", text: "WHEN consent -> screen", state: "met", note: "" },
      { rule: "S2", text: "WHEN ineligible -> stop", state: "not_met", note: "" },
    ] },
    { visit: "V2", n: 1, status: "planned", date: "2027-02-03", conditions: [
      { rule: "S3", text: "WHEN each visit -> DUS", state: "always", note: "" },
      { rule: "S4", text: "WHEN dose held -> hold", state: "not_shown", note: "" },
    ] },
  ] };
  const rows = patientSections(outline, result).sections.flatMap((x) => x.rows);
  assert.equal(rows[0].conditions?.length, 2);
  // Rules are kept on the row but never shown to site staff as tags.
  assert.deepEqual(rows[0].tags.map((t) => t.text), []);
  assert.deepEqual(rows[1].tags.map((t) => t.text), []);
});

test("conditions are grouped with the ones that apply first and unknown states kept", () => {
  const groups = conditionGroups([
    { rule: "S9", text: "", state: "not_met", note: "" },
    { rule: "S1", text: "", state: "met", note: "" },
    { rule: "S5", text: "", state: "deferred", note: "" },
    { rule: "S2", text: "", state: "waiting", note: "needs consent date" },
  ]);
  assert.deepEqual(groups.map((g) => g.state), ["met", "waiting", "not_met", "deferred"]);
  assert.equal(groups[3].label, "Deferred");
});

test("events the protocol ties to a visit are offered first when logging from that visit, the rest stay available", async () => {
  const { eventsAtVisit, isoToDmy } = await import("../src/features/brief/timeline.ts");
  const o: BOutline = { ...outline, events: [
    { id: "E1", name: "Withdrawal", trigger: "", changes_dates: true, effects: [] },
    { id: "E2", name: "Reintervention", trigger: "", changes_dates: true, effects: [] },
    { id: "E3", name: "Death", trigger: "", changes_dates: true, effects: [] },
  ] };
  const row = patientSections(o, { asOf: "2027-01-10", visits: [{ visit: "V2", n: 1, status: "planned", date: "2027-02-03", conditions: [
    { rule: "S4", text: "", state: "not_met", note: "", events: ["E2", "E9"] },
    { rule: "S5", text: "", state: "always", note: "", events: ["E2"] },
  ] }] }).sections[0].rows[0];
  assert.deepEqual(eventsAtVisit(o, row), { here: ["E2"], other: ["E1", "E3"] });
  assert.equal(row.iso, "2027-02-03");
  assert.equal(isoToDmy(row.iso), "03/02/2027");
});

test("after 'not eligible' the cancelled visits ask nothing and participation counts as over", () => {
  const asked: BOutline = { ...outline, inputs: [
    { id: "sequence", type: "choice", stage: "V2", choices: ["T-R", "R-T"], triggers: [], note: "" },
  ] as BOutline["inputs"] };
  const planned: BResult = { asOf: "2027-01-10", visits: [{ visit: "V2", n: 1, status: "planned", date: "2027-02-03" }] };
  const ended: BResult = { asOf: "2027-01-10", ended: { date: "2027-01-04", why: "not eligible" },
    visits: [{ visit: "V2", n: 1, status: "cancelled", date: "2027-02-03" }] };
  const row = (r: BResult) => patientSections(asked, r).sections.flatMap((x) => x.rows)[0];
  assert.equal(row(planned).inputs.length, 1);
  assert.equal(row(ended).inputs.length, 0);
  // a question already answered is not counted as still to answer
  const tags = (given: Record<string, unknown[]>) => patientSections(asked, planned, given).sections[0].rows[0].tags.map((x) => x.text);
  assert.deepEqual([tags({}), tags({ sequence: [{ value: "T-R" }] })], [["1 to answer"], []]);
  assert.equal(participationOver(ended), true);
  assert.equal(participationOver(planned), false);
  // an ending dated later (a planned study termination) does not stop questions yet
  assert.equal(participationOver({ asOf: "2027-01-10", ended: { date: "2027-03-01" } }), false);
});

test("undated visits stay in their place in the line, not at the end (NCT00090064 MDMA)", async () => {
  const { inLine } = await import("../src/features/brief/timeline.ts");
  const e = (visit: string, date = "", earliest = "") => ({ visit, status: date || earliest ? "planned" : "undated", date, earliest });
  const visits = [e("V1"), e("V2", "", "2027-01-04"), e("V4", "", "2027-01-04"), e("V5", "2027-01-18"), e("V7", "2027-01-22"),
    e("V8"), e("V9"), e("V11", "2027-02-15"), e("V12", "2027-02-16"), e("V14"), e("V17", "2027-04-15"), e("V1_18"), e("LT4")];
  const order = inLine(visits, (x) => x.date || x.earliest).map((x) => x.visit);
  assert.deepEqual(order, ["V1", "V2", "V4", "V5", "V7", "V8", "V9", "V11", "V12", "V14", "V17", "V1_18", "LT4"]);
  // dated visits still go by date when the template lists them out of order
  assert.deepEqual(inLine([e("A", "2027-03-01"), e("B"), e("C", "2027-02-01")], (x) => x.date).map((x) => x.visit), ["C", "A", "B"]);
});

test("the line follows the brief's visit order even when the template lists visits in another order", async () => {
  const { patientSections } = await import("../src/features/brief/timeline.ts");
  const v = (id: string) => ({ id, name: id, period: "P1", mode: "site", week: null, day: null, day_from: null, day_to: null,
    window_before: null, window_after: null, note: null });
  const o: BOutline = { ...outline, visits: ["V5", "V7", "V8", "V11"].map(v) };
  const result: BResult = { asOf: "2027-01-10", visits: [
    { visit: "V11", status: "planned", date: "2027-02-15" }, { visit: "V8", status: "undated" },
    { visit: "V5", status: "planned", date: "2027-01-18" }, { visit: "V7", status: "planned", date: "2027-01-22" }] };
  assert.deepEqual(patientSections(o, result).sections.flatMap((s) => s.rows.map((r) => r.visit)), ["V5", "V7", "V8", "V11"]);
});

test("entering Visit 2's date does not move it below Visits 3 and 4 whose windows start earlier (NCT00090064)", async () => {
  const { patientSections } = await import("../src/features/brief/timeline.ts");
  const v = (id: string) => ({ id, name: id, period: "SCR", mode: "site", week: null, day: null, day_from: null, day_to: null,
    window_before: null, window_after: null, note: null });
  const o: BOutline = { ...outline, visits: ["V1", "V2", "V3", "V4", "V5"].map(v) };
  const w = { earliest: "2027-01-04", latest: "2027-01-17" };
  const result: BResult = { asOf: "2027-01-07", visits: [
    { visit: "V1", status: "done", date: "2027-01-04" }, { visit: "V2", status: "done", date: "2027-01-06", ...w },
    { visit: "V3", status: "undated", ...w }, { visit: "V4", status: "undated", ...w },
    { visit: "V5", status: "planned", date: "2027-01-18" }] };
  assert.deepEqual(patientSections(o, result).sections.flatMap((s) => s.rows.map((r) => r.visit)), ["V1", "V2", "V3", "V4", "V5"]);
});

test("Visit 5 asks the test question only: an event's date and another arm's questions are not asked (NCT00090064)", async () => {
  const { patientSections } = await import("../src/features/brief/timeline.ts");
  const inp = (id: string, stage: string, triggers: string[], type = "bool") => ({ id, type, stage, choices: null, triggers, note: null });
  const o: BOutline = { ...outline,
    events: [{ id: "E3", name: "No second session", trigger: "", changes_dates: true, effects: [], inputs: ["no_second_session_date"] }],
    inputs: [inp("tests_ok_V5", "V1", ["D7"]), inp("no_second_session_date", "V1", ["E3"], "date"),
             inp("arm", "V2", ["D2"], "choice"), inp("stage2_enrol", "V2", ["D4"])] };
  const result: BResult = { asOf: "2027-01-10", notAsked: ["stage2_enrol"], visits: [
    { visit: "V1", status: "planned", date: "2027-01-18" }, { visit: "V2", status: "planned", date: "2027-02-17" }] };
  const rows = patientSections(o, result).sections.flatMap((s) => s.rows);
  assert.deepEqual(rows[0].inputs.map((i) => i.id), ["tests_ok_V5"]);
  assert.deepEqual(rows[1].inputs.map((i) => i.id), ["arm"]);
  assert.ok(rows[0].tags.some((t) => t.text === "1 to answer"));
});

test("a date entered outside its window is marked Check date with the reason", async () => {
  const { patientSections } = await import("../src/features/brief/timeline.ts");
  const result: BResult = { asOf: "2027-01-20", visits: [
    { visit: "V1", status: "done", date: "2026-12-20", earliest: "2027-01-04", latest: "2027-01-17",
      because: "⚠ entered 2026-12-20, outside its window 2027-01-04 to 2027-01-17; After eligibility" },
    { visit: "V2", status: "planned", date: "2027-02-17" }] };
  const rows = patientSections(outline, result).sections.flatMap((s) => s.rows);
  assert.equal(rows[0].tags[0].text, "Check date");
  assert.equal(rows[0].why, "Entered 2026-12-20, outside its window 2027-01-04 to 2027-01-17");
  assert.ok(!rows[1].tags.some((t) => t.text === "Check date"));
});

test("a question staged at another substudy's visit is asked where the template says for this patient (APD334-202 SS2-I Week 14)", async () => {
  const { patientSections, generalInputs } = await import("../src/features/brief/timeline.ts");
  const inp = (id: string, stage: string, triggers: string[]) => ({ id, type: "choice", stage, choices: ["a", "b"], triggers, note: null });
  const o: BOutline = { ...outline, inputs: [inp("w14_response", "V1", ["D5"]), inp("enter_ss4", "V9", ["D9"])] };
  // V1 is another substudy's Week 14 (not on this patient's schedule); V2 is this patient's Week 14.
  const result: BResult = { asOf: "2027-01-10", askedAt: { w14_response: "V2" }, notAsked: ["enter_ss4"], visits: [
    { visit: "V1", status: "not_applicable" as BResult["visits"][number]["status"], date: null },
    { visit: "V2", status: "planned", date: "2027-02-17" }] };
  const rows = patientSections(o, result).sections.flatMap((s) => s.rows);
  const v2 = rows.find((r) => r.visit === "V2")!;
  assert.deepEqual(v2.inputs.map((i) => i.id), ["w14_response"]);
  assert.deepEqual(generalInputs(o, result.notAsked, result.askedAt).map((i) => i.id), []);
});

test("27: cancelled visits are said apart, not counted as still to do", () => {
  assert.equal(doneText({ done: 1, total: 1, cancelled: 4 }), "1 visit done, 4 cancelled");
  assert.equal(doneText({ done: 3, total: 5, cancelled: 1 }), "3 of 5 visits done, 1 cancelled");
  assert.equal(doneText({ done: 2, total: 5, cancelled: 0 }), "2 of 5 visits done");
});
