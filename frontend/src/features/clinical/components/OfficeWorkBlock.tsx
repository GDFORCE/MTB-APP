// "Needs your action" on the Home of a hospital's or SMO's administrator: one small line for each kind of work.
import React from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";
import { workGroups, type OfficeWork } from "../officeWork";

export function OfficeWorkBlock({ rows, onOpen }: { rows: OfficeWork[]; onOpen: () => void }) {
  return (
    <View testID="office-work" style={s.card}>
      {workGroups(rows).map((g, i) => (
        <Pressable key={g.kind} testID={`to-do-${g.kind}`} accessibilityRole="button" accessibilityLabel={`${g.title}, ${g.count}: ${g.under}`} onPress={onOpen}
          style={({ pressed }) => [s.row, i > 0 && s.line, pressed && { opacity: 0.7 }]}>
          <View style={{ flex: 1, minWidth: 0 }}>
            <Text style={s.title}>{g.title}</Text>
            <Text style={s.under} numberOfLines={1}>{g.under}</Text>
          </View>
          <Text style={s.count}>{g.count}</Text>
        </Pressable>
      ))}
    </View>
  );
}

const s = StyleSheet.create({
  card: { backgroundColor: "#FFFFFF", borderRadius: 18, borderWidth: 1, borderColor: "#DDE3EA", overflow: "hidden" },
  row: { minHeight: 48, flexDirection: "row", alignItems: "center", gap: 12, paddingHorizontal: 14, paddingVertical: 7 },
  line: { borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: "#C9D2DD" },
  title: { color: "#0F1B2D", fontSize: 13, fontWeight: "600" },
  under: { marginTop: 2, color: "#556275", fontSize: 11.5 },
  count: { flexShrink: 0, color: "#0F1B2D", fontSize: 14, fontWeight: "700", fontVariant: ["tabular-nums"] },
});
