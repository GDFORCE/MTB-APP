// What the Organization admin page and the team page say about people and trials. No screen code, so it can be tested.
import { studyState } from "../patient/studyState.ts";
import type { OrgMember, OrgSubject, OrgTrial } from "../../components/org-admin-kit";

const ROLES: Record<string, { one: string; many: string }> = {
  pi: { one: "Principal Investigator", many: "PIs" }, crc: { one: "Study Coordinator", many: "Coordinators" },
  sponsor: { one: "Sponsor", many: "Sponsors" }, cro: { one: "CRO", many: "CRO" }, smo: { one: "Office staff", many: "Office staff" }, site: { one: "Office staff", many: "Office staff" },
};
export const ROLE_ORDER = Object.keys(ROLES);
/** The role as one person's title, and as a filter for many. */
export const roleOne = (role: string) => ROLES[role]?.one ?? role.toUpperCase();
export const roleMany = (role: string) => ROLES[role]?.many ?? role.toUpperCase();

export const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
/** "3 patients and 1 waiting invitation"; empty when there is nothing to hand over. */
export const looksAfter = ({ patients, waiting }: { patients: number; waiting: number }) =>
  [patients && plural(patients, "patient"), waiting && plural(waiting, "waiting invitation")].filter(Boolean).join(" and ");
const capital = (s: string) => s.charAt(0).toUpperCase() + s.slice(1).replace(/_/g, " ");

export const initials = (name: string) => name.replace(/^(Dr|Mr|Mrs|Ms)\.?\s+/i, "").split(/\s+/).filter(Boolean).slice(0, 2).map((w) => w[0]).join("").toUpperCase() || "?";

/** Who works here, who is invited, and who no longer can sign in. Someone who declined is in none of them. */
export function memberGroups(members: OrgMember[]) {
  const known = members.filter((m) => m.status !== "rejected");
  return {
    working: known.filter((m) => m.status === "active"),
    invited: known.filter((m) => !!m.invitation_id),
    stopped: known.filter((m) => !m.invitation_id && m.status !== "active"),
  };
}
export const memberState = (m: OrgMember) => m.status === "invite_expired" ? "Expired" : m.status ? capital(m.status) : "Not known";

/** The choice for an SMO's own people who work at no particular hospital (the server knows the same words). */
export const SMO_OFFICE = "SMO office";
export const sitesOf = (m: OrgMember) => m.sites?.length ? m.sites : m.site ? [m.site] : [];
/** Tick or untick one workplace: several hospitals, or the office alone. */
export function toggleSite(chosen: string[], site: string): string[] {
  if (chosen.includes(site)) return chosen.filter((x) => x !== site);
  return site === SMO_OFFICE ? [SMO_OFFICE] : [...chosen.filter((x) => x !== SMO_OFFICE), site];
}

export function findMembers(members: OrgMember[], { text, role, site }: { text: string; role: string; site: string }) {
  const q = text.trim().toLowerCase();
  return members.filter((m) => (role === "all" || m.role === role) && (site === "all" || sitesOf(m).includes(site))
    && (!q || [m.name, m.email, m.designation, m.department, m.site, roleOne(m.role)].some((v) => v?.toLowerCase().includes(q))));
}

/** The one word shown for a trial; an archived trial is only "Archived". */
export const trialState = (t: OrgTrial) => t.archived ? "archived" : (t.status || "active").toLowerCase();
export const stateText = (state: string) => capital(state);

/** The question before "Archive": it counts only for this organization (owner, 2026-12-28). */
export function archiveQuestion(t: OrgTrial, orgName: string, kind: "site" | "smo" | "sponsor") {
  const n = t.ownEnrolled || 0;
  return {
    title: `Archive ${t.protocol_id || t.title || "this trial"} for ${orgName || "your organization"}?`,
    message: kind === "sponsor"
      ? "It is archived only for your organization. The hospitals go on with their patients until they archive it themselves. To end the study, set it to Completed or Terminated instead: no hospital can then add new patients."
      : `${n ? `${n === 1 ? "1 patient" : `${n} patients`} of your ${kind === "smo" ? "organization" : "hospital"} ${n === 1 ? "is" : "are"} enrolled: their visits can no longer be recorded until you bring it back. ` : ""}Other hospitals and the sponsor are not affected.`,
  };
}
/** The patients one hospital of an SMO treats in a trial, and the line about those of no clear hospital. */
export const patientsAt = (t: OrgTrial, hospital: string) => t.enrolledAt?.[hospital] || 0;
export const unclearText = (t: OrgTrial) => t.unclearHospital
  ? `${plural(t.unclearHospital, "patient")} of this trial ${t.unclearHospital === 1 ? "has" : "have"} no clear hospital: check their PI and coordinator` : "";

export function trialGroups(trials: OrgTrial[]) {
  const full = trials.filter((t) => t.accessLevel === "full");
  return {
    own: full.filter((t) => t.permissions?.canEdit),
    shared: full.filter((t) => !t.permissions?.canEdit && !t.ownPatientsOnly),
    theirs: full.filter((t) => !t.permissions?.canEdit && t.ownPatientsOnly),
    closed: trials.filter((t) => t.accessLevel !== "full"),
  };
}
export function findTrials(trials: OrgTrial[], { text, state }: { text: string; state: string }) {
  const q = text.trim().toLowerCase();
  return trials.filter((t) => (state === "all" || trialState(t) === state)
    && (!q || [t.title, t.protocol_id, t.condition].some((v) => v?.toLowerCase().includes(q))));
}
/** The states these trials are in, with how many, "active" first. */
export function countStates(trials: OrgTrial[]) {
  const n = new Map<string, number>();
  for (const t of trials) n.set(trialState(t), (n.get(trialState(t)) || 0) + 1);
  return [...n].sort(([a], [b]) => Number(b === "active") - Number(a === "active") || a.localeCompare(b)).map(([key, count]) => ({ key, count }));
}
export const enrolledText = (t: OrgTrial) => t.ownPatientsOnly ? `${plural(t.enrolled || 0, "patient")} from your organization` : typeof t.target === "number" ? `${t.enrolled || 0} of ${plural(t.target, "patient")}` : plural(t.enrolled || 0, "patient");

/** "3 active · 1 completed": the patients' states as saved, never worked out. */
export function subjectCounts(subjects: OrgSubject[]): string {
  const n = new Map<string, number>();
  for (const s of subjects) { const key = s.status ? studyState(s.status).label.toLowerCase() : "no status"; n.set(key, (n.get(key) || 0) + 1); }
  return [...n].sort((a, b) => b[1] - a[1]).map(([key, count]) => `${count} ${key}`).join(" · ");
}
