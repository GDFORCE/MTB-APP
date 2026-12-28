import assert from "node:assert/strict";
import { test } from "node:test";
import { olderPatch, olderStart, olderVisit } from "../src/features/brief/olderVisit.ts";

const TODAY = "2026-12-28";

test("a visit that is due opens as completed today; a late one asks for the day; a later one asks what happened", () => {
  for (const kind of ["today", "last", "open"]) assert.deepEqual(olderStart(kind, TODAY), { status: "done", day: TODAY });
  assert.deepEqual(olderStart("overdue", TODAY), { status: null, day: "" });
  assert.equal(olderStart("future", TODAY).status, null);
});

test("the day it took place is sent, and only for a completed visit", () => {
  assert.deepEqual(olderPatch("done", "2026-12-24", TODAY), { status: "completed", actual_visit_at: "2026-12-24" });
  assert.deepEqual(olderPatch("done", TODAY, TODAY), { status: "completed" });
  assert.deepEqual(olderPatch("missed", "2026-12-24", TODAY), { status: "missed" });
  assert.deepEqual(olderPatch("withdrawn", TODAY, TODAY), { status: "withdrawn" });
});

test("a task row and a calendar row open the same visit", () => {
  const dates = { scheduled_date: "2026-12-20", window_start: "2026-12-18", window_end: "2026-12-22", patient_id: "p", activities: ["ECG"] };
  const task = olderVisit({ ...dates, id: "visit_due:v", visit_instance_id: "v", visit_name: "Week 2" }, "Rekha Das", "0501");
  assert.deepEqual(task, olderVisit({ ...dates, id: "v", name: "Week 2" }, "Rekha Das", "0501"));
  assert.equal(task.latest, "2026-12-22");
  assert.equal(olderVisit(dates, "0501", "0501").subtitle, "");
});
