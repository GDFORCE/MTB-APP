import test from "node:test";
import assert from "node:assert/strict";
import { stepProblem, stepsOf } from "../src/features/invite/steps.ts";

test("only the steps that are needed", () => {
  const of = (smo: boolean, asksTrials: boolean, trials: number | null, admin = true) => stepsOf({ smo, asksTrials, trials, admin }).join(" ");
  assert.equal(of(false, true, 3), "role person trials check");
  assert.equal(of(true, true, 3), "role person place trials check");
  assert.equal(of(false, true, 0), "role person check");            // nothing to choose yet
  assert.equal(of(false, true, null), "role person trials check");   // not known yet: never left out silently
  assert.equal(of(false, true, 0, false), "role person trials check");   // who asks the administrator needs a trial
  assert.equal(of(false, false, 3), "role person check");            // a CRO's people see all its trials
});

test("a step says what is still wrong", () => {
  const form = { role: null, name: "", nameProblem: "", emailProblem: "", phone: "", places: [], trials: [] };
  assert.equal(stepProblem("role", form, true), "Choose a role.");
  assert.equal(stepProblem("person", form, true), "Write the person's name.");
  assert.equal(stepProblem("person", { ...form, name: "Asha", emailProblem: "Enter the email address." }, true), "Enter the email address.");
  assert.equal(stepProblem("person", { ...form, name: "Asha", phone: "98765" }, true), "Write the full phone number, or leave it empty.");
  assert.equal(stepProblem("person", { ...form, name: "Asha", phone: "+91 98765 43210" }, true), "");
  assert.equal(stepProblem("place", form, true), "Choose where this person works.");
  assert.deepEqual([stepProblem("trials", form, true), stepProblem("trials", form, false)], ["", "Choose at least one trial."]);
});
