import assert from "node:assert/strict";
import { registerHooks } from "node:module";
import test from "node:test";

registerHooks({ resolve: (spec, ctx, next) => spec === "@/src/api/client" ? { url: "data:text/javascript,export const api = {}", shortCircuit: true } : next(spec, ctx) });
const { active, byDay, dayText, NO_FILTERS, params, valueText } = await import("../src/features/audit/api.ts");
const NOW = new Date(2026, 11, 22, 19, 30);
const at = (y: number, m: number, d: number, h: number) => ({ id: `${d}-${h}`, at: new Date(y, m - 1, d, h).toISOString() }) as any;

test("days follow this phone's clock", () => {
  const days = byDay([at(2026, 12, 22, 19), at(2026, 12, 22, 0), at(2026, 12, 21, 23), at(2026, 12, 18, 9)], NOW);
  assert.deepEqual(days.map((d) => [d.label, d.items.length]), [["Today", 2], ["Yesterday", 1], ["18 Dec 2026", 1]]);
  assert.equal(dayText(new Date(2026, 0, 1).toISOString(), new Date(2026, 0, 2, 0, 1)), "Yesterday");
});

test("picked dates hold both whole days; the presets count back from today", () => {
  const pick = params({ ...NO_FILTERS, preset: "pick", from: "2026-12-01", to: "2026-12-31", trial: "t1" }, "trials", "  phase ", NOW);
  assert.deepEqual(pick, { from: new Date(2026, 11, 1).toISOString(), to: new Date(2027, 0, 1).toISOString(), trial: "t1", area: "trials", q: "phase" });
  assert.deepEqual(params({ ...NO_FILTERS, preset: "7", from: "2020-01-01", to: "2020-01-02" }, "", "", NOW), { from: new Date(2026, 11, 16).toISOString() });
  assert.deepEqual(params(NO_FILTERS, "", "", NOW), {});
  assert.equal(active({ ...NO_FILTERS, preset: "30", role: "pi" }), 2);
});

test("a stored day never moves to another day; other text stays as saved", () => {
  assert.equal(valueText("2026-12-22"), "22 Dec 2026");
  assert.equal(valueText("2026-12-22T00:00:00+00:00"), "22 Dec 2026");
  assert.equal(valueText("Phase 3"), "Phase 3");
  assert.equal(valueText(""), "");
});

test("55: a big number is easy to read", async () => {
  const { thousands } = await import("../src/features/audit/api.ts");
  assert.deepEqual([7, 999, 7340, 1234567].map(thousands), ["7", "999", "7,340", "1,234,567"]);
});
