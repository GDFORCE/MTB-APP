// A newly published version of the terms or the privacy policy: everyone accepts it once, over the blurred app. It
// cannot be closed another way than by accepting or signing out. Without internet it is not shown.
import React, { useCallback, useEffect, useState } from "react";
import { AppState, Pressable, ScrollView, StyleSheet, Text, useWindowDimensions, View } from "react-native";
import { Check, FileText } from "lucide-react-native";
import { api } from "@/src/api/client";
import { errorText } from "@/src/api/errorText";
import { useAuth } from "@/src/auth/AuthContext";
import { BlurCard } from "@/src/components/BlurCard";
import { Small } from "@/src/components/ui";
import { useReconnect } from "@/src/hooks/use-reconnect";
import { colors, fonts, radii } from "@/src/theme/tokens";
import { termsWords, type NewTerms } from "./newTerms";

export function NewTermsPopup() {
  const { signOut } = useAuth();
  const { height } = useWindowDimensions();
  const [waiting, setWaiting] = useState<NewTerms[]>([]);
  const [ticked, setTicked] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const ask = useCallback(async () => {
    try { const { data } = await api.get<NewTerms[]>("/auth/new-terms"); setWaiting(Array.isArray(data) ? data : []); }
    catch { /* asked again the next time the app is opened */ }
  }, []);
  useEffect(() => {
    void ask();
    const sub = AppState.addEventListener("change", (state) => { if (state === "active") void ask(); });
    return () => sub.remove();
  }, [ask]);
  useReconnect(ask);

  const terms = waiting[0];
  useEffect(() => { setTicked(false); setError(""); }, [terms?.id]);
  if (!terms) return null;

  const accept = async () => {
    setBusy(true); setError("");
    try { setWaiting((await api.post<NewTerms[]>(`/auth/new-terms/${terms.id}/accept`)).data); }
    catch (e) { setError(errorText(e, "Couldn't save this. Check your internet and try again.")); }
    finally { setBusy(false); }
  };
  const words = termsWords(terms);
  return (
    <BlurCard testID="new-terms" icon={FileText} title={words.title} message={words.about} error={error} busy={busy} onBack={() => undefined}
      actions={[{ label: "Accept and continue", go: () => void accept(), disabled: !ticked }, { label: "Sign out", go: () => void signOut() }]}>
      <ScrollView nestedScrollEnabled testID="new-terms-text" style={[s.text, { maxHeight: Math.max(120, height * 0.32) }]} contentContainerStyle={{ padding: 12 }} persistentScrollbar>
        <Text selectable style={s.words}>{terms.content}</Text>
      </ScrollView>
      <Pressable testID="new-terms-tick" accessibilityRole="checkbox" accessibilityState={{ checked: ticked }} hitSlop={6} onPress={() => setTicked(!ticked)} style={s.tick}>
        <View style={[s.box, ticked && s.boxOn]}>{ticked ? <Check size={14} color={colors.white} strokeWidth={3} /> : null}</View>
        <Small color={colors.foreground} style={{ flex: 1 }}>{words.tick}</Small>
      </Pressable>
    </BlurCard>
  );
}

const s = StyleSheet.create({
  text: { alignSelf: "stretch", flexGrow: 0, marginTop: 14, borderRadius: radii.lg, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.background },
  words: { fontFamily: fonts.regular, fontSize: 14, lineHeight: 21, color: colors.foreground },
  tick: { alignSelf: "stretch", minHeight: 44, flexDirection: "row", alignItems: "center", gap: 10, marginTop: 8 },
  box: { width: 22, height: 22, borderRadius: 6, borderWidth: 2, borderColor: colors.primary, alignItems: "center", justifyContent: "center" },
  boxOn: { backgroundColor: colors.primary },
});
