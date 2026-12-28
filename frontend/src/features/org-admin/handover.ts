// Who takes over from a PI or coordinator, asked for each hospital (backend/handover.py). No screen code, so it can be tested.
import { looksAfter, plural } from "./model.ts";

export type Elsewhere = { id: string; name: string; site: string; sites: string[] };
export type HandoverGroup = {
  /** The hospital's name; "" when the organization is one hospital, "?" for patients without one clear hospital. */
  key: string; hospital: string; unclear: boolean;
  patients: { id: string; number: string }[]; waiting: { id: string; number: string }[];
  /** Trials without patients of theirs, which go to the same person: a PI's trials at the hospital, and (`team`) the
   * trials whose team they are on. */
  trials: { id: string; label: string; from?: string; team?: boolean }[];
  people: { id: string; name: string; site?: string }[];
  /** When nobody else works there: colleagues of the SMO's other hospitals, who could be given this one too. */
  elsewhere?: Elsewhere[];
};
export type HandoverPlan = { role: string; patients: number; waiting: number; groups: HandoverGroup[] };
/** Who takes each group, and what was unticked (only when the person stays). */
export type HandoverPick = { to: Record<string, string>; off: string[] };
export type Given = { to: string; patients: number; waiting: number; trials?: string[] };

export const oneOf = (plan: HandoverPlan) => plan.role === "pi" ? "PI" : "coordinator";
const ticked = (g: HandoverGroup, off: string[]) => {
  const on = <T extends { id: string }>(rows: T[]) => g.people.length ? rows.filter((r) => !off.includes(r.id)) : [];
  return { patients: on(g.patients), waiting: on(g.waiting) };
};

/** The hospitals where somebody will work from now on, as the server reads them. */
export const leavingQuery = (sites: string[]) => `?${sites.map((s) => `sites=${encodeURIComponent(s)}`).join("&")}`;

/** A hospital with one possible person has that person already chosen. */
export const firstPick = (plan: HandoverPlan): HandoverPick =>
  ({ to: Object.fromEntries(plan.groups.filter((g) => g.people.length === 1).map((g) => [g.key, g.people[0].id])), off: [] });

export const groupTitle = (g: HandoverGroup) => {
  const count = looksAfter({ patients: g.patients.length, waiting: g.waiting.length });
  return [g.unclear ? "Hospital not clear" : g.hospital, count].filter(Boolean).join(" · ");
};

/** "Ravi Kumar looks after 7 patients at 2 hospitals." */
export function planTitle(name: string, plan: HandoverPlan): string {
  const has = looksAfter(plan), places = plan.groups.filter((g) => g.hospital && (g.patients.length || g.waiting.length)).length;
  if (!has) return "";
  return name ? `${name} looks after ${has}${places > 1 ? ` at ${places} hospitals` : ""}.` : `${has} ${plan.patients + plan.waiting === 1 ? "has" : "have"} no coordinator.`;
}

export const trialLine = (g: HandoverGroup) => {
  const line = (rows: HandoverGroup["trials"], what: string) => rows.length
    ? `${plural(rows.length, "trial")} ${what}: ${rows.map((t) => t.from ? `${t.label} (${t.from})` : t.label).join(", ")}.` : "";
  return [line(g.trials.filter((t) => !t.team), "without patients yet"), line(g.trials.filter((t) => t.team), "where they are on the team")].filter(Boolean).join(" ");
};
/** Only places on a trial team: with nobody to take them they simply end. */
const onlyTeam = (g: HandoverGroup) => !g.patients.length && !g.waiting.length && g.trials.every((t) => t.team);

/** Why nobody can be chosen at this hospital; "" when somebody can. */
export function noPeople(plan: HandoverPlan, g: HandoverGroup, leaving: boolean, other = true): string {
  if (g.people.length || leaving && onlyTeam(g)) return "";
  if (leaving && plan.role === "crc") return `There is no other coordinator ${g.hospital ? `at ${g.hospital}` : "here"}, so the PI looks after them until one joins.`;
  return `There is no ${other ? "other " : ""}${oneOf(plan)} ${g.hospital ? `at ${g.hospital}` : "here"}. Invite one first.`;
}

/** "No other coordinator works at North Clinic. Farah Khan works at South Clinic: give them North Clinic too, or invite
 * somebody new." Only for a hospital of an SMO where a colleague of another hospital could help. */
export function helpFrom(plan: HandoverPlan, g: HandoverGroup, leaving: boolean, other = true): string {
  const near = g.elsewhere ?? [];
  if (!near.length || !noPeople(plan, g, leaving, other)) return "";
  const who = near.length === 1 ? `${near[0].name} works at ${near[0].site || "no hospital yet"}: give them ${g.hospital} too` : `Give ${g.hospital} to somebody of another hospital too`;
  return `No ${other ? "other " : ""}${oneOf(plan)} works at ${g.hospital}. ${who}, or invite somebody new.`;
}

/** A PI who leaves with nobody to take their patients: what has to be done first (owner, 2026-12-28, no. 204). "" when
 * every hospital has somebody. */
export function stuckWords(name: string, plan: HandoverPlan): string {
  const stuck = plan.role === "pi" ? plan.groups.filter((g) => noPeople(plan, g, true)) : [];
  if (!stuck.length) return "";
  const has = { patients: stuck.reduce((n, g) => n + g.patients.length, 0), waiting: stuck.reduce((n, g) => n + g.waiting.length, 0) };
  const trials = stuck.flatMap((g) => g.trials.filter((t) => !t.team));
  const what = looksAfter(has) ? `looks after ${looksAfter(has)}` : `runs ${plural(trials.length, "trial")}`;
  const places = stuck.map((g) => g.hospital).filter(Boolean);
  return `${name} ${what}${places.length ? ` at ${places.join(" and ")}` : ""}, and no other PI works there. Invite another PI first, or keep the account.`;
}

/** Everything has somebody, so it can be saved. */
export function settled(plan: HandoverPlan, pick: HandoverPick, leaving: boolean): boolean {
  if (leaving) return plan.groups.every((g) => g.people.length ? !!pick.to[g.key] : plan.role === "crc" || onlyTeam(g));
  const moving = plan.groups.filter((g) => { const on = ticked(g, pick.off); return on.patients.length || on.waiting.length; });
  return moving.length > 0 && moving.every((g) => !!pick.to[g.key]);
}

export function moveCount(plan: HandoverPlan, pick: HandoverPick): string {
  const all = plan.groups.map((g) => ticked(g, pick.off));
  return looksAfter({ patients: all.reduce((n, g) => n + g.patients.length, 0), waiting: all.reduce((n, g) => n + g.waiting.length, 0) });
}

/** What the server is asked to save. It checks that this is still what the person looks after. */
export function choicesOf(plan: HandoverPlan, pick: HandoverPick, leaving: boolean) {
  return plan.groups.map((g) => {
    const on = leaving ? g : ticked(g, pick.off);
    return { group: g.key, to: pick.to[g.key] || null, patients: on.patients.map((p) => p.id), waiting: on.waiting.map((i) => i.id) };
  }).filter((c) => leaving || c.patients.length || c.waiting.length);
}

/** What each person will get, for the last step before it is asked: "3 patients go to Anita Das". */
export function whoGetsWhat(plan: HandoverPlan, pick: HandoverPick): string[] {
  const by = new Map<string, Given>();
  for (const g of plan.groups) {
    const name = g.people.find((p) => p.id === pick.to[g.key])?.name ?? "";
    const row = by.get(name) ?? { to: name, patients: 0, waiting: 0, trials: [] };
    by.set(name, { ...row, patients: row.patients + g.patients.length, waiting: row.waiting + g.waiting.length, trials: [...(row.trials ?? []), ...g.trials.map((t) => t.label)] });
  }
  return [...by.values()].map((r) => {
    const n = r.patients + r.waiting + (r.trials?.length ?? 0), what = [looksAfter(r), r.trials?.length ? plural(r.trials.length, "trial") : ""].filter(Boolean).join(" and ");
    return r.to ? `${what} ${n === 1 ? "goes" : "go"} to ${r.to}` : `${what} ${n === 1 ? "stays" : "stay"} with the PI until a coordinator joins`;
  });
}

/** What really moved, person by person. */
export const movedWords = (given: Given[] = []): string => given.map((r) => {
  const has = looksAfter(r), trials = r.trials?.length ? r.trials.join(", ") : "";
  return has ? `${r.to} now looks after ${has}${trials ? ` and has ${trials}` : ""}.` : trials ? `${r.to} now has ${trials}.` : "";
}).filter(Boolean).join(" ");
