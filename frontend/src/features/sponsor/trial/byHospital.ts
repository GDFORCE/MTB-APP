// The sponsor's trial page by hospital (owner, 2026-12-28): who works on the trial there and which patients it has. The
// server says where everybody belongs (backend/trial_hospitals.py); nobody is guessed into a hospital or left out here.
// Tested in tests/trial-by-hospital.test.ts.
export const NOT_KNOWN = "Hospital not known";

export type HospitalCard = { name: string; city?: string; state?: string; removed?: boolean; /** The hospital archived the trial for itself. */ archived?: boolean; patients: number };
type Person = { id: string; role: string; organization?: string; /** Empty for people of the sponsor and of a CRO. */ hospitals?: string[] };
type Subject = { id: string; subject_id?: string; hospital?: string };
export type Hospital<P, S> = { name: string; place: string; removed: boolean; archived: boolean; people: P[]; patients: S[] };

export function byHospital<P extends Person, S extends Subject>(cards: HospitalCard[], team: P[], subjects: S[]): {
  hospitals: Hospital<P, S>[];
  /** Everybody who works at no hospital, by organization: the sponsor's own people first in the order they came. */
  others: { name: string; people: P[] }[];
} {
  const rows = new Map<string, Hospital<P, S>>();
  const at = (name: string) => rows.get(name) ?? rows.set(name, { name, place: "", removed: false, archived: false, people: [], patients: [] }).get(name)!;
  for (const card of cards) Object.assign(at(card.name), { place: [card.city, card.state].filter(Boolean).join(", "), removed: !!card.removed, archived: !!card.archived });
  const others = new Map<string, P[]>();
  for (const person of team) {
    if (person.hospitals?.length) for (const name of person.hospitals) at(name).people.push(person);
    else { const name = person.organization || "Other people"; others.set(name, [...(others.get(name) ?? []), person]); }
  }
  for (const subject of subjects) at(subject.hospital || NOT_KNOWN).patients.push(subject);
  const last = (one: { name: string }) => Number(one.name === NOT_KNOWN);
  return { hospitals: [...rows.values()].sort((a, b) => last(a) - last(b)), others: [...others].map(([name, people]) => ({ name, people })) };
}

/** Each hospital with its row of the recruitment numbers. A row whose name is no hospital here (an SMO that is listed as
 * one site) stays a card of its own. */
export function withSites<H extends { name: string }, T extends { name: string; /** The server's row of patients without one clear hospital. */ unclear?: boolean }>(hospitals: H[], sites: T[]) {
  const key = (name: string) => name.trim().toLowerCase().replace(/\s+/g, " ");
  const free = new Map(sites.map((site) => [key(site.unclear ? NOT_KNOWN : site.name), site]));
  const rows = hospitals.map((one) => { const site = free.get(key(one.name)); free.delete(key(one.name)); return { ...one, site: site as T | undefined }; });
  const empty = { place: "", removed: false, archived: false, people: [], patients: [] };
  return [...rows, ...[...free.values()].map((site) => ({ ...empty, name: site.name, site: site as T | undefined }) as unknown as H & { site?: T })];
}

const many = (n: number, one: string) => `${n} ${one}${n === 1 ? "" : "s"}`;
/** "1 PI · 2 CRCs · 1 invited"; somebody with another role is counted too. */
export function peopleLine(all: { role: string; state?: string }[]): string {
  const people = all.filter((one) => one.state !== "invited"), invited = all.length - people.length;
  const pis = people.filter((one) => one.role === "pi").length, crcs = people.filter((one) => one.role === "crc").length;
  const rest = people.length - pis - crcs;
  return !all.length ? "Nobody works on it yet" : [many(pis, "PI"), many(crcs, "CRC"), rest ? `${rest} other${rest === 1 ? "" : "s"}` : "", invited ? `${invited} invited` : ""].filter(Boolean).join(" · ");
}
export const patientsWord = (n: number) => (n ? many(n, "patient") : "No patients yet");
/** A long list starts with the first ten. */
export const FIRST = 10;
