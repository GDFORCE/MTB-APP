import assert from "node:assert/strict";
import test from "node:test";
import { byHospital, NOT_KNOWN, patientsWord, peopleLine, withSites } from "../src/features/sponsor/trial/byHospital.ts";

test("people and patients stand under their hospital, and nobody is left out", () => {
  const cards = [{ name: "Apollo", city: "Pune", state: "MH", patients: 2 }, { name: "Care", patients: 0 }, { name: "Old", removed: true, patients: 1 }];
  const team = [{ id: "s", role: "sponsor", organization: "Pharma", hospitals: [] }, { id: "p", role: "pi", organization: "Smo Ltd", hospitals: ["Apollo", "Care"] },
    { id: "c", role: "crc", hospitals: ["Apollo"] }, { id: "x", role: "cro" }];
  const subjects = [{ id: "1", hospital: "Apollo" }, { id: "2", hospital: "Old" }, { id: "3", hospital: "Apollo" }, { id: "4" }];
  const { hospitals, others } = byHospital(cards, team, subjects);
  assert.deepEqual(hospitals.map((h) => [h.name, h.place, h.removed, h.people.map((p) => p.id).join(""), h.patients.length]),
    [["Apollo", "Pune, MH", false, "pc", 2], ["Care", "", false, "p", 0], ["Old", "", true, "", 1], [NOT_KNOWN, "", false, "", 1]]);
  assert.equal(hospitals.reduce((sum, h) => sum + h.patients.length, 0), subjects.length);
  assert.deepEqual(others.map((o) => [o.name, o.people.length]), [["Pharma", 1], ["Other people", 1]]);
});

test("the words on the cards", () => {
  assert.equal(peopleLine([{ role: "pi" }, { role: "crc" }, { role: "crc" }]), "1 PI · 2 CRCs");
  assert.equal(peopleLine([{ role: "crc" }, { role: "site" }]), "0 PIs · 1 CRC · 1 other");
  assert.equal(peopleLine([{ role: "pi", state: "invited" }]), "0 PIs · 0 CRCs · 1 invited");
  assert.equal(peopleLine([]), "Nobody works on it yet");
  assert.deepEqual([0, 1, 2].map(patientsWord), ["No patients yet", "1 patient", "2 patients"]);
});

test("a hospital has its row of numbers, and no row is lost", () => {
  const hospitals = [{ name: "Apollo Pune" }, { name: "Old" }, { name: NOT_KNOWN }];
  const sites = [{ id: "1", name: " apollo  pune" }, { id: "2", name: "Smo Ltd" }, { id: "3", name: "Hospital not clear", unclear: true }];
  assert.deepEqual(withSites(hospitals, sites).map((h) => [h.name, h.site?.id]), [["Apollo Pune", "1"], ["Old", undefined], [NOT_KNOWN, "3"], ["Smo Ltd", "2"]]);
});
