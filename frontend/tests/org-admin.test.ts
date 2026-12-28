import test from "node:test";
import assert from "node:assert/strict";
import { countStates, enrolledText, findMembers, findTrials, initials, looksAfter, memberGroups, memberState, roleMany, roleOne, sitesOf, SMO_OFFICE, subjectCounts, toggleSite, trialGroups, archiveQuestion, patientsAt, unclearText } from "../src/features/org-admin/model.ts";

const person = (over: object) => ({ id: "x", name: "Dr Anil Reddy", role: "pi", admin: false, status: "active", ...over }) as any;
const trial = (over: object) => ({ id: "t", title: "Heart tablet", protocol_id: "CARDIO-1", status: "active", accessLevel: "full", permissions: { canEdit: true }, ...over }) as any;

test("only people who can sign in are listed as working; invited and deactivated people have their own lists", () => {
  const g = memberGroups([person({ id: "a" }), person({ id: "b", status: "invited", invitation_id: "i1" }), person({ id: "c", status: "invite_expired", invitation_id: "i2" }),
    person({ id: "d", status: "deactivated" }), person({ id: "e", status: "suspended" }), person({ id: "f", status: "rejected" })]);
  assert.deepEqual([g.working, g.invited, g.stopped].map((x) => x.map((m) => m.id)), [["a"], ["b", "c"], ["d", "e"]]);
  assert.equal(memberState(person({ status: "invite_expired" })), "Expired");
  assert.equal(memberState(person({ status: "" })), "Not known");
});

test("what a person looks after is said in words, and nothing is said when there is nothing", () => {
  assert.equal(looksAfter({ patients: 2, waiting: 1 }), "2 patients and 1 waiting invitation");
  assert.equal(looksAfter({ patients: 1, waiting: 0 }), "1 patient"); assert.equal(looksAfter({ patients: 0, waiting: 0 }), "");
});

test("roles are shown in words, and an unknown role by its own name", () => {
  assert.equal(roleOne("crc"), "Study Coordinator"); assert.equal(roleMany("pi"), "PIs"); assert.equal(roleOne("nurse"), "NURSE");
  assert.equal(initials("Dr. Meena Iyer"), "MI"); assert.equal(initials(""), "?");
});

test("people are found by name, role in words and hospital", () => {
  const all = [person({ id: "a", site: "Apollo" }), person({ id: "b", name: "Ravi Kumar", role: "crc", site: "Yashoda" })];
  const ids = (text: string, role = "all", site = "all") => findMembers(all, { text, role, site }).map((m) => m.id);
  assert.deepEqual(ids("coordinator"), ["b"]); assert.deepEqual(ids("", "pi"), ["a"]); assert.deepEqual(ids("", "all", "Yashoda"), ["b"]); assert.deepEqual(ids("anil", "crc"), []);
});

test("a person works at several hospitals or in the SMO office, never both", () => {
  assert.deepEqual(toggleSite(toggleSite([], "Apollo"), "Yashoda"), ["Apollo", "Yashoda"]);
  assert.deepEqual(toggleSite(["Apollo", "Yashoda"], "Apollo"), ["Yashoda"]);
  assert.deepEqual(toggleSite(["Apollo", "Yashoda"], SMO_OFFICE), [SMO_OFFICE]); assert.deepEqual(toggleSite([SMO_OFFICE], "Apollo"), ["Apollo"]);
  const both = person({ id: "b", site: "Apollo, Yashoda", sites: ["Apollo", "Yashoda"] });
  assert.deepEqual(findMembers([both, person({ id: "c", site: "Apollo" })], { text: "", role: "all", site: "Yashoda" }).map((m) => m.id), ["b"]);
  assert.deepEqual(sitesOf(person({ site: "Apollo" })), ["Apollo"]); assert.deepEqual(sitesOf(person({})), []);
});

test("a trial is in one group, and an archived trial counts only as archived", () => {
  const all = [trial({ id: "own" }), trial({ id: "old", archived: true }), trial({ id: "lent", permissions: { canEdit: false } }), trial({ id: "theirs", permissions: { canEdit: false }, ownPatientsOnly: true, enrolled: 2, target: 50 }), trial({ id: "shut", accessLevel: "restricted", status: "completed" })];
  const g = trialGroups(all);
  assert.deepEqual([g.own, g.shared, g.theirs, g.closed].map((x) => x.map((t) => t.id)), [["own", "old"], ["lent"], ["theirs"], ["shut"]]);
  assert.deepEqual(countStates(all), [{ key: "active", count: 3 }, { key: "archived", count: 1 }, { key: "completed", count: 1 }]);
  assert.deepEqual(findTrials(all, { text: "cardio", state: "archived" }).map((t) => t.id), ["old"]);
});

test("patients are counted by their saved state, and a missing goal is not invented", () => {
  assert.equal(subjectCounts([{ subject: "1", status: "active" }, { subject: "2", status: "Active" }, { subject: "3", status: "screening" }, { subject: "4" }]), "2 active · 1 screening · 1 no status");
  assert.equal(enrolledText(trial({ enrolled: 5, target: 120 })), "5 of 120 patients"); assert.equal(enrolledText(trial({ enrolled: 1, target: null })), "1 patient");
});

test("archiving is asked for one organization only", () => {
  const abc = trial({ protocol_id: "ABC-101", enrolled: 9, ownEnrolled: 5 });
  assert.deepEqual(archiveQuestion(abc, "Apollo Hospital", "site"), { title: "Archive ABC-101 for Apollo Hospital?",
    message: "5 patients of your hospital are enrolled: their visits can no longer be recorded until you bring it back. Other hospitals and the sponsor are not affected." });
  assert.match(archiveQuestion({ ...abc, ownEnrolled: 1 }, "Care", "smo").message, /^1 patient of your organization is enrolled/);
  assert.equal(archiveQuestion({ ...abc, ownEnrolled: 0 }, "Care", "site").message, "Other hospitals and the sponsor are not affected.");
  assert.match(archiveQuestion(abc, "Pharma One", "sponsor").message, /^It is archived only for your organization\. The hospitals go on .* no hospital can then add new patients\.$/);
});

test("a hospital of an SMO shows its own patients, and the unclear ones apart", () => {
  const t = trial({ enrolled: 6, enrolledAt: { North: 4, South: 1 }, unclearHospital: 1 });
  assert.deepEqual([patientsAt(t, "North"), patientsAt(t, "South"), patientsAt(t, "East")], [4, 1, 0]);
  assert.equal(unclearText(t), "1 patient of this trial has no clear hospital: check their PI and coordinator");
  assert.equal(unclearText(trial({})), "");
});
