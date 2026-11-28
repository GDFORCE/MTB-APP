// The logic behind the flow map input screens (stage B): controls from value types, validation, and building the
// participant record. The screens never compute dates; the backend follower does.
import assert from "node:assert/strict";
import test from "node:test";

import {
  addEntry, answerQuestion, buildAnswer, buildEntry, byLane, confirmRule, controlFor, correctEntry, dateFields, EMPTY_RECORD,
  isDate, isDateTime, parseValue, questionRows, raiseQuestion, recordable, setStepStatus, statusInfo, valueFields, windowText,
} from "../src/features/flowmap/model.ts";
import type { AskSpec, InputSpec, Occurrence } from "../src/features/flowmap/types.ts";

const SAE: InputSpec = {
  id: "sae", name: "Serious adverse event", kind: "INPUT-EVENT", dates: ["onset", "awareness"], timeDates: ["awareness"],
  recordedBy: ["pi", "crc"], neededBy: ["sae_report"],
};
const AE: InputSpec = {
  id: "ae", kind: "INPUT-EVENT", dates: ["onset"], timeDates: [], fields: { grade: { valueType: "number" } }, neededBy: [],
};
const TOX: InputSpec = { id: "tox", kind: "INPUT-VALUE", valueType: "number", dates: ["effective"], timeDates: [], neededBy: [] };

test("each value type gets its control", () => {
  assert.equal(controlFor("boolean"), "switch");
  assert.equal(controlFor("choice"), "choices");
  assert.equal(controlFor("quantity"), "number");
  assert.equal(controlFor("date"), "date");
  assert.equal(controlFor("instant"), "datetime");
  assert.equal(controlFor(undefined), "text");
});

test("dates are validated, never corrected", () => {
  assert.ok(isDate("2028-02-29"));
  assert.ok(!isDate("2027-02-29")); // not a leap year
  assert.ok(isDateTime("2026-02-11T09:30"));
  assert.ok(!isDateTime("2026-02-11T24:00"));
  assert.deepEqual(parseValue("3", { valueType: "number" }), { ok: true, value: 3 });
  assert.deepEqual(parseValue("x", { valueType: "number" }), { ok: false, error: "enter a number" });
  assert.deepEqual(parseValue("CR", { valueType: "choice", choices: ["PR", "SD"] }),
    { ok: false, error: "choose one of PR, SD" });
});

test("an event asks each of its dates; the one hours count from needs its time", () => {
  assert.deepEqual(dateFields(SAE), [{ role: "onset", required: true, withTime: false },
                                     { role: "awareness", required: false, withTime: true }]);
  const bad = buildEntry(SAE, { "date:onset": "2026-02-10", "date:awareness": "2026-02-11" }, "e1");
  assert.ok(!bad.ok && bad.errors["date:awareness"].includes("needs its time"));
  const good = buildEntry(SAE, { "date:onset": "2026-02-10", "date:awareness": "2026-02-11T09:30" }, "e1");
  assert.deepEqual(good, { ok: true, entry: { id: "e1", input: "sae", dates: { onset: "2026-02-10",
                                                                              awareness: "2026-02-11T09:30" }, fields: {} } });
});

test("value fields come from the input's fields, or one value", () => {
  assert.deepEqual(valueFields(AE), [["grade", { valueType: "number" }]]);
  assert.deepEqual(valueFields(TOX).map(([n]) => n), ["value"]);
  const built = buildEntry(AE, { "date:onset": "2026-02-10", "field:grade": "3" }, "ae1");
  assert.ok(built.ok && built.entry.fields.grade === 3);
  assert.ok(!buildEntry(AE, { "date:onset": "2026-02-10" }, "ae2").ok); // the grade is required
});

test("only the named roles may answer, and an ask never takes a date", () => {
  const ask: AskSpec = { id: "related", kind: "ASK-CLASSIFY", text: "Related to the study drug?",
                         answer: { valueType: "boolean" }, roles: ["pi"], neededBy: [] };
  assert.deepEqual(buildAnswer(ask, "yes", "2026-03-01", "crc"), { ok: false, error: "only pi may answer" });
  assert.deepEqual(buildAnswer(ask, "yes", "2026-03-01", "pi"),
    { ok: true, answer: { ask: "related", value: true, date: "2026-03-01", by: "pi" } });
  const dated: AskSpec = { ...ask, answer: { valueType: "date" } };
  assert.ok(!buildAnswer(dated, "2026-03-05", "2026-03-01", "pi").ok);
});

test("the record keeps corrections and replaces a status for the same occurrence", () => {
  let r = addEntry(EMPTY_RECORD, { id: "ae1", input: "ae", dates: { onset: "2026-02-10" }, fields: { grade: 3 } });
  r = correctEntry(r, "ae1", { id: "ae1b", input: "ae", dates: { onset: "2026-02-10" }, fields: { grade: 2 } },
                   "grade entered wrongly");
  assert.equal(r.entries.length, 2);
  assert.equal(r.entries[1].supersedes, "ae1");
  r = setStepStatus(r, "dose#c1", "done", "2026-01-05");
  r = setStepStatus(r, "dose#c1", "done", "2026-01-06");
  assert.deepEqual(r.steps, [{ key: "dose#c1", status: "done", date: "2026-01-06" }]);
});

test("one tap confirms a rule created at runtime", () => {
  const map: Record<string, any> = { arrows: [{ id: "a_new", origin: "runtime" }, { id: "a_old" }], steps: [] };
  const confirmed = confirmRule(map, "a_new");
  assert.equal(confirmed.arrows[0].confirmed, true);
  assert.equal(confirmed.arrows[1].confirmed, undefined);
  assert.equal(map.arrows[0].confirmed, undefined); // the original is not changed
});

test("the schedule groups by lane and shows windows and statuses in words", () => {
  const occ = (o: Partial<Occurrence>): Occurrence => ({ key: "v#1", step: "v", kind: "VISIT", target: "2026-03-15",
    earliest: "2026-03-15", latest: "2026-03-15", status: "upcoming", projected: false, ...o });
  const list = [occ({ key: "dose#c1", step: "dose", lane: "treatment", earliest: "2026-01-03", latest: "2026-01-07",
                      target: "2026-01-05" }),
                occ({ key: "sae_report#e:s1", step: "sae_report", lane: null, status: "overdue" }),
                occ({ key: "dose#c2", step: "dose", lane: "treatment", status: "done" })];
  assert.deepEqual(byLane(list).map((g) => [g.lane, g.items.length]), [["treatment", 2], ["Events and tasks", 1]]);
  assert.equal(windowText(list[0]), "2026-01-03 to 2026-01-07");
  assert.equal(windowText(occ({ windowPending: "Q1" })), "window not stated (Q1)");
  assert.equal(windowText(occ({ allowed: [["2026-06-04", "2026-06-05"], ["2026-06-08", "2026-06-08"]] })),
    "2026-06-04 to 2026-06-05; 2026-06-08");
  assert.deepEqual(recordable(list, "dose").map((o) => o.key), ["dose#c1"]);
  assert.equal(statusInfo("blocked").label, "Blocked by a check");
});

test("questions are listed in one place, answered, and staff can raise their own", () => {
  const map: Record<string, any> = { questions: [{ id: "Q1", text: "What window applies to the follow-up call?" }] };
  const raised = raiseQuestion(map, "Does the call count if the participant is in hospital?", "fu_call", "crc", "2026-05-02");
  assert.ok(raised.ok);
  const m2 = raised.map;
  assert.deepEqual(m2.questions[1], { id: "S2", text: "Does the call count if the participant is in hospital?",
                                      about: "fu_call", raisedBy: "crc", date: "2026-05-02" });
  assert.deepEqual(raiseQuestion(map, "  ", "fu_call", "crc", "2026-05-02"), { ok: false, error: "write the question" });
  const answered = answerQuestion({}, "Q1", "±7 days (protocol section 6.2)", "pi", "2026-05-03");
  assert.ok(answered.ok);
  const result = { reviewerQuestions: [{ id: "Q1", where: ["steps.fu_call.timing.window"], affectsThisSchedule: true }],
                   clarifications: [{ about: "t_later", question: "What does the protocol intend?", reason: "x" }] };
  const rows = questionRows(m2, answered.answers, result);
  assert.deepEqual(rows.map((r) => [r.id, r.kind, !!r.answer]),
    [["Q1", "reviewer", true], ["S2", "staff", false], ["clarify:t_later", "clarification", false]]);
  assert.deepEqual(rows[0].where, ["steps.fu_call.timing.window"]);
});

test("Add Trial sends only the questions raised on the review screen and redraws only with answers the map lacks", async () => {
  const { raisedSince, unapplied } = await import("../src/features/flowmap/model.ts");
  const drawn = { questions: [{ id: "Q1", text: "Window?" }, { id: "Q2", text: "Until?", answer: { text: "death", by: "pi", date: "2026-03-01" } }] };
  const current = { questions: [...drawn.questions, { id: "S1", text: "Last dose given?", about: "safety_visit", raisedBy: "crc" }] };
  assert.deepEqual(raisedSince(drawn, current).map((q) => q.id), ["S1"]);
  assert.deepEqual(raisedSince(drawn, drawn), []);
  const answers = {
    Q1: { text: "±7 days", by: "pi", date: "2026-03-05" },   // new: redraw applies it
    Q2: { text: "death", by: "pi", date: "2026-03-01" },     // already in the drawn map
    S1: { text: "yes", by: "pi", date: "2026-03-05" },       // raised here: saved with the trial, not redrawn
  };
  assert.deepEqual(Object.keys(unapplied(drawn, answers)), ["Q1"]);
});
