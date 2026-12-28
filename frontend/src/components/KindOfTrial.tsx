// The kind of trial and its CDSCO number (no. 250), in every form that edits a trial. Nothing here stops a save.
import React from "react";
import { Pressable, StyleSheet, Text, TextInput, View } from "react-native";
import { colors, fonts } from "@/src/theme/tokens";

export type TrialKind = "" | "regulatory" | "academic";
const KINDS: [TrialKind, string][] = [["regulatory", "Regulatory"], ["academic", "Academic"]];

export function KindOfTrial({ kind, cdsco, onChange }: { kind: TrialKind; cdsco: string; onChange: (kind: TrialKind, cdsco: string) => void }) {
  return <View style={{ gap: 12 }}>
    <View>
      <Text style={s.label}>Kind of trial</Text>
      <View style={{ flexDirection: "row", gap: 8 }}>
        {KINDS.map(([id, label]) => <Pressable key={id} testID={`trial-kind-${id}`} accessibilityRole="radio" accessibilityState={{ selected: kind === id }} aria-checked={kind === id}
          onPress={() => onChange(id, id === "academic" ? "" : cdsco)} style={[s.chip, kind === id && s.chipOn]}>
          <Text style={[s.chipText, kind === id && { color: colors.primaryFg }]}>{label}</Text>
        </Pressable>)}
      </View>
    </View>
    {kind !== "academic" && <View>
      <Text style={s.label}>CDSCO number (regulatory trials only)</Text>
      <TextInput testID="trial-cdsco" value={cdsco} onChangeText={(v) => onChange(kind, v)} maxLength={60} autoCapitalize="characters"
        placeholder="CT/ND/000/2026" placeholderTextColor={colors.mutedFg} style={s.input} />
    </View>}
  </View>;
}

const s = StyleSheet.create({
  label: { marginBottom: 7, color: colors.foreground, fontFamily: fonts.semibold, fontSize: 13 },
  chip: { flex: 1, minHeight: 44, alignItems: "center", justifyContent: "center", borderRadius: 12, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card },
  chipOn: { borderColor: colors.primary, backgroundColor: colors.primary },
  chipText: { color: colors.foreground, fontFamily: fonts.semibold, fontSize: 14 },
  input: { minHeight: 46, borderRadius: 12, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card, paddingHorizontal: 13, color: colors.foreground, fontFamily: fonts.regular, fontSize: 15 },
});
