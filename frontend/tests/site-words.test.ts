import assert from "node:assert/strict";
import test from "node:test";
import { archivedLast, inviteLine, isArchived, patientsLine, placeLine } from "../src/features/sponsor/siteWords.ts";

test("archived trials stand last and do not count as running", () => {
  const trials = [{ status: "Archived", enrolled: 4 }, { status: "Recruiting", enrolled: 6, recruitment: { screened: 8 } }, { status: "Active", enrolled: 1 }];
  assert.deepEqual(archivedLast(trials).map((t) => t.status), ["Recruiting", "Active", "Archived"]);
  assert.equal(isArchived(trials[0]), true);
  assert.equal(patientsLine(trials), "9 patients in 2 running trials · 1 archived");
  assert.equal(patientsLine([{ status: "Active", enrolled: 1 }]), "1 patient in 1 running trial");
});

test("the hospital's own name is not repeated in its place", () => {
  assert.equal(placeLine({ name: "Apollo Delhi", address: " apollo  delhi ", city: "New Delhi", state: "Delhi" }), "New Delhi, Delhi");
  assert.equal(placeLine({ name: "Apollo" }), "");
});

test("an invitation says when it ends or ended", () => {
  const now = new Date("2026-12-28T10:00:00Z");
  assert.deepEqual(inviteLine("2026-12-31T10:00:00Z", now), { text: "Invitation ends on 31 Dec", ended: false });
  assert.deepEqual(inviteLine("2026-12-24T10:00:00Z", now), { text: "Invitation ended on 24 Dec", ended: true });
  assert.deepEqual(inviteLine("2027-01-03T10:00:00Z", now), { text: "Invitation ends on 3 Jan 2027", ended: false });
  assert.equal(inviteLine(undefined, now).text, "");
});
