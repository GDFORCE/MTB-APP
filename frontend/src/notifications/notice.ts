// What the Notifications screen says about one notice: its kind (icon and colour), its day group, and the one screen it
// can open. No React here, so it is tested on its own (tests/notice.test.ts).
export type Notice = {
  id: string; title: string; body?: string; kind?: string; code?: string; read?: boolean; urgent?: boolean; created_at?: string;
  route?: string | null; params?: Record<string, string>; logical_key?: string; patient_id?: string; trial_id?: string;
};
/** The bell lists only what was not read yet: an opened notice, and all of them after "Read all", leave it (owner, 2026-12-28). */
export const unreadOnly = <T extends { read?: boolean }>(items: unknown): T[] => (Array.isArray(items) ? items as T[] : []).filter((n) => !n.read);
/** What "Read all" sends: the newest notice on the screen, so one that came meanwhile is not lost unseen. */
export const readUntil = (items: { created_at?: string }[]) => ({ until: items.map((n) => n.created_at || "").sort().pop() || undefined });
export type Look = "urgent" | "visit" | "patient" | "trial" | "message" | "support" | "audit" | "transfer" | "news" | "other";
export type Target = { pathname: string; params: Record<string, string>; label: string };

// The same groups as backend/notify_service.py.
const VISIT = new Set(["P2", "P3", "P4", "P5", "P6", "P7", "P8", "P9", "P10", "P11", "P16", "S1", "S2", "S3", "S4", "S5", "S7"]);
const PATIENT = new Set(["S6", "S8", "S9", "S10", "S11", "S12", "S21", "S31", "S32"]);
const TRIAL = new Set(["P1", "P14", "P15", "S13", "S14", "S15", "S17", "S20", "S25", "S27", "S29", "S30", "S34"]);

export function lookOf(n: Notice): Look {
  const kind = n.kind || "", code = n.code || "";
  if (n.urgent) return "urgent";
  if (kind === "message") return "message";
  if (kind === "support" || code === "T1" || code === "A1") return "support";
  if (kind === "audit") return "audit";
  if (kind === "ownership_transfer") return "transfer";
  if (kind === "broadcast" || kind === "system") return "news";
  if (PATIENT.has(code)) return "patient";
  if (TRIAL.has(code) || kind === "schedule" || kind.startsWith("trial_access")) return "trial";
  if (VISIT.has(code) || kind === "reminder" || kind === "result") return "visit";
  return "other";
}

const LABELS: [RegExp, string][] = [
  [/\/clinical\/action-board$/, "Open Needs Attention"], [/\/clinical\/team-calendar$/, "Open Team Calendar"], [/\/clinical\/invited-patients$/, "Open invited patients"], [/\/clinical\/patients$/, "Open Patients"],
  [/\/clinical\/my-trials$/, "Open My Trials"], [/\/sponsor\/sites$/, "Open the hospital"], [/\/clinical\/trial-summary$/, "Open the trial"], [/\/add-trial$/, "Open the protocol"],
  [/\/team-request$/, "Open the request"], [/\/ownership-transfer$/, "Open the request"], [/\/clinical\/team$/, "Open Organization Members"], [/\/admin\/organizations$/, "Open the organization"], [/\/patient\/visit-detail$/, "Open the visit"],
  [/\/patient\/my-trial$/, "Open My Trial"], [/\/profile\/edit$/, "Open my profile"],
  [/\/admin\/tickets$|\/profile\/help$|\/patient\/profile$/, "Open the support request"],
  [/\/conversation|\/chat$/, "Open the chat"], [/\/schedule-review$/, "Open the schedule"],
];

/** The screen a notice is about, or null when there is nothing to open (an announcement). */
export function targetOf(n: Notice, role?: string): Target | null {
  const to = (pathname: string, params: Record<string, string> = {}): Target => {
    if (/\/clinical\/brief-patient$/.test(pathname)) {
      const number = /\bSubject (\S+?)(?=[\s:,(]|\.?$)/.exec(n.body || "")?.[1];
      return { pathname, params, label: number ? `Open Patient ${number}` : "Open the patient" };
    }
    return { pathname, params, label: LABELS.find(([route]) => route.test(pathname))?.[1] || "Open" };
  };
  // Notices made since 2026-12-21 name their screen; the older ones are worked out from their kind.
  // My Visits was joined into My Trial on 2026-12-23; notices sent before still name it.
  // Trials are not shared with other organizations any more (2026-12-28): an old notice opens the trial, when it names one.
  if (n.kind === "trial_access_request" || /trial-access-requests/.test(n.route || "")) {
    const trial = n.params?.trial_id || n.trial_id;
    return trial ? to("/(app)/clinical/trial-summary", { id: trial }) : null;
  }
  if (n.route) {
    if (/\/remote-audit\//.test(n.route)) return null;      // switched off (2026-12-25): there is no screen to open
    // A patient in two studies: `patient` names the study the notice is about (older notices carry it beside their params).
    const params = role === "patient" && n.patient_id && !n.params?.patient ? { ...n.params, patient: n.patient_id } : n.params || {};
    return to(n.route.replace(/\/patient\/my-visits$/, "/patient/my-trial"), params);
  }
  // A request that was taken back has nothing to answer any more.
  if (n.kind === "ownership_transfer") return /^Ownership transfer cancelled/.test(n.title) ? null : to("/(app)/ownership-transfer");
  if (n.kind === "message") return to("/(app)/chat");
  if (!["reminder", "result", "schedule"].includes(n.kind || "")) return null;
  if (role === "patient") {
    const key = String(n.logical_key || "");
    return key.startsWith("brief:") ? to("/(app)/patient/visit-detail", { id: key.slice(6) }) : to("/(app)/patient/my-trial");
  }
  if (role === "pi" || role === "crc") return to("/(app)/clinical/action-board");
  return role === "admin" ? null : to("/(app)/clinical/schedule-review");
}

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
export type Group = "Today" | "Yesterday" | "Earlier";
export function groupOf(iso: string | undefined, now = new Date()): Group {
  const at = new Date(iso || ""), start = (back: number) => new Date(now.getFullYear(), now.getMonth(), now.getDate() - back);
  return at >= start(0) ? "Today" : at >= start(1) ? "Yesterday" : "Earlier";
}
const clock = (d: Date) => `${d.getHours() % 12 || 12}:${String(d.getMinutes()).padStart(2, "0")} ${d.getHours() < 12 ? "am" : "pm"}`;
const date = (d: Date, now: Date) => `${d.getDate()} ${MONTHS[d.getMonth()]}${d.getFullYear() === now.getFullYear() ? "" : ` ${d.getFullYear()}`}`;
/** In the list: the time today and yesterday, the date before that. */
export function shortWhen(iso: string | undefined, now = new Date()): string {
  const d = new Date(iso || "");
  return Number.isNaN(d.getTime()) ? "" : groupOf(iso, now) === "Earlier" ? date(d, now) : clock(d);
}
/** In the opened notice: "Today, 7:09 pm" or "19 Dec, 7:09 pm". */
export function fullWhen(iso: string | undefined, now = new Date()): string {
  const d = new Date(iso || ""), group = groupOf(iso, now);
  return Number.isNaN(d.getTime()) ? "" : `${group === "Earlier" ? date(d, now) : group}, ${clock(d)}`;
}
export function grouped<T extends Notice>(items: T[], now = new Date()): { group: Group; items: T[] }[] {
  return (["Today", "Yesterday", "Earlier"] as const).map((group) => ({ group, items: items.filter((n) => groupOf(n.created_at, now) === group) })).filter((g) => g.items.length);
}
