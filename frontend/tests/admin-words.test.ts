import test from "node:test";
import assert from "node:assert/strict";
import { agoWords, contactDigits, inStatus, isStopped, mergeAdmins, noReset, ORG_SUSPENDED, resetWords, signedIn, suspendWords } from "../src/features/admin/words.ts";

const now = new Date(2026, 11, 28, 18, 30);
const before = (min: number) => new Date(now.getTime() - min * 60_000).toISOString();

test("how long ago, and the last sign-in", () => {
  assert.deepEqual([0, 5, 60, 25 * 60, 72 * 60].map((m) => agoWords(before(m), now.getTime())), ["just now", "5 min ago", "1 h ago", "1 day ago", "3 days ago"]);
  assert.equal(agoWords("", now.getTime()), "");
  assert.equal(signedIn(before(15), now), "Today, 6:15 pm");
  assert.equal(signedIn(before(24 * 60 + 15), now), "27 Dec 2026, 6:15 pm");
  assert.equal(signedIn(undefined, now), "Never");
});

test("a suspended organization does not make the person suspended", () => {
  const u = { status: "Hospital suspended", own_status: "Active", organization: "Apollo" };
  assert.equal(isStopped(u), false);
  assert.equal(inStatus(u.status, ORG_SUSPENDED), true);
  assert.equal(inStatus(u.status, "Suspended"), false);
  assert.equal(noReset(u), "To reset the password, activate Apollo first.");
  assert.equal(noReset({ status: "Suspended", own_status: "Suspended" }), "To reset the password, activate this person first.");
  assert.equal(noReset({ status: "Active" }), "");
  assert.match(resetWords({ status: "Pending Verification", link_lives: "3 days" }), /works for 3 days\.$/);
});

test("before suspending: whose patients, and who is told", () => {
  const s = { patients: 3, waiting: 1, role: "crc", organization: "Apollo", org_id: "o", org_type: "site", administrators: ["Dr. Rao"] };
  assert.deepEqual(suspendWords("Asha", s), { noAdmin: false,
    text: "Asha looks after 3 patients and 1 invited patient at Apollo. Dr. Rao, the administrator there, will be told to give them to another CRC." });
  const alone = suspendWords("Asha", { ...s, is_admin: true, administrators: [] });
  assert.equal(alone.noAdmin, true);
  assert.match(alone.text, /This hospital has no other administrator\. Nobody could give the patients/);
  assert.deepEqual(suspendWords("Asha", { ...s, patients: 0, waiting: 0 }), { noAdmin: false, text: "" });
});

test("a contact number may be a landline or a number abroad", () => {
  assert.equal(contactDigits("+91 40-2345 6789 ext"), "+91 40-2345 6789 ");
  assert.equal(contactDigits("12345678901234567"), "123456789012345");
});

test("who is the administrator after a merge is asked only when both have one", () => {
  assert.equal(mergeAdmins({ admins: ["A"] }, { admins: [] }), null);
  assert.deepEqual(mergeAdmins({ admins: ["A"] }, { admins: ["B"] }), { only: "A only", other: "B stays as a member" });
});
