import assert from "node:assert/strict";
import test from "node:test";

import { PASSWORD_RULES } from "../src/lib/password.ts";
import { indianMobileDigits, sanitizeAddress, sanitizeDesignation, sanitizeName, sanitizeOrgName } from "../src/lib/validators.ts";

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

test("a letter pasted as letter + accent keeps the accent", () => {
  assert.equal(sanitizeName("Jose\u0301 Nun\u0303ez"), "José Nuñez");
});

test("an Indian mobile number is the same with or without +91", () => {
  for (const typed of ["9876543210", "+91 98765 43210", "919876543210", "09876543210"]) assert.equal(indianMobileDigits(typed), "9876543210");
  assert.equal(indianMobileDigits("9123456789"), "9123456789");
});

test("an emoji counts as one character of the password, like on the server", () => {
  const ok = (p: string) => PASSWORD_RULES.every((rule) => rule.test(p));
  assert.equal(ok("Abc12😀😀"), false);
  assert.equal(ok("Abc123😀😀"), true);
});
