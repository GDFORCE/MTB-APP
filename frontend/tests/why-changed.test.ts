import test from "node:test";
import assert from "node:assert/strict";
import { OTHER, whyChoices, whyText } from "../src/features/org-admin/whyChanged.ts";

test("the list says left the hospital, or the right word for the others", () => {
  assert.deepEqual([undefined, "site", "sponsor", "cro", "smo"].map((k) => whyChoices(k)[0]),
    ["Left the hospital", "Left the hospital", "Left the company", "Left the CRO", "Left the SMO"]);
  assert.equal(whyText("Long leave", ""), "Long leave");
  assert.equal(whyText(OTHER, " a "), "");
  assert.equal(whyText(OTHER, " Retired "), "Retired");
  assert.equal(whyText("", ""), "");
});
