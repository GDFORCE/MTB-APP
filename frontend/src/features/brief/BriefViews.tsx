// The protocol brief's screens' building blocks (Add Trial and the trial's brief screen): the reviewer's multiple-choice
// questions with both protocol quotes, and what was read by section (visits, what the site enters, events, decisions,
// answers). The report, the checks and the cost are never shown (owner, 2026-12-28).
import React, { useState } from "react";
import { Pressable, StyleSheet, Text, TextInput, View } from "react-native";
import { Info } from "lucide-react-native";
import { fonts } from "@/src/theme/tokens";
import { FlowButton, FlowSheet, flowStyles as f } from "@/src/features/common/FlowScreen";
import { FOCUS as G } from "@/src/features/common/focus";
import { Chip, s, SectionHead } from "@/src/features/common/forms";
import type { BriefAnswer, BriefQuestion, BriefView, VisitWords } from "./api";
import { ProtocolPage, type PagesOf } from "./ProtocolPage";
import { sideText, type Source } from "./protocolWords";
import { BriefTimeline, CardGroup, EventsList, InputCard, Legend } from "./BriefTimeline";
import { eventRows, generalInputs, plainName, protocolSections, testName, type BOutline } from "./timeline";

/** The review payload in the timeline's shape. */
export function outlineOf(view: BriefView): BOutline {
  return {
    periods: view.periods, decisions: view.decisions, inputs: view.inputs,
    visits: view.visits.map((v) => ({ ...v })),
    events: view.events.map((e) => ({ id: e.id, name: e.name, trigger: e.trigger, changes_dates: e.changes_dates, effects: e.effects,
      pages: e.pages || [] })),
    activities: view.activities.map((a) => ({ activity: a.activity, variant: a.variant, visits: a.visits, condition: a.condition })),
  };
}

/** The protocol as the design's timeline: phases, visits with their timing, decisions where they are asked, the
 * inputs asked at each visit as cards after it, then what can happen at any time. Read-only. */
export function ProtocolSchedule({ view }: { view: BriefView }) {
  const o = outlineOf(view);
  const general = generalInputs(o);
  return <View>
    <Legend />
    <BriefTimeline sections={protocolSections(o)}
      after={(row) => row.inputs.length ? <CardGroup keyName={row.key}>{row.inputs.map((i) => <InputCard key={i.id} input={i} />)}</CardGroup> : null} />
    {general.length > 0 && <View style={{ paddingTop: 24 }}>
      <SectionHead title="Entered at enrolment or whenever it happens" right={`${general.length}`} />
      {general.map((i) => <InputCard key={i.id} input={i} inset={false} />)}
    </View>}
    <EventsList events={eventRows(o)} />
  </View>;
}

const words = (id: string) => id.replace(/_/g, " ").replace(/\b(day|week|month|visit|cycle)(\d)/gi, "$1 $2");
const TYPE_TEXT: Record<string, string> = { date: "Date", bool: "Yes / no", choice: "Choice", number: "Number", text: "Text", map: "Per visit" };

export function dayText(v: BriefView["visits"][number]): string {
  const day = v.day != null ? `Day ${v.day}` : v.day_from != null ? `Day ${v.day_from} to ${v.day_to}` : "No fixed day";
  const week = v.week ? `Week ${v.week} · ` : "";
  return week + day;
}

export function windowText(v: BriefView["visits"][number]): string {
  if (v.window_before == null && v.window_after == null) return "No window";
  if (v.window_before === v.window_after) return `±${v.window_before} days`;
  return `−${v.window_before ?? 0} / +${v.window_after ?? 0} days`;
}

/** The reviewer's questions: pick an option (the first is recommended) or type an answer; both quotes are shown. */
export function BriefQuestions({ questions, answers, onAnswers }: {
  questions: BriefQuestion[]; answers: Record<string, BriefAnswer>;
  /** Without it the answers are only shown: they are in the schedule already. */
  onAnswers?: (a: Record<string, BriefAnswer>) => void;
}) {
  const [typing, setTyping] = useState<Record<string, boolean>>(() => Object.fromEntries(Object.entries(answers).filter(([, a]) => a.text?.trim()).map(([id]) => [id, true])));
  const locked = !onAnswers;
  const set = (id: string, a: BriefAnswer) => onAnswers?.({ ...answers, [id]: a });
  return <View>
    {questions.map((q, n) => {
      const a = answers[q.id];
      return <View key={q.id} style={s.card} testID={`brief-question-${q.id}`}>
        <Text style={s.meta}>{`Question ${n + 1} of ${questions.length} · ${q.id}`}</Text>
        <Text style={[s.title, { fontSize: 16, lineHeight: 22 }]}>{q.question}</Text>
        {[q.side_a, q.side_b].map((side, i) => side && <View key={i} style={{ gap: 2, marginTop: 4 }}>
          <Text style={s.label}>{`${i ? "Other place" : "The protocol"} (p${side.pages.join(", p")})`}</Text>
          <Text style={[s.meta, { fontStyle: "italic" }]} numberOfLines={8}>{`“${side.protocol_text}”`}</Text>
        </View>)}
        <View style={{ gap: 8, marginTop: 8 }}>
          {q.options.map((o) => {
            const on = a?.option === o.index && !typing[q.id];
            return <Pressable key={o.index} disabled={locked} accessibilityRole="radio" accessibilityState={{ selected: on, disabled: locked }}
              testID={`brief-option-${q.id}-${o.index}`}
              onPress={() => { setTyping((t) => ({ ...t, [q.id]: false })); set(q.id, { option: o.index }); }}
              style={[s.card, { marginTop: 0, borderColor: on ? G.accent : G.line, borderWidth: on ? 2 : 1 }]}>
              <Text style={[s.title, { fontSize: 14 }]}>{o.text}</Text>
              {o.recommended && <Text style={[s.meta, { color: G.accent }]}>Recommended</Text>}
            </Pressable>;
          })}
          {(!locked || typing[q.id]) && <Chip label={locked ? "Your own answer" : typing[q.id] ? "Typing my own answer" : "Type my own answer"} on={!!typing[q.id]}
            onPress={() => { if (locked) return; setTyping((t) => ({ ...t, [q.id]: true })); set(q.id, { text: a?.text ?? "" }); }} />}
          {typing[q.id] && <TextInput testID={`brief-text-${q.id}`} value={a?.text ?? ""} multiline editable={!locked}
            onChangeText={(text) => set(q.id, { text })} placeholder="What should the schedule do?"
            placeholderTextColor={G.muted} style={[s.input, { minHeight: 70, textAlignVertical: "top" }]} />}
        </View>
      </View>;
    })}
  </View>;
}

export function answeredCount(questions: BriefQuestion[], answers: Record<string, BriefAnswer>): number {
  return questions.filter((q) => answers[q.id]?.option != null || !!answers[q.id]?.text?.trim()).length;
}

/** The protocol was read, but the schedule itself was never written. `onFinish` (paid, so only ever on a press) is for who
 * may do it; everybody else reads that the trial cannot take patients yet. */
export function UnfinishedSchedule({ onFinish, busy, failed }: { onFinish?: () => void; busy?: boolean; failed?: boolean }) {
  return <View testID="schedule-unfinished" style={d.unfinished}>
    <Text style={d.unfinishedText}>{onFinish ? "The schedule is not finished yet." : "This schedule is not ready yet. No patients can be added."}</Text>
    {onFinish && failed && !busy && <Text testID="schedule-finish-failed" style={f.error}>The schedule could not be finished. Try again.</Text>}
    {onFinish && <FlowButton testID="schedule-finish" label="Finish the schedule" loading={busy} onPress={onFinish} />}
  </View>;
}

type Tab = "visits" | "inputs" | "events" | "decisions" | "answers";

/** Everything else that was read, section by section (opened from the schedule's "Review" / "Read" links). */
function BriefDetails({ view, initial, words: simple }: { view: BriefView; initial: Tab; words?: VisitWords }) {
  const [tab, setTab] = useState<Tab>(initial);
  const acts = (vid: string) => view.activities.filter((a) => a.visits.includes(vid)).map(testName);
  const answered = view.conflicts.filter((c) => c.needs_human);
  const named = (id: string) => view.visits.find((v) => v.id === id)?.name || words(id);
  const what = (id: string) => view.events.find((e) => e.id === id)?.name || view.decisions.find((x) => x.id === id)?.what || "";
  const tabs: [Tab, string][] = [["visits", `Visits · ${view.visits.length}`],
    ["inputs", `What the site enters · ${view.inputs.length}`], ["events", `Events · ${view.events.length}`],
    ["decisions", `Decisions · ${view.decisions.length}`], ["answers", `Answers · ${answered.length}`]];
  return <View>
    <View style={[f.chips, { marginTop: 4 }]} accessibilityRole="tablist">
      {tabs.map(([id, label]) => <Pressable key={id} testID={`brief-tab-${id}`} accessibilityRole="tab"
        accessibilityState={{ selected: tab === id }} onPress={() => setTab(id)} style={[f.chip, tab === id && f.chipOn]}>
        <Text style={[f.chipText, tab === id && f.chipTextOn]}>{label}</Text>
      </Pressable>)}
    </View>

    {tab === "visits" && view.visits.map((v) => <View key={v.id} style={s.card} testID={`brief-visit-${v.id}`}>
      <View style={{ flexDirection: "row", justifyContent: "space-between", gap: 8 }}>
        <Text style={[s.title, { flex: 1 }]}>{v.name}</Text>
        <Text style={s.lineValue}>{dayText(v)}</Text>
      </View>
      <Text style={s.meta}>{`${windowText(v)} · ${v.mode}${v.pages.length ? ` · p${v.pages.join(", p")}` : ""}`}</Text>
      {acts(v.id).length > 0 && <Text style={s.meta}>{acts(v.id).join(" · ")}</Text>}
      {!!v.note && <Text style={[s.meta, { color: G.ink }]}>{v.note}</Text>}
      {!!simple?.[v.id]?.name && <Text style={s.meta}>{`Patient sees: ${simple[v.id].name}`}</Text>}
    </View>)}

    {tab === "inputs" && <View>
      <Text style={[f.hint, { marginTop: 12 }]}>
        What site staff enter for each patient. Every date is worked out from these, the visits that took place and the
        events recorded.
      </Text>
      {view.inputs.map((i) => <View key={i.id} style={s.card} testID={`brief-input-${i.id}`}>
        <View style={{ flexDirection: "row", justifyContent: "space-between", gap: 8 }}>
          <Text style={[s.title, { flex: 1 }]}>{plainName(i.id)}</Text>
          <Text style={s.lineValue}>{TYPE_TEXT[i.type] ?? i.type}</Text>
        </View>
        <Text style={s.meta}>{`Entered ${i.stage === "initial" ? "at enrolment" : i.stage === "any" ? "whenever it happens"
          : i.stage === "ongoing" ? "as it happens" : `at ${named(i.stage)}`}${i.triggers.map(what).filter(Boolean).map((x) => ` · ${x}`).join("")}`}</Text>
        {!!i.choices?.length && <View style={s.row}>{i.choices.map((c) => <Chip key={c} label={plainName(c)} on={false} />)}</View>}
        {!!i.note && <Text style={[s.meta, { color: G.ink }]}>{i.note}</Text>}
      </View>)}
    </View>}

    {tab === "events" && view.events.map((e) => <View key={e.id} style={s.card}>
      <Text style={s.title}>{e.name}</Text>
      <Text style={s.meta}>{`${e.trigger}${e.pages.length ? ` (p${e.pages.join(", p")})` : ""}`}</Text>
      <Text style={[s.meta, { color: e.changes_dates ? G.amberText : G.muted }]}>{e.changes_dates ? "Changes dates" : "Does not change dates"}</Text>
      {e.effects.map((x) => <Text key={x.case} style={[s.meta, { color: G.ink }]}>{`${x.case === "default" ? "" : `${plainName(x.case)}: `}${x.effect}`}</Text>)}
    </View>)}

    {tab === "decisions" && view.decisions.map((d) => <View key={d.id} style={s.card}>
      <Text style={s.title}>{d.what}</Text>
      <Text style={s.meta}>{`Asked ${d.at === "any" ? "whenever it comes up" : `at ${named(d.at)}`} · ${d.values.map(words).join(" / ")} · ${d.changes_dates ? "changes dates" : "does not change dates"}`}</Text>
      <Text style={[s.meta, { color: G.ink }]}>{d.effect}</Text>
    </View>)}

    {tab === "answers" && (answered.length ? answered.map((c) => <View key={c.id} style={s.card}>
      <Text style={s.title}>{c.question}</Text>
      <Text style={[s.meta, { color: G.ink }]}>{c.answer ? `Decided: ${c.answer}` : `Assumed: ${c.assumption}`}</Text>
    </View>) : <Text style={[f.hint, { marginTop: 12 }]}>The protocol left no question open.</Text>)}
    {tab === "answers" && !!view.differences?.length && <View style={{ marginTop: 18 }} testID="protocol-differences">
      <Text style={s.label}>{`DIFFERENCES IN THE PROTOCOL · ${view.differences.length}`}</Text>
      {view.differences.map((x) => <View key={x.id} style={s.card} testID={`difference-${x.id}`}>
        <Text style={s.title}>{x.title}</Text>
        {x.sides.map((side, i) => <Text key={i} style={s.meta}>{sideText(side)}</Text>)}
        {!!x.used && <Text style={[s.meta, { color: G.ink, fontFamily: fonts.semibold }]}>{`We used: ${x.used}`}</Text>}
      </View>)}
    </View>}

  </View>;
}

// ---- The "Visit schedule designs" schedule screen (Add Trial step 5 and the saved trial's schedule) ----

/** How far the schedule reaches: the latest visit day (or the protocol's stated duration), in plain words. */
export function spanText(view: BriefView): string {
  let last = 0;
  for (const v of view.visits) {
    const wk = v.week != null && /^-?\d+(\.\d+)?$/.test(String(v.week).trim()) ? Number(v.week) * 7 : null;
    const d = v.day_to ?? v.day ?? v.day_from ?? wk;
    if (d != null && d > last) last = d;
  }
  const stated = (view.protocol.max_duration_weeks ?? 0) * 7;
  if (stated > last) last = stated;
  if (last <= 0) return "";
  if (last < 60) return `${last} day${last === 1 ? "" : "s"}`;
  if (last < 728) { const w = Math.round(last / 7); return `${w} weeks`; }
  const y = Math.round(last / 365.25);
  return `${y} year${y === 1 ? "" : "s"}`;
}

/** The visit the schedule counts from ("Day 1"), by name. */
export function anchorText(view: BriefView): string {
  const id = view.timeConvention?.anchor_visit;
  const v = view.visits.find((x) => x.id === id);
  return v ? `${v.id} · ${v.name}` : id || "";
}

/** The anchor visit in words for a sentence: "the Index Procedure / Implant", or "each patient's start date". */
export function anchorName(view: BriefView): string {
  const v = view.visits.find((x) => x.id === view.timeConvention?.anchor_visit);
  return v ? `the ${v.name}` : "each patient's start date";
}

export function scheduleHeading(view: BriefView): string {
  const n = view.visits.length, span = spanText(view);
  return `${n} visit${n === 1 ? "" : "s"}${span ? ` over ${span}` : ""}`;
}

/** What is asked for each patient when they are added (enrolment inputs). */
export function askedPerPatient(view: BriefView): string {
  const names = view.inputs.filter((i) => i.stage === "initial").map((i) => words(i.id).replace(/^./, (c) => c.toUpperCase()));
  if (!names.length) return "Start date only";
  return names.length <= 2 ? names.join(", ") : `${names.slice(0, 2).join(", ")}, ${names.length - 2} more`;
}

/** The design's step-5 body: the answers chip, the timeline by phase, "If something happens" and the protocol notes.
 * Everything else that was read opens in a sheet from those links. */
export function BriefSchedule({ view, legend, pagesOf, words, extra }: {
  view: BriefView; legend?: boolean; /** Where its protocol pages are; without it a page number is only text. */ pagesOf?: PagesOf;
  /** Simple names for patients, and the row to write them. */ words?: VisitWords; extra?: React.ReactNode;
}) {
  const [source, setSource] = useState<Source | null>(null);
  const [open, setOpen] = useState<Tab | null>(null);
  const o = outlineOf(view);
  const answers = view.conflicts.filter((c) => c.needs_human).length;
  const notes = view.visits.filter((v) => !!v.note).length;
  const differences = view.differences?.length ?? 0;
  const openPage = pagesOf && ((id: string) => {
    const visit = view.visits.find((v) => v.id === id);
    const from = visit ?? view.events.find((e) => e.id === id);
    if (from) setSource({ id, name: from.name, pages: from.pages || [], visit });
  });
  return <View>
    <View testID="made-by-ai" style={d.ai}>
      <Info size={18} color="#1F5A97" />
      <Text style={d.aiText}>Made by AI from your protocol. Compare it with the protocol before you use it.</Text>
    </View>
    <Pressable accessibilityRole="button" testID="brief-answers" onPress={() => setOpen("answers")} style={d.chip}>
      <Text style={d.chipText}>{`${answers} answer${answers === 1 ? "" : "s"}${differences ? ` · ${differences} difference${differences === 1 ? "" : "s"} in the protocol` : ""}`}</Text>
      <Text style={d.link}>Review</Text>
    </Pressable>
    {extra}
    {legend && <Legend />}
    <BriefTimeline onPage={openPage} sections={protocolSections(o).map((x) => ({ ...x, rows: x.rows.map((r) => ({ ...r, plain: words?.[r.visit ?? ""]?.name })) }))} />
    <EventsList onPage={openPage} events={eventRows(o).filter((e) => e.tag.text !== "Dates unchanged")} compact />
    <Pressable accessibilityRole="button" testID="brief-notes" onPress={() => setOpen("visits")} style={d.notes}>
      <Text style={d.notesText}>{notes ? `${notes} note${notes === 1 ? "" : "s"} from the protocol` : "Details from the protocol"}</Text>
      <Text style={d.link}>Read</Text>
    </Pressable>
    <FlowSheet visible={!!open} title="From the protocol" onClose={() => setOpen(null)}>
      {!!open && <BriefDetails key={open} view={view} initial={open} words={words} />}
    </FlowSheet>
    {!!pagesOf && <ProtocolPage of={pagesOf} view={view} source={source} onClose={() => setSource(null)} />}
  </View>;
}

const d = StyleSheet.create({
  ai: { flexDirection: "row", gap: 10, marginTop: 18, padding: 14, borderRadius: 12, backgroundColor: "#EAF2FB" },
  aiText: { flex: 1, color: "#1F4B7A", fontFamily: fonts.medium, fontSize: 14, lineHeight: 20 },
  chip: { flexDirection: "row", alignItems: "center", gap: 8, paddingVertical: 10, paddingHorizontal: 12, borderRadius: 12, minHeight: 44, marginTop: 18,
    borderWidth: 1, borderColor: G.line },
  chipText: { flex: 1, color: G.ink, fontFamily: fonts.medium, fontSize: 13 },
  unfinished: { marginTop: 18, padding: 16, gap: 12, borderRadius: 14, backgroundColor: G.amberBg },
  unfinishedText: { color: G.ink, fontFamily: fonts.medium, fontSize: 15, lineHeight: 21 },
  link: { color: G.accent, fontFamily: fonts.semibold, fontSize: 13 },
  notes: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", paddingVertical: 14, minHeight: 44 },
  notesText: { color: G.ink, fontFamily: fonts.medium, fontSize: 14 },
});
