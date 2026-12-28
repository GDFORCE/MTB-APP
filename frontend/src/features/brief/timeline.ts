// The protocol brief laid out as the "Visit schedule designs" timeline (kit Focus look): phases with a date column,
// a rail, a marker per row (site visit, phone call, repeat, decision, waiting for a date, done, next, overdue,
// cancelled), tags, and the questions/inputs asked at a visit as cards right after it. Nothing here works out a date:
// the protocol view shows the brief's nominal timing, the patient view the dates the server's template returned.
// No runtime imports, so it runs under node --test.

export type BDot = "site" | "phone" | "repeat" | "decision" | "wait" | "done" | "next" | "overdue" | "struck" | "event";
export type BTone = "green" | "amber" | "violet" | "red" | "grey";
/** `list`: what the tag counts (e.g. the assessments), shown when the tag is tapped. */
export type BTag = { text: string; tone: BTone; list?: string[] };
export type BInput = { id: string; type: string; stage: string; choices: string[] | null; triggers: string[]; note: string | null };
export type BOutline = {
  periods: { id: string; name: string; from_visit: string; to_visit: string }[];
  visits: { id: string; name: string; period: string; mode: string; week: string | null; day: number | null;
            day_from: number | null; day_to: number | null; window_before: number | null; window_after: number | null;
            note: string | null; pages?: number[] }[];
  decisions: { id: string; what: string; at: string; values: string[]; changes_dates: boolean; effect: string }[];
  events: { id: string; name: string; trigger: string; changes_dates: boolean; effects: { case: string; effect: string }[];
            inputs?: string[]; pages?: number[] }[];
  inputs: BInput[];
  activities: { activity: string; variant: string | null; visits: string[]; condition?: string | null }[];
  /** What the protocol allows a patient who did not pass screening: its events, and the answers that keep them in. */
  screeningAgain?: { events: BAgainEvent[]; answers: BAgainAnswer[] };
};
/** An event that screens or tests the patient again. `times` and `afterDays` only when the protocol says them. */
export type BAgainEvent = { event: string; name: string; text: string; pages: number[]; dateInput: string | null; times: number | null; afterDays: number | null };
/** `event`: the answer says the same as this event of the protocol ("rescreen"), so giving it asks for the new day. */
export type BAgainAnswer = { input: string; value: string; text: string; pages: number[]; event?: string | null };
/** An earlier screening that was put aside when the patient was screened again. */
export type BAgain = { event: string; name: string; date: string; failed?: string | null; how?: string | null;
  visits: { name: string; date: string; status: string }[]; answers: { name: string; value: unknown; date: string }[] };
/** A protocol rule that concerns a visit and its state for this patient (from the server's template):
 * met = applied here, not_met = its condition is false, waiting = an input it needs is missing, always = applies to
 * everyone, not_shown = the template did not report it (a gap in the template, shown so it is never hidden). */
export type BCondition = { rule: string; text: string; state: string; note: string; events?: string[] };
export type BRow = {
  key: string; visit: string | null; n: number; day: string; mon: string; year: string | null; name: string;
  meta: string; why: string | null; dot: BDot; tags: BTag[]; inputs: BInput[]; conditions?: BCondition[];
  /** The visit's date (actual, else target, else window start) as YYYY-MM-DD, if it has one. */
  iso?: string | null;
  /** Protocol pages the visit was read from (protocol view only), shown faintly as "p. 12, 14". */
  pages?: number[];
  /** The simple name the patient reads instead of the protocol's. */
  plain?: string;
  /** A phone / remote contact: the row shows a phone symbol (a site visit shows nothing). */
  remote?: boolean;
};
export type BSection = { key: string; label: string; range: string; rows: BRow[] };
export type BEntry = {
  visit: string; n?: number; name?: string; status: string; date?: string | null; earliest?: string | null;
  latest?: string | null; waiting?: string | null; because?: string; activities?: string[]; conditions?: BCondition[];
  /** The simple name and words the patient reads. */
  plain?: string; what?: string;
  /** The same tests with who gets them, for staff only. */
  tests?: string[];
};
export type BResult = { asOf: string; left?: { how: string; date: string } | null; completedOn?: string; lastMissedOn?: string; visits: BEntry[]; ended?: { date?: string | null; why?: string } | null; error?: string; notes?: string[];
  /** Inputs this patient will not be asked (another arm's or path's questions), from the template. */
  notAsked?: string[];
  /** The earlier screenings of a patient who was screened again, oldest first. */
  again?: BAgain[];
  /** Taking part ended while the patient was still being screened. */
  endedAtScreening?: boolean;
  /** What the schedule is waiting for, and which visits wait for it. */
  pending?: { input: string; neededFor?: string[] }[];
  /** Where this patient is asked an input staged at another schedule's visit, from the template. */
  askedAt?: Record<string, string> };

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
/** "day1_date" -> "day 1 date" */
const words = (s: string) => s.replace(/_/g, " ").replace(/\b(day|week|month|visit|cycle)(\d)/gi, "$1 $2");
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

/** The protocol's own timing for a visit's date column, in the unit the protocol uses and never converted (2026-12-27,
 * owner; before, Day 29 was shown as "1 mo"): "Wk 2", "Day 15", "Day -21 to 0", "Month 6", or "". */
export function nominal(v: BOutline["visits"][number]): string {
  const w = v.week != null && /^-?\d+(\.\d+)?$/.test(String(v.week).trim()) ? String(v.week).trim() : null;
  if (w != null) return `Wk ${w}`;
  if (v.day != null) return `Day ${v.day}`;
  const range = dayRange(v);
  if (range) {
    // a range around the day the visit is named after ("Visit 1 (Day -14)", days -16 to -12) shows that day
    const name = v.name.replace(/[−–]/g, "-");
    const named = /\bday\s*-?\d+\s*(-|to|through|or|and|\/|,)\s*(day\s*)?-?\d/i.test(name) ? null : /\bday\s*(-?\d+)\b/i.exec(name);
    const d = named ? +named[1] : null;
    return d != null && v.day_from != null && v.day_to != null && d >= v.day_from && d <= v.day_to ? `Day ${d}` : range;
  }
  // "2 months after V11" counts from another visit: it is not a month of the study
  if (/\b(after|post|before|since|prior|following|from)\b/i.test(v.name)) return "";
  // "Visit 3 Month 1" is month 1: the number after the word comes first, "6-Month" only when there is none
  const m = /\bmonth\s*(\d+)\b/i.exec(v.name) || /\b(\d+)[\s-]month\b/i.exec(v.name);
  return m ? `Month ${m[1]}` : "";
}

/** The days a visit may take place on when the protocol gives a range: "Day -21 to 0", "from Day 30", "up to Day 0". */
function dayRange(v: BOutline["visits"][number]): string {
  if (v.day_from != null && v.day_to != null) return v.day_from === v.day_to ? `Day ${v.day_from}` : `Day ${v.day_from} to ${v.day_to}`;
  return v.day_from != null ? `from Day ${v.day_from}` : v.day_to != null ? `up to Day ${v.day_to}` : "";
}

/** The line under a visit's name: its range of days, its window, or that the day is exact or not fixed. */
function dayText(v: BOutline["visits"][number]): string {
  const range = v.day == null ? dayRange(v) : "";
  const shown = nominal(v);
  return [range && range !== shown ? range : "", windowText(v)].filter(Boolean).join(" · ")
    || (v.day != null || (range && !/to|from/.test(range)) ? "Exact day" : range ? "A range of days" : shown ? "" : "No fixed day");
}

function windowText(v: BOutline["visits"][number]): string {
  if (!v.window_before && !v.window_after) return "";
  if (v.window_before === v.window_after) return `±${v.window_before} days`;
  return `−${v.window_before ?? 0}/+${v.window_after ?? 0} days`;
}

/** An assessment in readable words, its first letter a capital: "vital_signs" is "Vital signs". */
export function plainName(name: string): string {
  const text = name.replace(/[_\s]+/g, " ").trim();
  return text.charAt(0).toUpperCase() + text.slice(1);
}

/** A test with what the protocol says about who gets it: "Urine pregnancy test, only women who can become pregnant
 * (footnote, p. 1)" (owner, 2026-12-28, no. 246). Without a stated condition only its name. */
export const testName = (a: { activity: string; variant: string | null; condition?: string | null }) =>
  plainName(a.activity) + (a.variant ? ` (${words(a.variant)})` : "") + (a.condition ? `, ${a.condition}` : "");

/** What is done at a visit, as the patient view lists it ("4 assessments", tap to see them). */
function assessments(o: BOutline, visit: string): string[] {
  return [...new Set(o.activities.filter((a) => a.visits.includes(visit)).map(testName))];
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

/** When this patient is asked an input, so that a changed answer replaces the right one (record.changeInput): with each
 * time its event was logged, at every visit it is asked at (a repeating visit, or the visits its note names), or once. */
export function whenAsked(o: BOutline, result: Pick<BResult, "visits" | "askedAt"> | null | undefined, input: BInput,
  inputs: Readonly<Record<string, readonly { value: unknown; date: string }[]>>): { kind: "once" | "visits" | "events" | "open"; days: string[] } {
  const logged = o.events.filter((e) => e.inputs?.includes(input.id)).flatMap((e) => (inputs[e.id] ?? []).map((x) => String(x.value).slice(0, 10)));
  if (logged.length) return { kind: "events", days: [...new Set(logged)].sort() };
  if (input.stage === "initial") return { kind: "once", days: [] };
  const at = new Set([result?.askedAt?.[input.id] ?? input.stage]);
  const note = input.note || "";
  const again = input.type !== "date" && /\basked\b|\bagain\b|\beach\b|\bevery\b/i.test(note);
  if (again) {
    const named = o.visits.map((v) => ({ id: v.id, at: note.search(new RegExp(`(?<![\\w.])${v.id.replace(/[.*+?^${}()|[\]\\]/g, "\\$&")}(?!\\w)`)) }))
      .map((v, i) => ({ ...v, i })).filter((v) => v.at >= 0);
    for (const v of named) at.add(v.id);
    // "asked at V3-V6" names the visits between them too
    for (const a of named) for (const b of named) {
      if (a.i < b.i && /^\s*(-|–|to)\s*$/.test(note.slice(a.at + a.id.length, b.at))) o.visits.slice(a.i, b.i).forEach((v) => at.add(v.id));
    }
  }
  const days = (result?.visits ?? []).filter((e) => at.has(e.visit) && e.status !== "cancelled" && e.status !== "not_applicable")
    .map((e) => (e.date || e.earliest || e.latest || "").slice(0, 10)).filter(Boolean);
  if (new Set(days).size > 1) return { kind: "visits", days: [...new Set(days)].sort() };
  const stage = o.visits.find((v) => v.id === input.stage);
  return { kind: !stage || (again && !/^asked at \S+$/i.test(note.trim()) ) || at.size > 1 || repeats(stage.note) ? "open" : "once", days: [] };
}

/** The first warning the template put on a visit (a date entered outside its window or out of order, a window that
 * closed with nothing entered): marked "⚠ " in its note. */
export function warningOf(e: Pick<BEntry, "because">): string | null {
  const w = (e.because || "").split(/;\s*/).find((x) => x.trim().startsWith("⚠"));
  return w ? w.trim().replace(/^⚠\s*/, "").replace(/^[A-Z]\w*:\s*/, "") : null;
}

/** Where in the protocol something was read: "p. 12" or "p. 12, 14, 31 +2" (sorted, no repeats); "" when unknown. */
export function pagesText(pages: number[] | null | undefined, max = 3): string {
  const list = [...new Set((pages || []).filter((n) => Number.isFinite(n) && n > 0))].sort((a, b) => a - b);
  if (!list.length) return "";
  return `p. ${list.slice(0, max).join(", ")}${list.length > max ? ` +${list.length - max}` : ""}`;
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
    const done = assessments(o, v.id);
    // A site visit says nothing about its mode; a phone/remote one gets a phone symbol (`remote`); any other mode is named.
    const site = v.mode === "onsite" || !v.mode || /not specified|site|clinic|hospital/i.test(v.mode);
    const meta = [isPhone(v.mode) || site ? "" : capital(v.mode),
      dayText(v)]
      .filter(Boolean).join(" · ");
    const tags: BTag[] = [];
    if (done.length) tags.push({ text: plural(done.length, "assessment"), tone: "green", list: done });
    if (repeats(v.note)) tags.push({ text: "Repeats", tone: "green" });
    const asked = o.decisions.filter((x) => x.at === v.id && x.changes_dates).length;
    if (asked) tags.push({ text: `${asked} decision${asked === 1 ? "" : "s"} here`, tone: "violet" });
    const noDay = !nominal(v);
    sec.rows.push({ key: v.id, visit: v.id, n: 1, day: nominal(v), mon: "", year: null, name: `${v.id} · ${v.name}`, meta,
      why: null, dot: noDay ? "wait" : repeats(v.note) ? "repeat" : isPhone(v.mode) ? "phone" : "site", tags, inputs: askedAt(o, v.id),
      pages: v.pages || [], remote: isPhone(v.mode) });
  }
  for (const sec of sections) {
    const visits = sec.rows.filter((r) => r.visit);
    const dated = visits.filter((r) => r.day);
    const [first, last] = [dated[0]?.day ?? "", dated[dated.length - 1]?.day ?? ""];
    const span = dated.length < 2 || first === last ? first
      : `${first.replace(/^(Day -?\d+) to .*/, "$1")} – ${last.replace(/^Day -?\d+ to /, "Day ")}`;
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

// Which events of a protocol end the patient's schedule, read from what the brief says each one does. Before 2026-12-27
// any "end" counted, also inside "suspend", "extend" or "depending on".
const WHO = "(all|the|any|their|his|her|subject|participant|patient|study|future|further|scheduled|remaining|ordinary|routine|dosing|treatment and|and)";
const DRUG = "(?! (drug|medication|treatment|agent|dos))";

const ENDS = [
  `\\b(leaves?|left|removed from|withdrawn from|withdraws? from|discontinued from|exits?) (the )?(study|trial|pms)\\b${DRUG}`,
  `\\bremoved? (the )?(patient|subject|participant)s? from (the )?(study|trial)\\b${DRUG}`,
  `\\b(end|stop|discontinue|terminate)s?( ${WHO})* (participation|follow-?ups?|visits?|study|trial|schedule)\\b${DRUG}`,
  "\\b(participation|follow-?ups?|visits|study|trial|schedule)( \\([^)]*\\))? (then )?(ends?|stops?|is discontinued|is over|are discontinued)\\b",
  "\\b(patient|subject|participant)s?( is| are)?( considered)? (withdrawn|a drop-?out)\\b(?! from (the )?(study )?(drug|medication|treatment))",
  // Later cycle or treatment visits cancelled is a stopped treatment, not the end of the schedule.
  "\\b(every|all|remaining|later|scheduled)\\b(?![^.;]{0,60}\\b(cycles?|treatment|dosing|infusion)\\b)[^.;]{0,60}\\bvisits?\\b[^.;]{0,90}\\bcancelled\\b",
  "(?<!treatment )\\bvisits? (and (contacts?|calls?) )?(not (yet )?(done|attended)|after)\\b[^.;]{0,60}\\b(cancelled|not done|do not happen)\\b",
  "\\bno (further|later|more|study) (study )?(follow-?up |clinic )?(visits?|follow-?up)\\b",
  "^ends?$",
].map((p) => new RegExp(p));

/** Does this effect (all its cases together) end the schedule? */
export function endsSchedule(effect: string): boolean {
  const text = effect.toLowerCase().replace(/\bincl\./g, "incl").trim();
  return ENDS.some((p) => p.test(text));
}

/** "If something happens": each event and what it does to the schedule. */
export function eventRows(o: BOutline): { id: string; name: string; what: string; tag: BTag; pages: number[] }[] {
  return o.events.map((e) => {
    const text = e.effects.map((x) => x.effect).join(" ").toLowerCase();
    const tag: BTag = endsSchedule(text) ? { text: "Ends schedule", tone: "red" }
      : /add|extra|new visit|unscheduled/.test(text) ? { text: "Adds visits", tone: "green" }
      : e.changes_dates ? { text: "Changes dates", tone: "amber" } : { text: "Dates unchanged", tone: "grey" };
    return { id: e.id, name: plain(e.name, 50), what: plain(e.effects[0]?.effect || e.trigger, 90), tag, pages: e.pages || [] };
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

/** "2 of 5 visits done"; cancelled visits are said apart, never counted as visits still to do. */
export function doneText({ done, total, cancelled }: { done: number; total: number; cancelled: number }): string {
  const text = cancelled && done === total ? `${done} visit${done === 1 ? "" : "s"} done` : `${done} of ${total} visits done`;
  return cancelled ? `${text}, ${cancelled} cancelled` : text;
}

/** One patient's schedule (dates from the server's template) in the same sections, with the next visit highlighted,
 * overdue in red, waiting ones dashed, cancelled struck through, and the inputs asked at each visit after it. `answers` are
 * the answers already given: those questions are not counted as still to answer. */
export function patientSections(o: BOutline, result: BResult, answers: Record<string, readonly unknown[]> = {}): { sections: BSection[]; next: BRow | null; done: number; total: number; cancelled: number } {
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
      : overdue ? "Overdue" : !iso ? "Waiting" : "", win]
      .filter(Boolean).join(" · ");
    const tags: BTag[] = [];
    const tests = e.tests ?? e.activities ?? [];
    if (tests.length) tags.push({ text: plural(tests.length, "assessment"), tone: "green", list: tests });
    const notAsked = result.notAsked || [];
    const moved = result.askedAt || {};
    const qs = (e.n ?? 1) === 1 && e.status !== "done" && e.status !== "cancelled" ? askedAt(o, e.visit, notAsked, moved).filter((i) => !answers[i.id]?.length).length : 0;
    if (qs) tags.push({ text: `${qs} to answer`, tone: "amber" });
    // Protocol rules stay on the row (events offered at a visit come from them) but are not shown to site staff.
    const conds = e.conditions || [];
    const warning = e.status === "cancelled" ? null : warningOf(e);
    if (warning) tags.unshift({ text: "Check date", tone: "red" });
    if (e.status === "cancelled") tags.length = 0;
    const row: BRow = { key: `${e.visit}#${e.n ?? 1}`, visit: e.visit, n: e.n ?? 1, day: d ? String(+d) : "?",
      mon: m ? MONTHS[+m - 1] : "", year: y && y !== asOf.slice(0, 4) ? y : null,
      name: (e.name || v?.name || e.visit) + ((e.n ?? 1) > 1 ? ` (${e.n})` : ""), meta, plain: e.plain, remote: isPhone(v?.mode || ""),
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
  const cancelled = live.filter((e) => e.status === "cancelled").length;
  return { sections, next, done: live.filter((e) => e.status === "done").length, total: live.length - cancelled, cancelled };
}

/** Whether the patient's participation is over (not eligible, screen failure, withdrawal...): it has ended on or
 * before the schedule's day. From then on nothing new is asked; only answers already entered stay, so a wrong one
 * (e.g. "not eligible" by mistake) can still be changed. An ending dated later (a planned termination) asks as usual. */
export function participationOver(result: Pick<BResult, "asOf" | "ended">): boolean {
  const end = result.ended?.date;
  return !!result.ended && (!end || end.slice(0, 10) <= result.asOf);
}

/** Inputs asked at enrolment or at any time (not at one visit): shown above the timeline. */
/** Is this date question of an event the day the event happened (so it is saved as that day, not asked)? Only when
 * its id is the event's own date (`e8_date`, the brief's convention) or it is the event's only date question.
 * Any other date (a resume or recovery date) is a different day and is asked (2026-12-16: a dose hold's resume date
 * was saved as the day of the hold, so every later dose came out too early). */
export function isEventDay(o: BOutline, eventId: string, inputId: string): boolean {
  if (inputId === `${eventId.toLowerCase()}_date`) return true;
  const ev = o.events.find((e) => e.id === eventId);
  const dates = (ev?.inputs ?? []).filter((k) => o.inputs.find((i) => i.id === k)?.type === "date");
  return dates.length === 1 && dates[0] === inputId;
}

export type PendingDate = { input: BInput; event: string; eventName: string; eventDate: string };

/** Event date questions still to enter: for the latest logged occurrence of each event, every date question that is
 * not the event's day and has no answer dated on or after that occurrence. An earlier answer belongs to an earlier
 * occurrence, so it never counts for this one. */
export function pendingEventDates(o: BOutline, inputs: Readonly<Record<string, readonly { value: unknown; date: string }[]>>): PendingDate[] {
  const out: PendingDate[] = [];
  for (const ev of o.events) {
    const logged = (inputs[ev.id] ?? []).map((e) => String(e.value).slice(0, 10)).sort();
    const last = logged[logged.length - 1];
    if (!last) continue;
    for (const k of ev.inputs ?? []) {
      const input = o.inputs.find((i) => i.id === k);
      if (!input || input.type !== "date" || isEventDay(o, ev.id, k)) continue;
      if ((inputs[k] ?? []).some((e) => (e.date || "") >= last)) continue;
      out.push({ input, event: ev.id, eventName: ev.name, eventDate: last });
    }
  }
  return out;
}

/** Dates the schedule is waiting for that belong to no visit (e.g. the baseline date): each with how many visits have no
 * date until it is entered. Shown at the top, because every one of those visits says it is waiting for it. */
export function neededDates(o: BOutline, general: readonly BInput[], pending: BResult["pending"],
  inputs: Readonly<Record<string, readonly unknown[]>>): { input: BInput; visits: number }[] {
  return general.flatMap((input) => {
    const wanted = input.type === "date" && !inputs[input.id]?.length ? pending?.find((p) => p.input === input.id) : undefined;
    const visits = o.visits.filter((v) => wanted?.neededFor?.includes(v.id)).length;
    return visits ? [{ input, visits }] : [];
  });
}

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
