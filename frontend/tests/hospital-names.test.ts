// Two hospitals of an SMO with the same name (owner, 2026-12-28). The examples are the server's own.
import test from "node:test";
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { enteredTwice, shownNames } from "../src/features/auth/hospitalNames.ts";

const examples = JSON.parse(readFileSync(new URL("../../backend/tests/fixtures/hospital_names.json", import.meta.url), "utf8")) as { rows: string[][]; names: string[] }[];

test("the app shows the same names as the server", () => {
  for (const e of examples) assert.deepEqual(shownNames(e.rows.map(([name, address]) => ({ name, address }))), e.names);
});

test("only the same name at the same place is entered twice", () => {
  const at = (address: string, googlePlaceId?: string, name = "Sunrise Hospital") => ({ name, address, googlePlaceId });
  assert.equal(enteredTwice([at("Jubilee Hills"), at("Pune")]), false);
  assert.equal(enteredTwice([at("Baner, Pune"), at("pune,  Baner 411045", undefined, "sunrise hospital")]), true);
  assert.equal(enteredTwice([at("Baner, Pune", "g1"), at("Baner Road", "g1")]), true);
  assert.equal(enteredTwice([at(""), at("")]), false);
  // While the second address is still empty nothing is said about it.
  assert.deepEqual(shownNames([at("Pune"), at("")]), ["Sunrise Hospital, Pune", "Sunrise Hospital"]);
});
