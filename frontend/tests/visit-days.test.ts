import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import ts from "typescript";

// The file reads its colours through the app's "@/" path, which node does not know.
const source = readFileSync(new URL("../src/features/patient/visitStatus.ts", import.meta.url), "utf8")
  .replace(/^import .*tokens";$/m, "const colors: any = new Proxy({}, { get: (_, name) => name });")
  .replace(/^import .*today.ts";$/m, "const thisDay = () => new Date();");
const code = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText;
const { daysUntil, journey, lateAndNext, visitDays, visitStatus, whenNext } = await import(`data:text/javascript,${encodeURIComponent(code)}`);

test("the days a patient can visit, in plain words", () => {
  const days = (window_start: string | null, window_end: string | null, status = "scheduled") => visitDays({ status, window_start, window_end });
  assert.equal(days("2026-12-23", "2026-12-29"), "You can visit from 23 to 29 Dec");
  assert.equal(days("2026-12-29T09:00:00Z", "2027-01-04"), "You can visit from 29 Dec to 4 Jan");
  assert.equal(days("2026-12-29", "2027-12-04"), "You can visit from 29 Dec to 4 Dec");
  assert.equal(days(null, "2026-12-29"), "You can visit until 29 Dec");
  assert.equal(days("2026-12-29", "2026-12-29"), "");
  assert.equal(days(null, null), "");
  assert.equal(days("2026-12-23", "2026-12-25", "overdue"), "The allowed days were 23 to 25 Dec");
  assert.equal(days(null, "2026-12-25", "overdue"), "The last allowed day was 25 Dec");
  for (const status of ["completed", "missed", "cancelled"]) assert.equal(days("2026-12-23", "2026-12-29", status), "");
});

test("a visit is Due from its first day until the study team records it", () => {
  assert.equal(visitStatus({ status: "scheduled", due: false }).label, "Scheduled");
  assert.equal(visitStatus({ status: "scheduled", due: true }).label, "Due");
  assert.equal(visitStatus({ status: "completed", due: false }).label, "Done");
  assert.equal(visitStatus({ status: "missed" }).label, "Missed");
});

test("days to a visit are counted between calendar days", () => {
  const at = (hour: number, minute = 0) => new Date(2026, 11, 24, hour, minute);
  for (const now of [at(0, 5), at(5, 29), at(12), at(23, 59)]) {
    assert.equal(daysUntil("2026-12-27", now), 3);
    assert.equal(daysUntil("2026-12-24", now), 0);
    assert.equal(daysUntil("2026-12-20", now), -4);
  }
  assert.equal(daysUntil("2027-01-01T09:00:00Z", at(1)), 8);
  assert.equal(daysUntil(null), null);
});

test("progress never reads 100% while visits without a date are still to come", () => {
  const done = { status: "completed" }, ahead = { status: "scheduled" }, off = { status: "cancelled" };
  assert.deepEqual(journey([done], 11), { pct: 8, text: "1 visit done · more to come" });
  assert.deepEqual(journey([done, ahead, off]), { pct: 50, text: "1 of 2 visits done" });
  assert.deepEqual(journey([done]), { pct: 100, text: "1 of 1 visit done" });
  assert.deepEqual(journey([]), { pct: 0, text: "" });
});

test("a late visit never stands as the next one, and a past day is never called today", () => {
  const visit = (day: string, status: string, window_end: string | null = null) => ({ scheduled_date: `2026-12-${day}`, status, window_end });
  const late = visit("24", "overdue", "2026-12-25"), next = visit("31", "scheduled"), done = visit("17", "completed");
  assert.deepEqual(lateAndNext([next, late, done]), { late: [late], next });
  assert.deepEqual(lateAndNext([done, late]), { late: [late], next: null });
  const on = (day: number, v = visit("24", "scheduled", "2026-12-26")) => whenNext(v, new Date(2026, 11, day, 9));
  assert.deepEqual([22, 23, 24].map((d) => on(d).words), ["In 2 days", "Tomorrow", "Today"]);
  assert.deepEqual([on(25), on(26)], [{ words: "Come by 26 Dec", open: true }, { words: "Last day today", open: true }]);
  assert.deepEqual(on(27, visit("24", "scheduled")), { words: "Due now", open: true });
});
