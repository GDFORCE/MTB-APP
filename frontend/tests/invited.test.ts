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

test("30: a refused patient is told why, with the page where it is changed", async () => {
  const { firstDates, refusal } = await import("../src/features/clinical/addPatient.ts");
  assert.equal(firstDates("Dr Kiran Das", "Ramesh Gupta"), "After the patient joins, Dr Kiran Das (PI) or Ramesh Gupta (CRC) enters the first dates.");
  assert.equal(firstDates("Dr Kiran Das", ""), "After the patient joins, Dr Kiran Das (PI) enters the first dates.");
  assert.equal(firstDates("", ""), "");
  const said = (status: number, detail: unknown) => refusal({ response: { status, data: { detail } } });
  assert.deepEqual(said(409, "This phone number or email belongs to a staff account, so a patient cannot join with it"),
    { text: "This phone number or email belongs to a staff account, so a patient cannot join with it", step: "contact", button: "Change the phone number" });
  assert.equal(said(409, "Subject ID SUBJ-1011 already exists or is awaiting registration in this trial").step, "patient");
  assert.equal(said(409, "This person is already enrolled in this trial").step, "contact");
  assert.equal(said(400, "Date of birth cannot be in the future").button, "Change the date of birth");
  assert.deepEqual(said(422, [{ loc: ["body", "dob"], msg: "is not a date" }]), { text: "Date of birth: is not a date", step: "patient", button: "Change the date of birth" });
  assert.equal(said(500, null).text, "Couldn't add the patient. Please try again.");
  assert.match(refusal({}).text, /Check your internet/);
});
