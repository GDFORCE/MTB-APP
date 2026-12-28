import test from "node:test";
import assert from "node:assert/strict";
import { safeFileName } from "../src/lib/fileName.ts";

test("a file name is safe to store on a phone and keeps its ending", () => {
  assert.equal(safeFileName("Protocol AB/123 #2.pdf"), "Protocol_AB_123_2.pdf");
  assert.equal(safeFileName("../../x.docx"), "_.._x.docx");
  assert.equal(safeFileName("///"), "_");
  assert.equal(safeFileName(""), "file");
  assert.equal(safeFileName(`${"a".repeat(200)}.pdf`), `${"a".repeat(80)}.pdf`);
});
