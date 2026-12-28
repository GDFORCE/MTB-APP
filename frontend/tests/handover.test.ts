import test from "node:test";
import assert from "node:assert/strict";
import { helpFrom, leavingQuery, choicesOf, firstPick, groupTitle, moveCount, movedWords, noPeople, planTitle, settled, trialLine, whoGetsWhat, type HandoverGroup, type HandoverPlan } from "../src/features/org-admin/handover.ts";

const rows = (text: string) => text.split(" ").filter(Boolean).map((id) => ({ id, number: id.toUpperCase() }));
const who = (text: string) => text.split(" ").filter(Boolean).map((id) => ({ id, name: `${id[0].toUpperCase()}${id.slice(1)}` }));
const group = (key: string, patients: string, people: string, waiting = "", trials: HandoverGroup["trials"] = []): HandoverGroup =>
  ({ key, hospital: key === "?" ? "" : key, unclear: key === "?", patients: rows(patients), waiting: rows(waiting), people: who(people), trials });
const plan = (role: string, ...groups: HandoverGroup[]): HandoverPlan =>
  ({ role, groups, patients: groups.reduce((n, g) => n + g.patients.length, 0), waiting: groups.reduce((n, g) => n + g.waiting.length, 0) });
const two = plan("crc", group("North", "a b", "anita priya", "w"), group("South", "c", "suresh"));

test("each hospital is asked for itself, and one possible person is already chosen", () => {
  assert.equal(planTitle("Ravi Kumar", two), "Ravi Kumar looks after 3 patients and 1 waiting invitation at 2 hospitals.");
  assert.deepEqual(two.groups.map(groupTitle), ["North · 2 patients and 1 waiting invitation", "South · 1 patient"]);
  const pick = firstPick(two);
  assert.deepEqual(pick.to, { South: "suresh" });
  assert.equal(settled(two, pick, true), false);
  assert.equal(settled(two, { ...pick, to: { ...pick.to, North: "anita" } }, true), true);
  assert.equal(groupTitle(group("?", "x", "")), "Hospital not clear · 1 patient");
  assert.equal(planTitle("Dr. Rao", plan("pi", group("", "a", "b"))), "Dr. Rao looks after 1 patient.");
  assert.equal(planTitle("", plan("crc", group("", "a b", "b"))), "2 patients have no coordinator.");
});

test("only what is ticked moves, and a hospital with nothing ticked needs no person", () => {
  const pick = { to: { North: "anita" }, off: ["b", "c"] };
  assert.equal(moveCount(two, pick), "1 patient and 1 waiting invitation");
  assert.equal(settled(two, pick, false), true);
  assert.deepEqual(choicesOf(two, pick, false), [{ group: "North", to: "anita", patients: ["a"], waiting: ["w"] }]);
  assert.equal(settled(two, { to: {}, off: ["b", "c"] }, false), false);
  assert.equal(settled(two, { to: { North: "anita" }, off: ["a", "b", "c", "w"] }, false), false);
  // Where nobody works, nothing can be ticked and the other hospital still moves.
  const half = plan("crc", group("North", "a", "anita"), group("South", "c", ""));
  assert.equal(moveCount(half, firstPick(half)), "1 patient"); assert.equal(settled(half, firstPick(half), false), true);
});

test("when somebody leaves, a PI must be there; without a coordinator the PI looks after the patients", () => {
  const pi = plan("pi", group("North", "a", "")), crc = plan("crc", group("", "a", ""));
  assert.equal(settled(pi, firstPick(pi), true), false); assert.equal(settled(crc, firstPick(crc), true), true);
  assert.equal(noPeople(pi, pi.groups[0], true), "There is no other PI at North. Invite one first.");
  assert.equal(noPeople(crc, crc.groups[0], true), "There is no other coordinator here, so the PI looks after them until one joins.");
  assert.equal(noPeople(crc, crc.groups[0], false, false), "There is no coordinator here. Invite one first.");
  assert.deepEqual(whoGetsWhat(crc, firstPick(crc)), ["1 patient stays with the PI until a coordinator joins"]);
  const none = plan("pi"); assert.equal(settled(none, firstPick(none), true), true); assert.equal(planTitle("X", none), "");
});

test("a PI's trials without patients are named and go along", () => {
  const p = plan("pi", group("", "a", "kiran", "", [{ id: "t", label: "KLM-55", from: "Pharma Ltd" }]));
  assert.equal(trialLine(p.groups[0]), "1 trial without patients yet: KLM-55 (Pharma Ltd).");
  assert.deepEqual(whoGetsWhat(p, firstPick(p)), ["1 patient and 1 trial go to Kiran"]);
});

test("afterwards it says what really moved, for each person, and never 0 patients", () => {
  assert.equal(movedWords([{ to: "Anita Das", patients: 4, waiting: 1 }, { to: "Suresh Rao", patients: 0, waiting: 1 }]),
    "Anita Das now looks after 4 patients and 1 waiting invitation. Suresh Rao now looks after 1 waiting invitation.");
  assert.equal(movedWords([{ to: "Dr. Das", patients: 0, waiting: 0, trials: ["KLM-55"] }]), "Dr. Das now has KLM-55."); assert.equal(movedWords([]), "");
});

test("with nobody at the hospital, a colleague of another hospital can be given it", () => {
  const group = { key: "North Clinic", hospital: "North Clinic", unclear: false, patients: [{ id: "p1", number: "S-1" }], waiting: [], trials: [], people: [],
    elsewhere: [{ id: "u1", name: "Farah Khan", site: "South Clinic", sites: ["South Clinic"] }] };
  const plan = { role: "crc", patients: 1, waiting: 0, groups: [group] };
  assert.equal(helpFrom(plan, group, false), "No other coordinator works at North Clinic. Farah Khan works at South Clinic: give them North Clinic too, or invite somebody new.");
  assert.equal(helpFrom(plan, { ...group, elsewhere: [] }, false), "");
  assert.equal(helpFrom(plan, { ...group, people: [{ id: "u2", name: "Anita Das" }] }, false), "");
  assert.equal(leavingQuery(["North Clinic", "A & B"]), "?sites=North%20Clinic&sites=A%20%26%20B");
});
