import test from "node:test";
import assert from "node:assert/strict";
import { goneChat } from "../src/features/chat/gone.ts";
import { closedWords } from "../src/features/chat/closed.ts";

test("a removed person is told so, and no internet is not mistaken for it", () => {
  assert.equal(goneChat({ response: { status: 403 } })?.title, "You are no longer in this group");
  assert.equal(goneChat({ response: { status: 403, data: { detail: "You no longer look after this patient, so this chat is closed for you." } } })?.title, "This chat is closed");
  assert.equal(goneChat({ response: { status: 404 } })?.title, "This chat no longer exists");
  for (const e of [undefined, new Error("Network Error"), { response: { status: 500 } }]) assert.equal(goneChat(e), null);
});

test("a patient's chat with somebody who left says who to write to now", () => {
  const next = { id: "u2", name: "Priya Nair", role: "crc" };
  assert.deepEqual(closedWords({ name: "Ramesh Gupta", left: true, next, phone: "" }),
    { title: "Ramesh Gupta no longer works here.", text: "Priya Nair is your coordinator now.", button: "Write to Priya Nair" });
  assert.equal(closedWords({ name: "Dr. Rao", left: false, next: { ...next, role: "pi" }, phone: "" }).title, "Dr. Rao no longer looks after you.");
  assert.deepEqual(closedWords({ name: "Ramesh Gupta", left: true, next: null, phone: "+91 1" }),
    { title: "Ramesh Gupta no longer works here.", text: "Your study team will write to you here.", button: "" });
});
