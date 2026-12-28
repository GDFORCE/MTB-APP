import assert from "node:assert/strict";
import test from "node:test";
import { siteDone, visitsDone } from "../src/features/sponsor/homeWords.ts";
import { findInvestigators, investigatorsFromSites, investigatorsLine } from "../src/features/sponsor/investigators.ts";

test("the circle says how many of the visits that were due were done", () => {
  const line = (n?: number) => visitsDone(n).line;
  assert.deepEqual([100, 90].map(line), ["Most visits are done", "Most visits are done"]);
  assert.deepEqual([89, 75].map(line), ["Some visits are missed or late", "Some visits are missed or late"]);
  assert.deepEqual([74, 0].map(line), ["Many visits are missed or late", "Many visits are missed or late"]);
  assert.deepEqual(visitsDone(undefined), { value: "–", line: "No visits due yet" });
  assert.equal(visitsDone(0).value, "0%");
  assert.equal(siteDone({ id: "a", name: "A", visitCompliance: 0 }), "0%");
  assert.equal(siteDone({ id: "a", name: "A" }), "No visits due yet");
});

test("a PI is listed once with every hospital, and invited people count", () => {
  const rows = investigatorsFromSites([
    { id: "1", name: "Apollo", status: "active", pis: [{ id: "k", name: "Dr K", email: "k@x.in", department: "Heart", status: "invited" }, { name: "Dr New", email: "New@x.in", status: "invited" }] },
    { id: "2", name: "Care", status: "active", pis: [{ id: "k", name: "Dr K", email: "k@x.in", department: "Heart", status: "active" }, { name: "Dr New", email: "new@x.in", status: "invited" }] },
    { id: "3", name: "Empty", status: "active", pis: [] },
  ]);
  assert.deepEqual(rows.map((pi) => [pi.name, pi.status, pi.hospitals.map((at) => at.name).join("+"), pi.departments.join()]),
    [["Dr K", "active", "Apollo+Care", "Heart"], ["Dr New", "invited", "Apollo+Care", ""]]);
  assert.equal(investigatorsLine(rows), "2 PIs · 1 invited");
  for (const [words, found] of [["care", 2], ["heart", 1], ["new@", 1], ["invited", 1], ["zzz", 0], [" ", 2]] as const) assert.equal(findInvestigators(rows, words).length, found, words);
});
