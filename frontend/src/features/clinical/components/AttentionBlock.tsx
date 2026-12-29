import React from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";
import { AlertTriangle, CalendarClock, CalendarSync, CheckCircle2, HelpCircle, UserPlus } from "lucide-react-native";
import { AttentionKind, AttentionRow } from "../attention";

const RED = "#C23030", AMBER = "#8F5500", BLUE = "#1B5FC1";
const LOOK: Record<AttentionKind, { color: string; icon: any }> = {
  window_closes_today: { color: RED, icon: AlertTriangle },
  overdue_visit: { color: RED, icon: AlertTriangle },
  brief_decision: { color: AMBER, icon: HelpCircle },
  visit_today: { color: BLUE, icon: CalendarClock },
  team_request: { color: AMBER, icon: UserPlus },
  schedule_confirm: { color: BLUE, icon: CalendarSync },
};

export function AttentionBlock({ rows, summary, onOpen }: {
  rows: AttentionRow[]; summary: string; onOpen: (row: AttentionRow) => void;
}) {
  if (!rows.length) {
    return (
      <View style={[s.card, s.clear]}>
        <CheckCircle2 size={18} color="#1E7A46" />
        <Text style={s.clearText}>Nothing needs you today</Text>
      </View>
    );
  }
  return (
    <View style={s.card}>
      {rows.slice(0, 3).map((row) => {
        const { color, icon: Icon } = LOOK[row.kind];
        // A hospital's or SMO's office looks over everybody's patients: two short lines each, red only for what is late.
        if (row.trial !== undefined) return (
          <Pressable key={row.key} testID={`attention-${row.key}`} accessibilityRole="button" onPress={() => onOpen(row)}
            accessibilityLabel={[row.subject, row.what, row.when, row.trial, row.pi || "No PI yet"].filter(Boolean).join(", ")}
            style={({ pressed }) => [s.small, pressed && { opacity: 0.7 }]}>
            <View style={s.smallTop}>
              <Text style={s.smallTitle} numberOfLines={1}>{row.subject}<Text style={s.smallWhat}>{`  ${row.what}`}</Text></Text>
              <Text style={[s.smallWhen, color === RED && { color: RED }]}>{row.when}</Text>
            </View>
            <Text style={s.smallUnder} numberOfLines={1}>{[row.trial, row.pi || "No PI yet"].filter(Boolean).join(" · ")}</Text>
          </Pressable>
        );
        return (
          <Pressable
            key={row.key}
            testID={`attention-${row.key}`}
            accessibilityRole="button"
            accessibilityLabel={`${row.subject}, ${row.what}, ${row.when}`}
            onPress={() => onOpen(row)}
            style={({ pressed }) => [s.row, pressed && { opacity: 0.7 }]}
          >
            <View style={[s.icon, { backgroundColor: `${color}1A` }]}><Icon size={17} color={color} /></View>
            <View style={s.body}>
              <View style={s.top}>
                <Text style={s.subject}>{row.subject}</Text>
                <Text style={[s.when, { color }]}>{row.when}</Text>
              </View>
              <Text style={s.what} numberOfLines={2}>{row.what}</Text>
            </View>
          </Pressable>
        );
      })}
      <Text style={s.summary}>{summary}</Text>
    </View>
  );
}

const s = StyleSheet.create({
  card: { backgroundColor: "#FFFFFF", borderRadius: 18, borderWidth: 1, borderColor: "#DDE3EA", overflow: "hidden" },
  clear: { flexDirection: "row", alignItems: "center", gap: 10, padding: 16 },
  clearText: { flex: 1, color: "#0F1B2D", fontSize: 14, fontWeight: "600" },
  row: { minHeight: 60, flexDirection: "row", alignItems: "center", gap: 12, paddingHorizontal: 14, paddingVertical: 10, borderBottomWidth: 1, borderBottomColor: "#DDE3EA" },
  icon: { width: 34, height: 34, borderRadius: 17, alignItems: "center", justifyContent: "center" },
  body: { flex: 1, minWidth: 0 },
  top: { flexDirection: "row", flexWrap: "wrap", justifyContent: "space-between", columnGap: 8 },
  subject: { flexShrink: 1, color: "#0F1B2D", fontSize: 14, fontWeight: "700" },
  when: { fontSize: 12, lineHeight: 19, fontWeight: "700" },
  what: { marginTop: 2, color: "#556275", fontSize: 13 },
  small: { minHeight: 48, justifyContent: "center", paddingHorizontal: 14, paddingVertical: 7, borderBottomWidth: StyleSheet.hairlineWidth, borderBottomColor: "#C9D2DD" },
  smallTop: { flexDirection: "row", alignItems: "baseline", gap: 10 },
  smallTitle: { flex: 1, minWidth: 0, color: "#0F1B2D", fontSize: 13, fontWeight: "600" },
  smallWhat: { color: "#556275", fontWeight: "400" },
  smallWhen: { flexShrink: 0, color: "#556275", fontSize: 11.5, fontWeight: "600" },
  smallUnder: { marginTop: 2, color: "#556275", fontSize: 11.5 },
  summary: { paddingHorizontal: 14, paddingVertical: 10, backgroundColor: "#EDF1F6", color: "#556275", fontSize: 12, fontWeight: "600" },
});
