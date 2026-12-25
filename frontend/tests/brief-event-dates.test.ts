// An event's date questions (2026-12-16): only the event's own day is filled in from the day it happened; any other
// date (a dose hold's resume date) is asked and, while missing, listed as still to enter for that occurrence.
import { test } from "node:test";
import assert from "node:assert/strict";
import { isEventDay, neededDates, pendingEventDates, type BInput, type BOutline } from "../src/features/brief/timeline.ts";

const inp = (id: string, type: string): BInput => ({ id, type, stage: "any", choices: null, triggers: [], note: null });
const outline: BOutline = {
  periods: [], visits: [], decisions: [], activities: [],
  events: [
    { id: "E8", name: "Dose delay", trigger: "", changes_dates: true, effects: [], inputs: ["e8_date", "e8_case", "e8_resume_date"] },
    { id: "E4", name: "Withdrawal", trigger: "", changes_dates: true, effects: [], inputs: ["withdrawal_date"] },
  ],
  inputs: [inp("e8_date", "date"), inp("e8_case", "choice"), inp("e8_resume_date", "date"), inp("withdrawal_date", "date")],
};

test("the event's own date and a sole date question are the event's day; a resume date is not", () => {
  assert.equal(isEventDay(outline, "E8", "e8_date"), true);
  assert.equal(isEventDay(outline, "E8", "e8_resume_date"), false);
  assert.equal(isEventDay(outline, "E4", "withdrawal_date"), true);
});

test("a resume date is still to enter until one is dated on or after the latest hold", () => {
  const hold = (d: string) => ({ value: d, date: d });
  assert.deepEqual(pendingEventDates(outline, {}), []);
  let p = pendingEventDates(outline, { E8: [hold("2027-02-10")] });
  assert.deepEqual(p.map((x) => [x.input.id, x.eventDate]), [["e8_resume_date", "2027-02-10"]]);
  assert.deepEqual(pendingEventDates(outline, { E8: [hold("2027-02-10")], e8_resume_date: [hold("2027-02-24")] }), []);
  // a second hold: the first hold's resume date does not count for it
  p = pendingEventDates(outline, { E8: [hold("2027-02-10"), hold("2027-05-03")], e8_resume_date: [hold("2027-02-24")] });
  assert.deepEqual(p.map((x) => [x.input.id, x.eventDate]), [["e8_resume_date", "2027-05-03"]]);
});

test("a date many visits wait for is asked at the top until it is entered", () => {
  const visit = (id: string) => ({ id }) as BOutline["visits"][number];
  const o: BOutline = { ...outline, visits: [visit("V2"), visit("V3")] };
  const general = [inp("baseline_date", "date"), inp("weight", "number")];
  const pending = [{ input: "baseline_date", neededFor: ["V2", "V3", "D1"] }, { input: "weight", neededFor: ["V2"] }];
  assert.deepEqual(neededDates(o, general, pending, {}).map((n) => [n.input.id, n.visits]), [["baseline_date", 2]]);
  assert.deepEqual(neededDates(o, general, pending, { baseline_date: [{ value: "2026-12-25", date: "2026-12-25" }] }), []);
  assert.deepEqual(neededDates(o, general, undefined, {}), []);
});
