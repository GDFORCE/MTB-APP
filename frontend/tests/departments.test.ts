import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { test } from "node:test";
import { DEFAULT_DEPARTMENT_OPTIONS, sameDepartment, withoutDuplicates } from "../src/lib/departments.ts";

test("the same department typed another way is found in the list", () => {
  for (const typed of ["cardiology", "  CARDIOLOGY ", "Cardio-logy"]) assert.equal(sameDepartment(typed, DEFAULT_DEPARTMENT_OPTIONS), "Cardiology");
  assert.equal(sameDepartment("allergy and immunology", DEFAULT_DEPARTMENT_OPTIONS), "Allergy & Immunology");
  assert.equal(sameDepartment("Neuro Surgery", DEFAULT_DEPARTMENT_OPTIONS), "Neurosurgery");
});

test("a different or empty department is not", () => {
  for (const typed of ["Neuro-cardiology", "", " - "]) assert.equal(sameDepartment(typed, DEFAULT_DEPARTMENT_OPTIONS), undefined);
});

test("the dropdown keeps the first spelling", () => {
  assert.deepEqual(withoutDuplicates(["Cardiology", "cardiology", "Urology"]), ["Cardiology", "Urology"]);
  assert.equal(withoutDuplicates(DEFAULT_DEPARTMENT_OPTIONS).length, DEFAULT_DEPARTMENT_OPTIONS.length);
});

test("the server has the same built-in list", () => {
  const block = readFileSync(new URL("../../backend/master_data.py", import.meta.url), "utf8").split("BUILT_IN = {'department': (")[1].split(")}")[0];
  assert.deepEqual([...block.matchAll(/'([^']+)'/g)].map((m) => m[1]), DEFAULT_DEPARTMENT_OPTIONS);
});
