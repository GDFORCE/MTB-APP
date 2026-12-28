import test from "node:test";
import assert from "node:assert/strict";
import { clockIn, momentAt, twoClocks } from "../src/lib/clocks.ts";
import { setHospitalZone, today } from "../src/lib/today.ts";

const at = new Date("2026-12-31T05:00:00Z");
test("a visit's time at the hospital, and where the patient is", () => {
  assert.deepEqual(twoClocks(at, "Asia/Kolkata", "Asia/Dubai"), { there: "10:30", here: "09:00 where you are now (Dubai)" });
  assert.deepEqual(twoClocks(at, "Asia/Kolkata", "Asia/Calcutta"), { there: "10:30", here: "" });      // another name of the same zone
  assert.deepEqual(twoClocks(at, "", "Asia/Dubai"), { there: "09:00", here: "" });                      // the hospital has not chosen one
  assert.equal(twoClocks(at, "Asia/Kolkata", "America/New_York").here, "00:00 where you are now (New York)");
  assert.equal(twoClocks(new Date("2026-12-31T03:00:00Z"), "Asia/Kolkata", "America/New_York").here, "22:00 the day before where you are now (New York)");
  assert.equal(twoClocks(new Date("2026-12-31T16:00:00Z"), "Asia/Kolkata", "Asia/Tokyo").here, "01:00 the next day where you are now (Tokyo)");
});
test("the moment of a clock's time, also around a change of the clocks", () => {
  assert.equal(momentAt("Asia/Kolkata", "2026-12-31", "10:30").toISOString(), "2026-12-31T05:00:00.000Z");
  assert.equal(momentAt("Europe/London", "2026-07-01", "10:30").toISOString(), "2026-07-01T09:30:00.000Z");
  assert.equal(momentAt("America/New_York", "2026-03-08", "03:30").toISOString(), "2026-03-08T07:30:00.000Z");
});
test("today is the hospital's day, and an unknown zone changes nothing", () => {
  const far = ["Pacific/Kiritimati", "Pacific/Pago_Pago"].map((zone) => { setHospitalZone(zone); return today().getDate(); });
  assert.notEqual(far[0], far[1]);                     // 25 hours apart: never the same day
  const now = new Date();
  assert.equal(clockIn("Nowhere/Here", now), now);
  setHospitalZone("");
  assert.ok(Math.abs(today().getTime() - Date.now()) < 1000);
});
