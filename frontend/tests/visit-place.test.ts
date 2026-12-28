// Where a visit is, only as the protocol says (2026-12-28, no. 281), and one word for a planned visit (no. 319).
import assert from "node:assert/strict";
import test from "node:test";
import { visitPlace } from "../src/features/patient/visitPlace.ts";

test("the four places in the same words", () => {
  const label = (mode: string) => visitPlace({ mode })?.label;
  assert.deepEqual(["onsite", "home", "telephone", "remote"].map(label), ["Study site", "Home visit", "Phone call", "Online visit"]);
  assert.equal(visitPlace({ mode: "onsite", site: "Apollo" })?.label, "Apollo");
  assert.equal(visitPlace({ mode: "home", site: "Apollo" })?.label, "Home visit");
});

test("nothing when it is not said", () => {
  for (const visit of [{}, { mode: null }, { mode: "other" }, { site: "Apollo" }, { visit_type: "Treatment", site: "Apollo" }]) assert.equal(visitPlace(visit), null);
});

test("an older trial's own word", () => {
  assert.equal(visitPlace({ visit_type: "On-site" })?.kind, "site");
  assert.equal(visitPlace({ visit_type: "Telephonic follow-up" })?.kind, "phone");
});
