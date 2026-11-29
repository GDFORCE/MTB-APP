// A participant's schedule as the backend follower computed it, shown the way kit shows a patient's schedule:
// a heading with the next item, banners for what needs attention, and the green timeline. Tapping a row opens a
// sheet with its dates, window, dose, why it changed (with the page quote) and what it still waits for.
// Questions are doubts for the study team, never requests for a date.
import React, { useMemo, useState } from "react";
import { StyleSheet, Text, View } from "react-native";
import { fonts } from "@/src/theme/tokens";
import { FOCUS as G } from "../kit/focus";
import { FlowButton, FlowSheet } from "../kit/FlowScreen";
import { Banner, s } from "./FlowmapForms";
import { FlowTimeline, Tags } from "./FlowTimeline";
import { flowTimeline, namesOf, plain, short, visitWork, windowLine, type FlowRow, type Names } from "./timeline";
import type { FollowResult, Graph, Occurrence, StepRequirement, VisitActivity } from "./types";

function Line({ label, value }: { label: string; value?: string | null }) {
  if (!value) return null;
  return <View style={s.line}><Text style={s.lineLabel}>{label}</Text><Text style={s.lineValue}>{value}</Text></View>;
}

function Quote({ page, quote }: { page?: number | null; quote?: string | null }) {
  if (!page && !quote) return null;
  return <Text style={s.quote}>{page ? `p. ${page}` : ""}{page && quote ? ": " : ""}{quote ? `“${quote}”` : ""}</Text>;
}

type Work = { activities: VisitActivity[]; requirements: StepRequirement[] };

/** What to do at a visit, as the protocol's schedule table lists it (with its footnotes), and the protocol rules the
 * map links to the visit. Shown when a visit is tapped; nothing when the map has none for it. */
export function VisitWorkList({ work }: { work: Work }) {
  if (!work.activities.length && !work.requirements.length) return null;
  const pages = [...new Set(work.activities.map((a) => a.page).filter(Boolean))].join(", ");
  return <View style={{ gap: 12 }} testID="visit-work">
    {work.activities.length > 0 && <View style={{ gap: 6 }}>
      <Text style={s.label}>What to do at this visit ({work.activities.length})</Text>
      {work.activities.map((a, i) => <View key={`${a.name}-${i}`} style={st.item} testID="visit-activity">
        <Text style={st.bullet}>•</Text>
        <View style={{ flex: 1, gap: 2 }}>
          <Text style={st.body}>{a.name}</Text>
          {!!a.note && <Text style={s.meta}>{a.note}</Text>}
        </View>
      </View>)}
      {!!pages && <Text style={s.quote}>From the protocol's schedule table, p. {pages}</Text>}
    </View>}
    {work.requirements.length > 0 && <View style={{ gap: 6 }}>
      <Text style={s.label}>Protocol rules for this visit</Text>
      {work.requirements.map((r, i) => <Text key={`${r.id ?? ""}-${i}`} style={st.body}>{r.text}</Text>)}
    </View>}
  </View>;
}

function OccurrenceDetail({ row, o, names, work, onConfirm, onAsk }: {
  row: FlowRow; o: Occurrence; names: Names; work: Work; onConfirm: (id: string) => void; onAsk?: (o: Occurrence) => void;
}) {
  return <View style={{ gap: 12 }}>
    <Tags tags={row.tags} />
    <View>
      <Line label="Planned" value={o.target ? short(o.target) : "No date yet"} />
      <Line label="Done" value={o.actual ? short(o.actual) : null} />
      <Line label="Window" value={windowLine(o) || null} />
      <Line label="Not before" value={o.notBefore ? short(o.notBefore) : null} />
      <Line label="Clock time" value={o.clock ? [o.clock.from, o.clock.to].filter(Boolean).join(" – ") : null} />
      <Line label="Dose" value={o.dose} />
      <Line label="Booked" value={o.booked ? short(o.booked) : null} />
    </View>
    <VisitWorkList work={work} />
    {o.projected && !o.actual && <Text style={s.meta}>Projected: counted from planned dates, so it moves when earlier
      items are recorded.</Text>}
    {!!o.needs?.length && <View style={{ gap: 4 }}>
      <Text style={s.label}>Waits for</Text>
      {o.needs.map((n) => <Text key={n} style={st.body}>{plain(n, names)}</Text>)}
    </View>}
    {!!o.because?.length && <View style={{ gap: 8 }}>
      <Text style={s.label}>Why it changed</Text>
      {o.because.map((b, i) => <View key={i} style={{ gap: 2 }}>
        <Text style={st.body}>{plain(b.effect, names).replace(/^./, (c) => c.toUpperCase())}
          {b.fromPiece ? ` (${b.fromPiece})` : ""}{b.newRule ? " · new rule" : ""}</Text>
        <Quote page={b.page} quote={b.quote} />
      </View>)}
    </View>}
    {(o.warnings ?? []).map((w) => <Text key={w} style={s.error}>{plain(w, names)}</Text>)}
    {(o.checks ?? []).map((c) => <Text key={c.check} style={s.meta}>Check {names.label[c.check] ?? c.check}: {c.status.replace("_", " ")}
      {c.needs.length ? `, needs ${plain(c.needs.join(", "), names)}` : ""}</Text>)}
    {(o.toConfirm ?? []).map((id) => <FlowButton key={id} label={`Confirm new rule ${id}`} variant="secondary"
      onPress={() => onConfirm(id)} testID={`confirm-${id}`} />)}
    {onAsk && <FlowButton label="Ask about this" variant="secondary" onPress={() => onAsk(o)} testID={`ask-${o.key}`} />}
  </View>;
}

function HoldDetail({ row }: { row: FlowRow }) {
  const h = row.hold!;
  return <View style={{ gap: 12 }}>
    <Tags tags={row.tags} />
    <View>
      <Line label="Paused from" value={h.from ? short(h.from) : null} />
      <Line label="Resumed" value={h.resumed ? short(h.resumed) : null} />
      <Line label={h.outcome === "exceeded" ? "Stopped, not resumed by" : "Latest resume date"} value={h.deadline ? short(h.deadline) : null} />
    </View>
    {!!row.why && <Text style={st.body}>{row.why}</Text>}
    <Quote page={row.quote?.page} quote={row.quote?.quote} />
  </View>;
}

export function ScheduleView({ result, graph, onConfirm, onAsk, onOpenQuestions }: {
  result: FollowResult; graph?: Graph | null; onConfirm: (id: string) => void; onAsk?: (o: Occurrence) => void;
  onOpenQuestions?: () => void;
}) {
  const data = useMemo(() => (result.error ? null : flowTimeline(result, graph)), [result, graph]);
  const names = useMemo(() => namesOf(graph), [graph]);
  const [open, setOpen] = useState<FlowRow | null>(null);
  if (result.error || !data) return <View style={s.banners}><Banner tone="red" title="This schedule could not be worked out." text={result.error} /></View>;
  return <View>
    <Text style={st.heading}>{data.heading}</Text>
    <Text style={st.sub}>{data.sub}</Text>
    {data.banners.length > 0 && <View style={s.banners}>
      {data.banners.map((b) => <Banner key={b.title + (b.text ?? "")} tone={b.tone} title={b.title} text={b.text}
        action={b.action === "questions" && onOpenQuestions ? "Open" : undefined} onAction={onOpenQuestions} />)}
    </View>}
    <FlowTimeline sections={data.sections} onPressRow={setOpen} />
    {result.notes.map((n) => <Text key={n} style={[s.meta, { marginTop: 8 }]}>{plain(n, names)}</Text>)}
    {result.corrections.length > 0 && <View style={[s.card, { gap: 4 }]}>
      <Text style={s.title}>Corrected entries</Text>
      {result.corrections.map((c) => <Text key={c.entry} style={s.meta}>{c.entry}{c.replacedBy ? ` replaced by ${c.replacedBy}` : ""}
        {c.reason ? `: ${c.reason}` : ""}</Text>)}
    </View>}
    <FlowSheet visible={!!open} title={open ? [open.name, open.meta.split(" · ")[0]].filter(Boolean).join(" · ") : ""} onClose={() => setOpen(null)}>
      {open?.occurrence ? <OccurrenceDetail row={open} o={open.occurrence} names={names}
          work={visitWork(graph, open.occurrence.step)} onConfirm={onConfirm}
          onAsk={onAsk ? (o) => { setOpen(null); onAsk(o); } : undefined} />
        : open?.hold ? <HoldDetail row={open} /> : null}
    </FlowSheet>
  </View>;
}

const st = StyleSheet.create({
  heading: { color: G.ink, fontFamily: fonts.semibold, fontSize: 24, lineHeight: 30, letterSpacing: -0.3, marginTop: 20 },
  sub: { color: G.muted, fontFamily: fonts.regular, fontSize: 15, lineHeight: 22, marginTop: 6 },
  body: { color: G.ink, fontFamily: fonts.regular, fontSize: 14, lineHeight: 20 },
  item: { flexDirection: "row", gap: 8 },
  bullet: { color: G.accent, fontFamily: fonts.semibold, fontSize: 14, lineHeight: 20 },
});
