// The protocol brief laid out as the "Visit schedule designs" timeline (kit Focus look): phases with a date column,
// a rail, a marker per row (site visit, phone call, repeat, decision, waiting for a date, done, next, overdue,
// cancelled), tags, and the questions/inputs asked at a visit as cards right after it. Nothing here works out a date:
// the protocol view shows the brief's nominal timing, the patient view the dates the server's template returned.
// No runtime imports, so it runs under node --test.

export type BDot = "site" | "phone" | "repeat" | "decision" | "wait" | "done" | "next" | "overdue" | "struck" | "event";
export type BTone = "green" | "amber" | "violet" | "red" | "grey";
export type BTag = { text: string; tone: BTone };
export type BInput = { id: string; type: string; stage: string; choices: string[] | null; triggers: string[]; note: string | null };
export type BOutline = {
  periods: { id: string; name: string; from_visit: string; to_visit: string }[];
  visits: { id: string; name: string; period: string; mode: string; week: string | null; day: number | null;
            day_from: number | null; day_to: number | null; window_before: number | null; window_after: number | null;
            note: string | null }[];
  decisions: { id: string; what: string; at: string; values: string[]; changes_dates: boolean; effect: string }[];
  events: { id: string; name: string; trigger: string; changes_dates: boolean; effects: { case: string; effect: string }[];
            inputs?: string[] }[];
  inputs: BInput[];
  activities: { activity: string; variant: string | null; visits: string[] }[];
};
/** A protocol rule that concerns a visit and its state for this patient (from the server's template):
 * met = applied here, not_met = its condition is false, waiting = an input it needs is missing, always = applies to
 * everyone, not_shown = the template did not report it (a gap in the template, shown so it is never hidden). */
export type BCondition = { rule: string; text: string; state: string; note: string; events?: string[] };
export type BRow = {
  key: string; visit: string | null; n: number; day: string; mon: string; year: string | null; name: string;
  meta: string; why: string | null; dot: BDot; tags: BTag[]; inputs: BInput[]; conditions?: BCondition[];
  /** The visit's date (actual, else target, else window start) as YYYY-MM-DD, if it has one. */
  iso?: string | null;
};
export type BSection = { key: string; label: string; range: string; rows: BRow[] };
export type BEntry = {
  visit: string; n?: number; name?: string; status: string; date?: string | null; earliest?: string | null;
  latest?: string | null; waiting?: string | null; because?: string; activities?: string[]; conditions?: BCondition[];
};
export type BResult = { asOf: string; visits: BEntry[]; ended?: { date?: string | null; why?: string } | null; error?: string; notes?: string[];
  /** Inputs this patient will not be asked (another arm's or path's questions), from the template. */
  notAsked?: string[];
  /** Where this patient is asked an input staged at another schedule's visit, from the template. */
  askedAt?: Record<string, string> };

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const words = (s: string) => s.replace(/_/g, " ");
const capital = (s: string) => (s ? s[0].toUpperCase() + s.slice(1) : s);
const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
const isPhone = (mode: string) => /tele|phone|remote|call/i.test(mode || "");
const repeats = (note: string | null) => /\bevery\b|\brepeats?\b|\bannual|\byearly\b|\bcycles?\b/i.test(note || "");

/** Protocol text made short and readable: source tags and rule/decision/event codes ("S98", "(D6)", "[p10_b1]")
 * removed, the first sentence kept, cut to `max` characters. */
export function plain(s: string | null | undefined, max = 70): string {
  let x = (s || "").replace(/\s*\[p\d+_b\d+\]/g, "")
    .replace(/\s*\((?:[SDEICR]\d+[a-z]?(?:\.\d+)?(?:[\s,;/]+(?:and\s+)?[SDEICR]?\d+[a-z]?)*)\)/g, "")
    .replace(/(^|\s)[SR]\d+(?=[\s:,-]|$)[\s:,-]*/g, "$1").replace(/\s{2,}/g, " ").trim();
  x = x.split(/(?<=[.;])\s/)[0].replace(/[.;]$/, "");
  x = x ? x[0].toUpperCase() + x.slice(1) : x;
  return x.length > max ? x.slice(0, max - 1).trimEnd() + "…" : x;
}

export function shortDate(iso?: string | null): string {
  if (!iso) return "";
  const [, m, d] = iso.slice(0, 10).split("-");
  return `${+d} ${MONTHS[+m - 1]}`;
}

/** The protocol's own timing for a visit's date column: "Wk 2" / "D15" / "D−28…" / "—". */
export function nominal(v: BOutline["visits"][number]): string {
  const w = v.week != null && /^-?\d+(\.\d+)?$/.test(String(v.week).trim()) ? String(v.week).trim() : null;
  if (w != null) return `Wk ${w}`;
  const d = v.day ?? v.day_from;
  if (d != null) {
    const pre = v.day == null ? "from " : "";
    if (d < 28) return `${pre}Day ${d}`;
    if (d < 360) return `${pre}${Math.round(d / 30.44)} mo`;
    return `${pre}${Math.round(d / 365.25)} yr`;
  }
  const m = /month\s*(\d+)|(\d+)[\s-]*months?/i.exec(v.name);
  return m ? `${m[1] || m[2]} mo` : "";
}

function windowText(v: BOutline["visits"][number]): string {
  if (v.window_before == null && v.window_after == null) return "";
  if (v.window_before === v.window_after) return `±${v.window_before} days`;
  return `−${v.window_before ?? 0}/+${v.window_after ?? 0} days`;
}

function assessments(o: BOutline, visit: string): number {
  return o.activities.filter((a) => a.visits.includes(visit)).length;
}

/** Inputs asked at a visit (their stage is that visit's id). An input that only records an event ("the day the
 * safety limits were exceeded") is not a question: it is entered with that event under "+ Something happened". */
export function askedAt(o: BOutline, visit: string, notAsked: readonly string[] = [],
  moved: Readonly<Record<string, string>> = {}): BInput[] {
  const events = new Set(o.events.map((e) => e.id));
  const eventOnly = (i: BInput) => (i.triggers || []).length > 0 && (i.triggers || []).every((t) => events.has(t));
  // `moved`: where this patient is asked an input staged at another schedule's visit (the template's inputs_at)
  return o.inputs.filter((i) => (moved[i.id] ?? i.stage) === visit && !eventOnly(i) && !notAsked.includes(i.id));
}

/** The first warning the template put on a visit (a date entered outside its window or out of order, a window that
 * closed with nothing entered): marked "⚠ " in its note. */
export function warningOf(e: Pick<BEntry, "because">): string | null {
  const w = (e.because || "").split(/;\s*/).find((x) => x.trim().startsWith("⚠"));
  return w ? w.trim().replace(/^⚠\s*/, "").replace(/^[A-Z]\w*:\s*/, "") : null;
}

function sectionOf(o: BOutline, period: string) {
  const p = o.periods.find((x) => x.id === period);
  const name = (p?.name || "").replace(/\s*\(.*$/s, "").trim();
  return { key: period || "other", label: name || (period && period !== "any" ? words(period) : "Unscheduled") };
}

/** The protocol as the Add Trial / brief screens show it: one section per phase, each visit with its nominal timing,
 * the decisions asked there as violet rows, then "If something happens". */
export function protocolSections(o: BOutline): BSection[] {
  const sections: BSection[] = [];
  const byKey = new Map<string, BSection>();
  for (const v of o.visits) {
    const { key, label } = sectionOf(o, v.period);
    let sec = byKey.get(key);
    if (!sec) { sec = { key, label, range: "", rows: [] }; byKey.set(key, sec); sections.push(sec); }
    const n = assessments(o, v.id);
    const meta = [isPhone(v.mode) ? "Phone call" : v.mode === "onsite" || !v.mode || /not specified/i.test(v.mode) ? "Site visit" : capital(v.mode),
      windowText(v) || (v.day == null && v.day_from == null ? "no fixed day" : "exact day"), n ? plural(n, "assessment") : ""]
      .filter(Boolean).join(" · ");
    const tags: BTag[] = [];
    if (repeats(v.note)) tags.push({ text: "Repeats", tone: "green" });
    const asked = o.decisions.filter((x) => x.at === v.id && x.changes_dates).length;
    if (asked) tags.push({ text: `${asked} decision${asked === 1 ? "" : "s"} here`, tone: "violet" });
    const noDay = v.day == null && v.day_from == null && !nominal(v);
    sec.rows.push({ key: v.id, visit: v.id, n: 1, day: nominal(v), mon: "", year: null, name: `${v.id} · ${v.name}`, meta,
      why: null, dot: noDay ? "wait" : repeats(v.note) ? "repeat" : isPhone(v.mode) ? "phone" : "site", tags, inputs: askedAt(o, v.id) });
  }
  for (const sec of sections) {
    const visits = sec.rows.filter((r) => r.visit);
    const dated = visits.filter((r) => r.day);
    const span = !dated.length ? "" : dated.length === 1 || dated[0].day === dated[dated.length - 1].day ? dated[0].day
      : `${dated[0].day} – ${dated[dated.length - 1].day}`;
    sec.range = visits.length ? [span, plural(visits.length, "visit")].filter(Boolean).join(" · ") : "";
  }
  const anytime = o.decisions.filter((d) => d.at === "any" && d.changes_dates);
  if (anytime.length) {
    sections.push({ key: "anytime", label: "Decided at any time", range: plural(anytime.length, "decision"),
      rows: anytime.map((d) => ({ key: d.id, visit: null, n: 1, day: "", mon: "", year: null, name: plain(d.what, 60),
        meta: "", why: null, dot: "decision" as BDot, tags: [{ text: "Can change the schedule", tone: "violet" as BTone }], inputs: [] })) });
  }
  return sections;
}

/** "If something happens": each event and what it does to the schedule. */
export function eventRows(o: BOutline): { id: string; name: string; what: string; tag: BTag }[] {
  return o.events.map((e) => {
    const text = e.effects.map((x) => x.effect).join(" ").toLowerCase();
    const tag: BTag = /end|withdraw|discontinu|stop.*(study|participation)|terminat/.test(text) ? { text: "Ends schedule", tone: "red" }
      : /add|extra|new visit|unscheduled/.test(text) ? { text: "Adds visits", tone: "green" }
      : e.changes_dates ? { text: "Changes dates", tone: "amber" } : { text: "Dates unchanged", tone: "grey" };
    return { id: e.id, name: plain(e.name, 50), what: plain(e.effects[0]?.effect || e.trigger, 90), tag };
  });
}

/** The template's entries in the brief's own visit order (the template is not required to list them in that order).
 * Occurrences of one visit keep their order; an entry the brief does not list (an event-added visit) stays after the
 * entry the template put before it. */
export function protocolOrder(o: Pick<BOutline, "visits">, entries: BEntry[]): BEntry[] {
  const at = new Map(o.visits.map((v, i) => [v.id, i]));
  let prev = -1;
  return entries.map((e, i) => { const own = at.get(e.visit); if (own != null) prev = own; return { e, i, k: own ?? prev + 0.5 }; })
    .sort((a, b) => a.k - b.k || a.i - b.i)
    .map(({ e }) => e);
}

/** Visits in date order with the undated ones kept in their place in the protocol: each undated visit stays right after
 * the visit before it in the template's order (staff check the whole plan in one line; before 2026-12-09 every undated
 * visit went to the end). Undated visits before the first dated one come first. */
export function inLine<T>(entries: T[], day: (e: T) => string, hint: (e: T) => string = () => ""): T[] {
  // A visit with its own date sorts by it. A visit with only a window never jumps ahead of the visit before it in the
  // protocol: entering Visit 2's date must not move it below Visits 3 and 4, whose windows start earlier.
  let prev = "";
  return entries.map((e, i) => {
    const own = day(e);
    const h = hint(e);
    const key = own || (h > prev ? h : prev);
    prev = key;
    return { e, i, key };
  })
    .sort((a, b) => a.key.localeCompare(b.key) || a.i - b.i)
    .map(({ e }) => e);
}

/** One patient's schedule (dates from the server's template) in the same sections, with the next visit highlighted,
 * overdue in red, waiting ones dashed, cancelled struck through, and the inputs asked at each visit after it. */
export function patientSections(o: BOutline, result: BResult): { sections: BSection[]; next: BRow | null; done: number; total: number } {
  const asOf = result.asOf;
  const live = (result.visits || []).filter((e) => e.status !== "not_applicable");
  const day = (e: BEntry) => e.date || e.earliest || e.latest || "";
  const ordered = inLine(protocolOrder(o, live), (e) => e.date || "", (e) => e.earliest || e.latest || "");
  const visitOf = new Map(o.visits.map((v) => [v.id, v]));
  const nextEntry = ordered.find((e) => (e.status === "planned" || e.status === "waiting") && day(e) && (e.latest || e.date || "") >= asOf);
  const sections: BSection[] = [];
  const byKey = new Map<string, BSection>();
  let next: BRow | null = null;
  for (const e of ordered) {
    const v = visitOf.get(e.visit);
    const { key, label } = sectionOf(o, v?.period || "");
    let sec = byKey.get(key);
    if (!sec) { sec = { key, label, range: "", rows: [] }; byKey.set(key, sec); sections.push(sec); }
    const iso = e.date || e.earliest || null;
    const [y, m, d] = iso ? iso.slice(0, 10).split("-") : [null, null, null];
    const overdue = e.status === "planned" && !!(e.latest || e.date) && (e.latest || e.date || "") < asOf;
    const dot: BDot = e.status === "done" ? "done" : e.status === "cancelled" ? "struck" : e.status === "missed" ? "overdue"
      : e === nextEntry ? "next" : overdue ? "overdue" : !iso ? "wait" : e.status === "waiting" ? "wait" : isPhone(v?.mode || "") ? "phone" : "site";
    const win = e.earliest && e.latest && e.earliest !== e.latest ? `Window ${shortDate(e.earliest)} – ${shortDate(e.latest)}` : "";
    const meta = [e.status === "done" ? "Done" : e.status === "missed" ? "Missed" : e.status === "cancelled" ? "Cancelled"
      : overdue ? "Overdue" : !iso ? "Waiting" : "", win, isPhone(v?.mode || "") ? "Phone call" : ""]
      .filter(Boolean).join(" · ");
    const tags: BTag[] = [];
    if ((e.activities || []).length) tags.push({ text: plural((e.activities || []).length, "assessment"), tone: "green" });
    const notAsked = result.notAsked || [];
    const moved = result.askedAt || {};
    const qs = (e.n ?? 1) === 1 && e.status !== "done" && e.status !== "cancelled" ? askedAt(o, e.visit, notAsked, moved).length : 0;
    if (qs) tags.push({ text: `${qs} to answer`, tone: "amber" });
    const conds = e.conditions || [];
    if (conds.length) tags.push({ text: plural(conds.length, "rule"), tone: "violet" });
    const gaps = conds.filter((c) => c.state === "not_shown").length;
    if (gaps) tags.push({ text: `${gaps} not shown by template`, tone: "red" });
    const warning = e.status === "cancelled" ? null : warningOf(e);
    if (warning) tags.unshift({ text: "Check date", tone: "red" });
    if (e.status === "cancelled") tags.length = 0;
    const row: BRow = { key: `${e.visit}#${e.n ?? 1}`, visit: e.visit, n: e.n ?? 1, day: d ? String(+d) : "?",
      mon: m ? MONTHS[+m - 1] : "", year: y && y !== asOf.slice(0, 4) ? y : null,
      name: (e.name || v?.name || e.visit) + ((e.n ?? 1) > 1 ? ` (${e.n})` : ""), meta,
      why: warning ? capital(warning) : plain(!iso && e.waiting && e.status !== "cancelled" ? e.waiting : "", 60) || null, dot, tags,
      // A cancelled visit asks nothing: its questions only mattered if it took place.
      inputs: (e.n ?? 1) === 1 && e.status !== "cancelled" ? askedAt(o, e.visit, notAsked, moved) : [], conditions: conds, iso: iso ? iso.slice(0, 10) : null };
    if (dot === "next") next = row;
    sec.rows.push(row);
  }
  for (const sec of sections) {
    const dated = sec.rows.filter((r) => r.mon);
    const label = (r: BRow) => `${r.day} ${r.mon}${r.year ? ` ${r.year}` : ""}`;
    sec.range = !dated.length ? "dates pending" : dated.length === 1 ? label(dated[0]) : `${label(dated[0])} – ${label(dated[dated.length - 1])}`;
  }
  return { sections, next, done: live.filter((e) => e.status === "done").length, total: live.length };
}

/** Whether the patient's participation is over (not eligible, screen failure, withdrawal...): it has ended on or
 * before the schedule's day. From then on nothing new is asked; only answers already entered stay, so a wrong one
 * (e.g. "not eligible" by mistake) can still be changed. An ending dated later (a planned termination) asks as usual. */
export function participationOver(result: Pick<BResult, "asOf" | "ended">): boolean {
  const end = result.ended?.date;
  return !!result.ended && (!end || end.slice(0, 10) <= result.asOf);
}

/** Inputs asked at enrolment or at any time (not at one visit): shown above the timeline. */
export function generalInputs(o: BOutline, notAsked: readonly string[] = [],
  moved: Readonly<Record<string, string>> = {}): BInput[] {
  // Not tied to a visit. Left out: an event's own inputs (entered with the event), this patient's not-needed
  // questions, and those the template asks at one of this patient's visits.
  const visits = new Set(o.visits.map((v) => v.id));
  const events = new Set(o.events.map((e) => e.id));
  const eventOnly = (i: BInput) => (i.triggers || []).length > 0 && (i.triggers || []).every((t) => events.has(t));
  return o.inputs.filter((i) => !visits.has(i.stage) && !eventOnly(i) && !notAsked.includes(i.id) && !(i.id in moved));
}

/** The brief's source tags ("[p10_b1]", page and block) removed for display. */
export const untag = (s?: string | null) => (s || "").replace(/\s*\[p\d+_b\d+\]/g, "").replace(/\s{2,}/g, " ").trim();

/** The events staff can log from a visit: those the protocol's rules for this visit name (in rule order), then the
 * rest of the protocol's events, so anything can still be logged from any visit. */
export function eventsAtVisit(o: BOutline, row: BRow): { here: string[]; other: string[] } {
  const known = new Set(o.events.map((e) => e.id));
  const here = [...new Set((row.conditions || []).flatMap((c) => c.events || []))].filter((id) => known.has(id));
  return { here, other: o.events.map((e) => e.id).filter((id) => !here.includes(id)) };
}

/** YYYY-MM-DD as the DD/MM/YYYY the date fields take. */
export const isoToDmy = (iso?: string | null) => (iso && /^\d{4}-\d{2}-\d{2}/.test(iso) ? `${iso.slice(8, 10)}/${iso.slice(5, 7)}/${iso.slice(0, 4)}` : "");

export const CONDITION_STATE: Record<string, { label: string; tone: BTone }> = {
  met: { label: "Applies", tone: "green" }, always: { label: "Always", tone: "grey" },
  not_met: { label: "Not met", tone: "grey" }, waiting: { label: "Waiting for an entry", tone: "amber" },
  not_shown: { label: "Not shown by template", tone: "red" },
};

/** A visit's rules grouped for display: those that apply first, then waiting, not shown, always, not met. */
export function conditionGroups(conds: BCondition[]): { state: string; label: string; tone: BTone; items: BCondition[] }[] {
  const order = ["met", "waiting", "not_shown", "always", "not_met"];
  const states = [...order, ...[...new Set(conds.map((c) => c.state))].filter((x) => !order.includes(x))];
  return states.map((state) => ({ state, ...(CONDITION_STATE[state] || { label: capital(words(state)), tone: "grey" as BTone }),
    items: conds.filter((c) => c.state === state) })).filter((g) => g.items.length);
}

export const INPUT_KIND: Record<string, string> = {
  date: "Date", bool: "Yes / No", choice: "One choice", number: "Number", text: "Text", map: "Per visit",
};
export const inputLabel = (i: BInput) => capital(words(i.id));
