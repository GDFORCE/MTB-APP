// A flow-map schedule drawn exactly like kit's patient timeline (kit/PatientTimeline.tsx): the same date column,
// green rail, dots, tags and section heads, so a flow-map trial looks the same to staff as a kit trial. The styles
// are copied from that file rather than imported, so kit's live screens stay unchanged; keep the two in step.
// Flow-map rows add one line kit does not have: why the date changed (or what it waits for), in plain words.
import React from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";
import { fonts } from "@/src/theme/tokens";
import { FOCUS as G } from "../kit/focus";
import type { PDot, PTone } from "../kit/patientSections";
import type { FlowRow, FlowSection } from "./timeline";

export const TONE: Record<PTone, { bg: string; fg: string }> = {
  green: { bg: G.tag, fg: G.tagInk }, amber: { bg: G.amberBg, fg: G.amberInk }, violet: { bg: G.violetBg, fg: G.violetInk },
  red: { bg: G.redBg, fg: G.redInk }, grey: { bg: "#EEF1EE", fg: "#3F4A44" },
};
const DAY_COLOR: Partial<Record<PDot, string>> = {
  done: G.accent, overdue: G.redInk, wait: G.amberText, decision: G.violetInk, event: G.redInk, struck: "#8C9A92",
};

export function Tags({ tags }: { tags: FlowRow["tags"] }) {
  if (!tags.length) return null;
  return <View style={s.tags}>
    {tags.map((tag) => <Text key={tag.text} style={[s.tag, { backgroundColor: TONE[tag.tone].bg, color: TONE[tag.tone].fg }]}>{tag.text}</Text>)}
  </View>;
}

function Row({ row, last, onPress }: { row: FlowRow; last: boolean; onPress?: (row: FlowRow) => void }) {
  return <Pressable disabled={!onPress} onPress={onPress ? () => onPress(row) : undefined} testID={`row-${row.key}`}
    accessibilityRole={onPress ? "button" : undefined} style={[s.row, row.dot === "next" && s.rowNext]}>
    <View style={s.dateCol}>
      {!!row.year && <Text style={s.year}>{row.year}</Text>}
      <Text style={[s.day, { color: DAY_COLOR[row.dot] || G.ink }]}>{row.day}</Text>
      {!!row.mon && <Text style={s.mon}>{row.mon}</Text>}
    </View>
    <View style={s.railCol}>
      <View style={DOTS[row.dot]} />
      {!last && <View style={row.dot === "wait" ? s.railWait : row.dot === "done" ? s.railDone : s.rail} />}
    </View>
    <View style={s.content}>
      <Text style={[s.name, row.kind === "cancelled" && s.struck]}>{row.name}</Text>
      {!!row.meta && <Text style={[s.meta, row.dot === "overdue" && { color: G.redInk }]}>{row.meta}</Text>}
      {!!row.why && <Text style={[s.meta, s.why]}>{row.why}</Text>}
      <Tags tags={row.tags} />
    </View>
  </Pressable>;
}

/** The schedule's sections; tapping a row opens it (`onPressRow`), leave that out for a read-only view. */
export function FlowTimeline({ sections, onPressRow }: { sections: FlowSection[]; onPressRow?: (row: FlowRow) => void }) {
  return <View>
    {sections.map((section) => <View key={section.key} style={s.section}>
      <View style={s.sectionHead}>
        <Text style={s.sectionTitle}>{section.label}</Text>
        <Text style={s.range}>{section.range}</Text>
      </View>
      {section.rows.map((row, i) => <Row key={row.key} row={row} last={i === section.rows.length - 1} onPress={onPressRow} />)}
    </View>)}
  </View>;
}

const DOTS = StyleSheet.create({
  done: { width: 12, height: 12, borderRadius: 6, backgroundColor: G.accent, marginTop: 5 },
  next: { width: 14, height: 14, borderRadius: 7, borderWidth: 3, borderColor: G.accent, backgroundColor: "#FFFFFF", marginTop: 4 },
  todo: { width: 12, height: 12, borderRadius: 6, borderWidth: 2, borderColor: "#8C9A92", backgroundColor: "#FFFFFF", marginTop: 5 },
  overdue: { width: 12, height: 12, borderRadius: 6, borderWidth: 2, borderColor: G.redInk, backgroundColor: G.redBg, marginTop: 5 },
  wait: { width: 12, height: 12, borderRadius: 6, borderWidth: 2, borderStyle: "dashed", borderColor: "#B07A1E", backgroundColor: "#FFFFFF", marginTop: 5 },
  decision: { width: 11, height: 11, backgroundColor: G.violet, transform: [{ rotate: "45deg" }], marginTop: 6 },
  event: { width: 11, height: 11, backgroundColor: "#B4432A", transform: [{ rotate: "45deg" }], marginTop: 6 },
  struck: { width: 12, height: 12, borderRadius: 6, backgroundColor: "#C3CCC6", marginTop: 5 },
});

const s = StyleSheet.create({
  section: { paddingTop: 24 },
  sectionHead: { flexDirection: "row", alignItems: "flex-end", justifyContent: "space-between", gap: 12, paddingBottom: 12, borderBottomWidth: 1, borderBottomColor: G.track, marginBottom: 14 },
  sectionTitle: { color: G.ink, fontFamily: fonts.semibold, fontSize: 18, flexShrink: 1 },
  range: { color: G.muted, fontFamily: fonts.regular, fontSize: 12, textAlign: "right", flexShrink: 1 },
  row: { flexDirection: "row", gap: 12 },
  rowNext: { backgroundColor: G.selected, borderRadius: 12, marginHorizontal: -10, paddingHorizontal: 10, paddingTop: 8 },
  dateCol: { width: 40, alignItems: "flex-end" },
  year: { color: G.accent, fontFamily: fonts.bold, fontSize: 10, letterSpacing: 0.5 },
  day: { fontFamily: fonts.bold, fontSize: 17, lineHeight: 20 },
  mon: { color: G.muted, fontFamily: fonts.semibold, fontSize: 10, textTransform: "uppercase" },
  railCol: { width: 14, alignItems: "center" },
  rail: { flex: 1, width: 2, backgroundColor: G.line, marginTop: 4 },
  railDone: { flex: 1, width: 2, backgroundColor: G.accent, marginTop: 4 },
  railWait: { flex: 1, width: 0, borderLeftWidth: 2, borderStyle: "dashed", borderColor: G.amberLine, marginTop: 4 },
  content: { flex: 1, minWidth: 0, paddingBottom: 14 },
  name: { color: G.ink, fontFamily: fonts.semibold, fontSize: 15, lineHeight: 20 },
  struck: { color: G.muted, textDecorationLine: "line-through" },
  meta: { color: G.muted, fontFamily: fonts.regular, fontSize: 12, lineHeight: 17, marginTop: 2 },
  why: { fontStyle: "italic" },
  tags: { flexDirection: "row", flexWrap: "wrap", gap: 6, marginTop: 6 },
  tag: { fontFamily: fonts.medium, fontSize: 11, borderRadius: 6, paddingHorizontal: 8, paddingVertical: 3, overflow: "hidden" },
});
