// The rules of Add Patient that need no screen: what the server refused, and where it is put right.
export type AddStep = "trial" | "patient" | "contact" | "schedule";

const FIELDS: [RegExp, AddStep, string][] = [
  [/^This person/, "contact", "Change the phone number"],
  [/phone|mobile/i, "contact", "Change the phone number"],
  [/e-?mail/i, "contact", "Change the email"],
  [/date of birth|birth date|\bdob\b|\bage\b/i, "patient", "Change the date of birth"],
  [/subject (id|number)|subject_id|SUBJ-/i, "patient", "Change the subject number"],
  [/full name|full_name/i, "patient", "Change the name"],
  [/visit|schedule|screening|still to come|protocol brief/i, "schedule", "Go to the visit dates"],
  [/\bPI\b|\bCRC\b|coordinator|trial/i, "trial", "Go to the trial"],
];

/** Why the server did not add the patient, in its own words, and the button to the page where it is changed. */
export function refusal(e: any): { text: string; step?: AddStep; button?: string } {
  if (!e?.response) return { text: "Couldn't reach the server. Check your internet and try again. Nothing you typed is lost." };
  const detail = e.response.data?.detail;
  // A list: the form itself was refused; each entry names its field.
  const first = Array.isArray(detail) ? detail[0] : null;
  const field = first ? String(first.loc?.[first.loc.length - 1] ?? "") : "";
  const text = typeof detail === "string" && detail ? detail : typeof detail?.message === "string" ? detail.message
    : first ? `${field ? `${field === "dob" ? "Date of birth" : field.replace(/_/g, " ").replace(/^./, (c) => c.toUpperCase())}: ` : ""}${first.msg}` : "";
  if (!text) return { text: "Couldn't add the patient. Please try again." };
  const [, step, button] = FIELDS.find(([words]) => words.test(field || text)) ?? [];
  return { text, step, button };
}

/** For an administrator, who does not enter anything about the patient: who does, once the patient has joined. */
export function firstDates(pi?: string, crc?: string): string {
  const who = [pi && `${pi} (PI)`, crc && `${crc} (CRC)`].filter(Boolean).join(" or ");
  return who ? `After the patient joins, ${who} enters the first dates.` : "";
}

type TrialPi = { id: string; /** Works on the chosen trial. */ on_trial?: boolean };
/** The PI a coordinator's new patient gets (owner, 2026-12-28): the one who works on the trial, without asking. Several
 * on the trial: the one the server names, and the others can be picked instead. Nobody on it: only then it is asked. */
export function piOfTrial<T extends TrialPi>(pis: T[], named?: string | null): { id: string | null; choices: T[] } {
  const on = pis.filter((pi) => pi.on_trial);
  const choices = on.length ? on : pis;
  if (choices.length === 1) return { id: choices[0].id, choices };
  return { id: on.length ? (on.find((pi) => pi.id === named) || on[0]).id : null, choices };
}
