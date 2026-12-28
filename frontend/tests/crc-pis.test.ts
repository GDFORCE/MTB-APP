import assert from "node:assert/strict";
import { test } from "node:test";
import { about, findPis, initialsOf, lateWords, totals, visitWords, type MyPi, type PiPatient } from "../src/features/clinical/crcPis.ts";

const visit = (name: string, day: string) => ({ id: name, name, seq: 1, scheduled_date: day, status: "upcoming" });
const patient = (more: Partial<PiPatient> = {}): PiPatient =>
  ({ id: "p", subject_id: "1011", full_name: "Maya J", protocol_id: "ABC-101", status: "active", brief: true, next_visit: null, overdue_visit: null, overdue_count: 0, ...more });
const pi = (more: Partial<MyPi> = {}): MyPi =>
  ({ id: "1", name: "Dr Kiran Das", works_here: true, designation: "", hospital: "", email: "", phone: "", trials: [{ id: "t", protocol_id: "ABC-101", title: "Knee" }], patients: [patient()], ...more });

test("numbers, name and place", () => {
  assert.equal(totals([pi(), pi({ patients: [] })]), "2 PIs · 1 patient");
  assert.equal(about(pi()), "Principal Investigator");
  assert.equal(about(pi({ designation: "Head of Surgery", hospital: "North" })), "Head of Surgery · North");
  assert.equal(initialsOf("Dr. Kiran Das"), "KD");
  assert.equal(lateWords(pi()), "");
  assert.equal(lateWords(pi({ patients: [patient({ overdue_count: 1 }), patient({ overdue_count: 2 })] })), "3 late visits");
});

test("a patient's line: late first, then next, else where they stand", () => {
  const today = "2026-12-28", next = visit("Visit 5", "2027-01-04"), late = visit("Visit 2", "2026-12-20");
  assert.deepEqual(visitWords(patient({ next_visit: next }), today), { late: false, text: "Next: Visit 5 · 4\u00a0Jan" });
  assert.deepEqual(visitWords(patient({ next_visit: next, overdue_visit: late, overdue_count: 2 }), today), { late: true, text: "Late: Visit 2 · 20\u00a0Dec · 1 more late" });
  assert.equal(visitWords(patient(), today).text, "No visit planned");
  assert.equal(visitWords(patient({ status: "withdrawn", archived: true }), today).text, "Withdrawn");
  assert.equal(visitWords(patient({ archived: true }), today).text, "Trial archived");
  assert.equal(visitWords(patient({ status: "last_missed" }), today).text, "Last visit missed");
});

test("search by PI, trial and patient", () => {
  const list = [pi(), pi({ id: "2", name: "Dr Neha Rao", trials: [], patients: [] })];
  assert.deepEqual(["kiran", "abc", "1011", "maya", "rao", "zz", ""].map((q) => findPis(list, q).map((p) => p.id).join("")), ["1", "1", "1", "1", "2", "", "12"]);
});

test("the PI of a new patient comes from the trial and is asked only when nobody is on it", async () => {
  const { piOfTrial } = await import("../src/features/clinical/addPatient.ts");
  const kiran = { id: "k", on_trial: true }, neha = { id: "n", on_trial: true }, asha = { id: "a", on_trial: false };
  assert.deepEqual(piOfTrial([asha, kiran], "k"), { id: "k", choices: [kiran] });
  assert.deepEqual(piOfTrial([kiran, neha, asha], "n"), { id: "n", choices: [kiran, neha] });
  assert.equal(piOfTrial([kiran, neha], "a").id, "k");
  assert.deepEqual(piOfTrial([asha, { id: "b" }], "a"), { id: null, choices: [asha, { id: "b" }] });
  assert.equal(piOfTrial([asha]).id, "a");
  assert.deepEqual(piOfTrial([]), { id: null, choices: [] });
});

test("a trial page shows the numbers once when one hospital has them all", async () => {
  const { onlyHospital } = await import("../src/features/patient/studyState.ts");
  const site = { name: "Apollo", recruitment: { screened: 3, active: 2, withdrawn: 1 } };
  const page = { recruitment: { screened: 3, active: 2, withdrawn: 1, completed: 0 }, sites: [site] };
  assert.equal(onlyHospital(page), site);
  assert.equal(onlyHospital({ ...page, sites: [site, site] }), null);
  assert.equal(onlyHospital({ ...page, sites: [] }), null);
  assert.equal(onlyHospital({ ...page, recruitment: { ...page.recruitment, active: 3 } }), null);
  assert.equal(onlyHospital({ ...page, sites: [{ ...site, unclear: true }] }), null);
  assert.equal(onlyHospital({ ...page, removed_sites: [{}] }), null);
});
