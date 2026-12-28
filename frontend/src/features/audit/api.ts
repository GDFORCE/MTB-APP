// The Audit Trail's requests (backend/audit_trail.py). The server decides whose actions are in every answer.
import { api } from "@/src/api/client";

export type Area = "patients" | "trials" | "team" | "account";
export type Group = "day" | "patient" | "person" | "organization";
/** `from` is null when the old value was not saved (actions before December 2026), `to` when it is not plain text. */
export type Change = { what: string; from: string | null; to: string | null };
export type Entry = {
  id: string; at: string; area: Area; title: string; failed: boolean; mine: boolean;
  who: string; who_id: string; role: string; org: string; patient: string; patient_id: string; trial: string; trial_id: string;
  changes: Change[]; reason: string; detail: string; device: string; ip: string;
};
export type Page<T> = { items: T[]; next: string | number | null };
export type GroupRow = { key: string; label: string; role: string; org: string; trial: string; count: number; failed: number; last: string; items: Entry[] };
export type Scope = { kind: "mine" | "hospital" | "network" | "admin"; groups: Group[]; alerts: { count: number; who: string; who_id: string; role: string; org: string }[] };
export type Option = { id: string; label: string };
export type Options = Partial<Record<"trials" | "patients" | "people" | "organizations" | "roles", Option[]>>;
export type Filters = { from: string; to: string; preset: Preset; trial: string; patient: string; person: string; organization: string; role: string };
export type Preset = "today" | "7" | "30" | "all" | "pick";
export const NO_FILTERS: Filters = { from: "", to: "", preset: "all", trial: "", patient: "", person: "", organization: "", role: "" };

const day = (d: Date) => `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
const midnight = (iso: string, plus = 0) => new Date(+iso.slice(0, 4), +iso.slice(5, 7) - 1, +iso.slice(8, 10) + plus);

/** The filters as the server takes them; days begin and end at midnight on this phone. */
export function params(filters: Filters, area: Area | "", q: string, now = new Date()): Record<string, string> {
  const out: Record<string, string> = {};
  let { from, to } = filters;
  if (filters.preset !== "pick") {
    to = "";
    const back = filters.preset === "today" ? 0 : filters.preset === "7" ? 6 : filters.preset === "30" ? 29 : null;
    from = back === null ? "" : day(new Date(now.getFullYear(), now.getMonth(), now.getDate() - back));
  }
  if (from) out.from = midnight(from).toISOString();
  if (to) out.to = midnight(to, 1).toISOString();
  for (const key of ["trial", "patient", "person", "organization", "role"] as const) if (filters[key]) out[key] = filters[key];
  if (area) out.area = area;
  if (q.trim()) out.q = q.trim();
  return out;
}

/** How many actions the download would hold. */
export const countEntries = async (query: Record<string, string>): Promise<number> => (await api.get("/audit/count", { ...live, params: query })).data.count;
/** 7340 as "7,340". */
export const thousands = (n: number) => String(n).replace(/\B(?=(\d{3})+$)/g, ",");

/** How many filters are on (the dates count as one). */
export const active = (f: Filters) => (f.preset !== "all" ? 1 : 0) + (["trial", "patient", "person", "organization", "role"] as const).filter((k) => f[k]).length;

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
export const dateText = (d: Date) => `${d.getDate()} ${MONTHS[d.getMonth()]} ${d.getFullYear()}`;
export function timeText(d: Date, seconds = false): string {
  const h = d.getHours(), two = (n: number) => String(n).padStart(2, "0");
  return `${h % 12 || 12}:${two(d.getMinutes())}${seconds ? `:${two(d.getSeconds())}` : ""} ${h < 12 ? "am" : "pm"}`;
}
/** Today, Yesterday or the date, by this phone's clock. */
export function dayText(iso: string, now = new Date()): string {
  const d = new Date(iso);
  if (day(d) === day(now)) return "Today";
  return day(d) === day(new Date(now.getFullYear(), now.getMonth(), now.getDate() - 1)) ? "Yesterday" : dateText(d);
}
/** The phone's distance from UTC, e.g. "UTC+5:30". */
export function zoneText(d: Date): string {
  const m = -d.getTimezoneOffset(), a = Math.abs(m);
  return `UTC${m < 0 ? "-" : "+"}${Math.floor(a / 60)}${a % 60 ? `:${String(a % 60).padStart(2, "0")}` : ""}`;
}
/** A stored value as people read it: dates in words, everything else as saved. */
export function valueText(value: string): string {
  if (/^\d{4}-\d{2}-\d{2}$/.test(value)) return dateText(midnight(value));
  if (/^\d{4}-\d{2}-\d{2}T[\d:.]+(Z|[+-]\d{2}:?\d{2})?$/.test(value)) {
    const d = new Date(value);
    // A plain day is stored as midnight UTC: it must not move to another day here.
    if (/T00:00(:00(\.0+)?)?(Z|\+00:?00)?$/.test(value)) return dateText(midnight(value.slice(0, 10)));
    if (!Number.isNaN(d.getTime())) return `${dateText(d)}, ${timeText(d)}`;
  }
  return value;
}
const ROLES: Record<string, string> = { pi: "PI", crc: "CRC", smo: "SMO", cro: "CRO", site: "Site", sponsor: "Sponsor", admin: "MTB admin", patient: "Patient" };
export const roleText = (role: string) => ROLES[role] || role;

/** Rows in the order given, split where the day changes. */
export function byDay(items: Entry[], now = new Date()): { label: string; items: Entry[] }[] {
  const out: { label: string; items: Entry[] }[] = [];
  for (const item of items) {
    const label = dayText(item.at, now), last = out[out.length - 1];
    if (last?.label === label) last.items.push(item); else out.push({ label, items: [item] });
  }
  return out;
}

const live = { cache: false } as object;       // an audit list is always read again
export const getScope = async () => (await api.get<Scope>("/audit/scope", live)).data;
export const getOptions = async () => (await api.get<Options>("/audit/options", live)).data;
export const getEntries = async (p: Record<string, string>, before?: string) =>
  (await api.get<Page<Entry>>("/audit/entries", { ...live, params: { ...p, ...(before ? { before } : {}) } })).data;
export const getGroups = async (by: Group, p: Record<string, string>, skip = 0) =>
  (await api.get<Page<GroupRow>>("/audit/groups", { ...live, params: { ...p, by, skip } })).data;
export const getPatientHistory = async (id: string, before?: string) =>
  (await api.get<Page<Entry> & { patient: string }>(`/audit/patients/${id}`, { ...live, params: before ? { before } : {} })).data;
