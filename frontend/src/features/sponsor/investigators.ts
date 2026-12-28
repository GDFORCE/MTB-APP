// The list behind "Total PIs": every PI of every hospital once, with all hospitals they are at. The number is the server's
// (server.py `pi_keys`): the same person is known by the account, else the email. Tested in tests/sponsor-pis.test.ts.
import { archivedLast } from "./siteWords.ts";

type Pi = { id?: string; name?: string; email?: string; department?: string; status?: string };
type Site = { id: string; name: string; hospital?: string; status: string; department?: string; pi?: string; piId?: string; piEmail?: string; pis?: Pi[] };
export type Investigator = {
  id: string; name: string; /** "" when nobody gave one. */ email: string; departments: string[]; status: string; hospitals: { id: string; name: string }[];
};

export function investigatorsFromSites(sites: Site[]): Investigator[] {
  const unique = new Map<string, Investigator>();
  for (const site of sites) {
    const named: Pi[] = site.pis?.length ? site.pis
      : site.pi || site.piEmail || site.piId ? [{ id: site.piId, name: site.pi, email: site.piEmail, department: site.department }] : [];
    for (const pi of named) {
      const key = pi.id || pi.email?.toLowerCase() || `${pi.name}-${site.id}`;
      const status = pi.status || (pi.id ? site.status : "invited");
      const department = pi.department || (pi.id && pi.id === site.piId ? site.department : "") || "";
      const one = unique.get(key) ?? { id: key, name: pi.name || "Name not given", email: pi.email || "", departments: [], status, hospitals: [] };
      if (status.toLowerCase() === "active") one.status = status;                 // active somewhere is active
      if (department && !one.departments.includes(department)) one.departments.push(department);
      if (!one.hospitals.some((at) => at.id === site.id)) one.hospitals.push({ id: site.id, name: site.name || site.hospital || "Hospital not known" });
      unique.set(key, one);
    }
  }
  return archivedLast([...unique.values()].sort((a, b) => a.name.localeCompare(b.name)));
}

/** Name, email, hospital, department, or Active and Invited. */
export function findInvestigators(rows: Investigator[], query: string): Investigator[] {
  const needle = query.trim().toLowerCase();
  return !needle ? rows : rows.filter((pi) => [pi.name, pi.email, pi.status, ...pi.departments, ...pi.hospitals.map((at) => at.name)].some((text) => text.toLowerCase().includes(needle)));
}
/** "3 PIs · 1 invited" */
export function investigatorsLine(rows: Investigator[]): string {
  const invited = rows.filter((pi) => pi.status.toLowerCase() === "invited").length;
  return `${rows.length} PI${rows.length === 1 ? "" : "s"}${invited ? ` · ${invited} invited` : ""}`;
}
