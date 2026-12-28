// The protocol brief drawn as the "Visit schedule designs" timeline: the same date column, rail, markers, tags and
// section heads as flowmap/FlowTimeline.tsx (kit Focus look, styles copied so flow-map and kit screens stay
// unchanged), plus the design's site / phone / repeat markers, violet decision rows, and the cards for what is asked
// at a visit placed right after that visit (TlInputs: "each card sits between visits").
import React, { useEffect, useState } from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";
import { Phone } from "lucide-react-native";
import { fonts } from "@/src/theme/tokens";
import { FOCUS as G } from "@/src/features/common/focus";
import { DateField, ValueField } from "@/src/features/brief/RecordViews";
import { dmyToIso } from "@/src/features/brief/record";
import { INPUT_KIND, inputLabel, pagesText, type BDot, type BInput, type BRow, type BSection, type BTag, type BTone } from "./timeline";

export const TONE: Record<BTone, { bg: string; fg: string }> = {
  green: { bg: G.tag, fg: G.tagInk }, amber: { bg: G.amberBg, fg: G.amberInk }, violet: { bg: G.violetBg, fg: G.violetInk },
  red: { bg: G.redBg, fg: G.redInk }, grey: { bg: "#EDF1F6", fg: "#3A4659" },
};
const DAY_COLOR: Partial<Record<BDot, string>> = {
  done: G.accent, overdue: G.redInk, wait: G.amberText, decision: G.violetInk, event: G.redInk, struck: "#8A96A8",
};

/** Tags under a row. A tag with a `list` (e.g. "4 assessments") can be tapped to show what it counts. */
export function Tags({ tags }: { tags: BTag[] }) {
  const [shown, setShown] = useState<string | null>(null);
  if (!tags.length) return null;
  const open = tags.find((t) => t.text === shown && t.list?.length);
  return <View>
    <View style={s.tags}>
      {tags.map((tag) => tag.list?.length
        ? <Pressable key={tag.text} accessibilityRole="button" hitSlop={6} testID={`brief-tag-${tag.text}`}
            onPress={() => setShown(shown === tag.text ? null : tag.text)}>
            <Text style={[s.tag, { backgroundColor: TONE[tag.tone].bg, color: TONE[tag.tone].fg }]}>{`${tag.text} ${shown === tag.text ? "▴" : "▾"}`}</Text>
          </Pressable>
        : <Text key={tag.text} style={[s.tag, { backgroundColor: TONE[tag.tone].bg, color: TONE[tag.tone].fg }]}>{tag.text}</Text>)}
    </View>
    {!!open && <View style={s.tagList} testID="brief-tag-list">
      {open.list!.map((item, i) => <View key={`${item}-${i}`} style={{ flexDirection: "row", gap: 8 }}>
        <Text style={[s.meta, { color: G.accent }]}>•</Text>
        <Text style={[s.meta, { flex: 1, color: G.ink }]}>{item}</Text>
      </View>)}
    </View>}
  </View>;
}

/** "p. 12", tapped to read that place in the protocol. */
function PageLink({ pages, onPress, id }: { pages?: number[]; onPress: () => void; id: string }) {
  return <Pressable accessibilityRole="button" accessibilityLabel={`Open the protocol, ${pagesText(pages).replace("p. ", "page ")}`} testID={`brief-page-${id}`} onPress={onPress} hitSlop={12}>
    <Text style={s.pageLink}>{pagesText(pages)}</Text>
  </Pressable>;
}

function Row({ row, last, onPress, after, onPage }: { row: BRow; last: boolean; onPress?: (row: BRow) => void; after?: React.ReactNode; onPage?: (id: string) => void }) {
  const rail = row.dot === "wait" ? s.railWait : row.dot === "done" ? s.railDone : row.dot === "decision" ? s.railDecision : s.rail;
  return <View>
    <Pressable disabled={!onPress} onPress={onPress ? () => onPress(row) : undefined} testID={`brief-row-${row.key}`}
      accessibilityRole={onPress ? "button" : undefined} style={[s.row, row.dot === "next" && s.rowNext]}>
      <View style={s.dateCol}>
        {!!row.year && <Text style={s.year}>{row.year}</Text>}
        <Text style={[row.mon ? s.day : s.dayLabel, { color: DAY_COLOR[row.dot] || (row.mon ? G.ink : G.muted) }]}>{row.day}</Text>
        {!!row.mon && <Text style={s.mon}>{row.mon}</Text>}
      </View>
      <View style={s.railCol}>
        <View style={DOTS[row.dot]} />
        {(!last || !!after) && <View style={rail} />}
      </View>
      <View style={s.content}>
        <Text style={[s.name, row.dot === "struck" && s.struck, row.dot === "decision" && { color: G.violetInk }]}>{row.name}</Text>
        {(!!row.meta || !!pagesText(row.pages) || !!row.remote) && <View style={s.metaRow}>
          {!!row.remote && <Phone size={13} color={G.muted} strokeWidth={2} accessibilityLabel="Phone call" />}
          <Text style={[s.meta, { marginTop: 0, flexShrink: 1 }, row.dot === "overdue" && { color: G.redInk }]}>
            {row.meta}{!onPage && <Text style={s.page}>{pagesText(row.pages) ? `${row.meta ? " · " : ""}${pagesText(row.pages)}` : ""}</Text>}
          </Text>
          {!!onPage && !!pagesText(row.pages) && <PageLink id={row.key} pages={row.pages} onPress={() => onPage(row.visit ?? row.key)} />}
        </View>}
        {!!row.plain && <Text testID={`patient-sees-${row.key}`} style={s.meta}>{`Patient sees: ${row.plain}`}</Text>}
        {!!row.why && <Text style={[s.meta, s.why]}>{row.why}</Text>}
        <Tags tags={row.tags} />
      </View>
    </Pressable>
    {after}
  </View>;
}

/** Sections of rows; `after(row)` places cards right after a row (what is asked at that visit). */
export function BriefTimeline({ sections, onPressRow, after, onPage }: {
  /** A page number tapped: the visit whose place in the protocol is asked for. */
  onPage?: (visit: string) => void;
  sections: BSection[]; onPressRow?: (row: BRow) => void; after?: (row: BRow) => React.ReactNode;
}) {
  return <View>
    {sections.map((section) => <View key={section.key} style={s.section}>
      <View style={s.sectionHead}>
        <Text style={s.sectionTitle}>{section.label}</Text>
        <Text style={s.range}>{section.range}</Text>
      </View>
      {section.rows.map((row, i) => <Row key={row.key} row={row} last={i === section.rows.length - 1}
        onPress={onPressRow} after={after?.(row) || undefined} onPage={onPage} />)}
    </View>)}
  </View>;
}

/** The cards asked at one visit: the first two, then "Show N more" (a screening visit can ask 8 things). */
export function CardGroup({ children, keyName }: { children: React.ReactNode[]; keyName: string }) {
  const [all, setAll] = useState(false);
  if (children.length <= 2 || all) return <View>{children}</View>;
  return <View>
    {children.slice(0, 2)}
    <Pressable accessibilityRole="button" testID={`brief-more-${keyName}`} onPress={() => setAll(true)} style={s.more}>
      <Text style={s.moreText}>{`Show ${children.length - 2} more question${children.length - 2 === 1 ? "" : "s"} asked here`}</Text>
    </Pressable>
  </View>;
}

/** The design's legend: what each marker means. */
export function Legend() {
  const items: [BDot, string][] = [["site", "Site visit"], ["phone", "Phone call"], ["decision", "Decision"], ["wait", "Waits for a date"], ["repeat", "Repeats"]];
  return <View style={s.legend}>
    {items.map(([dot, label]) => <View key={dot} style={s.legendItem}><View style={[DOTS[dot], { marginTop: 0 }]} /><Text style={s.legendText}>{label}</Text></View>)}
  </View>;
}

/** "If something happens": events and what they do to the schedule. */
export function EventsList({ events, onPress, compact, onPage }: {
  onPage?: (event: string) => void;
  events: { id: string; name: string; what: string; tag: BTag; pages?: number[] }[]; onPress?: (id: string) => void; compact?: boolean;
}) {
  if (!events.length) return null;
  // The Add Trial design: one line per event, its name and what it does to the schedule.
  if (compact) return <View style={s.section}>
    <Text style={[s.sectionTitle, s.compactHead]}>If something happens</Text>
    {events.map((e) => <View key={e.id} style={s.eventLine} testID={`brief-event-${e.id}`}>
      <Text style={[s.name, { flex: 1, fontSize: 14, fontFamily: fonts.medium }]}>{e.name}
        {!onPage && !!pagesText(e.pages) && <Text style={s.page}>{`  ${pagesText(e.pages)}`}</Text>}</Text>
      {!!onPage && !!pagesText(e.pages) && <PageLink id={e.id} pages={e.pages} onPress={() => onPage(e.id)} />}
      <Text style={[s.tag, { backgroundColor: TONE[e.tag.tone].bg, color: TONE[e.tag.tone].fg }]}>{e.tag.text}</Text>
    </View>)}
  </View>;
  return <View style={s.section}>
    <Text style={s.sectionTitle}>If something happens</Text>
    <Text style={[s.meta, { marginBottom: 12 }]}>Logged on a patient's schedule; each one changes it.</Text>
    {events.map((e) => <Pressable key={e.id} disabled={!onPress} onPress={() => onPress?.(e.id)} accessibilityRole={onPress ? "button" : undefined}
      style={s.event} testID={`brief-event-${e.id}`}>
      <View style={{ flex: 1, minWidth: 0 }}>
        <Text style={s.name}>{e.name}</Text>
        <Text style={s.meta}>{e.what}{!!pagesText(e.pages) && <Text style={s.page}>{` · ${pagesText(e.pages)}`}</Text>}</Text>
      </View>
      <Tags tags={[e.tag]} />
    </Pressable>)}
  </View>;
}

/** A question or input asked at a visit, as the design's card between visits: its kind, the question, the answer
 * control for its type and what the answer does. `onSave` absent = read-only (the protocol view). It answers "" once
 * saved, else why not: the answer typed stays in the card with that reason. */
export function InputCard({ input, onSave, saving, answered, inset = true }: {
  input: BInput; onSave?: (value: unknown, date: string) => Promise<string | null>; saving?: boolean; answered?: string | null; inset?: boolean;
}) {
  const [value, setValue] = useState("");
  const [day, setDay] = useState("");
  const [changing, setChanging] = useState(false);  // an answered question being changed
  const [problem, setProblem] = useState("");
  // Saved here, or in the pop-up this answer opened: the card is empty again.
  const clear = () => { setValue(""); setDay(""); setChanging(false); setProblem(""); };
  useEffect(clear, [answered]);
  const type = input.type === "bool" ? "yes_no" : input.type;
  const spec = { id: input.id, name: inputLabel(input), type, choices: input.choices ?? null };
  const isDate = type === "date";
  const valueIso = isDate ? dmyToIso(value) : null;
  const dayIso = isDate ? valueIso : dmyToIso(day);
  const ready = !!dayIso && (isDate || value.trim() !== "");
  const decision = type === "yes_no" || type === "choice";
  return <View style={[s.card, !inset && { marginLeft: 0 }, decision ? s.cardDecision : s.cardInput]} testID={`brief-input-card-${input.id}`}>
    <Text style={[s.cardKind, { color: decision ? G.violetInk : G.amberInk }]}>{`${decision ? "Decision" : isDate ? "Date" : "Result"} · ${INPUT_KIND[input.type] ?? input.type}`}</Text>
    <Text style={s.cardTitle}>{inputLabel(input)}</Text>
    {!!answered && <View style={{ flexDirection: "row", alignItems: "center", gap: 12 }}>
      <Text style={[s.meta, { flex: 1, color: G.accent, fontFamily: fonts.semibold }]} testID={`brief-input-entered-${input.id}`}>{`Entered: ${answered}`}</Text>
      {onSave && <Pressable accessibilityRole="button" hitSlop={8} testID={`brief-input-change-${input.id}`}
        onPress={() => { const on = !changing; clear(); setChanging(on); }}>
        <Text style={{ color: G.accent, fontFamily: fonts.semibold, fontSize: 13 }}>{changing ? "Cancel" : "Change"}</Text>
      </Pressable>}
    </View>}
    {/* Once answered, the fields and Save are hidden until the site asks to change the answer. */}
    {onSave && (!answered || changing) && <>
      <ValueField spec={spec} value={value} onChange={setValue} />
      {!isDate && <DateField label="The day it happened or was decided" value={day} onChange={setDay} />}
      {!!problem && <Text style={s.problem} testID={`brief-input-problem-${input.id}`}>{problem}</Text>}
      <Pressable accessibilityRole="button" disabled={!ready || saving} testID={`brief-input-save-${input.id}`}
        onPress={() => { if (dayIso) { setProblem(""); void onSave(isDate ? valueIso : type === "number" ? Number(value) : value, dayIso).then((why) => { if (why) setProblem(why); else if (why === "") clear(); }); } }}
        style={[s.save, (!ready || saving) && { opacity: 0.4 }]}>
        <Text style={s.saveText}>{problem ? "Try again" : "Save"}</Text>
      </Pressable>
    </>}
  </View>;
}

const DOTS = StyleSheet.create({
  site: { width: 12, height: 12, borderRadius: 6, backgroundColor: G.accent, marginTop: 5 },
  phone: { width: 12, height: 12, borderRadius: 6, borderWidth: 2, borderColor: G.accent, backgroundColor: "#FFFFFF", marginTop: 5 },
  repeat: { width: 14, height: 14, borderRadius: 4, backgroundColor: G.accent, marginTop: 4 },
  done: { width: 12, height: 12, borderRadius: 6, backgroundColor: G.accent, marginTop: 5 },
  next: { width: 14, height: 14, borderRadius: 7, borderWidth: 3, borderColor: G.accent, backgroundColor: "#FFFFFF", marginTop: 4 },
  overdue: { width: 12, height: 12, borderRadius: 6, borderWidth: 2, borderColor: G.redInk, backgroundColor: G.redBg, marginTop: 5 },
  wait: { width: 12, height: 12, borderRadius: 6, borderWidth: 2, borderStyle: "dashed", borderColor: "#B07A1E", backgroundColor: "#FFFFFF", marginTop: 5 },
  decision: { width: 11, height: 11, backgroundColor: G.violet, transform: [{ rotate: "45deg" }], marginTop: 6 },
  event: { width: 11, height: 11, backgroundColor: "#B4432A", transform: [{ rotate: "45deg" }], marginTop: 6 },
  struck: { width: 12, height: 12, borderRadius: 6, backgroundColor: "#C9D2DD", marginTop: 5 },
});

const s = StyleSheet.create({
  section: { paddingTop: 24 },
  tagList: { marginTop: 8, gap: 4, padding: 10, borderRadius: 10, backgroundColor: G.tag },
  sectionHead: { flexDirection: "row", alignItems: "flex-end", justifyContent: "space-between", gap: 12, paddingBottom: 12, borderBottomWidth: 1, borderBottomColor: G.track, marginBottom: 14 },
  sectionTitle: { color: G.ink, fontFamily: fonts.semibold, fontSize: 18, flexShrink: 1 },
  range: { color: G.muted, fontFamily: fonts.regular, fontSize: 12, textAlign: "right", flexShrink: 1 },
  row: { flexDirection: "row", gap: 12 },
  rowNext: { backgroundColor: G.selected, borderRadius: 12, marginHorizontal: -10, paddingHorizontal: 10, paddingTop: 8 },
  dateCol: { width: 44, alignItems: "flex-end" },
  year: { color: G.accent, fontFamily: fonts.bold, fontSize: 10, letterSpacing: 0.5 },
  day: { fontFamily: fonts.bold, fontSize: 17, lineHeight: 20 },
  dayLabel: { fontFamily: fonts.semibold, fontSize: 12, lineHeight: 20, textAlign: "right" },
  mon: { color: G.muted, fontFamily: fonts.semibold, fontSize: 10, textTransform: "uppercase" },
  railCol: { width: 14, alignItems: "center" },
  rail: { flex: 1, width: 2, backgroundColor: G.line, marginTop: 4 },
  railDone: { flex: 1, width: 2, backgroundColor: G.accent, marginTop: 4 },
  railWait: { flex: 1, width: 0, borderLeftWidth: 2, borderStyle: "dashed", borderColor: G.amberLine, marginTop: 4 },
  railDecision: { flex: 1, width: 0, borderLeftWidth: 2, borderStyle: "dashed", borderColor: "#CFC6EE", marginTop: 4 },
  content: { flex: 1, minWidth: 0, paddingBottom: 14 },
  name: { color: G.ink, fontFamily: fonts.semibold, fontSize: 15, lineHeight: 20 },
  struck: { color: G.muted, textDecorationLine: "line-through" },
  meta: { color: G.muted, fontFamily: fonts.regular, fontSize: 12, lineHeight: 17, marginTop: 2 },
  metaRow: { flexDirection: "row", alignItems: "center", gap: 5, marginTop: 2 },
  page: { color: "#6B778A", fontFamily: fonts.regular, fontSize: 11 },
  pageLink: { color: G.accent, fontFamily: fonts.semibold, fontSize: 12, lineHeight: 17 },
  why: { fontStyle: "italic" },
  tags: { flexDirection: "row", flexWrap: "wrap", gap: 6, marginTop: 6 },
  tag: { fontFamily: fonts.medium, fontSize: 11, borderRadius: 6, paddingHorizontal: 8, paddingVertical: 3, overflow: "hidden" },
  legend: { flexDirection: "row", flexWrap: "wrap", gap: 14, paddingTop: 14 },
  legendItem: { flexDirection: "row", alignItems: "center", gap: 6 },
  legendText: { color: G.muted, fontFamily: fonts.regular, fontSize: 12 },
  compactHead: { paddingBottom: 12, borderBottomWidth: 1, borderBottomColor: G.track },
  eventLine: { flexDirection: "row", alignItems: "center", gap: 10, paddingVertical: 12, borderBottomWidth: 1, borderBottomColor: G.softLine },
  event: { flexDirection: "row", alignItems: "center", gap: 12, borderWidth: 1, borderColor: G.line, borderRadius: 12, paddingHorizontal: 14, paddingVertical: 12, marginBottom: 10 },
  card: { marginLeft: 70, marginBottom: 16, borderRadius: 12, paddingHorizontal: 14, paddingVertical: 12, gap: 6 },
  cardDecision: { borderWidth: 1.5, borderColor: "#B9AEE6", backgroundColor: "#FBFAFF" },
  cardInput: { borderWidth: 1, borderStyle: "dashed", borderColor: "#C9A35C", backgroundColor: "#FDF7EA" },
  cardKind: { fontFamily: fonts.semibold, fontSize: 11, letterSpacing: 1.2, textTransform: "uppercase" },
  cardTitle: { color: G.ink, fontFamily: fonts.semibold, fontSize: 16, lineHeight: 22 },
  save: { minHeight: 44, borderRadius: 10, backgroundColor: G.accent, alignItems: "center", justifyContent: "center", marginTop: 4 },
  problem: { color: G.redInk, fontFamily: fonts.medium, fontSize: 13, lineHeight: 18 },
  saveText: { color: "#FFFFFF", fontFamily: fonts.semibold, fontSize: 15 },
  more: { marginLeft: 70, marginTop: -6, marginBottom: 16, minHeight: 36, justifyContent: "center" },
  moreText: { color: G.accent, fontFamily: fonts.semibold, fontSize: 13 },
});
