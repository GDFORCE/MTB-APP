// Small shared pieces of the Focus look: chips, notices, section heads and their styles.
import React from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";
import { fonts } from "@/src/theme/tokens";
import { FOCUS as G } from "./focus";

/** A choice chip; without ``onPress`` it is a plain label (shown, not tappable). */
export function Chip({ label, on, onPress, testID }: { label: string; on?: boolean; onPress?: () => void; testID?: string }) {
  if (!onPress) {
    return (
      <View testID={testID} style={[s.chip, on && s.chipOn]}>
        <Text style={[s.chipText, on && s.chipTextOn]}>{label}</Text>
      </View>
    );
  }
  return (
    <Pressable onPress={onPress} testID={testID} style={[s.chip, on && s.chipOn]} accessibilityRole="button"
               accessibilityState={{ selected: !!on }}>
      <Text style={[s.chipText, on && s.chipTextOn]}>{label}</Text>
    </Pressable>
  );
}

/** A notice above the schedule, in the Focus colours. */
export function Banner({ tone, title, text, action, onAction }: {
  tone: "red" | "amber" | "violet" | "green"; title: string; text?: string; action?: string; onAction?: () => void;
}) {
  const c = { red: [G.redBg, "#F0C3B7", "#6E2414"], amber: ["#FDF7EA", "#E9CF97", "#5A3C00"], violet: [G.violetBg, "#CFC6EE", "#3B2F70"], green: [G.tag, "#BDD2F0", "#123F80"] }[tone];
  return <View accessibilityRole="summary" style={[s.banner, { backgroundColor: c[0], borderColor: c[1] }]}>
    <Text style={[s.bannerText, { color: c[2] }]}><Text style={{ fontFamily: fonts.semibold }}>{title}</Text>{text ? ` ${text}` : ""}</Text>
    {!!action && <Pressable accessibilityRole="button" onPress={onAction} hitSlop={8}><Text style={[s.bannerAction, { color: c[2] }]}>{action}</Text></Pressable>}
  </View>;
}

/** A section head like the patient timeline's: title on the left, a short summary on the right. */
export function SectionHead({ title, right }: { title: string; right?: string }) {
  return <View style={s.sectionHead}>
    <Text style={s.sectionTitle}>{title}</Text>
    {!!right && <Text style={s.range}>{right}</Text>}
  </View>;
}

// The "Focus" look (common/focus.ts, common/FlowScreen.tsx flowStyles): quiet greens on white, Figtree.
export const s = StyleSheet.create({
  card: { backgroundColor: "#FFFFFF", borderRadius: 12, borderWidth: 1, borderColor: G.line, padding: 14, marginTop: 12, gap: 8 },
  title: { fontFamily: fonts.semibold, fontSize: 15, lineHeight: 20, color: G.ink },
  meta: { fontFamily: fonts.regular, fontSize: 12, lineHeight: 17, color: G.muted },
  quote: { fontFamily: fonts.regular, fontSize: 12, lineHeight: 17, color: G.muted, fontStyle: "italic" },
  field: { gap: 6 },
  label: { color: G.ink, fontFamily: fonts.semibold, fontSize: 13 },
  input: { minHeight: 50, borderWidth: 1, borderColor: G.line, borderRadius: 12, paddingHorizontal: 14, paddingVertical: 12,
           color: G.ink, fontFamily: fonts.regular, fontSize: 15, backgroundColor: "#FFFFFF" },
  error: { color: G.error, fontFamily: fonts.medium, fontSize: 13, lineHeight: 18 },
  row: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
  chip: { minHeight: 40, paddingHorizontal: 14, justifyContent: "center", borderRadius: 999, borderWidth: 1, borderColor: G.line,
          backgroundColor: "#FFFFFF" },
  chipOn: { borderColor: G.accent, backgroundColor: G.accent },
  chipText: { color: G.ink, fontFamily: fonts.medium, fontSize: 14 },
  chipTextOn: { color: "#FFFFFF", fontFamily: fonts.semibold },
  button: { alignSelf: "flex-start", minHeight: 40, paddingHorizontal: 16, borderRadius: 10, backgroundColor: G.accent,
            justifyContent: "center", marginTop: 4 },
  buttonText: { color: "#FFFFFF", fontFamily: fonts.semibold, fontSize: 14 },
  secondary: { backgroundColor: "#FFFFFF", borderWidth: 1, borderColor: G.line },
  secondaryText: { color: G.ink },
  sectionHead: { flexDirection: "row", alignItems: "flex-end", justifyContent: "space-between", gap: 12, paddingTop: 24,
                 paddingBottom: 12, borderBottomWidth: 1, borderBottomColor: G.track, marginBottom: 6 },
  sectionTitle: { color: G.ink, fontFamily: fonts.semibold, fontSize: 18, flexShrink: 1 },
  range: { color: G.muted, fontFamily: fonts.regular, fontSize: 12, textAlign: "right", flexShrink: 1 },
  banners: { gap: 8, marginTop: 16 },
  banner: { flexDirection: "row", alignItems: "center", gap: 10, borderWidth: 1, borderRadius: 12, paddingHorizontal: 14, paddingVertical: 12 },
  bannerText: { flex: 1, fontFamily: fonts.regular, fontSize: 13, lineHeight: 18 },
  bannerAction: { fontFamily: fonts.semibold, fontSize: 13 },
  line: { flexDirection: "row", alignItems: "flex-start", gap: 12, paddingVertical: 12, borderBottomWidth: 1, borderBottomColor: G.softLine },
  lineLabel: { flex: 1, color: G.muted, fontFamily: fonts.medium, fontSize: 14 },
  lineValue: { flexShrink: 1, color: G.ink, fontFamily: fonts.semibold, fontSize: 14, textAlign: "right" },
});
