// "What for?" before a file with patients is made: one tap, or a few words for "Other" (2026-12-28, owner, no. 312).
import React, { useState } from "react";
import { Pressable, ScrollView, StyleSheet, Text, TextInput, useWindowDimensions, View } from "react-native";
import { Download } from "lucide-react-native";
import { BlurCard } from "@/src/components/BlurCard";
import { colors, fonts } from "@/src/theme/tokens";
import { REASONS, said, sent, type Why } from "./why";

export const KEPT = "Kept with this download: your name, the time, the reason, and the numbers of the patients in it.";

export function WhatFor({ value, onChange, disabled }: { value: Why | null; onChange: (why: Why) => void; disabled?: boolean }) {
  return <View style={{ alignSelf: "stretch" }}>
    <Text style={s.label}>WHAT FOR?</Text>
    <View style={{ gap: 8 }}>
      {REASONS.map(({ key, label }) => {
        const on = value?.reason === key;
        return <Pressable key={key} testID={`why-${key}`} accessibilityRole="radio" accessibilityState={{ checked: on }} disabled={disabled}
          onPress={() => onChange({ reason: key, words: value?.words })} style={[s.row, on && s.rowOn]}>
          <Text style={s.name}>{label}</Text>
          <View style={[s.dot, on && s.dotOn]}>{on && <View style={s.inner} />}</View>
        </Pressable>;
      })}
      {value?.reason === "other" && <>
        <TextInput testID="why-words" value={value.words ?? ""} onChangeText={(words) => onChange({ reason: "other", words })} editable={!disabled} maxLength={200}
          accessibilityLabel="What is the file for?" placeholder="What is the file for?" placeholderTextColor={colors.mutedFg} style={s.input} />
        <Text style={s.note}>Do not write a patient&apos;s name here.</Text>
      </>}
    </View>
  </View>;
}

/** The question on its own, over the page a file is taken from. Put it last inside the page's outer view. */
export function WhyCard({ title, message = "", error, busy = false, actions, onClose, children }: {
  title: string; message?: string; error?: string; busy?: boolean; onClose: () => void; children?: React.ReactNode;
  actions: { label: string; go: (why: Why) => void }[];
}) {
  const [why, setWhy] = useState<Why | null>(null);
  const { height } = useWindowDimensions();
  return <BlurCard testID="why-card" icon={Download} title={title} message={message} error={error} busy={busy} onBack={busy ? () => undefined : onClose}
    actions={[...actions.map(({ label, go }) => ({ label, disabled: !said(why), go: () => { if (said(why)) go(sent(why)); } })), { label: "Cancel", go: onClose }]}>
    <ScrollView nestedScrollEnabled style={[s.scroll, { maxHeight: Math.max(150, Math.min(420, height - 210 - 58 * (actions.length + 1))) }]} contentContainerStyle={{ gap: 12 }} keyboardShouldPersistTaps="handled">
      {children}
      <WhatFor value={why} onChange={setWhy} disabled={busy} />
      <Text style={s.note}>{KEPT}</Text>
    </ScrollView>
  </BlurCard>;
}

const s = StyleSheet.create({
  scroll: { alignSelf: "stretch", flexGrow: 0, marginTop: 10 },
  label: { marginBottom: 8, color: colors.mutedFg, fontFamily: fonts.semibold, fontSize: 12, letterSpacing: 1 },
  row: { minHeight: 46, flexDirection: "row", alignItems: "center", gap: 10, paddingHorizontal: 14, borderRadius: 12, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card },
  rowOn: { borderColor: colors.primary, backgroundColor: colors.primary + "0F" },
  name: { flex: 1, color: colors.foreground, fontFamily: fonts.semibold, fontSize: 14.5 },
  dot: { width: 20, height: 20, borderRadius: 10, borderWidth: 1.5, borderColor: colors.input, alignItems: "center", justifyContent: "center" },
  dotOn: { borderColor: colors.primary, backgroundColor: colors.primary },
  inner: { width: 7, height: 7, borderRadius: 4, backgroundColor: colors.white },
  input: { minHeight: 46, paddingHorizontal: 14, borderRadius: 12, borderWidth: 1, borderColor: colors.primary, color: colors.foreground, fontFamily: fonts.regular, fontSize: 15 },
  note: { color: colors.mutedFg, fontFamily: fonts.regular, fontSize: 12.5, lineHeight: 18 },
});
