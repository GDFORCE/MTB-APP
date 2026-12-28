import test from "node:test";
import assert from "node:assert/strict";
import { shortDay, weekStrip, weekSummary } from "../src/features/clinical/weekStrip.ts";
import { sentAgain } from "../src/features/clinical/invited.ts";
import { termsWords } from "../src/features/terms/newTerms.ts";

const now = new Date(2026, 11, 27, 23, 50);          // a Sunday, just before midnight

test("Home shows how many visits every day has, over the end of the year too", () => {
  const days = weekStrip({ "2026-12-25": 1, "2026-12-27": 10, "2026-12-31": 112, "2027-01-14": 3, "2027-01-15": 9 }, now);
  assert.equal(days.length, 21);
  assert.deepEqual([days[0].key, days[2].key, days[20].key], ["2026-12-25", "2026-12-27", "2027-01-14"]);
  assert.deepEqual(days.filter((d) => d.today).map((d) => d.count), [10]);
  assert.deepEqual([days[0].count, days[6].count, days[20].count, days[3].count], [1, 112, 3, 0]);
});

test("the busiest day comes from the same numbers, of the seven days from today", () => {
  const of = (counts: Record<string, number>) => weekSummary(weekStrip(counts, now));
  assert.deepEqual(of({ "2026-12-25": 50, "2026-12-27": 2, "2026-12-31": 5, "2027-01-03": 80 }), { total: 7, busiest: "Thursday" });
  assert.deepEqual(of({ "2026-12-28": 4, "2026-12-30": 4 }), { total: 8, busiest: "Monday" });
  assert.deepEqual(of({}), { total: 0, busiest: "" });
});

test("a day is Today or its date, never moved by the time zone", () => {
  assert.deepEqual(["2026-12-27", "2026-12-31T00:00:00+00:00", undefined].map((d) => shortDay(d, "2026-12-27")), ["Today", "31 Dec", ""]);
});

test("sending an invitation again says only what happened", () => {
  const words = (answer: object, phone?: string) => { const said = sentAgain(answer, phone); return [said.sent, said.words]; };
  assert.deepEqual(words({ sms_sent: true, email_sent: false }, "+91 98"), [true, "Sent again by SMS to +91 98."]);
  assert.deepEqual(words({ sms_sent: true, email_sent: true }), [true, "Sent again by SMS and by email."]);
  assert.deepEqual(words({ sms_sent: false, email_sent: true }, "1"), [true, "Sent again by email."]);
  assert.deepEqual(words({ sms_sent: false, email_sent: false }), [false, "No message was sent. Please give the patient the code above."]);
  assert.deepEqual(words({ sms_limit: 3 }), [false, "This phone already got 3 messages today. Please give the patient the code above."]);
});

test("the pop-up names what changed and its version", () => {
  const terms = termsWords({ type: "ToS", version: "2.0", what_is_new: " How long we keep chats. " });
  assert.equal(terms.about, "Terms of Service, version 2.0\nWhat is new: How long we keep chats.");
  assert.match(terms.tick, /accept the new terms/);
  const privacy = termsWords({ type: "Privacy", version: "3.1", what_is_new: "" });
  assert.deepEqual([privacy.title, privacy.about], ["Our privacy policy has changed", "Privacy Policy, version 3.1"]);
});
