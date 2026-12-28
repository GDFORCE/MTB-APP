// The reasons typed for a changed, late or missed visit: what the server asks, and how a kept one is shown.
// No runtime imports, so it runs under node --test.

export type ReasonAsk = {
  kind: "changed" | "outside" | "missed"; title: string; text: string; question: string;
  changes: { what: string; was: string; now: string }[];
};
/** A reason kept with a visit, an answer or an event. Only the patient's PI and CRC get them. */
export type Reason = {
  kind: ReasonAsk["kind"]; text: string; by: string; at: string;
  about: { visit?: string; n?: number; input?: string; row?: string; name?: string }[];
};

/** What the server wants to know before it saves; null for every other answer. */
export function reasonNeeded(e: any): ReasonAsk | null {
  const ask = e?.response?.status === 428 ? e.response.data?.detail?.reason_needed : null;
  return ask ? { ...ask, text: ask.text || "", changes: ask.changes ?? [] } : null;
}

/** At least a few letters, as the server counts them. */
export const enoughWords = (text: string) => (text.match(/\p{L}/gu) ?? []).length >= 3;

const WHY: Record<ReasonAsk["kind"], string> = { changed: "Why it was changed", outside: "Why on this day", missed: "Why it was missed" };
const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];

/** One kept reason in words, with who wrote it and on which day of this phone's calendar. */
export function reasonLine(r: Reason): { title: string; text: string; by: string } {
  const at = new Date(r.at);
  const day = Number.isNaN(at.getTime()) ? "" : `${at.getDate()} ${MONTHS[at.getMonth()]} ${at.getFullYear()}`;
  return { title: WHY[r.kind] ?? "Why", text: r.text, by: [r.by, day].filter(Boolean).join(", ") };
}

/** The reasons kept for one visit of a protocol patient, oldest first. */
export const reasonsAt = (list: readonly Reason[] | undefined, visit: string | null | undefined, n: number) =>
  (list ?? []).filter((r) => !!visit && r.about.some((a) => a.visit === visit && (a.n ?? 1) === n));

/** An older trial's visit marked as done with the day in the form left as planned: that day is saved as the day it took
 * place, not the day of typing. A planned day still to come is not, and nothing is added when the day was changed. */
export function withItsDay(patch: Record<string, string>, dateISO: string, today: string): Record<string, string> {
  return patch.status === "completed" && !patch.scheduled_date && dateISO && dateISO <= today ? { ...patch, actual_visit_at: dateISO } : patch;
}
