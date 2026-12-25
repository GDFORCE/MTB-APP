import assert from "node:assert/strict";
import test from "node:test";
import { notReached, patientsWillSeeEachOther } from "../src/features/chat/groups.ts";

const pi = { role: "pi" }, patient = { role: "patient" };

test("staff confirm only when patients would see each other", () => {
  assert.equal(patientsWillSeeEachOther([pi, patient]), false);
  assert.equal(patientsWillSeeEachOther([patient, patient]), true);
  assert.equal(patientsWillSeeEachOther([patient], [pi, patient]), true);
  assert.equal(patientsWillSeeEachOther([pi], [patient, patient]), false);   // already together: a new colleague changes nothing
});

test("who a message to a trial does not reach", () => {
  assert.equal(notReached({ no_app: 0, left: 0 }), "");
  assert.equal(notReached({ no_app: 1, left: 2 }), "1 patient has not joined the app yet and 2 patients left the study");
});
