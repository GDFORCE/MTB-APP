// The words and lists of the clinical Homes and the team calendar (screen changes 46-48, 58, 61, 62, 68).
import assert from "node:assert/strict";
import { test } from "node:test";
import { dayStatus, missedLine, offWord, weekLine, weekTitle, whose } from "../src/features/clinical/calendarWords.ts";
import { endsStudy, homeTasks, isLate, nextVisits, nothingListed, visitLists } from "../src/features/clinical/crcHome.ts";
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
  assert.deepEqual(nextVisits(today, later, 1).map((v) => v.id), ["a", "b"]);   // all of today's: the list scrolls
});

test("an empty list says that today is recorded, or that there was nothing", () => {
  assert.equal(nothingListed([visit("a", "2026-12-28", "completed")], "2026-12-28"), "All of today's visits are recorded");
  assert.equal(nothingListed([visit("a", "2026-12-28", "withdrawn")], "2026-12-28"), "All of today's visits are recorded");
  assert.equal(nothingListed([visit("a", "2026-12-28", "cancelled")], "2026-12-28"), "No visits today");
  assert.equal(nothingListed([], "2026-12-28"), "No visits today");
});

test("the calendar never calls a visit scheduled that will not take place", () => {
  const day = (...status: string[]) => dayStatus(status.map((s) => ({ status: s })));
  assert.equal(offWord("withdrawn"), "Withdrawn");
  assert.equal(offWord("upcoming"), "");
  assert.equal(day("completed", "withdrawn"), "completed");
  assert.equal(day("cancelled"), "cancelled");
  assert.equal(day("cancelled", "upcoming"), "upcoming");
  assert.equal(day("completed", "missed"), "missed");
  assert.equal(day("completed", "scheduled"), "scheduled");
  assert.equal(day(), null);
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

test("My Tasks Today: requests first, then the most urgent; a visit of today with days left is not there", () => {
  const row = (id: string, type: string, priority: string) => ({ id, type, priority, title: id, subtitle: "", due: null }) as any;
  const tasks = [row("chat", "unread_messages", "low"), row("today", "visit_today", "medium"), row("ask", "brief_decision", "medium"),
    row("last", "window_closes_today", "high"), row("late", "overdue_visit", "high")];
  assert.deepEqual(homeTasks([row("invite", "team_request", "high")], tasks).map((t) => t.id), ["invite", "last", "late", "ask", "chat"]);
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
