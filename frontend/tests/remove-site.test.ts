import assert from "node:assert/strict";
import { test } from "node:test";
import { removalText, removedLine, staysIn } from "../src/features/sponsor/removeSite.ts";

test("the question names only what there is", () => {
  assert.equal(removalText({ patients: 4, invited: 1, pi_name: "Dr. Neha Rao" }),
    "4 patients are treated here and 1 is invited. The hospital takes no new patients, and the invitation is cancelled. "
    + "The doctors there keep their 4 patients until their visits are finished. Nothing is deleted.");
  assert.equal(removalText({ patients: 0, invited: 0, pi_name: "Dr. Neha Rao" }), "Dr. Neha Rao will no longer see this trial.");
  assert.equal(removalText({ patients: 0, invited: 0, pi_name: "Dr. Neha Rao", pi_joined: false }), "Dr. Neha Rao's invitation will stop working.");
  for (const numbers of [{ patients: 1, invited: 0 }, { patients: 0, invited: 2 }, { patients: 3, invited: 2 }]) {
    assert.doesNotMatch(removalText(numbers), /\b0\b|undefined/);
  }
  assert.match(removalText({ patients: 0, invited: 2 }), /^2 patients are invited here\. .*the invitations are cancelled/);
});

test("the other trials and the removed line", () => {
  assert.equal(staysIn(["DEF-208"]), "It stays in your other trial, DEF-208.");
  assert.match(staysIn([]), /leaves your Sites list/);
  assert.equal(removedLine("2026-12-28T06:00:00Z", 4), "removed on 28 Dec 2026, 4 patients");
  assert.equal(removedLine("2026-12-28T06:00:00Z", 0), "removed on 28 Dec 2026");
});
