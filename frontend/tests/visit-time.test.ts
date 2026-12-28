import test from "node:test";
import assert from "node:assert/strict";
import { hasTime, todayWords } from "../src/features/clinical/visitTime.ts";

test("a time is shown only when somebody entered one", () => {
  for (const at of ["2026-12-27T00:00:00+00:00", "2026-12-27T00:00:00Z", "2026-12-27T00:00:00.000Z", "2026-12-27", "", null]) assert.equal(hasTime({ scheduled_date: at }), false, String(at));
  assert.equal(hasTime({ scheduled_date: "2026-12-27T08:30:00+00:00" }), true);
  assert.equal(hasTime({ scheduled_date: "2026-12-27T08:30:00+00:00", source: "brief" }), false);
  assert.equal(todayWords({ scheduled_date: "2026-12-27T00:00:00+00:00" }, "2026-12-27"), "Time to be confirmed");
  assert.match(todayWords({ scheduled_date: "2026-12-27T08:30:00+00:00" }, "2026-12-27"), /^\d+:\d\d/);
});

test("a visit planned earlier that can still take place says so", () => {
  const v = { scheduled_date: "2026-12-24", window_end: "2026-12-27", source: "brief" };
  assert.equal(todayWords(v, "2026-12-27"), "Last day today · planned for 24 Dec");
  assert.equal(todayWords(v, "2026-12-26"), "Planned for 24 Dec");
});
