import test from "node:test";
import assert from "node:assert/strict";
import { lateAndNext, type ListVisit } from "../src/features/clinical/lateAndNext.ts";

const visit = (n: number, status = "scheduled"): ListVisit => ({ id: `V${n}#1`, name: `Visit ${n}`, seq: n, scheduled_date: `2027-01-0${n}`, status });
const late = visit(3, "overdue");

test("a late visit is shown beside the next one", () => {
  assert.deepEqual(lateAndNext({ overdue_visit: late, overdue_count: 1, next_visit: visit(4) }), { late, more: "", next: visit(4) });
  assert.equal(lateAndNext({ overdue_visit: late, overdue_count: 3, next_visit: visit(4) }).more, "2 more overdue");
});

test("a late last visit is not shown twice, and without a late visit only the next one stays", () => {
  assert.equal(lateAndNext({ overdue_visit: late, overdue_count: 1, next_visit: visit(3) }).next, null);
  assert.deepEqual(lateAndNext({ overdue_visit: null, overdue_count: 0, next_visit: visit(4) }), { late: null, more: "", next: visit(4) });
});
