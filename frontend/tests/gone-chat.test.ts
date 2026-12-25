import test from "node:test";
import assert from "node:assert/strict";
import { goneChat } from "../src/features/chat/gone.ts";

test("a removed person is told so, and no internet is not mistaken for it", () => {
  assert.equal(goneChat({ response: { status: 403 } })?.title, "You are no longer in this group");
  assert.equal(goneChat({ response: { status: 404 } })?.title, "This chat no longer exists");
  for (const e of [undefined, new Error("Network Error"), { response: { status: 500 } }]) assert.equal(goneChat(e), null);
});
