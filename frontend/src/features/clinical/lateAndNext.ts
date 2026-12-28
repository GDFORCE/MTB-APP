// The Patients page: a late visit stays on the card beside the next one until it is recorded (owner, 2026-12-27).

export type ListVisit = { id: string; name: string; seq: number; scheduled_date: string; status: string };

export function lateAndNext(p: { overdue_visit: ListVisit | null; overdue_count: number; next_visit: ListVisit | null }) {
  const late = p.overdue_visit;
  const others = late ? p.overdue_count - 1 : 0;
  return {
    late,
    more: others > 0 ? `${others} more overdue` : "",
    // While nothing else is coming, the server names the late visit as the next one too: say it once.
    next: late && p.next_visit?.id === late.id ? null : p.next_visit,
  };
}
