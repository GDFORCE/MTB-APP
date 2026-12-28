// Where a patient stands in the study: the one list of words and colours for every page (2026-12-28). The server decides
// which one it is (backend: _set_study_status). No screen code, so it can be tested.
import { colors } from "../../theme/tokens.ts";

type Look = { label: string; color: string };
const LOOKS: Record<string, Look> = {
  screened: { label: "Screened", color: colors.foreground },
  active: { label: "Active", color: colors.accent },
  overdue: { label: "Overdue", color: colors.destructive },
  screen_fail: { label: "Screen failure", color: colors.mutedFg },
  randomized: { label: "Randomized", color: colors.violet },
  withdrawn: { label: "Withdrawn", color: colors.mutedFg },
  dropout: { label: "Dropout", color: colors.mutedFg },
  follow_up: { label: "Follow-up", color: colors.info },
  completed: { label: "Completed", color: colors.success },
  ended: { label: "Ended", color: colors.mutedFg },
};
const SAME: Record<string, string> = { screen_failure: "screen_fail", screenfailed: "screen_fail", followup: "follow_up", in_follow_up: "follow_up", drop_out: "dropout" };

/** The word and colour of a stored state; one the app does not know is shown as it is, with a capital. */
export function studyState(state?: string): Look {
  const key = (state || "active").trim().toLowerCase().replace(/[-\s]+/g, "_");
  const words = key.replace(/_/g, " ");
  return LOOKS[SAME[key] ?? key] ?? { label: words.charAt(0).toUpperCase() + words.slice(1), color: colors.mutedFg };
}

/** The numbers of patients on trial pages, sites and Patient Stats, in this order. */
export const FUNNEL = (["screened", "active", "screen_fail", "randomized", "withdrawn", "dropout", "follow_up", "completed", "ended"] as const)
  .map((key) => ({ key, label: LOOKS[key].label, color: LOOKS[key].color }));

type Numbers = Partial<Record<(typeof FUNNEL)[number]["key"], number>>;
/** The one hospital of a trial page whose numbers are the page's own numbers: they are shown once, not twice (owner,
 * 2026-12-28). Null with several hospitals, or when a patient is counted outside it. */
export function onlyHospital<T extends { recruitment?: Numbers; unclear?: boolean }>(page: { recruitment: Numbers; sites: T[]; removed_sites?: unknown[] }): T | null {
  const [site] = page.sites;
  return page.sites.length === 1 && !site.unclear && !page.removed_sites?.length
    && FUNNEL.every(({ key }) => (page.recruitment[key] || 0) === (site.recruitment?.[key] || 0)) ? site : null;
}
