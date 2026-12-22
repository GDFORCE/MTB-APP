import test from "node:test";
import assert from "node:assert/strict";
import { briefVisitOf, eventEntries, leavingEvents, monthDays, outsideWindow, visitTiming } from "../src/features/brief/visitUpdate.ts";

const week6 = { date: "2026-12-20", earliest: "2026-12-18", latest: "2026-12-22" };

test("how urgent a visit is", () => {
  assert.deepEqual([visitTiming(week6, "2026-12-22"), visitTiming(week6, "2026-12-20"), visitTiming(week6, "2026-12-19"), visitTiming(week6, "2027-01-03")]
    .map((t) => [t.kind, t.label]), [["last", "Last day today"], ["today", "Today"], ["open", "Window open"], ["overdue", "12 days late"]]);
  assert.equal(visitTiming({ date: "2026-12-22" }, "2026-12-22").kind, "today");
  assert.equal(visitTiming({ date: "2026-12-21" }, "2026-12-22").label, "1 day late");
});

test("a visit that is not due yet says how far away it is", () => {
  assert.deepEqual(visitTiming(week6, "2026-12-17"), { kind: "future", label: "In 3 days", late: 0 });
  assert.equal(visitTiming({ date: "2026-12-20" }, "2026-12-19").label, "In 1 day");
  assert.equal(visitTiming({}, "2026-12-19").kind, "open");
});

test("an upcoming visit's row names its patient, visit and occurrence", () => {
  assert.deepEqual(briefVisitOf("brief:3e55-ab:V13:2"), { patientId: "3e55-ab", visit: "V13", n: 2 });
  assert.equal(briefVisitOf("6f1c2a"), null);
});

test("a day outside the allowed dates is pointed out", () => {
  assert.equal(outsideWindow(week6, "2026-12-25"), "This is 3 days after the allowed dates.");
  assert.equal(outsideWindow(week6, "2026-12-17"), "This is 1 day before the allowed dates.");
  assert.equal(outsideWindow(week6, "2026-12-22"), null);
  assert.equal(outsideWindow({}, "2026-12-22"), null);
});

test("leaving events come first and none is hidden", () => {
  const ev = (id: string, name: string): any => ({ id, name });
  const events = [ev("E1", "Dose delay"), ev("E2", "Lost to follow-up"), ev("E3", "Consent withdrawal"), ev("E4", "Pregnancy")];
  assert.deepEqual(leavingEvents({ events }), { likely: ["E3", "E2"], other: ["E1", "E4"] });
  assert.deepEqual(leavingEvents({ events: [events[0]] }), { likely: [], other: ["E1"] });
});

test("an event saves its own day, its answers and other dates as given", () => {
  const q = (id: string, type: string): any => ({ id, type });
  assert.deepEqual(eventEntries("E1", "2026-12-15", [q("e1_date", "date"), q("last_dose_date", "date"), q("reason", "choice"), q("count", "number"), q("note", "text")],
    (id) => id === "e1_date", { last_dose_date: "2026-12-10", reason: "own choice", count: "2" }, (v) => v || null), [
    { id: "E1", value: "2026-12-15", date: "2026-12-15" },
    { id: "e1_date", value: "2026-12-15", date: "2026-12-15" },
    { id: "last_dose_date", value: "2026-12-10", date: "2026-12-10" },
    { id: "reason", value: "own choice", date: "2026-12-15" },
    { id: "count", value: 2, date: "2026-12-15" },
  ]);
});

test("a month starts on the right weekday", () => {
  const dec = monthDays(2026, 11);  // 1 Dec 2026 is a Tuesday
  assert.deepEqual([dec[0], dec[1], dec.length], [null, "2026-12-01", 32]);
  assert.equal(monthDays(2028, 1).filter(Boolean).length, 29);
});
