// The protocol as code on the app side (src/features/program/model.ts): no date is worked out here, only the record
// edits staff make before a save, the order a schedule is read in, and the patient app's rows.
import { test } from "node:test";
import assert from "node:assert/strict";
import {
  addInput, addVisit, answerText, changeInput, currentInput, dmyToIso, EMPTY_RECORD, inputKind, programVisitRows, removeInput, removeVisit, scheduleRows, setInput,
  visitPathTree, type ProgramResult,
} from "../src/features/brief/record.ts";
import { whenAsked } from "../src/features/brief/timeline.ts";

test("an answer reads as words, and an enrolment answer is replaced, never added twice", () => {
  assert.equal(answerText("not_eligible"), "not eligible");
  assert.equal(answerText("yes", "2026-10-24"), "yes (24 Oct 2026)");
  assert.equal(answerText("2026-10-24", "2026-10-24"), "24 Oct 2026");
  const once = setInput(EMPTY_RECORD, "arm", { value: "A", date: "2026-10-24" });
  assert.deepEqual(setInput(once, "arm", { value: "B", date: "2026-10-24" }).inputs.arm, [{ value: "B", date: "2026-10-24" }]);
  assert.deepEqual(setInput(once, "arm", null).inputs, {});
});

const RESULT: ProgramResult = {
  asOf: "2027-03-02",
  visits: [
    { visit: "V01", n: 1, name: "Screening", status: "done", date: "2027-01-04" },
    { visit: "V05", n: 2, name: "Annual follow-up", status: "cancelled", date: "2029-01-11", because: "after the withdrawal" },
    { visit: "V06", n: 1, name: "Early termination", status: "planned", earliest: "2027-03-01", latest: "2027-03-31",
      activities: ["Physical exam"] },
    { visit: "V03", n: 1, name: "Month 1", status: "done", date: "2027-02-13" },
    { visit: "V09", n: 1, name: "Other arm", status: "not_applicable" },
    { visit: "V07", n: 1, name: "Call", status: "waiting", waiting: "the dose increase date" },
  ],
  ended: { date: "2027-03-01", why: "withdrawal", rules: ["R003"] },
};

test("a schedule is read in date order, undated entries last, other routes left out", () => {
  assert.deepEqual(scheduleRows(RESULT).map((e) => e.visit), ["V01", "V03", "V06", "V05", "V07"]);
});

test("the visit tree shares screening and keeps separate outcomes and visit branches", () => {
  const tree = visitPathTree([
    { id: "P01", visits: ["V01"], ending: "Screen failure" },
    { id: "P02", visits: ["V01", "V02", "V04"], ending: "Complete" },
    { id: "P03", visits: ["V01", "V03", "V04"], ending: "Complete" },
  ]);
  assert.equal(tree.children.length, 1);
  const screening = tree.children[0];
  assert.equal(screening.visit, "V01");
  assert.deepEqual(screening.endings, [{ id: "P01", label: "Screen failure" }]);
  assert.deepEqual(screening.children.map((node) => [node.visit, node.children[0].visit]), [["V02", "V04"], ["V03", "V04"]]);
});

test("the patient app shows dated visits only, and not the ones cancelled because participation ended", () => {
  const rows = programVisitRows({ patient: { trial_id: "T1" }, protocol: { id: "VX-01" }, schedule: RESULT });
  assert.deepEqual(rows.map((r) => [r.id, r.status, r.scheduled_date]), [
    ["V01#1", "completed", "2027-01-04"], ["V03#1", "completed", "2027-02-13"], ["V06#1", "scheduled", "2027-03-01"]]);
  assert.equal(rows[2].window_end, "2027-03-31");
  // due from the first day it may take place; one already done never is
  const dueOn = (asOf: string) => programVisitRows({ patient: { trial_id: "T1" }, schedule: { ...RESULT, asOf } }).map((r) => r.due);
  assert.deepEqual(dueOn("2027-02-28"), [false, false, false]);
  assert.deepEqual(dueOn("2027-03-01"), [false, false, true]);
  assert.deepEqual(dueOn("2027-03-31"), [false, false, true]);
  // after its last allowed day it is overdue, as on the staff's pages, until the site records it
  const stateOn = (asOf: string) => programVisitRows({ patient: { trial_id: "T1" }, schedule: { ...RESULT, asOf } }).map((r) => [r.status, r.due])[2];
  assert.deepEqual(stateOn("2027-03-31"), ["scheduled", true]);
  assert.deepEqual(stateOn("2027-04-01"), ["overdue", false]);
  assert.deepEqual(rows[2].procedures, [{ label: "Physical exam" }]);
  assert.deepEqual(programVisitRows({ patient: { trial_id: "T1" }, schedule: { ...RESULT, error: "x" } }), []);
});

test("staff edits: a visit is numbered after the last one entered, removals and inputs keep the rest", () => {
  let r = addVisit(EMPTY_RECORD, "V05", "2028-01-11", "done");
  r = addVisit(r, "V05", "2029-01-14", "missed");
  assert.deepEqual(r.visits.V05.map((o) => [o.n, o.status]), [[1, "done"], [2, "missed"]]);
  r = removeVisit(r, "V05", 1);
  assert.deepEqual(r.visits.V05.map((o) => o.n), [2]);
  assert.deepEqual(removeVisit(r, "V05", 2).visits, {});
  r = addInput(addInput(r, "I03", "2027-03-01", "2027-03-01"), "I03", "2027-03-05", "2027-03-05");
  assert.deepEqual(removeInput(r, "I03", 0).inputs.I03, [{ value: "2027-03-05", date: "2027-03-05" }]);
  assert.deepEqual(EMPTY_RECORD, { inputs: {}, visits: {} }); // never changed in place
});

test("a changed answer takes the place of the wrong one, also when its day is earlier", () => {
  const once = { kind: "once" as const, days: [] };
  let r = addInput(EMPTY_RECORD, "day1_date", "2026-11-25", "2026-11-25");
  r = changeInput(r, "day1_date", "2026-11-18", "2026-11-18", once);
  assert.deepEqual(r.inputs.day1_date, [{ value: "2026-11-18", date: "2026-11-18" }]);
  // a patient corrected before this fix: both entries are stored, the schedule still reads the 25th and the card says so
  const old = addInput(addInput(EMPTY_RECORD, "day1_date", "2026-11-25", "2026-11-25"), "day1_date", "2026-11-18", "2026-11-18");
  assert.equal(currentInput(old, "day1_date")?.value, "2026-11-25");
  assert.equal(changeInput(old, "day1_date", "2026-11-18", "2026-11-18", once).inputs.day1_date.length, 1);
  assert.deepEqual(changeInput(EMPTY_RECORD, "arm", "A", "2026-11-18", once).inputs.arm, [{ value: "A", date: "2026-11-18" }]);
  assert.equal(old.inputs.day1_date.length, 2); // never changed in place
});

test("a question asked at several visits or with an event keeps the other answers", () => {
  const visits = { kind: "visits" as const, days: ["2026-01-01", "2026-01-22", "2026-02-12"] };
  let r = changeInput(EMPTY_RECORD, "anc", 900, "2026-01-01", visits);
  r = changeInput(r, "anc", 1500, "2026-01-22", visits);
  r = changeInput(r, "anc", 1600, "2026-01-21", visits);   // the lab was a day before that visit: the same answer, corrected
  assert.deepEqual(r.inputs.anc.map((e) => e.value), [900, 1600]);
  assert.equal(changeInput(r, "anc", 2000, "2026-02-12", visits).inputs.anc.length, 3);
  const events = { kind: "events" as const, days: ["2026-01-05", "2026-02-05"] };
  r = changeInput(changeInput(EMPTY_RECORD, "resume", "2026-01-20", "2026-01-20", events), "resume", "2026-02-20", "2026-02-20", events);
  r = changeInput(r, "resume", "2026-02-15", "2026-02-15", events);
  assert.deepEqual(r.inputs.resume.map((e) => e.value), ["2026-01-20", "2026-02-15"]);
  const open = { kind: "open" as const, days: [] };
  r = changeInput(changeInput(EMPTY_RECORD, "x", "a", "2026-01-10", open), "x", "b", "2026-01-20", open);
  assert.equal(r.inputs.x.length, 2);
  r = changeInput(r, "x", "c", "2026-01-15", open);
  assert.deepEqual(r.inputs.x.map((e) => e.value), ["a", "c"]);
  assert.equal(currentInput(r, "x")?.value, "c");
});

test("when a question is asked: once, at each of its visits, or with each time its event was logged", () => {
  const input = (id: string, type: string, stage: string, note: string | null = null) => ({ id, type, stage, note, choices: null, triggers: [] });
  const visit = (id: string, note: string | null = null) => ({ id, name: id, period: "", mode: "", week: null, day: null, day_from: null, day_to: null, window_before: null, window_after: null, note });
  const o = { periods: [], decisions: [], activities: [], inputs: [], visits: [visit("V1"), visit("V2"), visit("V3"), visit("V4", "every 3 weeks")],
    events: [{ id: "E1", name: "Hold", trigger: "", changes_dates: true, effects: [], inputs: ["resume"] }] };
  const result = { visits: [{ visit: "V1", status: "done", date: "2026-01-01" }, { visit: "V2", status: "planned", date: "2026-01-08" },
    { visit: "V3", status: "planned", date: "2026-01-15" }, { visit: "V4", n: 1, status: "planned", date: "2026-02-01" }, { visit: "V4", n: 2, status: "planned", date: "2026-02-22" }] };
  assert.equal(whenAsked(o, result, input("day1_date", "date", "initial", "anchor for every visit"), {}).kind, "once");
  assert.equal(whenAsked(o, result, input("eligible", "choice", "V1"), {}).kind, "once");
  assert.equal(whenAsked(o, result, input("site", "choice", "V1", "picks Day 7 or Day 14 for V3"), {}).kind, "once");
  assert.deepEqual(whenAsked(o, result, input("anc", "number", "V4"), {}), { kind: "visits", days: ["2026-02-01", "2026-02-22"] });
  assert.deepEqual(whenAsked(o, result, input("ok", "bool", "V1", "asked at V1-V3; within 90-110%"), {}).days, ["2026-01-01", "2026-01-08", "2026-01-15"]);
  assert.equal(whenAsked(o, null, input("ok", "bool", "V1", "asked at V1, V2 and V3"), {}).kind, "open");
  assert.equal(whenAsked(o, result, input("last_dose", "date", "ongoing"), {}).kind, "open");
  const logged = { E1: [{ value: "2026-01-05", date: "2026-01-05" }] };
  assert.deepEqual(whenAsked(o, result, input("resume", "date", "any"), logged), { kind: "events", days: ["2026-01-05"] });
});

test("dates as staff type them, and the kind of answer an input takes", () => {
  assert.equal(dmyToIso("4/1/2027"), "2027-01-04");
  assert.equal(dmyToIso("31/04/2027"), null);
  assert.equal(dmyToIso("2027-01-04"), null);
  assert.equal(inputKind({ id: "I1", type: "date" }), "date");
  assert.equal(inputKind({ id: "I2", type: "cohort", choices: ["A", "B"] }), "choice");
  assert.equal(inputKind({ id: "I3", type: "yes_no" }), "yes_no");
  assert.equal(inputKind({ id: "I4", type: "number" }), "number");
  assert.equal(inputKind({ id: "I5", type: "free text of its own" }), "text");
});

test("the enrolment visit comes from this patient's schedule once the deciding start question is answered", async () => {
  const { entryVisitsFor, offPathVisits } = await import("../src/features/brief/record.ts");
  const sub = { id: "substudy", name: "Substudy", type: "choice", choices: ["SSA-P2", "SS2"], drives: true } as any;
  const enrolment = { entryVisits: [{ id: "SSA_SCR" }], entryFromSchedule: true, startInputs: [sub], inputs: [sub], visits: [] } as any;
  const preview = { asOf: "2027-01-01", visits: [
    { visit: "SSA_SCR", n: 1, name: "SSA-P2 Screening", status: "not_applicable" },
    { visit: "SS2_SCR", n: 1, name: "SS2 Screening", status: "planned" },
  ] } as any;
  const none = { inputs: {}, visits: {} } as any;
  assert.deepEqual(entryVisitsFor(enrolment, none, preview).visits, []);
  assert.equal(entryVisitsFor(enrolment, none, preview).waitingFor[0].id, "substudy");
  const chosen = { inputs: { substudy: [{ value: "SS2", date: "2027-01-01" }] }, visits: { SSA_SCR: [{ n: 1, date: "2027-01-01" }] } } as any;
  assert.deepEqual(entryVisitsFor(enrolment, chosen, preview).visits, [{ id: "SS2_SCR", name: "SS2 Screening" }]);
  assert.deepEqual(offPathVisits(chosen, preview), ["SSA_SCR"]);
  // the program engine (no entryFromSchedule) keeps its fixed entry visit
  assert.deepEqual(entryVisitsFor({ ...enrolment, entryFromSchedule: false }, none, null).visits, [{ id: "SSA_SCR" }]);
});
