import assert from "node:assert/strict";
import test from "node:test";
import { deadlinesOf, dueWords, isSerious, seriousProblem, timeAsTyped, timeOf } from "../src/features/brief/seriousDeadlines.ts";

test("both deadlines count from when somebody heard of it", () => {
  const due = deadlinesOf("2026-12-27", "09:15")!;
  assert.equal(dueWords(due.first), "28 Dec, 09:15");
  assert.equal(dueWords(due.full), "10 Jan 2027");
  assert.equal(dueWords(deadlinesOf("2026-12-31", "23:50")!.first), "1 Jan, 23:50");
  assert.equal(deadlinesOf("2026-12-27", ""), null);
});

test("a time is read as it is typed", () => {
  assert.deepEqual(["9", "91", "915", "0915", "09:15"].map(timeAsTyped), ["9", "91", "9:15", "09:15", "09:15"]);
  assert.deepEqual(["9:15", "24:00", "09:61", "9"].map(timeOf), ["09:15", "", "", ""]);
});

test("only the protocol's own event for it counts as one", () => {
  assert.deepEqual(["Serious adverse event", "SAE reported", "serious_adverse_event", "Adverse event", "Rescue"].map(isSerious), [true, true, true, false, false]);
});

test("days still to come, or in the wrong order, are pointed out", () => {
  const now = "2026-12-27T10:00";
  assert.equal(seriousProblem("2026-12-26", "2026-12-27", "09:15", now), "");
  assert.match(seriousProblem("2026-12-28", "2026-12-28", "09:15", now), /still to come/);
  assert.match(seriousProblem("2026-12-26", "2026-12-27", "10:30", now), /heard of it is still to come/);
  assert.match(seriousProblem("2026-12-27", "2026-12-26", "09:15", now), /after you heard/);
});
