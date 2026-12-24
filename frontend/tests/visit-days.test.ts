import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import ts from "typescript";

// The file reads its colours through the app's "@/" path, which node does not know.
const source = readFileSync(new URL("../src/features/patient/visitStatus.ts", import.meta.url), "utf8")
  .replace(/^import .*tokens";$/m, "const colors: any = new Proxy({}, { get: (_, name) => name });");
const code = ts.transpileModule(source, { compilerOptions: { module: ts.ModuleKind.ESNext, target: ts.ScriptTarget.ES2022 } }).outputText;
const { visitDays, visitStatus } = await import(`data:text/javascript,${encodeURIComponent(code)}`);

test("the days a patient can visit, in plain words", () => {
  const days = (window_start: string | null, window_end: string | null, status = "scheduled") => visitDays({ status, window_start, window_end });
  assert.equal(days("2026-12-23", "2026-12-29"), "You can visit from 23 to 29 Dec");
  assert.equal(days("2026-12-29T09:00:00Z", "2027-01-04"), "You can visit from 29 Dec to 4 Jan");
  assert.equal(days("2026-12-29", "2027-12-04"), "You can visit from 29 Dec to 4 Dec");
  assert.equal(days(null, "2026-12-29"), "You can visit until 29 Dec");
  assert.equal(days("2026-12-29", "2026-12-29"), "");
  assert.equal(days(null, null), "");
  for (const status of ["completed", "missed", "cancelled"]) assert.equal(days("2026-12-23", "2026-12-29", status), "");
});

test("a visit is Due from its first day until the study team records it", () => {
  assert.equal(visitStatus({ status: "scheduled", due: false }).label, "Scheduled");
  assert.equal(visitStatus({ status: "scheduled", due: true }).label, "Due");
  assert.equal(visitStatus({ status: "completed", due: false }).label, "Done");
  assert.equal(visitStatus({ status: "missed" }).label, "Missed");
});
