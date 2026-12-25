// Which screens each role may open. The app only links people to their own; this is for a typed or old address, which goes
// Home instead of opening another role's page with nothing in it. The server guards the data itself.
// No React here, so it is tested on its own (tests/role-screens.test.ts).

const SHARED = ["chat", "conversation", "conversations", "notifications", "data-policy"];
const STAFF = [...SHARED, "audit-trail", "ownership-transfer", "dashboard", "clinical", "dev"];
/** The shared schedule screens under /sponsor that hospital and SMO people open from a trial. */
const TRIAL_SCREENS = ["brief-review", "protocol-schedule", "schedule-versions", "protocol-identity-review"];
/** Pages of the people who treat patients. */
const TREATING = ["action-board", "add-patient", "brief-patient", "invite-patient", "my-trials", "patient-history", "patients", "sites", "sponsors",
  "team-calendar", "visit-detail"];
const HOME: Record<string, string> = { pi: "pi", smo: "pi", crc: "crc", site: "site" };

type Person = { role: string; org_admin?: boolean };

/** `group` and `screen` are the two parts of the address after /(app). */
export function mayOpen({ role, org_admin }: Person, group?: string, screen?: string): boolean {
  if (!group) return true;
  if (role === "patient") return group === "patient" || SHARED.includes(group) || (group === "clinical" && screen === "calendar-settings");
  if (role === "admin") return group === "admin" || SHARED.includes(group) || group === "audit-trail";
  const sponsor = role === "sponsor" || role === "cro";
  if (group === "org-admin") {
    if (screen === "trial-access-requests") return true;
    return Boolean(org_admin) && (screen === "sponsor") === sponsor;
  }
  // Invited patients are shown by name, so only to the people who treat them.
  if (group === "clinical" && screen === "invited-patients") return role === "pi" || role === "crc";
  if (group === "clinical") return !(sponsor && TREATING.includes(screen || ""));
  if (group === "sponsor") return sponsor || TRIAL_SCREENS.includes(screen || "") || (screen === "add-trial" && role !== "crc");
  return STAFF.includes(group) || group === "remote-audit" || group === HOME[role];
}
