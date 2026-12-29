import test from "node:test";
import assert from "node:assert/strict";
import { attentionRows, trialLine } from "../src/features/clinical/attention.ts";

const task = (type: string, patient: string, title: string, extra: any = {}): any =>
  ({ id: `${type}:${patient}:${title}`, type, title, subtitle: patient, due: null, patient_id: patient, priority: "high", source: "brief", ...extra });

test("most urgent first, one row per patient", () => {
  const { rows, total, summary } = attentionRows([
    task("visit_today", "D", "Today: Week 8", { due_label: "Window open" }),
    task("brief_decision", "C", "Answer: Is the patient eligible?"),
    task("overdue_visit", "B", "Overdue: Week 2", { days_overdue: 4 }),
    task("overdue_visit", "A", "Overdue: Week 6", { days_overdue: 3, source: undefined }),
    task("overdue_visit", "B", "Overdue: Week 1", { days_overdue: 12 }),
    task("brief_decision", "B", "Answer: Dose?"),
    task("window_closes_today", "E", "Window closes today: Week 6"),
  ]);
  assert.deepEqual(rows.map((r) => [r.subject, r.what, r.when, r.brief]), [
    ["E", "Week 6", "Last day today", true],
    ["B", "2 overdue visits", "Oldest 12 days", true],
    ["A", "Week 6", "3 days late", false],
    ["C", "Is the patient eligible?", "Answer needed", true],
    ["D", "Week 8", "Window open", true],
  ]);
  assert.equal(total, 7);
  assert.equal(summary, "1 closing today  ·  3 overdue  ·  2 questions  ·  1 window open");
});

test("a request to invite somebody comes after every patient, one row each", () => {
  const { rows, total, summary } = attentionRows([
    { id: "r", type: "team_request", title: "Dr. Meera Iyer wants to invite Priya Nair", subtitle: "Study Coordinator, for SC-101", due: null, request_id: "7", priority: "high" } as any,
    task("visit_today", "D", "Today: Week 8", { due_label: "Window open" }),
  ]);
  assert.deepEqual(rows.map((r) => [r.kind, r.subject, r.when, r.patientId, r.requestId]), [
    ["visit_today", "D", "Window open", "D", undefined],
    ["team_request", "Dr. Meera Iyer wants to invite Priya Nair", "Answer needed", "", "7"],
  ]);
  assert.equal(total, 2);
  assert.equal(summary, "1 window open  ·  1 request");
});

test("messages and schedule reviews are left out", () => {
  const { rows, total } = attentionRows([
    task("unread_messages", "", "3 unread messages", { patient_id: undefined }),
    task("schedule_review", "", "Review visit schedule", { patient_id: undefined }),
  ]);
  assert.deepEqual([rows.length, total], [0, 0]);
});

// Owner, 2026-12-29: a hospital's office does not know a patient by a number alone.
test("a hospital's own list says the trial and the PI, a PI's list does not", () => {
  const { rows } = attentionRows([
    task("window_closes_today", "3003", "Window closes today: Visit 3", { trial_name: "Hemorrhoid study", trial_code: "ABC-101", pi_name: "Dr Kiran Das" }),
    task("overdue_visit", "3004", "Overdue: Visit 2", { days_overdue: 2, trial_name: "XYZ-204", trial_code: "XYZ-204", pi_name: "" }),
    task("visit_today", "3005", "Today: Visit 1"),
  ]);
  assert.deepEqual(rows.map((r) => [r.subject, r.trial, r.pi]), [
    ["Patient 3003", "ABC-101", "Dr Kiran Das"],
    ["Patient 3004", "XYZ-204", ""],
    ["3005", undefined, undefined],
  ]);
  assert.equal(trialLine({ trial_code: "ABC-101", trial_name: "Hemorrhoid study" }), "ABC-101 · Hemorrhoid study");
  assert.equal(trialLine({ trial_code: "ABC-101", trial_name: "ABC-101" }), "ABC-101");
});
