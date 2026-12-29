import test from "node:test";
import assert from "node:assert/strict";
import { daysLine, patientsText, weekByTrial, weekOf } from "../src/features/clinical/weekByTrial.ts";

test("the week is the Calendar's: Sunday first, or Monday first when that is set", () => {
  assert.deepEqual(weekOf("2026-12-29"), ["2026-12-27", "2027-01-02"]);
  assert.deepEqual(weekOf("2026-12-29", 1), ["2026-12-28", "2027-01-03"]);
  assert.deepEqual(weekOf("2026-12-27", 1), ["2026-12-21", "2026-12-27"]);
});

test("each trial says how many patients come this week, a patient once, the most first", () => {
  const visit = (day: string, trial: string, patient: string) => ({ day, trial_id: trial, protocol_id: trial.toUpperCase(), title: "Study", patient });
  const { trials, patients } = weekByTrial([
    visit("2026-12-31", "a", "1"), visit("2026-12-29", "b", "2"), visit("2026-12-29", "b", "3"), visit("2026-12-30", "b", "2"),
    visit("2026-12-26", "a", "4"), visit("2027-01-03", "c", "5"),
  ], weekOf("2026-12-29"));
  assert.deepEqual(trials.map((t) => [t.code, t.patients, daysLine(t.days, "2026-12-29")]), [["B", 2, "Today, Wed 30"], ["A", 1, "Thu 31"]]);
  assert.equal(patients, 3);
  assert.deepEqual([patientsText(1), patientsText(3)], ["1 patient", "3 patients"]);
  assert.deepEqual(weekByTrial([], weekOf("2026-12-29")), { trials: [], patients: 0 });
});
