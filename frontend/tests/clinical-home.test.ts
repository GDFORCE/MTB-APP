// The words and lists of the clinical Homes and the team calendar (screen changes 46-48, 58, 61, 62, 68).
import assert from "node:assert/strict";
import { test } from "node:test";
import { missedLine, weekLine, weekTitle, whose } from "../src/features/clinical/calendarWords.ts";
import { endsStudy, isLate, nextVisits, visitLists } from "../src/features/clinical/crcHome.ts";
import { greetName } from "../src/features/clinical/greeting.ts";

const visit = (id: string, scheduled_date: string, status = "upcoming", window_end?: string) =>
  ({ id, patient_id: "p", scheduled_date, status, window_end }) as any;

test("Dr. before the first name for PIs and CRCs only", () => {
  assert.equal(greetName("Kiran Rao", "pi"), "Dr. Kiran");
  assert.equal(greetName("Dr. Priya Shah", "crc"), "Dr. Priya");
  assert.equal(greetName("Asha Verma", "site"), "Asha");
  assert.equal(greetName("", "pi"), "");
});

test("a recorded visit leaves the list and the next one moves up", () => {
  const later = [visit("e", "2026-12-31"), visit("d", "2026-12-30"), visit("b", "2026-12-28")];
  const today = [visit("a", "2026-12-28"), visit("b", "2026-12-28")];
  assert.deepEqual(nextVisits(today, later, 3).map((v) => v.id), ["a", "b", "d"]);
  assert.deepEqual(nextVisits([{ ...today[0], status: "completed" }, today[1]], later, 3).map((v) => v.id), ["b", "d", "e"]);
});

test("see all: late first, then by day; recorded ones newest first", () => {
  const day = "2026-12-28";
  const list = [visit("next", "2026-12-30"), visit("late", "2026-12-20", "overdue"), visit("old", "2026-12-10", "scheduled", "2026-12-12"),
    visit("open", "2026-12-26", "upcoming", "2026-12-29"), visit("d1", "2026-12-01", "completed"), visit("m", "2026-12-05", "missed"), visit("x", "2026-12-06", "cancelled")];
  const { open, done } = visitLists(list, day);
  assert.deepEqual(open.map((v) => v.id), ["old", "late", "open", "next"]);
  assert.deepEqual(done.map((v) => v.id), ["m", "d1"]);
  assert.equal(isLate(visit("t", day), day), false);
});

test("the words of leaving the study", () => {
  assert.match(endsStudy("withdrawn"), /counted as withdrawn/);
  assert.equal(endsStudy("missed"), "");
});

test("the calendar says whose week it is and what a missed visit means", () => {
  const at = (iso: string) => new Date(`${iso}T00:00:00`);
  assert.equal(whose("crc"), "CRC · My patients");
  assert.equal(weekTitle(at("2026-12-07"), at("2026-12-13")), "7–13 December 2026");
  assert.equal(weekTitle(at("2026-12-28"), at("2027-01-03")), "28 December – 3 January 2027");
  assert.equal(weekLine(at("2026-12-28"), at("2027-01-03"), at("2026-12-28"), [{ status: "missed" }, {}]), "This week: 2 visits · 1 missed");
  assert.equal(missedLine("missed", "2026-12-05"), "Recorded as missed on 5 Dec");
  assert.equal(missedLine("upcoming"), "");
});
