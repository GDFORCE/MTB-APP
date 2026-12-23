import assert from "node:assert/strict";
import test from "node:test";

import { sanitizeAddress, sanitizeDesignation, sanitizeName, sanitizeOrgName } from "../src/lib/validators.ts";

test("names can be typed in the scripts people write them in", () => {
  for (const name of ["ఆశా రావు", "आशा राव", "ஆஷா ராவ்", "আশা রাও", "ਆਸ਼ਾ", "આશા", "ಆಶಾ", "ആശ", "آشا", "क्\u200Dष", "José Ñúñez", "O'Neil-Smith Jr."]) {
    assert.equal(sanitizeName(name), name);
    assert.equal(sanitizeDesignation(name), name);
    assert.equal(sanitizeOrgName(name), name);
    assert.equal(sanitizeAddress(name), name);
  }
});

test("digits and symbols still cannot be typed in a name", () => {
  assert.equal(sanitizeName("Asha1 <Rao>@"), "Asha Rao");
  assert.equal(sanitizeOrgName("3M <India>"), "3M India");
  assert.equal(sanitizeAddress("12/A, MG Road #4 {x}"), "12/A, MG Road #4 x");
});
