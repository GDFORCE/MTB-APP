import assert from "node:assert/strict";
import test from "node:test";

import { cleanEmail, emailProblem } from "../src/lib/email.ts";

test("each mistake is named (Test-004 to Test-008)", () => {
  const cases: [string, RegExp][] = [
    [".rahul@gmail.com", /start with a dot/],
    ["rahul.@gmail.com", /just before the @/],
    ["rahul..sharma@gmail.com", /two dots/],
    ["rahul@gmail..com", /two dots/],
    ["rahul@gmail.com.", /end with a dot/],
    ["ra hul@gmail.com", /spaces/],
    ["ra@hul@gmail.com", /only one @/],
    ["rahul😀@gmail.com", /can't contain 😀$/u],
    ["ra’hul@gmail.com", /can't contain ’$/],
    ["rahul@gmail.123", /end with numbers/],
    [`${"a".repeat(65)}@gmail.com`, /too long/],
    [`a@${"b".repeat(64)}.com`, /too long/],
    [`a@${Array(5).fill("b".repeat(60)).join(".")}.com`, /too long/],
    ...[..."<>()[]\",:;\\"].map((c): [string, RegExp] => [`ra${c}hul@gmail.com`, /can't contain \S$/]),
  ];
  for (const [typed, message] of cases) assert.match(emailProblem(typed), message, typed);
});

test("an unfinished address is not accepted", () => {
  for (const typed of ["", "rahul", "@gmail.com", "rahul@", "rahul@gmail", "rahul@.com", "rahul@gmail.c", "rahul@-gmail.com", "rahul@gmail-.com"])
    assert.notEqual(emailProblem(typed), "", typed);
});

test("real addresses are accepted", () => {
  for (const typed of ["rahul@gmail.com", " Rahul.Sharma@Gmail.com ", "rahul.s+trial_1@my-site.co.in", "o'neil@site.org", `${"a".repeat(64)}@gmail.com`, "राहुल@gmail.com", "9876543210@upi.in", "a@b.museum"])
    assert.equal(emailProblem(typed), "", typed);
});

test("an account that already has a curly quote in its email can still ask for a code", () => {
  assert.notEqual(emailProblem("sean.o\u2019brien@site.org"), "");
  assert.equal(emailProblem("sean.o\u2019brien@site.org", true), "");
  for (const typed of ["a,b@gmail.com", "a<b@gmail.com", "a\\b@gmail.com", "a..b@gmail.com", ".a@gmail.com", "a b@gmail.com"])
    assert.notEqual(emailProblem(typed, true), "", typed);
});

test("hidden characters from copy and paste are taken out", () => {
  assert.equal(emailProblem("\uFEFFra\u200Bhul@gmail.com\u200E"), "");
  assert.equal(cleanEmail(" \uFEFFRa\u200Bhul@gmail.com\u200E "), "rahul@gmail.com");
});
