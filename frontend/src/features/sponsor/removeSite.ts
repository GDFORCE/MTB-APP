// The words of "Remove from trial" (owner, 2026-12-28): a hospital can be removed also while it has patients.
export type RemovalNumbers = { patients: number; invited: number; pi_name?: string; pi_joined?: boolean };

const patients = (n: number) => `${n} patient${n === 1 ? "" : "s"}`;

/** What happens, naming only what there is. */
export function removalText({ patients: n, invited, pi_name, pi_joined = true }: RemovalNumbers): string {
  const pi = !pi_name ? "" : pi_joined ? `${pi_name} will no longer see this trial.` : `${pi_name}'s invitation will stop working.`;
  if (!n && !invited) return pi;
  const here = n && invited ? `${patients(n)} ${n === 1 ? "is" : "are"} treated here and ${invited} ${invited === 1 ? "is" : "are"} invited.`
    : n ? `${patients(n)} ${n === 1 ? "is" : "are"} treated here.` : `${patients(invited)} ${invited === 1 ? "is" : "are"} invited here.`;
  const stops = `The hospital takes no new patients${invited ? `, and the invitation${invited === 1 ? " is" : "s are"} cancelled` : ""}.`;
  const keep = n ? `The doctors there keep their ${n === 1 ? "patient" : patients(n)} until ${n === 1 ? "the" : "their"} visits are finished.` : pi;
  return [here, stops, keep, "Nothing is deleted."].filter(Boolean).join(" ");
}

/** Whether the hospital stays in the sponsor's other trials. */
export function staysIn(others: string[]): string {
  return others.length === 1 ? `It stays in your other trial, ${others[0]}.` : others.length ? `It stays in your ${others.length} other trials.`
    : "It is in no other trial, so it also leaves your Sites list.";
}

/** "removed on 28 Dec 2026, 4 patients" */
export function removedLine(at: string, n: number): string {
  const day = new Date(at).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
  return `removed on ${day}${n ? `, ${patients(n)}` : ""}`;
}
