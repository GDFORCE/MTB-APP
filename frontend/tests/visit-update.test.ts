import test from "node:test";
import assert from "node:assert/strict";
import { againByAnswer, againChoices, againDay, againQuestions, allowedDates, answerInstead, briefVisitOf, endsScreening, endTitle, eventEntries, leavingChoices, leavingEvents, leftTooEarly, monthDays, screenAgain, stillToCome, timesText, typedAnswers, undoAgain, visitOnDay, visitTiming } from "../src/features/brief/visitUpdate.ts";
import { enteredCount, enteredList, markLeft, undoLeft } from "../src/features/brief/record.ts";

const week6 = { date: "2026-12-20", earliest: "2026-12-18", latest: "2026-12-22" };

test("how urgent a visit is", () => {
  assert.deepEqual([visitTiming(week6, "2026-12-22"), visitTiming(week6, "2026-12-20"), visitTiming(week6, "2026-12-19"), visitTiming(week6, "2027-01-03")]
    .map((t) => [t.kind, t.label]), [["last", "Last day today"], ["today", "Today"], ["open", "Window open"], ["overdue", "12 days late"]]);
  assert.equal(visitTiming({ date: "2026-12-22" }, "2026-12-22").kind, "today");
  assert.equal(visitTiming({ date: "2026-12-21" }, "2026-12-22").label, "1 day late");
});

test("a visit that is not due yet says how far away it is", () => {
  assert.deepEqual(visitTiming(week6, "2026-12-17"), { kind: "future", label: "In 3 days", late: 0 });
  assert.equal(visitTiming({ date: "2026-12-20" }, "2026-12-19").label, "In 1 day");
  assert.equal(visitTiming({}, "2026-12-19").kind, "open");
});

test("an upcoming visit's row names its patient, visit and occurrence", () => {
  assert.deepEqual(briefVisitOf("brief:3e55-ab:V13:2"), { patientId: "3e55-ab", visit: "V13", n: 2 });
  assert.equal(briefVisitOf("6f1c2a"), null);
});

test("leaving events come first and none is hidden", () => {
  const ev = (id: string, name: string): any => ({ id, name });
  const events = [ev("E1", "Dose delay"), ev("E2", "Lost to follow-up"), ev("E3", "Consent withdrawal"), ev("E4", "Pregnancy")];
  assert.deepEqual(leavingEvents({ events }), { likely: ["E3", "E2"], other: ["E1", "E4"] });
  assert.deepEqual(leavingEvents({ events: [events[0]] }), { likely: [], other: ["E1"] });
});

test("an event saves its own day, its answers and other dates as given", () => {
  const q = (id: string, type: string): any => ({ id, type });
  assert.deepEqual(eventEntries("E1", "2026-12-15", [q("e1_date", "date"), q("last_dose_date", "date"), q("reason", "choice"), q("count", "number"), q("note", "text")],
    (id) => id === "e1_date", { last_dose_date: "2026-12-10", reason: "own choice", count: "2" }, (v) => v || null), [
    { id: "E1", value: "2026-12-15", date: "2026-12-15" },
    { id: "e1_date", value: "2026-12-15", date: "2026-12-15" },
    { id: "last_dose_date", value: "2026-12-10", date: "2026-12-10" },
    { id: "reason", value: "own choice", date: "2026-12-15" },
    { id: "count", value: 2, date: "2026-12-15" },
  ]);
});

test("a month starts on the right weekday", () => {
  const dec = monthDays(2026, 11);  // 1 Dec 2026 is a Tuesday
  assert.deepEqual([dec[0], dec[1], dec.length], [null, "2026-12-01", 32]);
  assert.equal(monthDays(2028, 1).filter(Boolean).length, 29);
});

test("Withdrawn and Dropout each offer the protocol's own events, and only one clear match is chosen", () => {
  const ev = (id: string, name: string): any => ({ id, name });
  const events = [ev("E1", "Dose delay"), ev("E2", "Lost to follow-up"), ev("E3", "Consent withdrawal"), ev("E4", "Death")];
  assert.deepEqual(leavingChoices({ events }, "withdrawn"), { likely: ["E3", "E2", "E4"], other: ["E1"], pick: "E3" });
  assert.deepEqual(leavingChoices({ events }, "dropout"), { likely: ["E2", "E3", "E4"], other: ["E1"], pick: "E2" });
  assert.deepEqual(leavingChoices({ events }, "screen_fail"), { likely: [], other: ["E3", "E2", "E4", "E1"], pick: "" });
  assert.equal(leavingChoices({ events: [...events, ev("E5", "Screening failure")] }, "screen_fail").pick, "E5");
  // Two withdrawals: staff choose. No event for a dropout: nothing is guessed.
  const two = [ev("E4", "Withdrawal of consent"), ev("E6", "Sponsor decision to withdraw")];
  assert.equal(leavingChoices({ events: two }, "withdrawn").pick, "");
  assert.equal(leavingChoices({ events: two }, "dropout").pick, "");
});

test("a patient marked as left by mistake can be put back", () => {
  const before: any = { visits: {}, inputs: { E3: [{ value: "2026-01-02", date: "2026-01-02" }], day1: [{ value: "2026-01-01", date: "2026-01-01" }] } };
  const left = markLeft(before, { how: "withdrawn", date: "2026-12-20", event: "E3" },
    [{ id: "E3", value: "2026-12-20", date: "2026-12-20" }, { id: "why", value: "moved", date: "2026-12-20" }]);
  assert.deepEqual(left.left, { how: "withdrawn", date: "2026-12-20", event: "E3", before: { E3: before.inputs.E3, why: [] } });
  assert.equal(left.inputs.E3.length, 2);
  assert.deepEqual(undoLeft(left, ["why"]), before);
  assert.deepEqual(undoLeft(markLeft(before, { how: "dropout", date: "2026-12-20" })), before);
});

test("undoing it puts the event's questions back exactly, whatever their day", () => {
  const e = (value: string, date = value) => ({ value, date });
  const before: any = { visits: {}, inputs: { why: [e("moved", "2026-12-20")], day1: [e("2026-01-01")] } };
  const qs = ["last_dose_date", "why", "resume_date"];
  const left = markLeft(before, { how: "withdrawn", date: "2026-12-20", event: "E3" },
    [{ id: "E3", ...e("2026-12-20") }, { id: "last_dose_date", ...e("2026-12-15") }, { id: "why", ...e("tired", "2026-12-20") }], qs);
  // A question left empty then and answered later goes too; an answer given the same day before the patient left stays.
  const later = { ...left, inputs: { ...left.inputs, resume_date: [e("2026-12-28")] } };
  assert.deepEqual(undoLeft(later, qs), before);
  // A record saved before the app kept those answers: as it was.
  const { before: _, ...old } = left.left!;
  assert.deepEqual(undoLeft({ ...left, left: old }, qs).inputs, { last_dose_date: [e("2026-12-15")], day1: before.inputs.day1 });
});

test("the allowed dates are written out, and a day still to come is refused", () => {
  const said = (earliest?: string, latest?: string, date?: string) => allowedDates({ earliest, latest, date });
  assert.deepEqual([said("2026-12-18", "2026-12-22"), said("2026-12-30", "2027-01-03"), said("2026-12-20", "2026-12-20"), said("2026-12-18"),
    said(undefined, "2026-12-22"), said(undefined, undefined, "2026-12-20"), said()],
  ["Allowed dates: 18 Dec – 22 Dec 2026", "Allowed dates: 30 Dec 2026 – 3 Jan 2027", "Allowed date: 20 Dec 2026", "Allowed from 18 Dec 2026",
    "Allowed until 22 Dec 2026", "Planned for 20 Dec 2026", ""]);
  assert.deepEqual([stillToCome("2026-12-27", "2026-12-27"), stillToCome("2026-12-01", "2026-12-27")], ["", ""]);
  assert.match(stillToCome("2027-12-24", "2026-12-27"), /^24 Dec 2027 is still to come/);
});

test("one save takes the visit and its answers, each on the visit's day unless it was changed", () => {
  const q = (id: string, type: string) => ({ id, name: id, type }) as never;
  const questions = [q("weight", "number"), q("ok", "yes_no"), q("seen", "date"), q("note", "text")];
  const drafts = { weight: { value: " 71.5 " }, ok: { value: "yes", day: "2026-12-19" }, seen: { value: "2026-12-02" }, note: { value: "  " } };
  const { answers, incomplete } = typedAnswers(questions, drafts, "2026-12-20");
  assert.deepEqual(answers.map((a) => [a.input.id, a.value, a.date]), [["weight", 71.5, "2026-12-20"], ["ok", "yes", "2026-12-19"], ["seen", "2026-12-02", "2026-12-02"]]);
  assert.equal(incomplete, false);
  assert.equal(typedAnswers(questions, { weight: { value: "heavy" } }, "2026-12-20").incomplete, true);
  assert.equal(typedAnswers(questions, { ok: { value: "yes" } }, "").incomplete, true);
  assert.deepEqual(typedAnswers(questions, {}, ""), { answers: [], incomplete: false });
});

// ---- Not eligible: what the protocol allows (2026-12-27) ----
const RESCREEN = { event: "E6", name: "Rescreening", text: "One rescreening", pages: [89], dateInput: "rescreening_date", times: 1, afterDays: 10 };
const AGAIN: any = {
  screeningAgain: { events: [RESCREEN], answers: [{ input: "eligible", value: "retest lab", text: "", pages: [56] }] },
  events: [{ id: "E6", name: "Rescreening", inputs: ["rescreening_date"] }, { id: "E5", name: "Repeat lab test", inputs: ["lab_result"] }],
  inputs: [{ id: "eligible", type: "choice", choices: ["eligible", "not eligible"] }, { id: "tb_result", type: "choice", choices: ["a"] },
    { id: "day1_date", type: "date", choices: null }, { id: "lab_result", type: "choice", choices: ["normal", "high"] }],
};
const NO: any = { visits: {}, inputs: { eligible: [{ value: "not eligible", date: "2026-12-10" }] } };

test("the protocol's own ways to go on come first, and only as often as it allows", () => {
  assert.deepEqual(againChoices(AGAIN, NO, "eligible").open.map((e) => e.name), ["Rescreening"]);
  assert.deepEqual(againChoices(AGAIN, NO, "tb_result").answers, []);                       // that answer belongs to another question
  const once = { ...NO, again: [{ event: "E6", date: "2026-12-20", inputs: {}, visits: {} }] };
  const { open, used } = againChoices(AGAIN, once);
  assert.deepEqual([open.length, used.length], [0, 1]);
  assert.equal(againChoices({ screeningAgain: { events: [{ ...RESCREEN, times: null }], answers: [] } }, once).open.length, 1);
  // "rescreen" as an answer of the question: it asks for the new day, and is not a second choice beside the event
  const both = { screeningAgain: { events: [RESCREEN], answers: [{ input: "eligible", value: "rescreen", text: "", pages: [], event: RESCREEN.event }] } };
  assert.equal(againByAnswer(both, "eligible", "rescreen"), RESCREEN.event);
  assert.equal(againByAnswer(both, "eligible", "not eligible"), null);
  assert.deepEqual(againChoices(both, NO, "eligible").answers, []);
  assert.deepEqual(againChoices({}, NO), { open: [], used: [], answers: [] });               // no rule in the protocol: nothing made up
});

test("the day is filled in only when the protocol gives the number of days", () => {
  assert.equal(againDay(RESCREEN, "2026-12-27"), "2027-01-06");
  assert.equal(againDay({ afterDays: null }, "2026-12-27"), "");
  assert.deepEqual([timesText(1), timesText(3), timesText(null)], ["Allowed once", "Allowed 3 times", ""]);
});

test("a new screening is the protocol's event with its day; another day moves it and an undo takes it out", () => {
  const planned = screenAgain(NO, RESCREEN, "2026-12-20");
  const row = [{ value: "2026-12-20", date: "2026-12-20" }];
  assert.deepEqual(planned.inputs, { ...NO.inputs, E6: row, rescreening_date: row });
  const moved = screenAgain(planned, RESCREEN, "2026-12-22", "2026-12-20");
  assert.deepEqual([moved.inputs.E6.length, moved.inputs.rescreening_date[0].value], [1, "2026-12-22"]);
  assert.deepEqual(undoAgain(moved, RESCREEN, "2026-12-22"), NO);
  assert.deepEqual(Object.keys(screenAgain(NO, { event: "E5", dateInput: null }, "2026-12-20").inputs), ["eligible", "E5"]);
});

test("another answer takes the place of the one just given, on its day", () => {
  assert.deepEqual(answerInstead(NO, "eligible", "retest lab").inputs.eligible, [{ value: "retest lab", date: "2026-12-10" }]);
});

test("the questions of the new screening stay open until they are answered", () => {
  const rec = (inputs: any, event = "E6"): any => ({ visits: {}, inputs, again: [{ event, date: "2026-12-20", failed: "2026-12-10", visits: {},
    inputs: { ...NO.inputs, tb_result: [{ value: "a", date: "2026-12-01" }], day1_date: [{ value: "2027-01-01", date: "2026-12-10" }] } }] });
  assert.deepEqual(againQuestions(AGAIN, rec({})).map((i) => i.id), ["eligible"]);
  assert.deepEqual(againQuestions(AGAIN, rec({ eligible: [{ value: "eligible", date: "2026-12-21" }] })), []);
  assert.deepEqual(againQuestions(AGAIN, rec({}, "E5")).map((i) => i.id), ["eligible", "lab_result"]);   // the repeated test's own result
  assert.deepEqual(againQuestions(AGAIN, NO), []);
});

test("staff are asked what happens next only when the answer ends the study at screening", () => {
  const ended: any = { asOf: "2026-12-10", visits: [], ended: { date: "2026-12-10" }, endedAtScreening: true };
  assert.equal(endsScreening({ ended: null }, ended), true);
  assert.equal(endsScreening(ended, ended), false);                                          // it had ended already
  assert.equal(endsScreening(null, { ...ended, endedAtScreening: false }), false);
  assert.equal(endsScreening(null, { ...ended, left: { how: "withdrawn", date: "2026-12-10" } }), false);
  assert.equal(endsScreening(null, { ...ended, error: "x" }), false);
  assert.equal(endTitle({ id: "eligible" }), "Not eligible");
  assert.equal(endTitle({ id: "consent_signed" }, "consent refused"), "This answer ends the study");
});

const PLAN = { visits: [
  { visit: "V2", n: 1, name: "Visit 2", status: "done", date: "2026-12-17" },
  { visit: "V3", n: 1, name: "Visit 3", status: "planned", date: "2026-12-24", earliest: "2026-12-21", latest: "2026-12-27" },
  { visit: "V4", n: 1, name: "Visit 4", status: "planned", date: "2026-12-26", earliest: "2026-12-26", latest: "2026-12-30" },
  { visit: "V5", n: 1, name: "Visit 5", status: "cancelled", date: "2026-12-24" }] } as any;
const PLAN_RECORD = { inputs: { day1_date: [{ value: "2026-12-17", date: "2026-12-17" }], eligible: [{ value: "yes", date: "2026-12-17" }] },
  visits: { V2: [{ n: 1, date: "2026-12-17", status: "done" as const }] } };

test("21: leaving on the day of a visit names the visit that may have taken place", () => {
  assert.deepEqual(visitOnDay(PLAN, PLAN_RECORD, "2026-12-24"), { visit: "V3", n: 1, name: "Visit 3" });
  assert.equal(visitOnDay(PLAN, PLAN_RECORD, "2026-12-26")?.visit, "V4", "the one planned for that very day");
  assert.equal(visitOnDay(PLAN, PLAN_RECORD, "2026-12-26", { visit: "V3", n: 1 })?.visit, "V3", "the visit the sheet was opened for goes first");
  assert.equal(visitOnDay(PLAN, PLAN_RECORD, "2026-12-17"), null, "a visit is already recorded that day");
  assert.equal(visitOnDay(PLAN, PLAN_RECORD, "2026-12-19"), null);
  assert.equal(visitOnDay(null, PLAN_RECORD, ""), null);
});

test("24: a leaving day before a completed visit is pointed out", () => {
  assert.equal(leftTooEarly(PLAN, PLAN_RECORD, "2026-12-10"), "Visit 2 is recorded as done on 17 Dec, after this day. Check the date.");
  assert.equal(leftTooEarly(PLAN, PLAN_RECORD, "2026-12-17"), null);
  assert.equal(leftTooEarly(PLAN, PLAN_RECORD, ""), null);
});

test("25: what was entered has real names, and Remove takes out only that entry", () => {
  const list = enteredList({ visits: [], events: [] }, PLAN, PLAN_RECORD);
  assert.deepEqual(list.map((x) => [x.kind, x.name, x.text]), [["visit", "Visit 2", "Done on 17 Dec 2026"], ["date", "Day 1 date", "17 Dec 2026"], ["answer", "Eligible", "yes (17 Dec 2026)"]]);
  assert.equal(enteredCount(list), "1 visit, 1 date and 1 answer");
  assert.equal(enteredCount([]), "Nothing entered yet");
  assert.deepEqual(list[1].remove(PLAN_RECORD), { ...PLAN_RECORD, inputs: { eligible: PLAN_RECORD.inputs.eligible } });
});
