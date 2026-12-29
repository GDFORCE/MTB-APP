// The small steps of "Invite staff" (owner, 2026-12-29: not everything on one page). No React here, so it is tested
// (tests/invite-steps.test.ts).
export type InviteRole = "pi" | "crc" | "sponsor" | "cro" | "site" | "smo";
/** A second person in the office of a hospital or SMO: treats nobody, and sees every trial and hospital of it. */
export const isOffice = (role: InviteRole | null) => role === "site" || role === "smo";
export type InviteStep = "role" | "person" | "place" | "trials" | "check";

export const ROLE_NAME: Record<InviteRole, string> = { pi: "Principal Investigator", crc: "Study Coordinator", sponsor: "Sponsor", cro: "CRO", site: "Office staff", smo: "Office staff" };
export const ROLE_DOES: Record<InviteRole, string> = {
  pi: "Is responsible for the patients in a trial and records their visits",
  crc: "Adds patients, records their visits and works with the PI",
  sponsor: "Works for your company. Sees the trials you choose, with patient numbers only",
  cro: "Works for your CRO. Sees its trials, with patient numbers only",
  site: "Works in your office. Sees all trials and visits, with patient numbers only. Is not an administrator",
  smo: "Works in your office. Sees all hospitals, trials and visits, with patient numbers only. Is not an administrator",
};
export const HEADING: Record<InviteStep, string> = {
  role: "Who do you want to invite?", person: "Who is it?", place: "Where do they work?", trials: "Which trials will they work on?", check: "Is this right?",
};

/** `smo`: its people work at chosen hospitals. `trials`: how many running trials can be chosen, null while that is not known.
 * Somebody who asks the administrator always has to choose one; an administrator with none has nothing to choose. */
export function stepsOf({ smo, asksTrials, trials, admin }: { smo: boolean; asksTrials: boolean; trials: number | null; admin: boolean }): InviteStep[] {
  const steps: InviteStep[] = ["role", "person"];
  if (smo) steps.push("place");
  if (asksTrials && (trials !== 0 || !admin)) steps.push("trials");
  return [...steps, "check"];
}

type Form = { role: InviteRole | null; name: string; nameProblem: string; emailProblem: string; phone: string; places: string[]; trials: string[] };
/** What is still wrong on this step, in one sentence; "" = go on. */
export function stepProblem(step: InviteStep, form: Form, admin: boolean): string {
  if (step === "role") return form.role ? "" : "Choose a role.";
  if (step === "person") {
    if (!form.name.trim()) return "Write the person's name.";
    if (form.nameProblem) return form.nameProblem;
    if (form.emailProblem) return form.emailProblem;
    const digits = form.phone.replace(/\D/g, "").length;
    return form.phone.trim() && (digits < 10 || digits > 15) ? "Write the full phone number, or leave it empty." : "";
  }
  if (step === "place") return form.places.length ? "" : "Choose where this person works.";
  if (step === "trials") return admin || form.trials.length ? "" : "Choose at least one trial.";
  return "";
}
