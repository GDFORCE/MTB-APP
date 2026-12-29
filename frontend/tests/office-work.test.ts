import test from "node:test";
import assert from "node:assert/strict";
import { countOf, endsText, named, workGroups, type OfficeWork } from "../src/features/clinical/officeWork.ts";
import { mayOpen } from "../src/navigation/roleScreens.ts";
import { isOffice, stepsOf } from "../src/features/invite/steps.ts";

const now = new Date(2026, 11, 29, 15, 0);
const at = (day: number, hour: number) => new Date(2026, 11, day, hour).toISOString();
const invitation = (name: string, expires_at: string): OfficeWork => ({ id: name, kind: "invitation", invitation_id: name, name, email: "", role: "pi", site: "", expires_at });

test("how long an invitation still works", () => {
  assert.deepEqual([at(29, 14), at(28, 23), at(20, 9), at(29, 23), at(30, 1)].map((x) => endsText(x, now).text),
    ["Ended today", "Ended yesterday", "Ended 9 days ago", "Ends today", "Ends tomorrow"]);
  assert.deepEqual([endsText(at(29, 14), now).ended, endsText(at(29, 16), now).ended], [true, false]);
});

test("names are listed, and the rest counted", () => {
  assert.deepEqual([named([]), named(["A"]), named(["A", "B"]), named(["A", "B", "C"]), named(["A", "B", "C", "D", "E"])], ["", "A", "A and B", "A, B and C", "A, B, C and 2 more"]);
});

test("one line for each kind of work, patients counted one by one", () => {
  const rows: OfficeWork[] = [
    invitation("Leena Joseph", at(30, 9)),
    { id: "a", kind: "no_crc", hospital: "", numbers: ["2004", "2009"], can_choose: true },
    { id: "b", kind: "trial_no_pi", trial_id: "t", label: "AST-310", title: "Asthma" },
  ];
  assert.equal(countOf(rows), 4);
  assert.deepEqual(workGroups(rows, now).map((g) => [g.title, g.under, g.count]), [
    ["Patients without a coordinator", "2004 and 2009", 2], ["Trials without a PI", "AST-310", 1], ["Invitations not accepted", "Leena Joseph, ends tomorrow", 1]]);
  // An SMO's rows name the hospital; several invitations name no day.
  assert.deepEqual(workGroups([{ id: "x", kind: "no_pi", hospital: "Hill View", numbers: ["1", "2"] }, invitation("A", at(28, 9)), invitation("B", at(30, 9)), invitation("C", at(30, 9))], now)
    .map((g) => [g.under, g.count]), [["Hill View", 2], ["A, B and 1 more", 3]]);
  assert.deepEqual(workGroups([]), []);
});

test("the page is for the administrator of a hospital's or SMO's office only", () => {
  assert.deepEqual([["site", true], ["smo", true], ["site", false], ["pi", true], ["sponsor", true]].map(([role, org_admin]) => mayOpen({ role: role as string, org_admin: org_admin as boolean }, "clinical", "to-do")),
    [true, true, false, false, false]);
});

test("office staff are not asked for a hospital or trials", () => {
  assert.deepEqual([isOffice("site"), isOffice("smo"), isOffice("pi"), isOffice(null)], [true, true, false, false]);
  assert.deepEqual(stepsOf({ smo: false, asksTrials: false, trials: 3, admin: true }), ["role", "person", "check"]);
});
