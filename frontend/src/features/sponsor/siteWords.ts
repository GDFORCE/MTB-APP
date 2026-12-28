// Words the sponsor's lists share: which trials are archived, the hospital's place, a PI's invitation
// (owner, 2026-12-28, no. 134 to 144).
export const isArchived = (one: { status?: string }) => (one.status || "").toLowerCase() === "archived";
/** The same order, with the archived ones at the end. */
export const archivedLast = <T extends { status?: string }>(rows: T[]): T[] => [...rows.filter((r) => !isArchived(r)), ...rows.filter(isArchived)];

const many = (n: number, one: string) => `${n} ${n === 1 ? one : `${one}s`}`;
/** "6 patients in 1 running trial · 1 archived" */
export function patientsLine(trials: { status?: string; recruitment?: { screened: number }; enrolled: number }[]): string {
  const running = trials.filter((t) => !isArchived(t));
  const patients = running.reduce((sum, t) => sum + (t.recruitment?.screened ?? t.enrolled), 0);
  const archived = trials.length - running.length;
  return `${many(patients, "patient")} in ${many(running.length, "running trial")}${archived ? ` · ${archived} archived` : ""}`;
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
