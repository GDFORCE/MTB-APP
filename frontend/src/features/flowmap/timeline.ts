// The follower's result laid out the way kit's patient timeline shows a schedule (PatientTimeline / patientSections):
// rows in date order, grouped into sections, each with a dot, a day/month, a name, one line of detail and tags.
// Nothing here works out a date: every date comes from the backend follower. This file only words and orders them.
import type { PDot, PTone } from "../kit/patientSections";
import type { FollowResult, Graph, Occurrence, StepRequirement, VisitActivity } from "./types";

export type FlowTag = { text: string; tone: PTone };
export type FlowHold = FollowResult["holds"][number];
export type FlowRow = {
  key: string; kind: "visit" | "event" | "cancelled"; date: string | null; day: string; mon: string; year: string | null;
  name: string; meta: string; why: string | null; dot: PDot; tags: FlowTag[];
  occurrence?: Occurrence; hold?: FlowHold; quote?: { page?: number | null; quote?: string | null } | null;
};
export type FlowSection = { key: string; label: string; range: string; rows: FlowRow[] };
export type FlowBanner = {
  tone: "red" | "amber" | "violet" | "green"; title: string; text?: string; action?: "questions";
};
export type FlowTimelineData = {
  sections: FlowSection[]; next: FlowRow | null; done: number; total: number; overdue: number;
  banners: FlowBanner[]; heading: string; sub: string;
};

const MONTHS = ["Jan", "Feb", "Mar", "Apr", "May", "Jun", "Jul", "Aug", "Sep", "Oct", "Nov", "Dec"];
const datePart = (s?: string | null) => (s ? s.slice(0, 10) : null);
const timePart = (s?: string | null) => (s && s.length > 15 && s[10] === "T" ? s.slice(11, 16) : null);
const parts = (iso: string) => { const [y, m, d] = iso.slice(0, 10).split("-"); return { y, m: MONTHS[+m - 1], d }; };

/** "2026-03-18" → "18 Mar"; a date with a time keeps the time: "12 Feb, 09:30". */
export function short(value: string): string {
  const p = parts(value);
  const t = timePart(value);
  return `${+p.d} ${p.m}${t ? `, ${t}` : ""}`;
}
const monthYear = (iso: string) => { const p = parts(iso); return `${p.m} ${p.y}`; };
const plural = (n: number, one: string, many = `${one}s`) => `${n} ${n === 1 ? one : many}`;
const capital = (s: string) => (s ? s[0].toUpperCase() + s.slice(1) : s);

/** The map's own names keyed by id ("tox_assessment" → "Toxicity grade at reassessment"), and the ids that may be
 * replaced inside the follower's sentences: every input and ask, and a step or lane only when its id cannot be an
 * ordinary word (it has an underscore or a digit), so "or treatment stops" keeps the word "treatment". */
export type Names = { label: Record<string, string>; words: string[] };
export function namesOf(graph?: Graph | null): Names {
  const label: Record<string, string> = {};
  const words: string[] = [];
  for (const n of graph?.nodes ?? []) {
    const id = n.id.split(".").slice(1).join(".");
    label[id] = n.label;
    if (/^[A-Za-z]\w*$/.test(id) && (n.type === "input" || n.type === "ask" || /[_\d]/.test(id))) words.push(id);
  }
  return { label, words: words.sort((a, b) => b.length - a.length) };
}

/** What is done at a step's visit (from the protocol's schedule table) and the protocol rules the map links to it,
 * for the sheet a tap opens. Empty when the map has none for this step. */
export function visitWork(graph: Graph | null | undefined, step: string): { activities: VisitActivity[]; requirements: StepRequirement[] } {
  const node = graph?.nodes.find((n) => n.id === `steps.${step}`);
  return { activities: node?.activities ?? [], requirements: node?.requirements ?? [] };
}

/** The follower's sentences with ids replaced by their names and ISO dates by short dates. */
export function plain(text: string, names: Names): string {
  const out = text.replace(/\d{4}-\d{2}-\d{2}(T\d{2}:\d{2}(:\d{2})?([+-]\d{2}:\d{2}|Z)?)?/g, (m) => short(m));
  if (!names.words.length) return out;
  const re = new RegExp(`\\b(${names.words.join("|")})\\b`, "g");
  return out.replace(re, (id: string, _g: string, at: number) => {
    const name = names.label[id];
    return at === 0 ? name : name.charAt(0).toLowerCase() + name.slice(1);
  });
}

const DOT: Record<string, PDot> = {
  done: "done", passed: "done", upcoming: "todo", due: "todo", overdue: "overdue", missed: "overdue",
  not_done: "overdue", blocked: "overdue", conflict: "overdue", failed: "overdue", waiting: "wait", on_hold: "wait",
  cancelled: "struck", substituted: "struck", not_applicable: "struck", inactive: "struck",
};
const STATUS_TAG: Record<string, FlowTag> = {
  due: { text: "Due now", tone: "green" }, overdue: { text: "Overdue", tone: "red" }, missed: { text: "Missed", tone: "red" },
  not_done: { text: "Not done", tone: "red" }, blocked: { text: "Blocked by a check", tone: "red" },
  conflict: { text: "Conflict", tone: "red" }, failed: { text: "Check failed", tone: "red" },
  waiting: { text: "Waiting", tone: "amber" }, on_hold: { text: "On hold", tone: "amber" },
  cancelled: { text: "Cancelled", tone: "red" }, substituted: { text: "Replaced", tone: "grey" },
  not_applicable: { text: "Not applicable", tone: "grey" }, inactive: { text: "Not started", tone: "grey" },
};
const GONE = new Set(["cancelled", "substituted", "not_applicable", "inactive"]);
const OPEN = new Set(["upcoming", "due"]);

/** "c3" → "Cycle 3", "ep2" → "Episode 2", "2" → "No. 2" when the step happens more than once. */
export function occurrenceLabel(o: Occurrence, count: number): string {
  const suffix = o.key.split("#")[1] ?? "";
  let m = /^c(\d+)$/.exec(suffix);
  if (m) return `Cycle ${m[1]}`;
  m = /^ep(\d+)$/.exec(suffix);
  if (m) return `Episode ${m[1]}`;
  m = /^(\d+)$/.exec(suffix);
  return m && count > 1 ? `No. ${m[1]}` : "";
}

export function windowLine(o: Occurrence): string {
  if (o.allowed?.length) return `Allowed ${o.allowed.map(([a, b]) => (a === b ? short(a) : `${short(a)} – ${short(b)}`)).join("; ")}`;
  if (o.windowPending) return "Window not stated in the protocol";
  if (o.earliest && o.latest && o.earliest !== o.latest) {
    if (timePart(o.target) && o.target === o.latest) return `Due by ${short(o.latest)}`;
    return `Window ${short(o.earliest)} – ${short(o.latest)}`;
  }
  if (o.earliest && o.earliest === o.latest) return timePart(o.target) ? `At ${short(o.target!)}` : "Exact day";
  return "";
}

type Draft = Omit<FlowRow, "year"> & { year: string | null; lane: string | null; order: number };

function occurrenceRow(o: Occurrence, names: Names, count: number, previousDose?: string): Draft {
  const when = o.actual ?? o.target;
  const date = datePart(when);
  const meta: string[] = [occurrenceLabel(o, count)];
  if (o.actual) {
    meta.push(`Done ${short(o.actual)}`);
    if (o.target && datePart(o.target) !== datePart(o.actual))
      meta.push(timePart(o.target) ? `due by ${short(o.target)}` : `planned ${short(o.target)}`);
  } else if (!o.target) meta.push("No date yet");
  else if (GONE.has(o.status)) meta.push(`Was planned ${short(o.target)}`);
  else meta.push(windowLine(o));
  if (o.booked) meta.push(`Booked ${short(o.booked)}`);
  const waits = (o.status === "on_hold" || o.status === "waiting" || !o.target) && o.needs?.length;
  const why = waits ? plain(`Waits for ${o.needs!.join(", ")}`, names)
    : o.because?.length ? capital(plain(o.because[0].effect, names)) : null;
  const tags: FlowTag[] = [];
  if (STATUS_TAG[o.status]) tags.push(STATUS_TAG[o.status]);
  if (o.dose) tags.push(previousDose && previousDose !== o.dose ? { text: `Dose now ${o.dose}`, tone: "amber" } : { text: o.dose, tone: "grey" });
  if (o.projected && !o.actual) tags.push({ text: "Projected", tone: "grey" });
  if (o.warnings?.length) tags.push({ text: "Check needed", tone: "red" });
  if (o.toConfirm?.length) tags.push({ text: "New rule to confirm", tone: "violet" });
  return {
    key: o.key, kind: GONE.has(o.status) && o.status !== "not_applicable" ? "cancelled" : "visit", date,
    day: date ? parts(date).d : "—", mon: date ? parts(date).m : "", year: null,
    name: o.name ?? names.label[o.step] ?? o.step, meta: meta.filter(Boolean).join(" · "), why, dot: DOT[o.status] ?? "todo", tags,
    occurrence: o, lane: o.lane ?? null, order: 0,
  };
}

function holdRow(h: FlowHold, graph: Graph | null | undefined, names: Names): Draft {
  const edge = graph?.edges.find((e) => e.id === `arrows.${h.arrow}`);
  const trigger = edge?.from ? names.label[edge.from.split(".").slice(1).join(".")] : undefined;
  const lane = edge?.to?.startsWith("lanes.") ? edge.to.slice(6) : null;
  const date = datePart(h.from);
  const meta = h.outcome === "resumed" && h.resumed ? `Resumed ${short(h.resumed)}`
    : h.outcome === "exceeded" ? `Not resumed by ${h.deadline ? short(h.deadline) : "the time allowed"}, so it stopped`
    : `Waiting to resume${h.deadline ? `, until ${short(h.deadline)} at the latest` : ""}`;
  const tag: FlowTag = h.outcome === "resumed" ? { text: "Resumed", tone: "green" }
    : h.outcome === "exceeded" ? { text: "Stopped", tone: "red" } : { text: "On hold", tone: "amber" };
  return {
    key: `hold:${h.arrow}:${h.from}`, kind: "event", date, day: date ? parts(date).d : "—", mon: date ? parts(date).m : "",
    year: null, name: trigger ? `Paused after ${trigger.toLowerCase()}` : "Paused", meta,
    why: edge?.label ? capital(plain(edge.label, names)) : null, dot: "event", tags: [tag], hold: h,
    quote: edge?.source ?? null, lane, order: 0,
  };
}

/** The schedule as timeline sections, banners and a heading, in kit's words and order. */
export function flowTimeline(result: FollowResult, graph?: Graph | null): FlowTimelineData {
  const names = namesOf(graph);
  // A branch that does not apply to this participant (another arm, another regimen) is left out: listing it as
  // "Not applicable" under every date buried the participant's own visits (ChemoID: 12 other regimens).
  const shown = result.occurrences.filter((o) => o.status !== "not_applicable");
  const counts = new Map<string, number>();
  for (const o of shown) counts.set(o.step, (counts.get(o.step) ?? 0) + 1);
  const lastDose = new Map<string, string>();
  const drafts: Draft[] = [];
  for (const o of shown) {
    drafts.push(occurrenceRow(o, names, counts.get(o.step) ?? 1, lastDose.get(o.step)));
    if (o.dose && !GONE.has(o.status)) lastDose.set(o.step, o.dose);
  }
  for (const h of result.holds) drafts.push(holdRow(h, graph, names));
  drafts.forEach((d, i) => { d.order = i; });

  // Dated rows in date order (a time sorts within its day), then the undated ones in the follower's order.
  const when = (d: Draft) => d.occurrence?.actual ?? d.occurrence?.target ?? d.hold?.from ?? "";
  const ordered = [...drafts].sort((a, b) => {
    if (a.date && b.date) return a.date !== b.date ? (a.date < b.date ? -1 : 1) : when(a) !== when(b) ? (when(a) < when(b) ? -1 : 1) : a.order - b.order;
    if (a.date) return -1;
    if (b.date) return 1;
    return a.order - b.order;
  });

  const next = ordered.find((d) => d.date && d.occurrence && OPEN.has(d.occurrence.status)) ?? null;
  if (next) next.dot = "next";

  const laneName = (id: string | null) => (id ? names.label[id] ?? id : "Events and tasks");
  let lane = ordered.find((d) => d.lane)?.lane ?? null;
  let lastYear: string | null = null;
  const groups: { label: string; rows: Draft[] }[] = [];
  for (const d of ordered) {
    if (d.lane) lane = d.lane; // a row with no lane of its own (an event, a task it added) stays in the current section
    if (d.date) {
      const y = parts(d.date).y;
      if (y !== lastYear) { d.year = y; lastYear = y; }
    }
    const label = d.date ? laneName(lane) : "Dates still to come";
    const last = groups[groups.length - 1];
    if (last?.label === label) last.rows.push(d); else groups.push({ label, rows: [d] });
  }
  const sections: FlowSection[] = groups.map((g, gi) => {
    const items = g.rows.filter((r) => r.occurrence && r.kind !== "cancelled");
    const done = items.filter((r) => r.dot === "done").length;
    const dated = g.rows.filter((r) => r.date);
    const first = dated[0]?.date, last = dated[dated.length - 1]?.date;
    const span = !first ? "Waits for a date" : monthYear(first) === monthYear(last!) ? monthYear(first) : `${monthYear(first)} – ${monthYear(last!)}`;
    const count = items.length ? (done === items.length ? `all ${done} done` : done ? `${done}/${items.length} done` : `${items.length} planned`) : "";
    return {
      key: `${g.label}-${gi}`, label: g.label, range: [span, count].filter(Boolean).join(" · "),
      rows: g.rows.map(({ lane: _l, order: _o, ...r }) => r),
    };
  });

  const live = result.occurrences.filter((o) => !GONE.has(o.status));
  const done = live.filter((o) => o.status === "done").length;
  const overdue = live.filter((o) => o.status === "overdue").length;
  const banners: FlowBanner[] = [];
  for (const h of result.holds) {
    if (h.outcome === "waiting") {
      const held = result.occurrences.filter((o) => o.status === "on_hold");
      const needs = held.find((o) => o.needs?.length)?.needs;
      banners.push({ tone: "amber", title: `${plural(held.length, "planned item")} on hold.`,
        text: needs ? plain(`${held.length === 1 ? "It waits" : "They wait"} for ${needs.join(", ")}.`, names) : undefined });
    } else if (h.outcome === "exceeded") {
      const gone = result.occurrences.filter((o) => o.status === "cancelled").length;
      banners.push({ tone: "red", title: `Not resumed by ${h.deadline ? short(h.deadline) : "the time allowed"}.`,
        text: gone ? `${plural(gone, "planned item")} cancelled.` : "Later items were cancelled." });
    }
  }
  if (overdue) banners.push({ tone: "red", title: `${plural(overdue, "item")} ${overdue === 1 ? "is" : "are"} overdue.`, text: "Their window has closed." });
  for (const w of [...new Set(result.occurrences.flatMap((o) => o.warnings ?? []))])
    banners.push({ tone: "amber", title: "Check:", text: plain(w, names) });
  if (result.clarifications.length)
    banners.push({ tone: "violet", title: `${plural(result.clarifications.length, "question")} for the study team.`,
      text: "A date could not be worked out.", action: "questions" });
  if (result.pendingApprovals.length)
    banners.push({ tone: "violet", title: `${plural(result.pendingApprovals.length, "change")} ${result.pendingApprovals.length === 1 ? "waits" : "wait"} for approval.`,
      text: result.pendingApprovals[0].text ?? undefined });
  const toConfirm = new Set(result.occurrences.flatMap((o) => o.toConfirm ?? []));
  if (toConfirm.size)
    banners.push({ tone: "violet", title: `${plural(toConfirm.size, "new rule")} to confirm.`, text: "Open the item it changed." });
  const open = result.reviewerQuestions.filter((q) => q.affectsThisSchedule).length;
  if (open)
    banners.push({ tone: "violet", title: `${plural(open, "open question")} about this protocol.`,
      text: "Some dates may change once answered.", action: "questions" });

  const holding = result.holds.find((h) => h.outcome === "waiting");
  const heading = holding ? `On hold since ${holding.from ? short(holding.from) : "an event"}`
    : next ? (next.occurrence?.status === "due" ? `Due now: ${next.name}` : `Next: ${next.name} on ${short(next.date!)}`)
    : overdue ? `${plural(overdue, "item")} overdue`
    : live.length && done === live.length ? "Everything done" : "Nothing dated yet";
  return { sections, next, done, total: live.length, overdue, banners, heading, sub: `${done} of ${live.length} done` };
}
