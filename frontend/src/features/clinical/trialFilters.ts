// The My Trials filter: its choices always come from the trials on the screen, never from a fixed list.
// No runtime imports, so it runs under node --test.

export type FilterTrial = {
  protocol_id?: string; title?: string; condition?: string; drug?: string; site_names?: string[];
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

const tidy = (text?: string | null) => (text || "").replace(/\s+/g, " ").trim();
const capital = (text: string) => text.charAt(0).toUpperCase() + text.slice(1);

/** What a trial says for a group, as the protocol or sponsor wrote it. A trial with no status counts as Active, as on its card. */
export function labelOf(trial: FilterTrial, group: FilterGroup): string {
  if (group === "status") return trial.archived ? "Archived" : capital(tidy(trial.recruitment_status || trial.status).replace(/_/g, " ") || "Active");
  return tidy(group === "phase" ? trial.phase : trial.sponsor_name) || NOT_STATED;
}
/** Two spellings are one choice only when they differ in capitals or spaces. */
const valueOf = (trial: FilterTrial, group: FilterGroup) => labelOf(trial, group).toLowerCase();

function passes(trial: FilterTrial, filters: TrialFilters, query: string, except?: FilterGroup): boolean {
  const needle = tidy(query).toLowerCase();
  const text = [trial.protocol_id, trial.title, trial.condition, trial.drug, trial.sponsor_name, ...(trial.site_names || [])]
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
