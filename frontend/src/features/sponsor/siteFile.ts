// The sites read out of an uploaded file, before they are saved: what is still wrong with each one, and what the person
// should compare with the file. No screen code, so it can be tested alone.
import { cleanEmail, emailProblem } from "../../lib/email.ts";
import { indianMobileDigits, sanitizeAddress, sanitizeDesignation, sanitizeName, sanitizeOrgName } from "../../lib/validators.ts";

export const SITE_FIELDS = ["name", "address", "city", "state", "hospital_type", "department", "pi_name", "pi_email", "pi_phone",
  "target_enrollment"] as const;
export type SiteField = (typeof SITE_FIELDS)[number];
/** `check`: fields to compare with the file. `failed`: why the server did not add it. `notInList`: the server says that
 * this PI is not in this hospital's list, and `confirmed`: the person said that they are right all the same. */
export type FileSite = Record<SiteField, string> & { key: string; check: SiteField[]; failed?: string; notInList?: boolean; confirmed?: boolean };
/** A hospital that already runs the chosen trial. */
export type SiteInTrial = { name: string; piName?: string };

export const FIELD_WORDS: Record<SiteField, string> = {
  name: "hospital name", address: "address", city: "city", state: "state", hospital_type: "hospital type", department: "department",
  pi_name: "PI name", pi_email: "PI email", pi_phone: "PI phone", target_enrollment: "target",
};
const same = (text: string) => text.trim().replace(/\s+/g, " ").toLowerCase();

/** The 10 digits of an Indian mobile number; anything else stays as the file has it, so that nothing is cut off unseen. */
const phone = (text: string) => {
  const digits = text.replace(/\D/g, "").replace(/^0+/, "");
  return digits.length === 10 || (digits.length === 12 && digits.startsWith("91")) ? indianMobileDigits(text) : text.trim();
};

/** A row of the server's answer as the form holds it. */
export function toFileSite(raw: Partial<Record<SiteField, unknown>> & { check?: string[] }, key: string): FileSite {
  const text = (field: SiteField) => String(raw[field] ?? "").trim().replace(/\s+/g, " ");
  return {
    key, name: sanitizeOrgName(text("name")), address: sanitizeAddress(text("address")), city: sanitizeAddress(text("city")), state: sanitizeName(text("state")),
    // Empty stays empty: the server keeps what it has stored for this hospital.
    hospital_type: /^gov/i.test(text("hospital_type")) ? "Government" : text("hospital_type") ? "Private" : "", department: sanitizeDesignation(text("department")),
    pi_name: sanitizeName(text("pi_name")), pi_email: cleanEmail(text("pi_email")), pi_phone: phone(text("pi_phone")),
    target_enrollment: text("target_enrollment"),
    check: SITE_FIELDS.filter((field) => raw.check?.includes(field)),
  };
}

/** How often each hospital is in the list: counted once per list, which can hold hundreds of sites. */
const counted = new WeakMap<FileSite[], Map<string, number>>();
function timesInList(name: string, all: FileSite[]): number {
  let names = counted.get(all);
  if (!names) {
    names = new Map();
    for (const site of all) names.set(same(site.name), (names.get(same(site.name)) ?? 0) + 1);
    counted.set(all, names);
  }
  return names.get(same(name)) ?? 0;
}

/** What must be put right before this site can be saved, field by field, in words for the person. */
export function siteProblems(site: FileSite, all: FileSite[]): Partial<Record<SiteField, string>> {
  const out: Partial<Record<SiteField, string>> = {};
  if (!site.name.trim()) out.name = "The hospital name is missing.";
  else if (timesInList(site.name, all) > 1) {
    out.name = "This hospital is in the list twice. A hospital has one PI in a trial, so remove one.";
  }
  if (!site.pi_name.trim()) out.pi_name = "The PI's name is missing.";
  const email = site.pi_email.trim() ? emailProblem(site.pi_email) : "The PI's email is missing.";
  if (email) out.pi_email = email;
  if (site.pi_phone && !/^\d{10}$/.test(site.pi_phone)) out.pi_phone = "Enter one 10-digit mobile number, or leave it empty.";
  if (site.target_enrollment && !/^\d{1,6}$/.test(site.target_enrollment)) out.target_enrollment = "Enter a whole number, or leave it empty.";
  return out;
}

/** What saving changes when the hospital already runs this trial. */
export function alreadyThere(site: FileSite, inTrial: SiteInTrial[]): string {
  const there = inTrial.find((other) => same(other.name) === same(site.name));
  if (!there) return "";
  return there.piName && same(there.piName) !== same(site.pi_name)
    ? `Already in this trial with ${there.piName} as PI. Saving makes ${site.pi_name || "the new PI"} the PI instead.`
    : "Already in this trial. Saving updates its details.";
}

/** Empty when the PI is in the hospital's list, or once the person confirmed it. */
export const otherHospital = (site: FileSite): string =>
  site.notInList && !site.confirmed ? "This PI is not in this hospital's list. Correct the email, or confirm." : "";

/** A field was corrected. The PI is compared with the hospital again when the email or the hospital's name changed. */
export function changeSite(site: FileSite, field: SiteField, value: string): FileSite {
  const next = { ...site, [field]: value, failed: undefined, check: site.check.filter((f) => f !== field) };
  return field === "name" || field === "pi_email" ? { ...next, notInList: undefined, confirmed: undefined } : next;
}
/** "It is right": what was marked is right as it stands. */
export const confirmSite = (site: FileSite): FileSite => ({ ...site, check: [], confirmed: site.notInList });

/** What to compare on the server: each email with its hospital, once. */
export const piKey = (site: FileSite) => site.name.trim() && !emailProblem(site.pi_email) ? `${same(site.name)}|${cleanEmail(site.pi_email)}` : "";

export type SiteState = "fix" | "check" | "ready";
export const siteState = (site: FileSite, all: FileSite[]): SiteState =>
  site.failed || Object.keys(siteProblems(site, all)).length ? "fix" : site.check.length || otherHospital(site) ? "check" : "ready";

export function stateCounts(sites: FileSite[]): Record<SiteState, number> {
  const out = { fix: 0, check: 0, ready: 0 };
  for (const site of sites) out[siteState(site, sites)] += 1;
  return out;
}

/** The words on the save button. It works only when every site is ready. */
export function saveLabel(sites: FileSite[]): string {
  const { fix, check } = stateCounts(sites);
  const words = (n: number) => `${n} site${n === 1 ? "" : "s"}`;
  if (fix) return `Fix ${words(fix)} first`;
  if (check) return `Check ${words(check)} first`;
  return `Save ${words(sites.length)} and invite ${sites.length === 1 ? "the PI" : "the PIs"}`;
}

/** What is sent: only what the person saw. */
export const toSave = (site: FileSite) => ({
  ...Object.fromEntries(SITE_FIELDS.map((field) => [field, site[field]])), ...(site.confirmed ? { pi_confirmed: true } : {}),
});
