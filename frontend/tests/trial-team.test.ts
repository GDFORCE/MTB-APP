import assert from "node:assert/strict";
import test from "node:test";
import {
  addButton, addedText, atHospital, chosenBody, requestState, requestUnder, stateLine, underName, workAt, workOn, type Candidate,
} from "../src/features/trial-team/words.ts";

const who = (id: string, role: string, hospitals: string[] = [], invited = false): Candidate => ({ id, name: id, role, hospitals, invited });

test("the sheet says who somebody is and where they work", () => {
  assert.equal(underName(who("a", "crc")), "Study Coordinator");
  assert.equal(underName(who("a", "pi", ["North Clinic"], true)), "Principal Investigator · North Clinic · invited, not joined yet");
  assert.deepEqual([0, 1, 2].map(addButton), ["Add", "Add 1 person", "Add 2 people"]);
});

test("a hospital's filter shows only its people; ticked people and invitations are sent apart", () => {
  const all = [who("a", "pi", ["North"]), who("b", "crc", ["North", "South"]), who("i", "crc", ["South"], true)];
  assert.deepEqual(atHospital(all, "South").map((p) => p.id), ["b", "i"]);
  assert.equal(atHospital(all, "").length, 3);
  assert.deepEqual(chosenBody(all, ["a", "i"]), { people: ["a"], invitations: ["i"] });
});

test("the message after adding", () => {
  assert.equal(addedText(["Dr. Arjun Nair"], "SC-101"), "Dr. Arjun Nair was added to SC-101.");
  assert.equal(addedText(["A", "B"], "SC-101"), "A and B were added to SC-101.");
  assert.equal(addedText(["A", "B", "C"], "SC-101"), "3 people were added to SC-101.");
  assert.equal(addedText([], "SC-101"), "They are on the team already.");
});

test("somebody who has not joined yet says so", () => {
  const member = { id: "x", name: "Priya", role: "crc" };
  assert.equal(stateLine({ ...member, state: "invited" }), "Study Coordinator · not joined yet");
  assert.equal(stateLine({ ...member, state: "waiting" }), "Study Coordinator · the administrator was asked");
  assert.equal(stateLine({ ...member, state: "working" }), "");
});

test("a request and its answer in words", () => {
  const ask = { role: "crc", trials: [{ protocol_id: "SC-101" }], asked_by_name: "Dr. Meera Iyer", status: "waiting" };
  assert.equal(requestUnder(ask), "Study Coordinator, for SC-101");
  assert.equal(requestUnder({ ...ask, site: "North Clinic", trials: [{ protocol_id: "SC-101" }, { title: "Knee" }] }), "Study Coordinator, for SC-101 and Knee · North Clinic");
  assert.equal(requestState({ ...ask, status: "declined", answered_by_name: "Sunita Das", reason: "We are full" }), "Sunita Das said no: We are full");
  assert.equal(requestState({ ...ask, status: "sent", answered_by_name: "Sunita Das" }), "Sunita Das sent the invitation.");
});

test("the sign-up form names the trial and, in an SMO, the hospital", () => {
  assert.equal(workOn([{ protocol_id: "SC-101", title: "Sugar Care Study" }]), "You will work on SC-101, Sugar Care Study");
  assert.equal(workOn([]), "");
  assert.equal(workAt(["North Clinic"]), "You will work at North Clinic");
  assert.equal(workAt(), "");
});
