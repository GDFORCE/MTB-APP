// The small, sharp look of the sponsor's pages (owner, 2026-12-28: "sharp and clean, small, professional"): white panels
// with thin lines, 13 px words, 11.5 px details. Trial page, Patients and PIs; use these parts instead of new sizes.
import React from "react";
import { ActivityIndicator, Pressable, StyleSheet, Text, View, type StyleProp, type ViewStyle } from "react-native";
import type { LucideIcon } from "lucide-react-native";
import { FUNNEL } from "@/src/features/patient/studyState";
import { colors, fonts } from "@/src/theme/tokens";
import type { RecruitmentFunnel } from "./types";

export function Panel({ title, action, children, style }: { title?: string; action?: React.ReactNode; children: React.ReactNode; style?: StyleProp<ViewStyle> }) {
  return (
    <View style={style}>
      {title || action ? <View style={c.head}><Text accessibilityRole="header" style={c.headText}>{title}</Text>{action}</View> : null}
      <View style={c.panel}>{children}</View>
    </View>
  );
}

/** A small button in words, beside the title of a panel. */
export function Act({ icon: Icon, label, onPress, testID }: { icon?: LucideIcon; label: string; onPress: () => void; testID: string }) {
  return <Pressable testID={testID} accessibilityRole="button" onPress={onPress} hitSlop={10} style={({ pressed }) => [c.act, pressed && c.pressed]}>
    {Icon ? <Icon size={13} color={colors.primary} strokeWidth={2.4} /> : null}<Text style={c.actText}>{label}</Text></Pressable>;
}

/** A dot and a word: how a trial, a patient or a PI stands. */
export const State = ({ text, color, testID }: { text: string; color: string; testID?: string }) => (
  <View testID={testID} style={c.state}><View style={[c.dot, { backgroundColor: color }]} /><Text numberOfLines={1} style={[c.stateText, { color }]}>{text}</Text></View>
);

/** Where the patients stand, three to a line. A zero is pale, never left out. */
export function Numbers({ data, all = false }: { data?: RecruitmentFunnel; /** With "Screened", which is every patient. */ all?: boolean }) {
  return <View style={c.grid}>{FUNNEL.filter((one) => all || one.key !== "screened").map((one) => {
    const value = Number(data?.[one.key] || 0);
    return <View key={one.key} accessible accessibilityLabel={`${one.label}: ${value}`} style={c.cell}>
      <Text style={[c.cellValue, { color: value ? one.color : colors.input }]}>{value}</Text><Text numberOfLines={1} style={c.cellLabel}>{one.label}</Text></View>;
  })}</View>;
}

/** The page is loading, or why it could not be read. */
export function Waiting({ error, onRetry }: { error: string; onRetry: () => void }) {
  return <View style={c.waiting}>{error ? <>
    <Text style={[c.empty, { color: colors.destructive }]}>{error}</Text>
    <Pressable accessibilityRole="button" onPress={onRetry} style={c.retry}><Text style={c.retryText}>Try again</Text></Pressable></> : <ActivityIndicator color={colors.primary} />}</View>;
}

export const Empty = ({ text }: { text: string }) => <Text style={c.empty}>{text}</Text>;

export const c = StyleSheet.create({
  page: { padding: 14, paddingBottom: 32, gap: 16 },
  pressed: { opacity: 0.6 },
  panel: { overflow: "hidden", borderRadius: 10, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card },
  head: { minHeight: 26, marginBottom: 6, paddingHorizontal: 2, flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 10 },
  headText: { flexShrink: 1, color: colors.foreground, fontFamily: fonts.semibold, fontSize: 13.5 },
  act: { flexDirection: "row", alignItems: "center", gap: 4 },
  actText: { color: colors.primary, fontFamily: fonts.semibold, fontSize: 12.5 },
  /** Between two rows of a panel: every row but the first. */
  line: { borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: colors.input },
  row: { minHeight: 48, paddingHorizontal: 12, paddingVertical: 8, flexDirection: "row", alignItems: "center", gap: 10 },
  title: { flexShrink: 1, color: colors.foreground, fontFamily: fonts.semibold, fontSize: 13, lineHeight: 18 },
  small: { color: colors.mutedFg, fontFamily: fonts.regular, fontSize: 11.5, lineHeight: 16 },
  hint: { paddingHorizontal: 2, marginTop: 6, color: colors.mutedFg, fontFamily: fonts.regular, fontSize: 11.5, lineHeight: 16 },
  state: { flexShrink: 0, flexDirection: "row", alignItems: "center", gap: 5 },
  dot: { width: 6, height: 6, borderRadius: 3 },
  stateText: { fontFamily: fonts.semibold, fontSize: 11.5 },
  grid: { flexDirection: "row", flexWrap: "wrap", paddingHorizontal: 12, paddingVertical: 7 },
  cell: { width: "33.33%", minHeight: 24, flexDirection: "row", alignItems: "center", gap: 5 },
  cellValue: { minWidth: 14, fontFamily: fonts.bold, fontSize: 13 },
  cellLabel: { flexShrink: 1, color: colors.mutedFg, fontFamily: fonts.regular, fontSize: 11.5 },
  empty: { paddingHorizontal: 14, paddingVertical: 14, textAlign: "center", color: colors.mutedFg, fontFamily: fonts.regular, fontSize: 12.5, lineHeight: 18 },
  waiting: { minHeight: 200, alignItems: "center", justifyContent: "center", gap: 6, padding: 20 },
  retry: { minHeight: 38, paddingHorizontal: 18, borderRadius: 8, alignItems: "center", justifyContent: "center", backgroundColor: colors.primary },
  retryText: { color: colors.primaryFg, fontFamily: fonts.semibold, fontSize: 13 },
});
