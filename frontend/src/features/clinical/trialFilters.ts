// The My Trials filter: its choices always come from the trials on the screen, never from a fixed list.
// No runtime imports, so it runs under node --test.

export type FilterTrial = {
  protocol_id?: string; title?: string; condition?: string; drug?: string; site_names?: string[]; site_name?: string; /** The reader's own hospitals in it, one by one (site_name joins them). */ own_sites?: string[]; pi_name?: string; department?: string;
  phase?: string; status?: string; recruitment_status?: string; archived?: boolean; sponsor_name?: string; created_at?: string | null;
};
export type FilterGroup = "status" | "phase" | "sponsor";
/** The chosen values of each group; an empty group lets every trial through. */
export type TrialFilters = Record<FilterGroup, string[]>;
export type FilterOption = { value: string; label: string; count: number };
export type TrialSort = "newest" | "name";

export const GROUPS: { id: FilterGroup; label: string }[] = [
  { id: "status", label: "Status" }, { id: "phase", label: "Phase" }, { id: "sponsor", label: "Sponsor" },
];
export const NO_FILTERS: TrialFilters = { status: [], phase: [], sponsor: [] };
export const NOT_STATED = "Not stated";

/** The hospitals of a trial, for the Sites page: where its patients are treated and, before the first patient, the one
 * the trial card names. */
export function hospitalsOf(trial: Pick<FilterTrial, "site_names" | "site_name" | "own_sites">): string[] {
  return [...new Set([...(trial.site_names || []), ...(trial.own_sites || [trial.site_name || ""])].map((name) => name.trim()).filter(Boolean))];
}

const tidy = (text?: string | null) => (text || "").replace(/\s+/g, " ").trim();
const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

/** Given only to look at, before 2026-12-28: such a trial is shown last, marked "Only looking", and counted nowhere. */
export const onlyLooking = (trial: { access?: string; shared_by?: string | null }) => trial.access === "view" && !!trial.shared_by;

type TrialState = Pick<FilterTrial, "archived" | "status" | "recruitment_status"> & { /** A sponsor removed the reader's hospital from it. */ removed_here?: boolean };
/** "completed" or "terminated" once the trial has ended, else "" (as trial_access.closed on the server). */
export function endedAs(trial: TrialState): string {
  return [trial.status, trial.recruitment_status].map((s) => tidy(s).toLowerCase()).find((s) => s === "completed" || s === "terminated") || "";
}
/** An ended or archived trial, and one the hospital was removed from, takes no new patients (2026-12-27 and 28, owner). */
export const takesNewPatients = (trial: TrialState) => !trial.archived && !trial.removed_here && !endedAs(trial);
/** The status every page shows. The recruitment status is a text of its own that nobody changes when the trial ends, so
 * a terminated trial went on saying "Recruiting". */
export function trialStatus(trial: TrialState): string {
  return trial.archived ? "Archived" : capital((endedAs(trial) || tidy(trial.recruitment_status || trial.status)).replace(/_/g, " ") || "Active");
}

/** What a trial says for a group, as the protocol or sponsor wrote it. A trial with no status counts as Active, as on its card. */
export function labelOf(trial: FilterTrial, group: FilterGroup): string {
  if (group === "status") return trialStatus(trial);
  return tidy(group === "phase" ? trial.phase : trial.sponsor_name) || NOT_STATED;
}
/** Two spellings are one choice only when they differ in capitals or spaces. */
const valueOf = (trial: FilterTrial, group: FilterGroup) => labelOf(trial, group).toLowerCase();

function passes(trial: FilterTrial, filters: TrialFilters, query: string, except?: FilterGroup): boolean {
  const needle = tidy(query).toLowerCase();
  // Everything written on the card can be searched.
  const text = [trial.protocol_id, trial.title, trial.condition, trial.drug, trial.sponsor_name, trial.site_name, trial.pi_name,
    trial.department, ...(trial.site_names || [])]
    .filter(Boolean).join(" ").toLowerCase();
  return (!needle || text.includes(needle))
    && GROUPS.every(({ id }) => id === except || !filters[id].length || filters[id].includes(valueOf(trial, id)));
}

export function filterTrials<T extends FilterTrial>(trials: T[], filters: TrialFilters, query: string, sort: TrialSort): T[] {
  const added = (t: T) => Date.parse(t.created_at || "") || 0;
  return trials.filter((t) => passes(t, filters, query))
    .sort((a, b) => (sort === "name" ? tidy(a.title).localeCompare(tidy(b.title)) : added(b) - added(a)));
}

/** Every value the trials have for a group, most used first and "Not stated" last. The count is how many trials
 * choosing it would show with the search and the other groups as they are. */
export function optionsFor(trials: FilterTrial[], group: FilterGroup, filters: TrialFilters, query = ""): FilterOption[] {
  const found = new Map<string, FilterOption & { all: number }>();
  for (const trial of trials) {
    const value = valueOf(trial, group);
    const option = found.get(value) || { value, label: labelOf(trial, group), count: 0, all: 0 };
    option.all += 1;
    if (passes(trial, filters, query, group)) option.count += 1;
    found.set(value, option);
  }
  const last = (o: FilterOption) => (o.value === NOT_STATED.toLowerCase() ? 1 : 0);
  return [...found.values()].sort((a, b) => last(a) - last(b) || b.all - a.all || a.label.localeCompare(b.label))
    .map(({ value, label, count }) => ({ value, label, count }));
}

export const toggle = (filters: TrialFilters, group: FilterGroup, value: string): TrialFilters => ({
  ...filters, [group]: filters[group].includes(value) ? filters[group].filter((v) => v !== value) : [...filters[group], value],
});
export const activeCount = (filters: TrialFilters) => GROUPS.reduce((n, { id }) => n + filters[id].length, 0);

export type TrialGroup<T> = { /** "" = the trials that name no sponsor (or hospital). */ name: string; trials: T[] };
/** The Sponsors and Sites pages: the trials of each name, A to Z; those without a name last, never left out. */
export function groupsBy<T extends FilterTrial>(trials: T[], kind: "sites" | "sponsors", query = "", /** Hospitals to list also without a trial. */ always: string[] = []): TrialGroup<T>[] {
  const needle = tidy(query).toLowerCase(), found = new Map<string, TrialGroup<T>>();
  for (const trial of filterTrials(trials, NO_FILTERS, "", "newest")) {
    const names = kind === "sites" ? hospitalsOf(trial) : [tidy(trial.sponsor_name)];
    for (const name of names.length ? names : [""]) {
      const key = tidy(name).toLowerCase(), group = found.get(key) || { name: tidy(name), trials: [] };
      if ([name, trial.protocol_id, trial.title, trial.condition].some((text) => tidy(text).toLowerCase().includes(needle))) group.trials.push(trial);
      found.set(key, group);
    }
  }
  for (const name of always.map(tidy)) if (!found.has(name.toLowerCase())) found.set(name.toLowerCase(), { name, trials: [] });
  return [...found.values()].filter((group) => group.trials.length || group.name.toLowerCase().includes(needle)).sort((a, b) => Number(!a.name) - Number(!b.name) || a.name.localeCompare(b.name));
}
/** "3 trials · 1 archived" */
export function trialCount(trials: FilterTrial[]): string {
  const archived = trials.filter((trial) => trial.archived).length;
  return `${trials.length} trial${trials.length === 1 ? "" : "s"}${archived ? ` · ${archived} archived` : ""}`;
}
/** "Phase II · Knee pain": only what is known. */
export const aboutTrial = (trial: FilterTrial) =>
  [trial.phase, trial.condition].map(tidy).filter((text) => text && text.toLowerCase() !== NOT_STATED.toLowerCase()).join(" · ");
