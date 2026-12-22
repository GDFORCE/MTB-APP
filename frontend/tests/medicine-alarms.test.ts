import test from "node:test";
import assert from "node:assert/strict";
import { medicineSlots, MAX_ALARMS } from "../src/notifications/medicineSlots.ts";

const from = new Date(2026, 11, 21, 9, 0);   // 21 Dec 2026, 09:00 phone time

test("rings for each future dose slot inside the prescription dates", () => {
  const slots = medicineSlots([{ id: "m1", name: "X", start_date: "2026-12-21", end_date: "2026-12-22",
    schedule: [{ time: "08:00" }, { time: "20:00" }] }], from);
  assert.deepEqual(slots.map((s) => s.id), ["med:m1:2026-12-21:20:00", "med:m1:2026-12-22:08:00", "med:m1:2026-12-22:20:00"]);
  assert.equal(slots[0].at.getHours(), 20);
});

test("stopped, not yet started and malformed medicines do not ring", () => {
  assert.equal(medicineSlots([{ id: "a", name: "A", active: false, schedule: [{ time: "10:00" }] }], from).length, 0);
  assert.equal(medicineSlots([{ id: "b", name: "B", start_date: "2027-02-01", schedule: [{ time: "10:00" }] }], from).length, 0);
  assert.equal(medicineSlots([{ id: "c", name: "C", schedule: [{ time: "later" }] }], from).length, 0);
});

test("never more alarms than the phone keeps", () => {
  const times = Array.from({ length: 24 }, (_, h) => ({ time: `${String(h).padStart(2, "0")}:30` }));
  assert.equal(medicineSlots([{ id: "d", name: "D", schedule: times }], from).length, MAX_ALARMS);
});
