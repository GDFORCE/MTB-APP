import test from "node:test";
import assert from "node:assert/strict";
import { marked, sideText } from "../src/features/brief/protocolWords.ts";
import { programVisitRows } from "../src/features/brief/record.ts";

const visit = (x: object) => ({ id: "V", name: "V", period: "", week: null, day: null, day_from: null, day_to: null, window_before: null, window_after: null, mode: "", note: null, pages: [], ...x });
const on = (text: string, v: object) => marked(text, visit(v)).filter((p) => p.on).map((p) => p.text);

test("the visit's own day, week and window are marked, no other number", () => {
  assert.deepEqual(on("Visit 3 is on Day 8 (± 1 day), Visit 4 on Day 80 and Day 18.", { day: 8, window_before: 1, window_after: 1 }), ["Day 8", "± 1 day"]);
  assert.deepEqual(on("Screening: Day −28 to −1", { day_from: -28, day_to: -1 }), ["Day −28 to −1"]);
  assert.deepEqual(on("W2 (± 3D), W20", { week: "2", window_before: 3, window_after: 3 }), ["W2", "± 3D"]);
  assert.equal(marked("Anything", undefined)[0].on, false);
  assert.equal(marked("On Day 8.", visit({ day: 8 })).map((p) => p.text).join(""), "On Day 8.");
});

test("both places of a difference carry their page", () => {
  assert.equal(sideText({ text: "Day 30", pages: [3] }), "Page 3: Day 30");
  assert.equal(sideText({ text: "Day 29", pages: [] }), "Day 29");
});

test("a patient reads the simple name and what happens, else the protocol's name", () => {
  const rows = programVisitRows({ patient: { trial_id: "t" }, schedule: { asOf: "2026-12-01", visits: [
    { visit: "V4", n: 2, name: "End of treatment", status: "planned", date: "2026-12-20", plain: "Last treatment visit", what: "Blood test." },
    { visit: "V5", name: "Follow-up", status: "planned", date: "2026-12-30" }] } });
  assert.deepEqual(rows.map((r) => [r.name, r.what]), [["Last treatment visit (2)", "Blood test."], ["Follow-up", ""]]);
});
