import assert from "node:assert/strict";
import test from "node:test";
import { ANSWER_MS, QUIET_MS, afterAway, hold, isBusy, leftByChoice, leftQuietly, pageLeft, passwordAsked, quiet, signedOutQuietly } from "../src/auth/quiet.ts";

test("the question comes after 15 quiet minutes and the sign-out 20 seconds later", () => {
  assert.deepEqual(quiet(0, QUIET_MS - 1), { state: "working" });
  assert.deepEqual(quiet(0, QUIET_MS), { state: "asking", seconds: 20 });
  assert.deepEqual(quiet(0, QUIET_MS + 15_000), { state: "asking", seconds: 5 });
  assert.deepEqual(quiet(0, QUIET_MS + ANSWER_MS), { state: "over" });
});

test("on a phone the time away does not count", () => {
  const hour = 60 * 60_000;
  assert.equal(quiet(afterAway(0, 60_000, 60_000 + hour), 60_000 + hour).state, "working");
  // 14 minutes before, one hour away, then two minutes more: that is 16 quiet minutes on the screen
  const last = afterAway(0, 14 * 60_000, 14 * 60_000 + hour);
  assert.equal(quiet(last, 16 * 60_000 + hour).state, "over");
});

test("a file being sent keeps the person signed in until it is done", () => {
  const first = hold(), second = hold();
  first(); first();
  assert.equal(isBusy(), true);
  second();
  assert.equal(isBusy(), false);
});

test("after Sign out the sign-in page comes, and then Home", () => {
  assert.equal(passwordAsked(), false);
  leftByChoice();
  assert.equal(passwordAsked(), true);
  assert.equal(signedOutQuietly(), false);                 // no "you were away" note
  assert.equal(pageLeft("a"), "");
  assert.equal(passwordAsked(), false);
});

test("only the same person comes back to the page", () => {
  leftQuietly("a", "/patients/1");
  assert.equal(signedOutQuietly(), true);
  assert.equal(pageLeft("b"), "");
  assert.equal(pageLeft("a"), "");
  leftQuietly("a", "/patients/1");
  assert.equal(pageLeft("a"), "/patients/1");
  assert.equal(signedOutQuietly(), false);
});
