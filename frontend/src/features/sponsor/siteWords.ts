// Words the sponsor's lists share: which trials are archived, the hospital's place, a PI's invitation
// (owner, 2026-12-28, no. 134 to 144).
export const isArchived = (one: { status?: string }) => (one.status || "").toLowerCase() === "archived";
/** A hospital can be added to it: not archived and not ended, as server._trial_for_new_sites. */
export const takesNewSites = (trial: { status?: string; recruitmentStatus?: string }) =>
  ![trial.status, trial.recruitmentStatus].some((word) => /^(archived|completed|terminated)$/i.test((word || "").trim()));
/** The same order, with the archived ones at the end. */
export const archivedLast = <T extends { status?: string }>(rows: T[]): T[] => [...rows.filter((r) => !isArchived(r)), ...rows.filter(isArchived)];

const many = (n: number, one: string) => `${n} ${n === 1 ? one : `${one}s`}`;
/** Every patient of a trial, wherever they stand in it. */
export const patientsIn = (trial: { recruitment?: { screened: number }; enrolled: number }) => trial.recruitment?.screened ?? trial.enrolled;
/** Beside the total of patients: "in 1 running trial · 1 archived"; "trials" alone when one of them has ended. */
export function trialsLine(trials: { status?: string }[]): string {
  const running = trials.filter((t) => !isArchived(t));
  const archived = trials.length - running.length;
  const ended = running.some((t) => /complete|terminat/i.test(t.status || ""));
  return `in ${many(running.length, ended ? "trial" : "running trial")}${archived ? ` · ${archived} archived` : ""}`;
}

const key = (text?: string) => (text || "").trim().toLowerCase().replace(/\s+/g, " ");
/** Street, city and state; the hospital's own name stands above it already. */
export function placeLine(site: { name?: string; address?: string; city?: string; state?: string }): string {
  return [site.address, site.city, site.state].map((part) => (part || "").trim()).filter((part) => part && key(part) !== key(site.name)).join(", ");
}

/** "Invitation ends on 31 Dec" or "Invitation ended on 24 Dec"; "" when the day is not known. */
export function inviteLine(endsAt?: string, now = new Date()): { text: string; ended: boolean } {
  const end = endsAt ? new Date(endsAt) : null;
  if (!end || Number.isNaN(end.getTime())) return { text: "", ended: false };
  const ended = end.getTime() <= now.getTime();
  const day = end.toLocaleDateString("en-GB", { day: "numeric", month: "short", ...(end.getFullYear() !== now.getFullYear() ? { year: "numeric" } : {}) });
  return { text: `Invitation ${ended ? "ended" : "ends"} on ${day}`, ended };
}
