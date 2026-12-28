import test from "node:test";
import assert from "node:assert/strict";
import { ageOn, consentNeeds, formatTime, guardianNeeds, isMinor, NO_CONSENT } from "../src/features/clinical/patientPapers.ts";

test("a patient is a child until the day they turn 18", () => {
  assert.equal(ageOn("2012-08-14", "2026-12-28"), 14);
  assert.ok(isMinor("2008-12-29", "2026-12-28") && !isMinor("2008-12-28", "2026-12-28"));
  assert.ok(!isMinor("", "2026-12-28") && !isMinor("2030-01-01", "2026-12-28"));
});
test("a child needs a parent, an adult only when a helper was chosen", () => {
  assert.match(guardianNeeds(null, true)!, /parent or guardian/);
  assert.equal(guardianNeeds(null, false), null);
  assert.match(guardianNeeds({ name: "Lakshmi", relation: "Carer" }, true)!, /related/);
  assert.equal(guardianNeeds({ name: "Lakshmi", relation: "Mother" }, true), null);
});
test("the signed consent needs a day, a time and a version, and is never in the future", () => {
  const now = { day: "2026-12-28", time: "10:00" }, c = { ...NO_CONSENT, time: "09:30", version: "2.0" };
  assert.match(consentNeeds(c, "", now)!, /day/);
  assert.match(consentNeeds({ ...c, time: "25:00" }, "2026-12-01", now)!, /time/);
  assert.match(consentNeeds({ ...c, version: " " }, "2026-12-01", now)!, /version/);
  assert.equal(consentNeeds(c, "2026-12-28", now), null);
  assert.match(consentNeeds({ ...c, time: "10:01" }, "2026-12-28", now)!, /future/);
  assert.equal(formatTime("1040"), "10:40");
});
