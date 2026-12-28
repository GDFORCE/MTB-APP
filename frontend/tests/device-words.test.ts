import assert from "node:assert/strict";
import test from "node:test";
import { deviceLine, type Device } from "../src/features/account/deviceWords.ts";
import { moveDay, today } from "../src/lib/today.ts";

const row = (more: Partial<Device>): Device => ({ id: "1", name: "Chrome on Windows", place: "", first_at: new Date(2026, 11, 1).toISOString(), last_at: new Date(2026, 11, 28, 9, 12).toISOString(), here: false, signed_in: true, notices: false, new: false, ...more });

test("a device says when it was used, and never a place nobody told", () => {
  const now = new Date(2026, 11, 28, 18, 0);
  assert.equal(deviceLine(row({}), now), "last used today, 9:12 am");
  assert.equal(deviceLine(row({ place: "Hyderabad", here: true }), now), "Chrome on Windows · Hyderabad · now");
  assert.equal(deviceLine(row({ new: true, first_at: new Date(2026, 11, 27, 23, 40).toISOString() }), now), "first used yesterday, 11:40 pm");
  assert.equal(deviceLine(row({ signed_in: false, notices: true }), now), "signed out, still gets your notices");
});

test("a tester's own day keeps the time and can be taken back", () => {
  moveDay("2027-01-14");
  assert.equal(today().toLocaleDateString("sv-SE"), "2027-01-14");
  moveDay("nonsense");
  assert.equal(today().toLocaleDateString("sv-SE"), new Date().toLocaleDateString("sv-SE"));
});
