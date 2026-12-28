import test from "node:test";
import assert from "node:assert/strict";
import { signOuts, type SignOut } from "../src/api/signOuts.ts";
import { groupOf, groupsShown } from "../src/features/sponsor/notices.ts";

function phone(answers: (row: SignOut) => "ok" | "lost" | "refused") {
  const kept = new Map<string, string>(), sent: string[] = [];
  const store = { get: async (k: string) => kept.get(k) ?? null, set: async (k: string, v: string) => { kept.set(k, v); }, del: async (k: string) => { kept.delete(k); } };
  const make = () => signOuts(store, async (row) => {
    const said = answers(row);
    if (said !== "ok") throw new Error(said);
    sent.push(`${row.refresh_token}/${row.push_token || ""}`);
  }, (error) => (error as Error).message === "lost");
  return { kept, sent, make };
}

test("a sign-out without internet is sent as soon as the server answers, also after the app was started again", async () => {
  let online = false;
  const p = phone(() => online ? "ok" : "lost");
  await p.make().end({ refresh_token: "one", push_token: "phone" });
  assert.equal(p.kept.size, 1);
  online = true;
  const later = p.make();
  await Promise.all([later.flush(), later.flush()]);
  assert.deepEqual(p.sent, ["one/phone"]);
  assert.equal(p.kept.size, 0);
});

test("a sign-out with internet leaves nothing behind, and one the server refuses is not asked again", async () => {
  const p = phone((row) => row.refresh_token === "bad" ? "refused" : "ok");
  const ending = p.make();
  await ending.end({ refresh_token: "bad" });
  await ending.end({ refresh_token: "good" });
  assert.deepEqual(p.sent, ["good/"]);
  assert.equal(p.kept.size, 0);
});

test("a sponsor's notices are grouped by what they are about and empty groups are not shown", () => {
  const ready = { kind: "alert", code: "S13" }, access = { kind: "trial_access_request" }, news = { kind: "broadcast", code: "B1" };
  assert.deepEqual([ready, access, news].map(groupOf), ["Trials", "Trials", "System"]);
  assert.equal(groupOf({ kind: "alert", code: "S8" }), "Recruitment");
  assert.deepEqual(groupsShown([ready, news], "All"), ["All", "Trials", "System"]);
  assert.deepEqual(groupsShown([], "Trials"), ["All", "Trials"]);
});
