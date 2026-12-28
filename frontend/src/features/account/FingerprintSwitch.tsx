import React, { useEffect, useState } from "react";
import { StyleSheet, Switch, Text, View } from "react-native";
import { Fingerprint } from "lucide-react-native";
import { useAuth } from "@/src/auth/AuthContext";
import { fingerprintOn, hasFingerprint, setFingerprint } from "@/src/auth/fingerprint";
import { refused } from "@/src/lib/messages";
import { colors, fonts, shadows } from "@/src/theme/tokens";

/** On Me, only on a phone whose owner has set up a fingerprint or face. */
export function FingerprintSwitch() {
  const { user } = useAuth();
  const [there] = useState(hasFingerprint);
  const [on, setOn] = useState(false);
  const [busy, setBusy] = useState(false);
  const id = user?.id;
  useEffect(() => { if (there && id) void fingerprintOn(id).then(setOn, () => undefined); }, [there, id]);
  if (!there || !id) return null;
  const change = async (next: boolean) => {
    setBusy(true);
    if (await setFingerprint(id, next)) setOn(next); else refused("Not changed.");
    setBusy(false);
  };
  return <View style={s.card}>
    <View style={s.icon}><Fingerprint size={17} color={colors.mutedFg} /></View>
    <View style={{ flex: 1 }}><Text style={s.label}>Open the app with fingerprint</Text><Text style={s.hint}>Your password always works too.</Text></View>
    <Switch testID="fingerprint-switch" value={on} disabled={busy} onValueChange={(next) => void change(next)} trackColor={{ true: colors.primary, false: colors.border }} />
  </View>;
}

const s = StyleSheet.create({
  card: { marginTop: 10, minHeight: 56, paddingHorizontal: 13, paddingVertical: 8, borderRadius: 18, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card, flexDirection: "row", alignItems: "center", gap: 10, ...shadows.sm },
  icon: { width: 30, height: 30, borderRadius: 10, alignItems: "center", justifyContent: "center", backgroundColor: colors.surface },
  label: { color: colors.foreground, fontFamily: fonts.medium, fontSize: 13 },
  hint: { marginTop: 1, color: colors.mutedFg, fontFamily: fonts.regular, fontSize: 11 },
});
