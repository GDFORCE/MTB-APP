// The protocol brief's screens' building blocks (Add Trial and the trial's brief screen): the reviewer's multiple-choice
// questions with both protocol quotes, the brief by section (visits, what the site enters, events, decisions, answers,
// report) and the schedule template's writer notes.
import React, { useState } from "react";
import { Pressable, StyleSheet, Text, TextInput, View } from "react-native";
import { AlertTriangle, Check } from "lucide-react-native";
import { fonts } from "@/src/theme/tokens";
import { FlowSheet, flowStyles as f } from "@/src/features/common/FlowScreen";
import { FOCUS as G } from "@/src/features/common/focus";
import { Banner, Chip, s, SectionHead } from "@/src/features/common/forms";
import type { BriefAnswer, BriefQuestion, BriefView, TemplateMetadata } from "./api";
import { BriefTimeline, CardGroup, EventsList, InputCard, Legend } from "./BriefTimeline";
import { eventRows, generalInputs, protocolSections, type BOutline } from "./timeline";

/** The review payload in the timeline's shape. */
export function outlineOf(view: BriefView): BOutline {
  return {
    periods: view.periods, decisions: view.decisions, inputs: view.inputs,
    visits: view.visits.map((v) => ({ ...v })),
    events: view.events.map((e) => ({ id: e.id, name: e.name, trigger: e.trigger, changes_dates: e.changes_dates, effects: e.effects,
      pages: e.pages || [] })),
    activities: view.activities.map((a) => ({ activity: a.activity, variant: a.variant, visits: a.visits })),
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

const words = (id: string) => id.replace(/_/g, " ");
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
  questions: BriefQuestion[]; answers: Record<string, BriefAnswer>; onAnswers: (a: Record<string, BriefAnswer>) => void;
}) {
  const [typing, setTyping] = useState<Record<string, boolean>>({});
  const set = (id: string, a: BriefAnswer) => onAnswers({ ...answers, [id]: a });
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
            return <Pressable key={o.index} accessibilityRole="radio" accessibilityState={{ selected: on }}
              testID={`brief-option-${q.id}-${o.index}`}
              onPress={() => { setTyping((t) => ({ ...t, [q.id]: false })); set(q.id, { option: o.index }); }}
              style={[s.card, { marginTop: 0, borderColor: on ? G.accent : G.line, borderWidth: on ? 2 : 1 }]}>
              <Text style={[s.title, { fontSize: 14 }]}>{o.text}</Text>
              {o.recommended && <Text style={[s.meta, { color: G.accent }]}>Recommended (what the brief assumed)</Text>}
            </Pressable>;
          })}
          <Chip label={typing[q.id] ? "Typing my own answer" : "Type my own answer"} on={!!typing[q.id]}
            onPress={() => { setTyping((t) => ({ ...t, [q.id]: true })); set(q.id, { text: a?.text ?? "" }); }} />
          {typing[q.id] && <TextInput testID={`brief-text-${q.id}`} value={a?.text ?? ""} multiline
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

function TemplateDetails({ template, onRewrite, busy }: { template: TemplateMetadata | null; onRewrite?: () => void; busy?: boolean }) {
  return <View style={s.banners} testID="brief-template-status">
    {!template && <Banner tone="amber" title="Schedule template needed" text="Generate it from the finished protocol brief." />}
    {!!template?.check?.rules?.total && (() => {
      const r = template.check!.rules;
      const shown = (r.atVisits ?? 0) - Object.keys(r.unshown || {}).length;
      const complete = !(r.notActing || []).length && !Object.keys(r.unshown || {}).length;
      return <Banner tone={complete ? "green" : "amber"} title={complete ? "Every protocol rule is implemented" : "Some protocol rules are not implemented yet"}
        text={`${r.acting}/${r.total} rules take effect for an example patient; ${shown}/${r.atVisits} are shown at every visit they concern.`
          + ((r.notActing || []).length ? ` Never taking effect: ${(r.notActing || []).slice(0, 12).join(", ")}${(r.notActing || []).length > 12 ? "…" : ""}.` : "")
          + (complete ? "" : " Regenerate the template to have them written.")} />;
    })()}
    {(template?.check?.rules?.disagreements || []).length > 0 && <Banner tone="amber"
      title={`The template follows the protocol text over the brief in ${template!.check!.rules.disagreements!.length} place(s)`}
      text={template!.check!.rules.disagreements!.map((d) => `${d.item}: the brief says ${String(d.json_says ?? "nothing")}; `
        + `page ${d.page} says "${d.quote}"${d.quote_found === false ? " (NOT found on that page)" : ""} -> uses ${d.used}`).join("\n")} />}
    {(template?.check?.rules?.more || []).length > 0 && <Text style={s.meta}>
      {`${template!.check!.rules.more!.length} item(s) of logic the brief's fields could not hold, to read against the template: `
        + template!.check!.rules.more!.slice(0, 8).map((x) => `${x.id} (${x.what})`).join(", ")
        + (template!.check!.rules.more!.length > 8 ? "…" : "")}</Text>}
    {!!template?.notes && <Text style={s.meta}>{`Writer's notes: ${template.notes}`}</Text>}
    {onRewrite && <Pressable accessibilityRole="button" disabled={busy} onPress={onRewrite}
      testID="brief-template-rewrite" style={[s.button, busy && { opacity: 0.4 }]}>
      <Text style={s.buttonText}>{busy ? "Writing…" : template ? "Regenerate template" : "Generate template"}</Text>
    </Pressable>}
  </View>;
}

type Tab = "overview" | "visits" | "inputs" | "events" | "decisions" | "answers" | "report";
export type DetailTab = Tab;

/** Everything else in the brief, section by section (opened from the schedule's "Review" / "Read" links). */
export function BriefDetails({ view, initial = "overview", onRewrite, rewriting }: {
  view: BriefView; initial?: Tab; onRewrite?: () => void; rewriting?: boolean;
}) {
  const [tab, setTab] = useState<Tab>(initial);
  const acts = (vid: string) => view.activities.filter((a) => a.visits.includes(vid))
    .map((a) => words(a.activity) + (a.variant ? ` (${words(a.variant)})` : ""));
  const answered = view.conflicts.filter((c) => c.needs_human);
  const tabs: [Tab, string][] = [["overview", "Checks"], ["visits", `Visits · ${view.visits.length}`],
    ["inputs", `What the site enters · ${view.inputs.length}`], ["events", `Events · ${view.events.length}`],
    ["decisions", `Decisions · ${view.decisions.length}`], ["answers", `Answers · ${answered.length}`], ["report", "Report"]];
  const tc = view.timeConvention;
  return <View>
    <View style={[f.chips, { marginTop: 4 }]} accessibilityRole="tablist">
      {tabs.map(([id, label]) => <Pressable key={id} testID={`brief-tab-${id}`} accessibilityRole="tab"
        accessibilityState={{ selected: tab === id }} onPress={() => setTab(id)} style={[f.chip, tab === id && f.chipOn]}>
        <Text style={[f.chipText, tab === id && f.chipTextOn]}>{label}</Text>
      </Pressable>)}
    </View>

    {tab === "overview" && <View>
      <TemplateDetails template={view.template} onRewrite={onRewrite} busy={rewriting} />
      {(view.warnings ?? []).map((w) => <View key={w} style={s.banners}><Banner tone="amber" title="Note:" text={w} /></View>)}
      {view.openErrors > 0 && <View style={s.banners}>
        <Banner tone="amber" title={`${view.openErrors} open problem(s) in the brief`} text="See the Report tab." /></View>}
      <SectionHead title="How time works" right={`Anchor: ${tc.anchor_visit}`} />
      <View style={s.card}>
        {[["Day 1", `${tc.anchor_visit} (the anchor visit)`], ["Day 0", tc.day_zero_exists ? "Exists" : "There is no Day 0"],
          ["Week to day", tc.week_to_day], ["Target date", tc.target_date], ["Counted from", words(tc.targets_from)],
          ["Duration", view.protocol.max_duration_weeks ? `${view.protocol.max_duration_weeks} weeks per patient` : "Not stated"]]
          .map(([k, v]) => <View key={k} style={s.line}><Text style={s.lineLabel}>{k}</Text>
            <Text style={[s.lineValue, { flexShrink: 1, textAlign: "right" }]}>{v}</Text></View>)}
      </View>
      <SectionHead title="Periods" right={`${view.periods.length}`} />
      {view.periods.map((p) => <Text key={p.id} style={[s.meta, { marginTop: 4 }]}>{`${p.name} (${p.id}): ${p.from_visit} → ${p.to_visit}`}</Text>)}
      {view.schedules.length > 1 && <>
        <SectionHead title="Schedules" right={`${view.schedules.length}`} />
        {view.schedules.map((x) => <Text key={x.id} style={[s.meta, { marginTop: 4 }]}>{`${x.name}: ${x.who}${x.selected_by ? ` (chosen by ${x.selected_by})` : ""}`}</Text>)}
      </>}
      {view.dropped.length > 0 && <>
        <SectionHead title="Left out on purpose" right={`${view.dropped.length}`} />
        {view.dropped.map((d) => <Text key={d.id} style={[s.meta, { marginTop: 4 }]}>{`${d.id}: ${d.reason}`}</Text>)}
      </>}
    </View>}

    {tab === "visits" && view.visits.map((v) => <View key={v.id} style={s.card} testID={`brief-visit-${v.id}`}>
      <View style={{ flexDirection: "row", justifyContent: "space-between", gap: 8 }}>
        <Text style={[s.title, { flex: 1 }]}>{`${v.id} · ${v.name}`}</Text>
        <Text style={s.lineValue}>{dayText(v)}</Text>
      </View>
      <Text style={s.meta}>{`${windowText(v)} · ${v.mode}${v.pages.length ? ` · p${v.pages.join(", p")}` : ""}`}</Text>
      {acts(v.id).length > 0 && <Text style={s.meta}>{acts(v.id).join(" · ")}</Text>}
      {!!v.note && <Text style={[s.meta, { color: G.ink }]}>{v.note}</Text>}
    </View>)}

    {tab === "inputs" && <View>
      <Text style={[f.hint, { marginTop: 12 }]}>
        What site staff enter for each patient. The schedule template works every date out from these, the visits that
        took place and the events recorded.
      </Text>
      {view.inputs.map((i) => <View key={i.id} style={s.card} testID={`brief-input-${i.id}`}>
        <View style={{ flexDirection: "row", justifyContent: "space-between", gap: 8 }}>
          <Text style={[s.title, { flex: 1 }]}>{words(i.id)}</Text>
          <Text style={s.lineValue}>{TYPE_TEXT[i.type] ?? i.type}</Text>
        </View>
        <Text style={s.meta}>{`Entered ${i.stage === "initial" ? "at enrolment" : i.stage === "any" ? "whenever it happens"
          : i.stage === "ongoing" ? "as it happens" : `at ${i.stage}`}${i.triggers.length ? ` · drives ${i.triggers.join(", ")}` : ""}`}</Text>
        {!!i.choices?.length && <View style={s.row}>{i.choices.map((c) => <Chip key={c} label={c} on={false} onPress={() => {}} />)}</View>}
        {!!i.note && <Text style={[s.meta, { color: G.ink }]}>{i.note}</Text>}
      </View>)}
    </View>}

    {tab === "events" && view.events.map((e) => <View key={e.id} style={s.card}>
      <Text style={s.title}>{`${e.id} · ${e.name}`}</Text>
      <Text style={s.meta}>{`${e.trigger}${e.pages.length ? ` (p${e.pages.join(", p")})` : ""}`}</Text>
      <Text style={[s.meta, { color: e.changes_dates ? G.amberText : G.muted }]}>{e.changes_dates ? "Changes dates" : "Does not change dates"}</Text>
      {e.effects.map((x) => <Text key={x.case} style={[s.meta, { color: G.ink }]}>{`${x.case === "default" ? "" : `${words(x.case)}: `}${x.effect}`}</Text>)}
    </View>)}

    {tab === "decisions" && view.decisions.map((d) => <View key={d.id} style={s.card}>
      <Text style={s.title}>{`${d.id} · ${d.what}`}</Text>
      <Text style={s.meta}>{`Asked ${d.at === "any" ? "whenever it comes up" : `at ${d.at}`} · ${d.values.join(" / ")} · ${d.changes_dates ? "changes dates" : "does not change dates"}`}</Text>
      <Text style={[s.meta, { color: G.ink }]}>{d.effect}</Text>
    </View>)}

    {tab === "answers" && (answered.length ? answered.map((c) => <View key={c.id} style={s.card}>
      <Text style={s.title}>{`${c.id} · ${c.question}`}</Text>
      <Text style={[s.meta, { color: G.ink }]}>{c.answer ? `Decided: ${c.answer}` : `Assumed: ${c.assumption}`}</Text>
    </View>) : <Text style={[f.hint, { marginTop: 12 }]}>No question needed a reviewer.</Text>)}

    {tab === "report" && <View style={s.card}>
      <Text style={[s.meta, { color: G.ink, fontFamily: undefined }]}>{view.report}</Text>
      {view.cost != null && <Text style={s.meta}>{`AI cost of this analysis: $${view.cost.toFixed(2)}`}</Text>}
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

/** The design's step-5 body: a check chip and an answers chip, the timeline by phase, "If something happens" and
 * the protocol notes. Everything else in the brief opens in a sheet from those links, so nothing is lost. */
export function BriefSchedule({ view, legend, onRewrite, rewriting }: {
  view: BriefView; legend?: boolean; onRewrite?: () => void; rewriting?: boolean;
}) {
  const [open, setOpen] = useState<Tab | null>(null);
  const o = outlineOf(view);
  const answers = view.conflicts.filter((c) => c.needs_human).length;
  const notes = view.visits.filter((v) => !!v.note).length + (view.warnings ?? []).length + (view.dropped ?? []).length;
  const ok = view.openErrors === 0 && !!view.template;
  return <View>
    <View style={d.chipRow}>
      <Pressable accessibilityRole="button" testID="brief-checks" onPress={() => setOpen(ok ? "overview" : "report")}
        style={[d.chip, ok ? d.chipOk : d.chipWarn]}>
        {ok ? <Check size={16} color={G.accent} strokeWidth={2.5} /> : <AlertTriangle size={16} color={G.amberInk} />}
        <Text style={d.chipText} numberOfLines={2}>{ok ? "Matches the tables"
          : !view.template ? "Template needed" : `${view.openErrors} to check`}</Text>
      </Pressable>
      <Pressable accessibilityRole="button" testID="brief-answers" onPress={() => setOpen("answers")} style={[d.chip, d.chipLine]}>
        <Text style={[d.chipText, { flex: 1 }]}>{`${answers} answer${answers === 1 ? "" : "s"}`}</Text>
        <Text style={d.link}>Review</Text>
      </Pressable>
    </View>
    {!view.template && <TemplateDetails template={null} onRewrite={onRewrite} busy={rewriting} />}
    {legend && <Legend />}
    <BriefTimeline sections={protocolSections(o)} />
    <EventsList events={eventRows(o).filter((e) => e.tag.text !== "Dates unchanged")} compact />
    <Pressable accessibilityRole="button" testID="brief-notes" onPress={() => setOpen("visits")} style={d.notes}>
      <Text style={d.notesText}>{notes ? `${notes} note${notes === 1 ? "" : "s"} from the protocol` : "Details from the protocol"}</Text>
      <Text style={d.link}>Read</Text>
    </Pressable>
    <FlowSheet visible={!!open} title="Protocol brief" onClose={() => setOpen(null)}>
      {!!open && <BriefDetails key={open} view={view} initial={open} onRewrite={onRewrite} rewriting={rewriting} />}
    </FlowSheet>
  </View>;
}

const d = StyleSheet.create({
  chipRow: { flexDirection: "row", gap: 8, marginTop: 18 },
  chip: { flex: 1, flexDirection: "row", alignItems: "center", gap: 8, paddingVertical: 10, paddingHorizontal: 12, borderRadius: 12, minHeight: 44 },
  chipOk: { backgroundColor: "#F2F7EE" },
  chipWarn: { backgroundColor: G.amberBg },
  chipLine: { borderWidth: 1, borderColor: G.line },
  chipText: { color: G.ink, fontFamily: fonts.medium, fontSize: 13, flexShrink: 1 },
  link: { color: G.accent, fontFamily: fonts.semibold, fontSize: 13 },
  notes: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", paddingVertical: 14, minHeight: 44 },
  notesText: { color: G.ink, fontFamily: fonts.medium, fontSize: 14 },
});
