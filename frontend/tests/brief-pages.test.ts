// Protocol page references on the Add Trial schedule: each visit and event says where in the protocol it was read.
import test from "node:test";
import assert from "node:assert/strict";
import { eventRows, pagesText, protocolSections, type BOutline } from "../src/features/brief/timeline.ts";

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
