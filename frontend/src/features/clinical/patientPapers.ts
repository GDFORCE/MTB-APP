// A patient's age, who uses the app for them and the signed consent, as Add Patient and the Details sheet ask for them
// (2026-12-28, nos. 256, 257 and 270). The server checks all of it again (backend patient_details.py). No runtime imports,
// so it runs under node --test. Days are typed as DD/MM/YYYY and sent as YYYY-MM-DD.
export type Guardian = { name: string; relation: string };
export type Consent = { date: string; time: string; version: string; video: boolean };

export const NOBODY: Guardian = { name: "", relation: "" };
export const NO_CONSENT: Consent = { date: "", time: "", version: "", video: false };
export const FOR_A_CHILD = ["Mother", "Father", "Legal guardian"];
export const FOR_AN_ADULT = ["Husband or wife", "Son or daughter", "Other relative", "Carer"];

/** Full years on a day; both as YYYY-MM-DD. Null when the birth date is not whole. */
export function ageOn(born: string, day: string): number | null {
  const a = /^(\d{4})-(\d{2})-(\d{2})/.exec(born), b = /^(\d{4})-(\d{2})-(\d{2})/.exec(day);
  if (!a || !b) return null;
  return +b[1] - +a[1] - (`${b[2]}${b[3]}` < `${a[2]}${a[3]}` ? 1 : 0);
}
export const isMinor = (born: string, day: string) => { const age = ageOn(born, day); return age !== null && age >= 0 && age < 18; };

/** What is still missing about the parent, guardian or helper; null when it is whole. */
export function guardianNeeds(g: Guardian | null, minor: boolean): string | null {
  if (!g && !minor) return null;
  const child = minor ? "parent or guardian" : "person who helps";
  if (!g?.name.trim()) return `Enter the name of the ${child}`;
  if (!g.relation || (minor && !FOR_A_CHILD.includes(g.relation))) return "Choose how they are related to the patient";
  return null;
}

/** 1040 -> 10:40 while it is typed. */
export const formatTime = (value: string) => {
  const digits = value.replace(/\D/g, "").slice(0, 4);
  return digits.length > 2 ? `${digits.slice(0, 2)}:${digits.slice(2)}` : digits;
};
export const isTime = (value: string) => /^([01]\d|2[0-3]):[0-5]\d$/.test(value);

/** What is still missing in the signed consent; `iso` is its day as YYYY-MM-DD, "" when it is not a real day. */
export function consentNeeds(c: Consent, iso: string, now: { day: string; time: string }): string | null {
  if (!iso) return "Enter the day the consent was signed as DD/MM/YYYY";
  if (!isTime(c.time)) return "Enter the time the consent was signed, like 10:40";
  if (!c.version.trim()) return "Enter the version of the consent form";
  return `${iso} ${c.time}` > `${now.day} ${now.time}` ? "The signed consent cannot be in the future" : null;
}
export const clockNow = (d = new Date()) => `${String(d.getHours()).padStart(2, "0")}:${String(d.getMinutes()).padStart(2, "0")}`;
