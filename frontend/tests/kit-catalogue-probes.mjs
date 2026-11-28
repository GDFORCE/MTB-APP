// Catalogue audit fixtures with expected dates and decision outcomes from the
// shared examples. The output is consumed by backend/scripts/kit_catalogue_audit.py.
import assert from "node:assert/strict";
import { readFileSync } from "node:fs";
import { computeKitSchedule } from "../src/features/kit/index.ts";
import { condState } from "../src/features/kit/schedule.ts";

const evidence = {};
const start = "2028-01-01";
const anchor = (id, kind, extra = {}) => ({ id, label: id, kind, ...extra });
const visit = (id, offset, extra = {}) => ({
  id, code: id.toUpperCase(), name: id, phase: "Treatment", modality: "site", anchor: "d1",
  offset_days: offset, window_before: 0, window_after: 0, follows: null, procedures: [],
  repeat: null, duration_days: null, timepoints: [], include_if: [], ...extra,
});
const repeat = (days, count, extra = {}) => ({ every_days: days, count, chain: false, ...extra });
const event = (id, visits = []) => ({ id, label: id, visits, questions: [], repeatable: false, ends_schedule: false });
const logged = (id, date) => ({ key: id, type: id, date, answers: {} });
const rule = (id, when, extra = {}) => ({
  id, label: id, when, if: [], stop_all: false, stop_visits: [], same_day: "keep", blocks: [], ...extra,
});
const kit = (visits, extra = {}) => ({
  protocol: {}, arms: [], questions: [], events: [], rules: [], notes: [], review_questions: [],
  anchors: [anchor("d1", "start", { is_day1: true })], visits, ...extra,
});
const run = (model, extra = {}) => computeKitSchedule(model, {}, {
  startAnchor: "d1", startDate: start, answers: {}, today: start, ...extra,
});
const rows = (schedule, id) => schedule.rows.filter((row) => row.type === "visit" && row.visitId === id);
const dates = (schedule, id) => rows(schedule, id).map((row) => row.date);
const first = (schedule, id) => rows(schedule, id)[0];
const choice = (question, value) => ({ question, in: [value] });

function probe(ids, result, detail, check) {
  try {
    check();
  } catch (error) {
    throw new Error(`${ids.join(", ")}: ${detail}`, { cause: error });
  }
  for (const id of ids) {
    assert.equal(evidence[id], undefined, `Duplicate evidence for ${id}`);
    evidence[id] = { result, detail };
  }
}

probe(["G1.01.02"], "pass", "Fixed Day 1, 7, 14, and 28 targets from one baseline", () => {
  const ids = ["v1", "v7", "v14", "v28"];
  const schedule = run(kit(ids.map((id, i) => visit(id, [0, 6, 13, 27][i]))));
  assert.deepEqual(ids.map((id) => first(schedule, id).date), ["2028-01-01", "2028-01-07", "2028-01-14", "2028-01-28"]);
});

probe(["G1.01.15"], "pass", "Day 14 with a two-day early and three-day late window", () => {
  const row = first(run(kit([visit("v14", 13, { window_before: 2, window_after: 3 })])), "v14");
  assert.deepEqual([row.date, row.windowStart, row.windowEnd], ["2028-01-14", "2028-01-12", "2028-01-17"]);
});

probe(["G1.01.19"], "pass", "A recorded Day 7 delay leaves the Day 14 target fixed", () => {
  const schedule = run(kit([visit("v7", 6), visit("v14", 13)]), { actuals: { "v7#1": "2028-01-09" } });
  assert.equal(first(schedule, "v7").date, "2028-01-09");
  assert.equal(first(schedule, "v14").date, "2028-01-14");
});

const calendarMonths = kit([visit("monthly", 30, { repeat: repeat(30, 3) })], {
  pattern_rules: [{ id: "calendar", label: "Calendar month", pattern: "CALENDAR_MONTHS", visits: ["monthly"],
    params: { months: 1, every_months: 1, missing_day: "last_day_of_month" } }],
});
probe(["G1.03.12"], "pass", "January 31 plus one calendar month reaches February 29 in a leap year", () => {
  assert.equal(first(run(calendarMonths, { startDate: "2028-01-31" }), "monthly").date, "2028-02-29");
});
probe(["G1.03.25"], "pass", "An end-of-month clamp preserves the original day for later occurrences", () => {
  assert.deepEqual(dates(run(calendarMonths, { startDate: "2027-01-31" }), "monthly"),
    ["2027-02-28", "2027-03-31", "2027-04-30"]);
});

probe(["G2.01.01"], "pass", "Three cycle starts on a seven-day grid", () => {
  assert.deepEqual(dates(run(kit([visit("cycle", 0, { repeat: repeat(7, 3) })])), "cycle"),
    ["2028-01-01", "2028-01-08", "2028-01-15"]);
});
probe(["G2.03.02"], "pass", "A two-cycle schedule generates two starts spaced 21 days apart", () => {
  assert.deepEqual(dates(run(kit([visit("cycle", 0, { repeat: repeat(21, 2) })])), "cycle"),
    ["2028-01-01", "2028-01-22"]);
});
probe(["G2.06.01"], "pass", "An assessment override adds a procedure to the first cycle alone", () => {
  const overrides = [{ n: [1], add: [{ name: "Baseline biomarker" }] }];
  const schedule = run(kit([visit("cycle", 0, { repeat: repeat(21, 2, { overrides }) })]));
  assert.deepEqual(rows(schedule, "cycle").map((row) => row.procedures.map((item) => item.name)),
    [["Baseline biomarker"], []]);
});
probe(["G2.20.02", "G7.25.01"], "pass", "Independent weekly assessments coexist with the treatment calendar across cycle boundaries", () => {
  const model = kit([visit("cycle", 0, { repeat: repeat(21, 2) }), visit("assessment", 0, { repeat: repeat(7, 5) })]);
  const schedule = run(model, { actuals: { "cycle#2": "2028-01-24" } });
  assert.deepEqual(dates(schedule, "cycle"), ["2028-01-01", "2028-01-24"]);
  assert.deepEqual(dates(schedule, "assessment"), ["2028-01-01", "2028-01-08", "2028-01-15", "2028-01-22", "2028-01-29"]);
});

probe(["G3.01.01"], "pass", "Two 28-day periods use separate period anchors", () => {
  const model = kit([visit("period1", 0), visit("period2", 0, { anchor: "p2" }), visit("end", 28, { anchor: "p2" })], {
    anchors: [anchor("d1", "start"), anchor("p2", "relative", { relative_to: "d1", offset_days: 28 })],
  });
  const schedule = run(model);
  assert.deepEqual(["period1", "period2", "end"].map((id) => first(schedule, id).date),
    ["2028-01-01", "2028-01-29", "2028-02-26"]);
});
probe(["G3.04.01"], "pass", "Recorded AB and BA assignments activate opposite treatment orders", () => {
  const model = kit([
    visit("p1_a", 0, { include_if: [choice("sequence", "AB")] }),
    visit("p1_b", 0, { include_if: [choice("sequence", "BA")] }),
    visit("p2_a", 28, { include_if: [choice("sequence", "BA")] }),
    visit("p2_b", 28, { include_if: [choice("sequence", "AB")] }),
  ]);
  for (const [sequence, ids] of [["AB", ["p1_a", "p2_b"]], ["BA", ["p1_b", "p2_a"]]]) {
    const active = run(model, { answers: { sequence } }).rows.filter((row) => row.type === "visit");
    assert.deepEqual(active.map((row) => [row.visitId, row.date]), [[ids[0], "2028-01-01"], [ids[1], "2028-01-29"]]);
  }
});
probe(["G3.07.04"], "pass", "A day-based washout places the next phase three dates after the last recorded dose", () => {
  const model = kit([visit("dose", 0), visit("restart", 3, { follows: "dose" })]);
  assert.equal(first(run(model, { actuals: { "dose#1": "2028-01-02" } }), "restart").date, "2028-01-05");
});

probe(["G4.02.01"], "pass", "Two recorded arm assignments yield an identical common calendar", () => {
  const model = kit([visit("baseline", 0), visit("follow", 6)]);
  for (const arm of ["active", "placebo"]) {
    const schedule = run(model, { answers: { arm } });
    assert.deepEqual([first(schedule, "baseline").date, first(schedule, "follow").date], ["2028-01-01", "2028-01-07"]);
  }
});
probe(["G4.03.01", "G7.08.01"], "pass", "Arm conditions select distinct repeat intervals from one baseline", () => {
  for (const [a, b, aNext, bNext] of [[1, 7, "2028-01-02", "2028-01-08"], [21, 28, "2028-01-22", "2028-01-29"]]) {
    const model = kit([visit("a", 0, { include_if: [choice("arm", "A")], repeat: repeat(a, 2) }),
      visit("b", 0, { include_if: [choice("arm", "B")], repeat: repeat(b, 2) })]);
    for (const [arm, active, inactive, next] of [["A", "a", "b", aNext], ["B", "b", "a", bNext]]) {
      const schedule = run(model, { answers: { arm } });
      assert.deepEqual(dates(schedule, active), [start, next]);
      assert.deepEqual(dates(schedule, inactive), []);
    }
  }
});

probe(["G5.09.01", "G7.14.01"], "pass", "A logged condition steps a future cycle dose down by one level", () => {
  const model = kit([visit("cycle", 0, { repeat: repeat(21, 3) })], {
    events: [event("reduce")],
    rules: [rule("reduction", { event: "reduce" }, { dose_changes: [{ dose: "drug", step: -1 }] })],
    doses: [{ id: "drug", label: "Study treatment", levels: ["3", "2", "1"].map((id) => ({ id, label: id })),
      start: "3", visits: ["cycle"], below_lowest: "warn", stop_visits: [] }],
  });
  const schedule = run(model, { events: [logged("reduce", "2028-01-10")] });
  assert.deepEqual(rows(schedule, "cycle").map((row) => row.doses[0]?.level), ["3", "2", "2"]);
});
const subjects = [choice("a", "yes"), choice("b", "yes")];
probe(["G5.28.01"], "pass", "Two conditions must both be true and a missing answer stays unknown when required", () => {
  for (const [answers, state] of [[{ a: "yes", b: "yes" }, "yes"], [{ a: "yes" }, "unknown"], [{ b: "no" }, "no"]]) {
    assert.equal(condState(subjects, (id) => answers[id]), state);
  }
});
probe(["G5.29.01"], "pass", "Either condition can satisfy the branch and a missing alternative can leave it unknown", () => {
  for (const [answers, state] of [[{ a: "yes" }, "yes"], [{ b: "yes", a: "no" }, "yes"],
    [{ a: "no" }, "unknown"], [{ a: "no", b: "no" }, "no"]]) {
    assert.equal(condState([{ any: subjects }], (id) => answers[id]), state);
  }
});
probe(["G5.32.01"], "pass", "A logged event omits only the named visit while other visits continue", () => {
  const model = kit([visit("v3", 2), visit("v4", 3), visit("v5", 4)], {
    events: [event("skip")], rules: [rule("skip4", { event: "skip" }, { stop_visits: ["v4"] })],
  });
  const schedule = run(model, { events: [logged("skip", "2028-01-02")] });
  assert.equal(first(schedule, "v3").date, "2028-01-03");
  assert.equal(first(schedule, "v4"), undefined);
  assert.equal(first(schedule, "v5").date, "2028-01-05");
});

probe(["G6.04.01"], "gap", "Strict last-actual-dose reference produces a date before an actual dose is available", () => {
  const model = kit([visit("dose", 0), visit("safety", 30, { anchor: "last" })], {
    anchors: [anchor("d1", "start"), anchor("last", "last_visit", { last_of: ["dose"] })],
  });
  assert.equal(first(run(model), "safety").date, "2028-01-31", "A strict actual-only rule would still be pending");
  assert.equal(first(run(model, { actuals: { "dose#1": "2028-01-03" } }), "safety").date, "2028-02-02");
});
probe(["G6.21.50"], "pass", "A two-day event offset crosses February 29 correctly", () => {
  const model = kit([], { events: [event("trigger", [visit("follow", 2)])] });
  assert.equal(first(run(model, { events: [logged("trigger", "2028-02-28")] }), "follow").date, "2028-03-01");
});
probe(["G6.22.02"], "pass", "An event-relative visit computes both asymmetric bounds", () => {
  const model = kit([], { events: [event("trigger", [visit("follow", 14, { window_before: 2, window_after: 5 })])] });
  const row = first(run(model, { events: [logged("trigger", "2028-01-10")] }), "follow");
  assert.deepEqual([row.date, row.windowStart, row.windowEnd], ["2028-01-24", "2028-01-22", "2028-01-29"]);
});

const operation = (op, ...args) => ({ op, args });
const firstEvent = (id) => operation("first", { fact: "event_dates", id });
const referenceModel = (op, oneSuffices) => {
  const a = firstEvent("a");
  const b = firstEvent("b");
  const selected = operation(op, a, b);
  return kit([visit("review", 0)], {
    events: [event("a"), event("b")],
    pattern_rules: [{ id: "event_reference", pattern: "SELECT_EVENT_REFERENCE", label: "Select logged event date",
      visits: ["review"], output: { kind: "date" },
      program: { record: { date: oneSuffices ? operation("coalesce", selected, a, b) : selected } },
      generated: { calc_version: 1, tests: [], reads: [] } }],
  });
};
const eventA = logged("a", "2028-01-10");
const eventB = logged("b", "2028-01-04");
probe(["G6.25.01"], "pass", "A supplied calc v1 comparison takes the earlier of two qualifying logged dates", () => {
  const model = referenceModel("min", true);
  assert.equal(first(run(model), "review").date, null);
  assert.equal(first(run(model, { events: [eventA] }), "review").date, "2028-01-10");
  assert.equal(first(run(model, { events: [eventA, eventB] }), "review").date, "2028-01-04");
});
probe(["G6.26.01"], "pass", "A supplied calc v1 comparison waits for both logged dates and takes the later one", () => {
  const model = referenceModel("max", false);
  assert.equal(first(run(model, { events: [eventB] }), "review").date, null);
  assert.equal(first(run(model, { events: [eventB, eventA] }), "review").date, "2028-01-10");
});

probe(["G7.01.01"], "pass", "Three fixed study days share a two-day symmetric visit window", () => {
  const days = [7, 14, 28];
  const schedule = run(kit(days.map((day) => visit(`v${day}`, day - 1, { window_before: 2, window_after: 2 }))));
  assert.deepEqual(days.map((day) => {
    const row = first(schedule, `v${day}`);
    return [row.date, row.windowStart, row.windowEnd];
  }), [["2028-01-07", "2028-01-05", "2028-01-09"], ["2028-01-14", "2028-01-12", "2028-01-16"],
    ["2028-01-28", "2028-01-26", "2028-01-30"]]);
});

if (process.argv.includes("--catalogue-examples")) {
  const examples = JSON.parse(readFileSync(0, "utf8"));
  for (const example of examples) {
    if (evidence[example.id]) continue;
    const fixtures = example.visits.map(({ offset, early, late }, i) => visit(`v${i}`, offset, {
      window_before: early, window_after: late,
    }));
    const detail = {
      fixed: "The numeric study-day example yields the independently calculated target and bounds",
      repeat: "The stated whole-day interval and cycle count yield the independently calculated starts",
      event: "The stated event offset and bounds match independent calendar arithmetic",
    }[example.kind];
    probe([example.id], "pass", detail, () => {
      let actual;
      if (example.kind === "repeat") {
        const cycle = visit("cycle", 0, { repeat: repeat(example.interval, example.visits.length) });
        actual = rows(run(kit([cycle]), { startDate: example.anchor }), "cycle");
      } else if (example.kind === "event") {
        const model = kit([], { events: [event("reference", fixtures)] });
        const schedule = run(model, { events: [logged("reference", example.anchor)] });
        actual = fixtures.map(({ id }) => first(schedule, id));
      } else {
        assert.equal(example.kind, "fixed");
        const schedule = run(kit(fixtures), { startDate: example.anchor });
        actual = fixtures.map(({ id }) => first(schedule, id));
      }
      assert.deepEqual(actual.map(({ date, windowStart, windowEnd }) => [date, windowStart, windowEnd]),
        example.visits.map(({ expected }) => expected));
    });
  }
}

process.stdout.write(`${JSON.stringify(evidence)}\n`);
