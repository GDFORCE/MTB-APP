// "Needs your action" on the Home of a hospital's or SMO's administrator, and the page behind it (owner, 2026-12-29). The
// server (backend/office_work.py) says what waits; the words are here. No React, so it is tested (tests/office-work.test.ts).
export type OfficeWork = { id: string } & (
  | { kind: "no_pi"; hospital: string; numbers: string[] }
  | { kind: "no_crc"; hospital: string; numbers: string[]; can_choose: boolean }
  | { kind: "request"; request_id?: string; title: string; subtitle: string; email: string; problem?: string; name: string; asker: string }
  | { kind: "trial_no_pi"; trial_id: string; label: string; title: string }
  | { kind: "invitation"; invitation_id: string; name: string; email: string; role: string; site: string; expires_at: string }
);
type Kind = OfficeWork["kind"];
export type WorkOf<K extends Kind> = Extract<OfficeWork, { kind: K }>;
export const TITLE: Record<Kind, string> = {
  no_pi: "Patients without a PI", request: "Requests to invite staff", no_crc: "Patients without a coordinator",
  trial_no_pi: "Trials without a PI", invitation: "Invitations not accepted",
};
const ORDER = Object.keys(TITLE) as Kind[];
const SHOWN = 3;

/** Patients are counted one by one, everything else by row. */
export const countOf = (rows: OfficeWork[]) => rows.reduce((n, r) => n + (r.kind === "no_pi" || r.kind === "no_crc" ? r.numbers.length : 1), 0);

/** "3003, 3004 and 5 more". */
export function named(words: string[], shown = SHOWN): string {
  const some = words.filter(Boolean), more = some.length - shown;
  return more > 0 ? `${some.slice(0, shown).join(", ")} and ${more} more` : some.length > 1 ? `${some.slice(0, -1).join(", ")} and ${some.at(-1)}` : some[0] || "";
}

/** How long an invitation still works, by the days of this phone. */
export function endsText(iso: string, now = new Date()): { text: string; ended: boolean } {
  const at = new Date(iso), ended = at <= now;
  const day = (d: Date) => Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()) / 86400000;
  const days = day(at) - day(now);
  if (ended) return { text: days >= 0 ? "Ended today" : days === -1 ? "Ended yesterday" : `Ended ${-days} days ago`, ended };
  return { text: days <= 0 ? "Ends today" : days === 1 ? "Ends tomorrow" : `Ends in ${days} days`, ended };
}

export type WorkGroup = { kind: Kind; title: string; under: string; count: number; rows: OfficeWork[] };
/** One small row for each kind of work on Home, in the order of the page. */
export function workGroups(rows: OfficeWork[], now = new Date()): WorkGroup[] {
  return ORDER.map((kind) => rows.filter((r) => r.kind === kind)).filter((list) => list.length).map((list) => {
    const first = list[0], under = named(list.flatMap((r) => r.kind === "no_pi" || r.kind === "no_crc" ? (r.hospital ? [r.hospital] : r.numbers)
      : r.kind === "request" ? [r.name] : r.kind === "trial_no_pi" ? [r.label] : [r.name]), first.kind === "request" || first.kind === "invitation" ? 2 : SHOWN);
    const end = first.kind === "invitation" && list.length === 1 ? endsText(first.expires_at, now).text.toLowerCase() : "";
    return { kind: first.kind, title: TITLE[first.kind], under: [under, end].filter(Boolean).join(", "), count: countOf(list), rows: list };
  });
}
