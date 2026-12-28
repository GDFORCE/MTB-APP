import test from "node:test";
import assert from "node:assert/strict";
import { loadedDays, monthsBetween, withMonths } from "../src/features/clinical/calendarMonths.ts";

const day = (v: { on: string }) => v.on;

test("months over the end of the year", () => {
  assert.deepEqual(monthsBetween("2026-11-01", "2027-01-31"), ["2026-11", "2026-12", "2027-01"]);
});

test("an answer renews its own months and leaves the others", () => {
  const first = withMonths({}, "2026-11-01", "2027-01-31", [{ on: "2026-12-03" }, { on: "2027-01-05" }], day);
  assert.equal(first["2026-12"].length, 1);
  assert.deepEqual(first["2026-11"], []);
  const second = withMonths(first, "2027-01-01", "2027-03-31", [{ on: "2027-02-01" }], day);
  assert.equal(second["2026-12"].length, 1);     // still there
  assert.deepEqual(second["2027-01"], []);       // the visit is gone from the newer answer
});

test("a month without visits is loaded, a month never read is not", () => {
  const kept = withMonths({}, "2026-11-01", "2026-11-30", [] as { on: string }[], day);
  assert.equal(loadedDays(kept, ["2026-11-30"]), true);
  assert.equal(loadedDays(kept, ["2026-11-30", "2026-12-01"]), false);
});
