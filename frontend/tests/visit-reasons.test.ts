import test from "node:test";
import assert from "node:assert/strict";
import { enoughWords, reasonLine, reasonNeeded, reasonsAt, withItsDay } from "../src/features/brief/reasons.ts";

test("only the server's own answer opens the card", () => {
  const ask = { kind: "outside", title: "This day is outside the window", text: "…", question: "Why is it done on this day?", changes: [] };
  assert.equal(reasonNeeded({ response: { status: 428, data: { detail: { reason_needed: ask } } } })?.kind, "outside");
  assert.equal(reasonNeeded({ response: { status: 422, data: { detail: "no" } } }), null);
  assert.equal(reasonNeeded(new Error("offline")), null);
});

test("a few letters are needed, in any script", () => {
  assert.equal(enoughWords(" .. 1"), false);
  assert.equal(enoughWords("ab"), false);
  assert.equal(enoughWords("ill"), true);
  assert.equal(enoughWords("बीमार"), true);
});

test("a kept reason is shown at its own visit, with who and when", () => {
  const list: any[] = [{ kind: "missed", text: "Was ill", by: "Dr Rao", at: "2026-12-28T10:00:00Z", about: [{ visit: "V3", n: 2 }] },
    { kind: "changed", text: "Typed wrongly", by: "", at: "", about: [{ input: "eligible" }] }];
  assert.equal(reasonsAt(list, "V3", 2).length, 1);
  assert.equal(reasonsAt(list, "V3", 1).length, 0);
  assert.deepEqual(reasonsAt(undefined, "V3", 1), []);
  assert.equal(reasonLine(list[0]).by, "Dr Rao, 28 Dec 2026");
  assert.equal(reasonLine(list[1]).by, "");
});

test("a visit marked as done keeps the day in the form", () => {
  assert.equal(withItsDay({ status: "completed" }, "2026-12-20", "2026-12-28").actual_visit_at, "2026-12-20");
  assert.equal(withItsDay({ status: "completed" }, "2026-12-30", "2026-12-28").actual_visit_at, undefined);
  assert.equal(withItsDay({ status: "completed", scheduled_date: "2026-12-21" }, "2026-12-21", "2026-12-28").actual_visit_at, undefined);
  assert.equal(withItsDay({ status: "missed" }, "2026-12-20", "2026-12-28").actual_visit_at, undefined);
});
