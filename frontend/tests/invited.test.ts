import assert from "node:assert/strict";
import test from "node:test";
import { invitedCounts, invitedStatus } from "../src/features/clinical/invited.ts";

const waiting = { status: "pending", expires_at: "2026-12-28T12:00:00Z" };
const over = { status: "expired", expires_at: "2026-12-24T12:00:00Z" };

test("an invited patient's status says until when the code works, or that it ran out", () => {
  assert.deepEqual(invitedStatus(waiting), { words: "Waiting to join · code works until 28 Dec", over: false });
  assert.deepEqual(invitedStatus(over), { words: "Code ran out on 24 Dec", over: true });
  assert.equal(invitedStatus({ status: "pending" }).words, "Waiting to join");
});

test("the button counts the two kinds", () => {
  assert.equal(invitedCounts([waiting, waiting, over]), "2 waiting to join · 1 code ran out");
  assert.equal(invitedCounts([over, over]), "2 codes ran out");
});
