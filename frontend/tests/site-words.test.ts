import assert from "node:assert/strict";
import test from "node:test";
import { archivedLast, inviteLine, isArchived, patientsIn, placeLine, takesNewSites, trialsLine } from "../src/features/sponsor/siteWords.ts";

test("archived trials stand last and do not count as running", () => {
  const trials = [{ status: "Archived", enrolled: 4 }, { status: "Recruiting", enrolled: 6, recruitment: { screened: 8 } }, { status: "Active", enrolled: 1 }];
  assert.deepEqual(archivedLast(trials).map((t) => t.status), ["Recruiting", "Active", "Archived"]);
  assert.equal(isArchived(trials[0]), true);
  assert.deepEqual(trials.map(patientsIn), [4, 8, 1]);
  assert.equal(trialsLine(trials), "in 2 running trials · 1 archived");
  assert.equal(trialsLine([{ status: "Active" }]), "in 1 running trial");
  assert.equal(trialsLine([{ status: "Active" }, { status: "completed" }]), "in 2 trials");
});

test("an archived or ended trial takes no new hospital", () => {
  const trials = [{ status: "Archived" }, { status: "active", recruitmentStatus: "Terminated" }, { status: "Completed" }, { status: "Active", recruitmentStatus: "Recruiting" }, {}];
  assert.deepEqual(trials.map(takesNewSites), [false, false, false, true, true]);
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
