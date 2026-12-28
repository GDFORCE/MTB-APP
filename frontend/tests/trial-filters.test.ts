import test from "node:test";
import assert from "node:assert/strict";
import { activeCount, filterTrials, hospitalsOf, NO_FILTERS, optionsFor, takesNewPatients, toggle, trialStatus, aboutTrial, groupsBy, trialCount } from "../src/features/clinical/trialFilters.ts";

const trials = [
  { title: "B study", phase: "Phase 3", sponsor_name: "Innovent", recruitment_status: "recruiting", created_at: "2026-01-01T00:00:00Z" },
  { title: "A study", phase: "phase  3", sponsor_name: "Sun Pharma", recruitment_status: "completed", created_at: "2026-12-01T00:00:00Z" },
  { title: "C study", phase: "Bioequivalence (two-period crossover)", sponsor_name: "Sun Pharma", status: "active" },
  { title: "D study", phase: "", created_at: "2026-06-01T00:00:00Z" },
];
const names = (list: { title: string }[]) => list.map((t) => t.title[0]).join("");

test("an archived trial is only Archived, whatever its status was", () => {
  const archived = [{ title: "E study", status: "active", archived: true }, ...trials];
  assert.deepEqual(optionsFor(archived, "status", NO_FILTERS).filter((o) => o.label === "Archived").map((o) => o.count), [1]);
  assert.equal(names(filterTrials(archived, { ...NO_FILTERS, status: ["archived"] }, "", "name")), "E");
});

test("a hospital without a patient yet is on the Sites page, and none is there twice", () => {
  assert.deepEqual(hospitalsOf({ site_names: [], site_name: "Care Hospital" }), ["Care Hospital"]);
  assert.deepEqual(hospitalsOf({ site_names: ["Care Hospital", ""], site_name: " Care Hospital" }), ["Care Hospital"]);
  assert.deepEqual(hospitalsOf({ site_names: ["East", "West"], site_name: "" }), ["East", "West"]);
  assert.deepEqual(hospitalsOf({}), []);
  // Two clinics of one SMO are two hospitals, never a third one called "East, West".
  assert.deepEqual(hospitalsOf({ site_names: ["East", "West"], own_sites: ["East", "West"], site_name: "East, West" }), ["East", "West"]);
});

test("the choices are whatever the trials have", () => {
  assert.deepEqual(optionsFor(trials, "phase", NO_FILTERS).map((o) => [o.label, o.count]),
    [["Phase 3", 2], ["Bioequivalence (two-period crossover)", 1], ["Not stated", 1]]);
  assert.deepEqual(optionsFor(trials, "sponsor", NO_FILTERS).map((o) => o.label), ["Sun Pharma", "Innovent", "Not stated"]);
  assert.deepEqual(optionsFor(trials, "status", NO_FILTERS).map((o) => [o.label, o.count]), [["Active", 2], ["Completed", 1], ["Recruiting", 1]]);
  const added = [...trials, { title: "E", phase: "Phase 1/2a", sponsor_name: "New Sponsor" }];
  assert.ok(optionsFor(added, "phase", NO_FILTERS).some((o) => o.label === "Phase 1/2a"));
  assert.deepEqual(optionsFor([], "phase", NO_FILTERS), []);
});

test("choices in one group add up, groups narrow each other", () => {
  let f = toggle(NO_FILTERS, "phase", "phase 3");
  assert.equal(names(filterTrials(trials, f, "", "newest")), "AB");
  assert.deepEqual(optionsFor(trials, "sponsor", f).map((o) => [o.label, o.count]), [["Sun Pharma", 1], ["Innovent", 1], ["Not stated", 0]]);
  f = toggle(f, "phase", "not stated");
  assert.equal(names(filterTrials(trials, f, "", "newest")), "ADB");
  f = toggle(f, "sponsor", "sun pharma");
  assert.equal(names(filterTrials(trials, f, "", "newest")), "A");
  assert.equal(activeCount(f), 3);
  assert.equal(activeCount(toggle(f, "phase", "phase 3")), 2);
});

test("a trial is found by the site, PI and department on its card", () => {
  const seen = [{ title: "F study", site_name: "Apollo Hospital, Chennai", pi_name: "Dr Meena", department: "Cardiology" }, ...trials];
  for (const typed of ["apollo", "meena", "cardio"]) assert.equal(names(filterTrials(seen, NO_FILTERS, typed, "name")), "F");
});

test("search and order", () => {
  assert.equal(names(filterTrials(trials, NO_FILTERS, " sun ", "name")), "AC");
  assert.equal(names(filterTrials(trials, NO_FILTERS, "", "newest")), "ADBC");
  assert.equal(names(trials), "BACD");
});

test("an ended trial says so on every page and takes no new patients until it recruits again", () => {
  const seen = (trial: object) => [trialStatus(trial as never), takesNewPatients(trial as never)];
  assert.deepEqual(seen({ status: "terminated", recruitment_status: "Recruiting" }), ["Terminated", false]);
  assert.deepEqual(seen({ status: "active", recruitment_status: "COMPLETED" }), ["Completed", false]);
  assert.deepEqual(seen({ status: "active", recruitment_status: "Recruiting", archived: true }), ["Archived", false]);
  assert.deepEqual(seen({ status: "active", recruitment_status: "Not yet recruiting" }), ["Not yet recruiting", true]);
  assert.deepEqual(seen({}), ["Active", true]);
});

test("sponsors page: every trial is there, also one that names no sponsor", () => {
  const trials = [{ protocol_id: "B", title: "Bowel", sponsor_name: "Zeta Ltd", archived: true }, { protocol_id: "X", title: "Managed", sponsor_name: "" },
    { protocol_id: "A", title: "Knee", sponsor_name: "Alpha", condition: "Knee pain", phase: "Phase II" }, { protocol_id: "C", title: "Liver", sponsor_name: "zeta  ltd", phase: "Not stated" }];
  const names = (query = "") => groupsBy(trials, "sponsors", query).map((g) => [g.name, g.trials.map((t) => t.protocol_id).join("")]);
  assert.deepEqual(names(), [["Alpha", "A"], ["Zeta Ltd", "BC"], ["", "X"]]);
  assert.deepEqual(names("liver"), [["Zeta Ltd", "C"]]);
  assert.deepEqual(names("zeta"), [["Zeta Ltd", "BC"]]);
  assert.equal(trialCount(groupsBy(trials, "sponsors")[1].trials), "2 trials · 1 archived");
  const clinics = (query = "") => groupsBy([{ protocol_id: "S", own_sites: ["City"] }], "sites", query, ["city ", "Hill"]).map((g) => [g.name, g.trials.length]);
  assert.deepEqual(clinics(), [["City", 1], ["Hill", 0]]);          // a clinic without a trial is listed too
  assert.deepEqual(clinics("hill"), [["Hill", 0]]);
  assert.equal(aboutTrial(trials[2]), "Phase II · Knee pain");
  assert.equal(aboutTrial(trials[3]), "");
  assert.deepEqual(groupsBy([{ protocol_id: "S", site_names: ["City", "Apollo"] }, { protocol_id: "N" }], "sites").map((g) => g.name), ["Apollo", "City", ""]);
});
