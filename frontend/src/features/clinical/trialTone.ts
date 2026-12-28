import { colors } from "@/src/theme/tokens";
import { trialStatus } from "./trialFilters";

/** The colour of a trial's status, the same on My Trials, Sponsors and Sites. */
export function trialTone(trial: Parameters<typeof trialStatus>[0]): string {
  if (trial.archived) return colors.mutedFg;
  const state = trialStatus(trial).toLowerCase();
  return state.includes("complete") ? colors.success : /terminat|withdraw/.test(state) ? colors.destructive : colors.accent;
}
