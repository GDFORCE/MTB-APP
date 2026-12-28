// Whether a saved phone number or email is verified (owner, 2026-12-28): a small shield, or the word "Verify", which sends
// the code there and asks for it. The same on every profile page. Nothing when none is saved.
import React, { useCallback, useEffect, useState } from "react";
import { ActivityIndicator, KeyboardAvoidingView, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from "react-native";
import { Modal } from "@/src/components/Modal";
import { Mail, Phone, ShieldCheck } from "lucide-react-native";
import { api } from "@/src/api/client";
import { errorText } from "@/src/api/errorText";
import { useAuth } from "@/src/auth/AuthContext";
import { Small } from "@/src/components/ui";
import { say } from "@/src/lib/messages";
import { colors, fonts, radii, spacing } from "@/src/theme/tokens";

const WAIT = { phone: 60, email: 120 } as const;      // seconds before another code can be sent
const clock = (seconds: number) => `${Math.floor(seconds / 60)}:${String(seconds % 60).padStart(2, "0")}`;

export function ContactMark({ field }: { field: "phone" | "email" }) {
  const { user } = useAuth();
  const [open, setOpen] = useState(false);
  const close = useCallback(() => setOpen(false), []);
  const value = (user?.[field] || "").trim(), verified = field === "phone" ? user?.phone_verified : user?.email_verified;
  if (!value) return null;
  if (verified && !open) return <View testID={`verified-${field}`} accessible accessibilityLabel="Verified"><ShieldCheck size={13} color={colors.success} /></View>;
  return <>
    <Pressable testID={`verify-${field}`} accessibilityRole="button" accessibilityLabel={field === "phone" ? "Verify phone number" : "Verify email"}
      hitSlop={{ top: 14, bottom: 14, left: 10, right: 16 }} onPress={() => setOpen(true)} style={({ pressed }) => pressed && { opacity: 0.6 }}>
      <Text style={s.verify}>Verify</Text>
    </Pressable>
    {open && <VerifySheet field={field} value={field === "phone" && !value.startsWith("+") ? "+91" + value.replace(/\D/g, "") : value} onClose={close} />}
  </>;
}

export function VerifySheet({ field, value, onClose }: { field: "phone" | "email"; value: string; onClose: () => void }) {
  const { refresh } = useAuth();
  const [code, setCode] = useState("");
  const [busy, setBusy] = useState<"sending" | "checking" | "">("");
  const [error, setError] = useState("");
  const [ends, setEnds] = useState(0);            // when the code stops working; 0: none was sent
  const [again, setAgain] = useState(0);          // when another code can be sent
  const [now, setNow] = useState(Date.now());
  useEffect(() => { const timer = setInterval(() => setNow(Date.now()), 1000); return () => clearInterval(timer); }, []);

  const send = useCallback(async () => {
    setBusy("sending"); setError(""); setCode("");
    try {
      const { data } = await api.post("/auth/change-contact/start", { field, value });
      const at = Date.now();
      setNow(at); setEnds(at + (data?.expires_in || 600) * 1000); setAgain(at + WAIT[field] * 1000);
    } catch (e) { setError(errorText(e, "The code could not be sent. Try again in a moment.")); }
    finally { setBusy(""); }
  }, [field, value]);
  useEffect(() => { void send(); }, [send]);

  const check = async () => {
    setBusy("checking"); setError("");
    try {
      await api.post("/auth/change-contact/verify", { code });
      await refresh();
      onClose();
      say(field === "phone" ? "Phone number verified" : "Email verified");
    } catch (e: any) {
      const status = e?.response?.status;
      // Too many tries or too old: this code is gone, so only a new one helps.
      if (status === 429 || status === 404 || /expired/i.test(e?.response?.data?.detail || "")) { setEnds(0); setAgain(0); setCode(""); }
      setError(errorText(e, "The code could not be checked. Try again."));
      setBusy("");
    }
  };

  const left = Math.max(0, Math.ceil((ends - now) / 1000)), wait = Math.max(0, Math.ceil((again - now) / 1000)), old = ends > 0 && !left;
  const Icon = field === "phone" ? Phone : Mail, ready = code.length === 6 && left > 0 && !busy;
  return (
    <Modal visible transparent animationType="fade" onRequestClose={onClose}>
      <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : undefined} style={s.layer}>
        <ScrollView testID="verify-contact" accessibilityViewIsModal style={s.box} contentContainerStyle={s.card} keyboardShouldPersistTaps="handled">
          <View style={s.icon}><Icon size={22} color={colors.primary} /></View>
          <Text style={s.title}>{field === "phone" ? "Verify your phone number" : "Verify your email"}</Text>
          <Small style={s.text}>{busy === "sending" ? `Sending a code to ${value}…` : ends ? `Enter the 6-digit code sent to ${value}.` : `No code is waiting for ${value}.`}</Small>
          <TextInput testID="verify-code" accessibilityLabel="6-digit code" value={code} editable={left > 0 && !busy} keyboardType="number-pad" autoComplete="one-time-code"
            onChangeText={(text) => { setCode(text.replace(/\D/g, "").slice(0, 6)); setError(""); }} placeholder="000000" placeholderTextColor={colors.mutedFg + "99"} style={s.code} />
          {!!error && <Small testID="verify-error" color={colors.destructive} style={[s.text, { marginBottom: 8 }]}>{error}</Small>}
          {!busy && ends > 0 && !error && <Small style={s.text}>{old ? "This code no longer works. Send a new one." : `The code works for ${clock(left)}`}</Small>}
          <Pressable testID="verify-again" accessibilityRole="button" disabled={!!busy || wait > 0} onPress={() => void send()} style={[s.again, (!!busy || wait > 0) && { opacity: 0.45 }]}>
            <Small color={colors.primary} weight="700">{wait > 0 ? `Send again in ${clock(wait)}` : "Send again"}</Small>
          </Pressable>
          <View style={s.row}>
            <Pressable testID="verify-cancel" accessibilityRole="button" onPress={onClose} style={[s.button, s.outline]}><Small weight="700" color={colors.foreground}>Cancel</Small></Pressable>
            <Pressable testID="verify-confirm" accessibilityRole="button" disabled={!ready} onPress={() => void check()} style={[s.button, { backgroundColor: colors.primaryDeep }, !ready && { opacity: 0.45 }]}>
              {busy === "checking" ? <ActivityIndicator size="small" color={colors.primaryFg} /> : <Small weight="700" color={colors.primaryFg}>Verify</Small>}
            </Pressable>
          </View>
        </ScrollView>
      </KeyboardAvoidingView>
    </Modal>
  );
}

const s = StyleSheet.create({
  verify: { fontFamily: fonts.bold, fontSize: 12.5, color: colors.primary, textDecorationLine: "underline" },
  layer: { flex: 1, alignItems: "center", justifyContent: "center", paddingHorizontal: 28, paddingVertical: 16, backgroundColor: "rgba(10,25,48,0.45)" },
  box: { flexGrow: 0, width: "100%", maxWidth: 340, borderRadius: radii.xl, backgroundColor: colors.card },
  card: { padding: 22, alignItems: "center" },
  icon: { width: 48, height: 48, borderRadius: 24, alignItems: "center", justifyContent: "center", marginBottom: 12, backgroundColor: colors.primary + "1A" },
  title: { fontFamily: fonts.heading, fontSize: 18, color: colors.foreground, textAlign: "center", marginBottom: 6 },
  text: { textAlign: "center", lineHeight: 20 },
  code: { alignSelf: "stretch", minHeight: 50, marginVertical: 12, borderRadius: radii.md, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surface,
    textAlign: "center", letterSpacing: 8, fontFamily: fonts.semibold, fontSize: 20, color: colors.foreground },
  again: { minHeight: 44, justifyContent: "center", paddingHorizontal: 12 },
  row: { flexDirection: "row", gap: spacing.sm, alignSelf: "stretch", marginTop: 6 },
  button: { flex: 1, minHeight: 46, borderRadius: radii.pill, alignItems: "center", justifyContent: "center" },
  outline: { borderWidth: 1, borderColor: colors.border },
});
