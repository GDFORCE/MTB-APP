// "Dr. Meera Iyer wants to invite Priya Nair": the administrator sends the invitation or says no, with a short reason.
import React, { useState } from "react";
import { ActivityIndicator, Pressable, StyleSheet, TextInput, View } from "react-native";
import { UserPlus } from "lucide-react-native";
import { errorText } from "@/src/api/errorText";
import { Body, Small } from "@/src/components/ui";
import { say } from "@/src/lib/messages";
import { colors, fonts, radii } from "@/src/theme/tokens";
import { declineRequest, sendRequest } from "./api";

export function TeamRequestCard({ id, title, under, email, problem, name, asker, onAnswered }: {
  id: string; title: string; under: string; email: string; problem?: string;
  /** The person to invite, and who asked. */
  name: string; asker: string; onAnswered: () => Promise<void> | void;
}) {
  const [saying, setSaying] = useState(false);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState<"" | "send" | "no">("");
  const [error, setError] = useState("");
  const answer = async (what: "send" | "no") => {
    if (busy) return;
    setBusy(what); setError("");
    try {
      if (what === "send") await sendRequest(id); else await declineRequest(id, reason.trim());
      say(what === "send" ? `Invitation sent to ${name}.` : `${asker} is told that ${name} is not invited.`);
      await onAnswered();
    } catch (e: any) {
      const why = errorText(e, "This did not work. Check your internet and try again.");
      setError(why); setBusy("");
      // Another administrator was quicker, or the person took it back: nothing is left to answer here.
      if (e?.response?.status === 404 || /already|took this request back/.test(why)) { say(why); await onAnswered(); }
    }
  };
  const button = (what: "send" | "no", label: string, go: () => void, main: boolean, off = false) => (
    <Pressable testID={`team-request-${what}-${id}`} accessibilityRole="button" disabled={!!busy || off} onPress={go}
      style={({ pressed }) => [s.button, main && s.main, (pressed || off) && { opacity: 0.6 }]}>
      {busy === what ? <ActivityIndicator color={main ? colors.white : colors.primary} /> : <Small weight="700" color={main ? colors.white : colors.primary}>{label}</Small>}
    </Pressable>
  );
  return (
    <View testID={`team-request-${id}`} style={s.card}>
      <View style={s.top}>
        <View style={s.icon}><UserPlus size={18} color={colors.primary} /></View>
        <View style={{ flex: 1, minWidth: 0 }}>
          <Body weight="700">{title}</Body>
          <Small style={s.line}>{under}</Small>
          <Small selectable style={s.line}>{email}</Small>
        </View>
      </View>
      {problem && !error ? <Small color={colors.destructive} style={s.line}>{problem}</Small> : null}
      {saying ? <>
        <TextInput testID={`team-request-reason-${id}`} value={reason} onChangeText={(v) => { setReason(v); setError(""); }} maxLength={300} autoFocus
          placeholder={`Why not? ${asker} will read this.`} placeholderTextColor={colors.mutedFg} style={s.input} />
      </> : null}
      {error ? <Small testID="team-request-error" color={colors.destructive} style={s.line}>{error}</Small> : null}
      <View style={s.buttons}>
        {saying ? <>{button("send", "Go back", () => { setSaying(false); setError(""); }, false)}{button("no", "Say no", () => void answer("no"), true, reason.trim().length < 2)}</>
          : <>{button("no", "No", () => setSaying(true), false)}{button("send", "Send invitation", () => void answer("send"), true)}</>}
      </View>
    </View>
  );
}

const s = StyleSheet.create({
  card: { padding: 14, gap: 4, borderTopWidth: 1, borderTopColor: colors.border },
  top: { flexDirection: "row", alignItems: "flex-start", gap: 12 },
  icon: { width: 38, height: 38, borderRadius: 19, alignItems: "center", justifyContent: "center", backgroundColor: colors.secondary },
  line: { marginTop: 2, lineHeight: 19 },
  input: { marginTop: 10, minHeight: 46, paddingHorizontal: 13, borderRadius: 12, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.background, color: colors.foreground, fontFamily: fonts.regular, fontSize: 14 },
  buttons: { flexDirection: "row", gap: 10, marginTop: 12 },
  button: { flex: 1, minHeight: 44, alignItems: "center", justifyContent: "center", borderRadius: radii.pill, borderWidth: 1, borderColor: colors.primary + "55", backgroundColor: colors.card },
  main: { flex: 1.5, borderColor: colors.primary, backgroundColor: colors.primary },
});
