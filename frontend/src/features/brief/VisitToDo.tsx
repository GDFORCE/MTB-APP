// What has to be done for a patient at a visit, and which PI sees them. Used by the visit pop-ups.
import React, { useState } from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";
import { Stethoscope } from "lucide-react-native";
import { colors, fonts } from "@/src/theme/tokens";

const SHOWN = 6;

/** The PI this patient is seen by; nothing for a PI, whose own patient it is. */
export function SeenBy({ pi }: { pi?: string | null }) {
  if (!pi) return null;
  return <View style={s.pi} testID="visit-pi">
    <View style={s.piIcon}><Stethoscope size={17} color={colors.primary} /></View>
    <View style={{ flex: 1 }}><Text style={s.piLabel}>PI for this patient</Text><Text style={s.piName}>{pi}</Text></View>
  </View>;
}

export function VisitToDo({ items }: { items: string[] }) {
  const [all, setAll] = useState(false);
  if (!items.length) return null;
  return <View testID="visit-to-do">
    <Text style={s.section}>{`TO DO AT THIS VISIT · ${items.length}`}</Text>
    <View style={s.list}>
      {(all ? items : items.slice(0, SHOWN)).map((item, i) => <View key={`${item}${i}`} style={[s.row, i > 0 && s.line]}>
        <Text style={s.number}>{i + 1}</Text><Text style={s.item}>{item}</Text></View>)}
      {items.length > SHOWN && <Pressable testID="visit-to-do-all" accessibilityRole="button" onPress={() => setAll(!all)} style={[s.more, s.line]}>
        <Text style={s.moreText}>{all ? "Show less" : `Show all ${items.length}`}</Text></Pressable>}
    </View>
  </View>;
}

const s = StyleSheet.create({
  pi: { flexDirection: "row", alignItems: "center", gap: 11, marginBottom: 10, paddingHorizontal: 12, paddingVertical: 10, borderRadius: 14, backgroundColor: `${colors.primary}10` },
  piIcon: { width: 34, height: 34, borderRadius: 17, alignItems: "center", justifyContent: "center", backgroundColor: "#FFFFFF" },
  piLabel: { color: colors.mutedFg, fontFamily: fonts.medium, fontSize: 12 },
  piName: { marginTop: 1, color: colors.foreground, fontFamily: fonts.bold, fontSize: 15 },
  section: { marginTop: 18, marginBottom: 8, color: colors.mutedFg, fontFamily: fonts.bold, fontSize: 12, letterSpacing: 0.8 },
  list: { borderWidth: 1, borderColor: colors.border, borderRadius: 14, overflow: "hidden" },
  row: { minHeight: 42, flexDirection: "row", alignItems: "center", gap: 10, paddingHorizontal: 14, paddingVertical: 9 },
  line: { borderTopWidth: 1, borderTopColor: colors.border },
  number: { minWidth: 18, color: colors.mutedFg, fontFamily: fonts.bold, fontSize: 13 },
  item: { flex: 1, color: colors.foreground, fontFamily: fonts.medium, fontSize: 14 },
  more: { minHeight: 44, alignItems: "center", justifyContent: "center" },
  moreText: { color: colors.primary, fontFamily: fonts.bold, fontSize: 13.5 },
});
