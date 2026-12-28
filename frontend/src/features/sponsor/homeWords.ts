// The words of the circle on the sponsor's Home (owner, 2026-12-28). No React here, so it is
// tested (tests/sponsor-home.test.ts).
type Site = { id: string; name: string; status?: string; visitCompliance?: number };

/** Of the visits that were due, how many were done; undefined while none was due. */
export function visitsDone(percent?: number): { value: string; line: string } {
  if (percent === undefined) return { value: "–", line: "No visits due yet" };
  return { value: `${percent}%`, line: percent >= 90 ? "Most visits are done" : percent >= 75 ? "Some visits are missed or late" : "Many visits are missed or late" };
}
/** The one sentence behind the circle. */
export const VISITS_DONE = "Of all visits that were due until today, this many were done. The rest are missed or late.";
/** Beside a hospital: its own percent, or why it has none. */
export const siteDone = (site: Site) => (site.visitCompliance === undefined ? "No visits due yet" : `${site.visitCompliance}%`);
