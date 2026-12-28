// Where a patient's visit takes place, in the same few words on Home, My Trial, the calendar and the visit's page (owner,
// 2026-12-28, no. 281). Only what the protocol says: with nothing stated, or "other", nothing is shown. Never a guess.
export type Place = { kind: "site" | "home" | "phone" | "online"; label: string };

const KINDS: [Place["kind"], RegExp][] = [
  ["phone", /tele(phone|phonic|contact)?\b|phone|\bcall\b/], ["online", /remote|online|video|virtual/], ["home", /\bhome\b/],
  ["site", /on-?\s?site|\bsite\b|clinic|hospital|in[- ]person/],
];

/** `mode`: from the protocol's reading. `visit_type`: an older trial's own word for the visit; its name is never read. */
export function visitPlace(visit: { mode?: string | null; visit_type?: string | null; type?: string | null; location_type?: string | null; site?: string | null }): Place | null {
  const said = String(visit.mode || visit.visit_type || visit.type || visit.location_type || "").toLowerCase();
  const kind = said === "other" ? undefined : KINDS.find(([, words]) => words.test(said))?.[0];
  if (!kind) return null;
  return { kind, label: kind === "phone" ? "Phone call" : kind === "online" ? "Online visit" : kind === "home" ? "Home visit" : visit.site || "Study site" };
}
