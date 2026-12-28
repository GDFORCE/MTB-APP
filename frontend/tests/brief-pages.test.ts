// Protocol page references on the Add Trial schedule: each visit and event says where in the protocol it was read.
import test from "node:test";
import assert from "node:assert/strict";
import { endsSchedule, eventRows, pagesText, protocolSections, type BOutline } from "../src/features/brief/timeline.ts";

test("pages read as a short, sorted reference", () => {
  assert.equal(pagesText([14, 12, 12]), "p. 12, 14");
  assert.equal(pagesText([40, 3, 9, 22, 31]), "p. 3, 9, 22 +2");
  assert.equal(pagesText([]), "");
  assert.equal(pagesText(undefined), "");
});

test("visit rows and events carry the pages they were read from", () => {
  const o: BOutline = {
    periods: [{ id: "T", name: "Treatment", from_visit: "V1", to_visit: "V1" }],
    visits: [{ id: "V1", name: "Baseline", period: "T", mode: "onsite", week: null, day: 1, day_from: null, day_to: null,
      window_before: null, window_after: null, note: null, pages: [23, 41] }],
    decisions: [], inputs: [], activities: [],
    events: [{ id: "E1", name: "Withdrawal", trigger: "consent withdrawn", changes_dates: true,
      effects: [{ case: "any", effect: "Ends the schedule" }], pages: [57] }],
  };
  assert.deepEqual(protocolSections(o)[0].rows[0].pages, [23, 41]);
  assert.deepEqual(eventRows(o)[0].pages, [57]);
});

test("assessments are a tappable list; a site visit names no mode; a phone visit is marked remote", () => {
  const o: BOutline = {
    periods: [{ id: "T", name: "Treatment", from_visit: "V1", to_visit: "V2" }],
    visits: [
      { id: "V1", name: "Baseline", period: "T", mode: "onsite", week: null, day: 1, day_from: null, day_to: null,
        window_before: null, window_after: null, note: null },
      { id: "V2", name: "Safety call", period: "T", mode: "telephone", week: null, day: 8, day_from: null, day_to: null,
        window_before: 1, window_after: 1, note: null },
    ],
    decisions: [], inputs: [], events: [],
    activities: [{ activity: "Vital signs", variant: null, visits: ["V1"] }, { activity: "Labs", variant: "fasting", visits: ["V1"] }],
  };
  const [site, call] = protocolSections(o)[0].rows;
  assert.deepEqual(site.tags[0], { text: "2 assessments", tone: "green", list: ["Vital signs", "Labs (fasting)"] });
  assert.ok(!/site|assessment/i.test(site.meta), site.meta);
  assert.equal(site.remote, false);
  assert.equal(call.remote, true);
  assert.ok(!/phone/i.test(call.meta), call.meta);
});

test("only an event that ends the visits is marked so", () => {
  for (const effect of ["Ends the schedule", "Every visit after death_date cancelled; no ET", "Later visits cancelled; ET within 7 days",
    "Patient withdrawn from the study", "No further visits", "Stop treatment and ordinary study visits",
    "Treatment stops; every later visit (incl. visit 7) cancelled"]) assert.equal(endsSchedule(effect), true, effect);
  for (const effect of ["Suspend the study drug until recovery", "Screening may be extended once", "Send a certified letter",
    "Cycle delayed, depending on the blood count", "Study drug discontinued; visits continue as planned", "Pending work-up, hold therapy",
    "Treatment ends: later cycle visits cancelled; survival follow-up every 12 weeks"]) assert.equal(endsSchedule(effect), false, effect);
});

test("a visit's day is shown in the protocol's own unit and is never converted", () => {
  const visit = (name: string, more = {}) => ({ id: "V", name, period: "T", mode: "onsite", week: null, day: null, day_from: null,
    day_to: null, window_before: null, window_after: null, note: null, ...more });
  const shown = (name: string, more = {}) => {
    const row = protocolSections({ periods: [], visits: [visit(name, more)], decisions: [], inputs: [], events: [], activities: [] })[0].rows[0];
    return [row.day, row.meta];
  };
  for (const day of [-14, 0, 1, 27, 28, 29, 30, 31, 57, 90, 180, 359, 360, 365, 400, 1009]) {
    assert.deepEqual(shown("Follow-up", { day }), [`Day ${day}`, "Exact day"]);
  }
  for (const week of ["-1", "0", "4", "52", "144"]) assert.equal(shown("Visit", { week, day: 29 })[0], `Wk ${week}`);
  assert.deepEqual(shown("Visit 1 Screening (Day -14)", { day_from: -16, day_to: -12 }), ["Day -14", "Day -16 to -12"]);
  assert.deepEqual(shown("Screening", { day_from: -21, day_to: 0 }), ["Day -21 to 0", "A range of days"]);
  assert.equal(shown("Screening (Day -21 to -1)", { day_from: -21, day_to: 0 })[0], "Day -21 to 0");
  assert.deepEqual(shown("Visit 3 Month 1", { window_before: 7, window_after: 7 }), ["Month 1", "±7 days"]);   // the visit's number is not its month
  assert.deepEqual(shown("6-Month telephone follow-up"), ["Month 6", ""]);
  assert.deepEqual(shown("Phone call 6 months after F10"), ["", "No fixed day"]);       // counted from another visit
  assert.deepEqual(shown("Follow-up (1 to 4 months post-injection)"), ["", "No fixed day"]);
  assert.deepEqual(shown("Dosing", { day: 22, window_before: 0, window_after: 0 }), ["Day 22", "Exact day"]);
});

test("the days of a phase run from its first visit's first day to its last visit's last day", () => {
  const v = (id: string, more = {}) => ({ id, name: id, period: "T", mode: "onsite", week: null, day: null, day_from: null, day_to: null,
    window_before: null, window_after: null, note: null, ...more });
  const o = { periods: [{ id: "T", name: "Screening", from_visit: "A", to_visit: "B" }], decisions: [], inputs: [], events: [], activities: [],
    visits: [v("A", { day_from: -21, day_to: -8 }), v("B", { day_from: -7, day_to: -1 })] };
  assert.equal(protocolSections(o)[0].range, "Day -21 – Day -1 · 2 visits");
});
