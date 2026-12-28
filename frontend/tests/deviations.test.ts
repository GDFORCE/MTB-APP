import assert from "node:assert/strict";
import { test } from "node:test";
import { howFar, howMany, question, type Deviation } from "../src/features/clinical/deviationWords.ts";

const visit = (more: Partial<Deviation> = {}): Deviation => ({ patient_id: "p", key: "V1#1", patient: "1007", visit: "Visit 3", what: "", reason: "", reason_by: "", state: "missed", ...more });

test("what the page says about a visit", () => {
  const late = visit({ state: "late", off: "2 days late" }), old = visit({ state: undefined });
  assert.deepEqual([visit(), late, old].map(howFar), ["Missed", "2 days late", ""]);
  assert.deepEqual([visit(), late, old].map(question), ["Why was it missed?", "Why was it done on this day?", "What was the reason?"]);
  assert.deepEqual([howMany([late]), howMany([late, old])], ["1 deviation", "2 deviations"]);
});
