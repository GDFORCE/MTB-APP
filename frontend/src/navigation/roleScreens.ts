// Which screens each role may open. The app only links people to their own; this is for a typed or old address, which goes
// Home instead of opening another role's page with nothing in it. The server guards the data itself.
// No React here, so it is tested on its own (tests/role-screens.test.ts).

const SHARED = ["chat", "conversation", "conversations", "notifications", "data-policy", "devices", "about", "test-day"];
const STAFF = [...SHARED, "audit-trail", "ownership-transfer", "clinical", "dev"];
/** The shared schedule screens under /sponsor that hospital and SMO people open from a trial. */
const TRIAL_SCREENS = ["brief-review", "schedule-changes", "protocol-schedule", "schedule-versions", "protocol-identity-review"];
/** Pages of the people who treat patients. */
const TREATING = ["action-board", "add-patient", "brief-patient", "my-trials", "patient-history", "patients", "sites", "sponsors",
  "team-calendar", "team-request", "visit-detail"];
const HOME: Record<string, string> = { pi: "pi", smo: "pi", crc: "crc", site: "site" };

type Person = { role: string; org_admin?: boolean };

/** `group` and `screen` are the two parts of the address after /(app). */
export function mayOpen({ role, org_admin }: Person, group?: string, screen?: string): boolean {
  if (!group) return true;
  // Two pages from before the app of today; nothing links to them (owner, 2026-12-28).
  if (group === "dashboard" || (group === "clinical" && screen === "invite-patient")) return false;
  if (role === "patient") return group === "patient" || SHARED.includes(group) || (group === "clinical" && screen === "calendar-settings");
  if (role === "admin") return group === "admin" || SHARED.includes(group) || group === "audit-trail";
  const sponsor = role === "sponsor" || role === "cro";
  if (group === "org-admin") {
    if (screen === "trial-access-requests") return true;      // an old address: it leads to the trial or Home
    if (screen === "downloads") return Boolean(org_admin);     // who took which file, and what for
    return Boolean(org_admin) && (screen === "sponsor") === sponsor;
  }
  // Invited patients are shown by name, so only to the people who treat them.
  if (group === "clinical" && screen === "invited-patients") return role === "pi" || role === "crc";
  // A PI or coordinator asks the administrator to invite somebody; an administrator sends the invitation.
  if (group === "clinical" && screen === "invite-member") return Boolean(org_admin) || role === "pi" || role === "crc";
  // "Needs your action" of a hospital's or SMO's office.
  if (group === "clinical" && screen === "to-do") return Boolean(org_admin) && (role === "site" || role === "smo");
  // Organization Members is for administrators, opened from Me (owner, 2026-12-28).
  if (group === "clinical" && (screen === "team" || screen === "team-member")) return Boolean(org_admin);
  // At a hospital and an SMO only an administrator adds patients.
  if (group === "clinical" && screen === "add-patient" && (role === "site" || role === "smo")) return Boolean(org_admin);
  if (group === "clinical") return !(sponsor && TREATING.includes(screen || ""));
  if (group === "sponsor") return sponsor || TRIAL_SCREENS.includes(screen || "") || (screen === "add-trial" && (role === "pi" || Boolean(org_admin)));
  return STAFF.includes(group) || group === "remote-audit" || group === HOME[role];
}

/** Where an address leads that this person may not open: an administrator's page to Me, every other one Home. */
export function insteadOf(person: Person, group?: string, screen?: string): string {
  if (person.org_admin || !mayOpen({ ...person, org_admin: true }, group, screen)) return "/";
  return person.role === "sponsor" || person.role === "cro" ? "/(app)/sponsor/profile" : "/(app)/clinical/profile";
}
