// The words and rules of the MTB admin's pages that are worth a test (owner, 2026-12-28, no. 180 to 200).
import { plural } from "../org-admin/model.ts";

const KIND: Record<string, string> = { site: "hospital", sponsor: "sponsor", cro: "CRO", smo: "SMO" };

/** "just now", "5 min ago", "1 h ago", "3 days ago" */
export function agoWords(iso: string | undefined | null, now = Date.now()): string {
  const at = new Date(iso || "").getTime();
  if (isNaN(at)) return "";
  const min = Math.floor(Math.max(0, now - at) / 60_000);
  if (min < 1) return "just now";
  if (min < 60) return `${min} min ago`;
  const h = Math.floor(min / 60);
  return h < 24 ? `${h} h ago` : `${plural(Math.floor(h / 24), "day")} ago`;
}

/** "Today, 6:15 pm", "27 Dec 2026, 6:15 pm", or "Never" */
export function signedIn(iso: string | undefined | null, now = new Date()): string {
  const at = new Date(iso || "");
  if (!iso || isNaN(at.getTime())) return "Never";
  const time = at.toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit", hour12: true }).toLowerCase();
  return `${at.toDateString() === now.toDateString() ? "Today" : at.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })}, ${time}`;
}

const STOPPED = /^(suspended|deactivated|removed|inactive)$/i;
type Person = { status?: string; own_status?: string; organization?: string; link_lives?: string };
/** Their own account is stopped, whatever happened to their organization. */
export const isStopped = (u: Person) => STOPPED.test(u.own_status || u.status || "");
/** "Hospital suspended" and the like: the organization is stopped, the person is not. */
export const orgSuspended = (status?: string) => / suspended$/i.test(status || "");
export const ORG_SUSPENDED = "Organization suspended";
export const inStatus = (status: string | undefined, filter: string) =>
  filter === "all" || (filter === ORG_SUSPENDED ? orgSuspended(status) : (status || "Active") === filter);

/** Why no password link can be sent, or "". */
export function noReset(u: Person): string {
  if (orgSuspended(u.status)) return `To reset the password, activate ${u.organization || "the organization"} first.`;
  if (/^suspended$/i.test(u.own_status || u.status || "")) return "To reset the password, activate this person first.";
  return isStopped(u) ? `This person no longer works at ${u.organization || "their organization"}, so there is no password to reset.` : "";
}

export const resetWords = (u: Person) => (u.status === "Pending Verification"
  ? "They get a new email with a link to choose their password. The link sent before stops working."
  : "They are signed out now, and the old password stops working at once. They get an email with a link to choose a new one.")
  + ` The link works for ${u.link_lives || "30 minutes"}.`;

/** GET /admin/users/{id}/suspending */
export type Suspending = { patients: number; waiting: number; role?: string; organization?: string; org_id?: string | null; org_type?: string; is_admin?: boolean; administrators: string[] };

/** What MTB should know before suspending somebody: numbers only, and who gives the patients to a colleague. */
export function suspendWords(name: string, s: Suspending): { text: string; noAdmin: boolean } {
  const place = KIND[s.org_type || ""] || "organization";
  const holds = [s.patients && plural(s.patients, "patient"), s.waiting && plural(s.waiting, "invited patient")].filter(Boolean).join(" and ");
  const noAdmin = !!s.org_id && !s.administrators.length && (!!holds || !!s.is_admin);
  const out = [], role = (s.role || "").toUpperCase();
  if (holds) out.push(`${name} looks after ${holds} at ${s.organization}.`);
  if (holds && s.administrators.length) {
    const names = s.administrators, last = names[names.length - 1];
    out.push(names.length === 1 ? `${last}, the administrator there, will be told to give them to another ${role}.`
      : `${names.slice(0, -1).join(", ")} and ${last}, the administrators there, will be told to give them to another ${role}.`);
  }
  if (noAdmin) out.push(`This ${place} has no other administrator.${holds ? " Nobody could give the patients to a colleague." : ""}`);
  return { text: out.join(" "), noAdmin };
}

type Alert = { count?: number; last_at?: string; person?: string; organization?: string; hospital?: string; hospital_phone?: string; subject?: string; trial?: string;
  place?: { route: string } | null };
/** Whom and what an alert is about; a patient by number only. */
export function alertAbout(a: Alert): string {
  const rows = [a.subject && `Patient ${a.subject}`, a.trial, [a.person, a.organization].filter(Boolean).join(", ")];
  return rows.filter(Boolean).join(" · ");
}
export const alertPlace = (a: Alert) => (/invitations$/.test(a.place?.route || "") ? "Open the invitation" : /messages$/.test(a.place?.route || "") ? "Open the messages"
  : /trials$/.test(a.place?.route || "") ? "Open the trial" : "Open");

/** A contact number as it is typed: digits, spaces, + - ( ), and 15 digits at most. A landline or a number abroad is fine too. */
export function contactDigits(text: string): string {
  let left = 15;
  return text.replace(/[^\d +()-]/g, "").replace(/\d/g, (d) => (left-- > 0 ? d : ""));
}

/** Who is the administrator after a merge: the first choice is the administrator of the organization that stays. */
export function mergeAdmins(target?: { admins?: string[] } | null, source?: { admins?: string[] } | null): { only: string; other: string } | null {
  if (!target?.admins?.length || !source?.admins?.length) return null;
  return { only: `${target.admins.join(" and ")} only`, other: `${source.admins.join(" and ")} ${source.admins.length > 1 ? "stay as members" : "stays as a member"}` };
}
