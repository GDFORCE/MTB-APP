import test from "node:test";
import assert from "node:assert/strict";
import { lastSeen, longDay, OTHER, whyChoices, whyText } from "../src/features/org-admin/whyChanged.ts";

test("the list says left the hospital, or the right word for the others", () => {
  assert.deepEqual([undefined, "site", "sponsor", "cro", "smo"].map((k) => whyChoices(k)[0]),
    ["Left the hospital", "Left the hospital", "Left the company", "Left the CRO", "Left the SMO"]);
  assert.equal(whyText("Long leave", ""), "Long leave");
  assert.equal(whyText(OTHER, " a "), "");
  assert.equal(whyText(OTHER, " Retired "), "Retired");
  assert.equal(whyText("", ""), "");
});
test("when somebody was last seen", () => {
  const now = new Date(2026, 11, 28, 9);
  const on = (d: Date) => lastSeen(d.toISOString(), now);
  assert.equal(on(new Date(2026, 11, 28, 1)), "last seen today");
  assert.equal(on(new Date(2026, 11, 27, 23)), "last seen yesterday");
  assert.equal(on(new Date(2026, 11, 1)), "last seen 27 days ago");
  assert.equal(on(new Date(2026, 7, 20)), "last seen 4 months ago");
  assert.equal(lastSeen(null, now), "last seen: not known");
  assert.equal(longDay("2027-01-10"), "10 Jan 2027");
});
