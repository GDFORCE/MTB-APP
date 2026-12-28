import test from "node:test";
import assert from "node:assert/strict";
import { briefJobStopped, longDay, versionText, whyAsked } from "../src/features/brief/versionWords.ts";

const confirm = { protocolId: "ABC-301", sponsor: "Sample Pharma", version: "", versionDate: "", ask: ["version", "versionDate"], dateSays: "", dateOptions: [] as string[] };

test("a version date is written with its month in words", () => {
  assert.equal(longDay("2020-06-11"), "11 June 2020");
  assert.deepEqual([longDay(""), longDay(null), longDay("2020-13-01")], ["", "", ""]);
  assert.equal(versionText({ version: "Amendment 2", versionDate: "2020-06-11" }), "Amendment 2, 11 June 2020");
});

test("only what the file does not settle is asked, with what the file says", () => {
  assert.equal(whyAsked(confirm, "sponsor"), "");
  assert.equal(whyAsked(confirm, "version"), "Not found in the file. Type it here.");
  assert.equal(whyAsked(confirm, "versionDate"), "Not found in the file. Type it here.");
  assert.equal(whyAsked({ ...confirm, dateSays: "01/09/2019", dateOptions: ["2019-09-01", "2019-01-09"] }, "versionDate"),
    "The file says 01/09/2019. Is it 1 September or 9 January?");
  assert.equal(whyAsked({ ...confirm, dateSays: "June 2020" }, "versionDate"), "The file says June 2020. Type the full date here.");
  assert.equal(whyAsked({ ...confirm, dateSays: "1 Jan 2019, 2 Feb 2020", dateOptions: ["2019-01-01", "2020-02-02"] }, "versionDate"),
    "The file says 1 Jan 2019, 2 Feb 2020. Is it 1 January 2019 or 2 February 2020?");
});

test("an upload that was only just sent is followed on", () => {
  const stops = (status: any, result?: any) => briefJobStopped({ status, result });
  assert.deepEqual([undefined, "running", "failed", "done"].map((x) => stops(x)), [false, false, false, false]);
  assert.deepEqual(["confirm", "match", "different", "questions"].map((x) => stops(x)), [true, true, true, true]);
  assert.equal(stops("done", {}), true);
});
