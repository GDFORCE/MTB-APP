import React, { useEffect, useRef, useState } from "react";
import { View, Text, TextInput, StyleSheet, ScrollView, Pressable, KeyboardAvoidingView, Platform, ActivityIndicator } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { useLocalSearchParams, useRouter } from "expo-router";
import { AxiosError } from "axios";
import { Ticket, ArrowRight, UserCheck, AlertCircle, Clock, XCircle, CheckCircle2 } from "lucide-react-native";
import { api } from "@/src/api/client";
import { errorText } from "@/src/api/errorText";
import { holdInvite } from "@/src/features/auth/formMemory";
import { colors, spacing, radii, fonts } from "@/src/theme/tokens";
import { Eyebrow, Body, Small } from "@/src/components/ui";
import { AuthHeader } from "@/src/components/AuthHeader";
import { BlurCard } from "@/src/components/BlurCard";
import { Rise } from "@/src/components/Rise";
import { Springy } from "@/src/components/Springy";

// Resolved from GET /api/invitations/{token}: the admin who sent the invite already
// chose the org/site and the role — the invitee only accepts, never edits them.
interface ResolvedInvite {
  org: string;
  site: string;
  role: string;
  inviter: string;
  admin_name?: string;
  org_name?: string;
  full_name?: string;
  designation?: string;
  phone?: string;
  dob?: string;
  gender?: string;
  for_name?: string;
  language?: string;
  email: string;
  has_account?: boolean; // this patient already uses the app
  status: string; // pending | expired | cancelled | accepted
  expires_at: string;
}

const ROLE_LABELS: Record<string, string> = {
  sponsor: "Sponsor", cro: "CRO", smo: "SMO Manager", site: "Site / Hospital",
  pi: "Principal Investigator", crc: "Research Coordinator (CRC)", patient: "Patient",
};
const roleLabel = (r?: string) => (r ? ROLE_LABELS[r] || r : "Organization member");
const normalizeInviteCode = (value: string) => {
  let raw = value.trim();
  // A pasted link: the code stands after the # (or at the end of an older link).
  if (/[/#?]/.test(raw)) raw = raw.split("#").pop()!.split("?")[0].replace(/\/+$/, "").split("/").pop() || raw;
  const compact = raw.replace(/[^a-z0-9]/gi, "");
  if (compact.slice(0, 3).toUpperCase() === "MTB") {
    const suffix = compact.slice(3, 11).toUpperCase();
    const groups = suffix.match(/.{1,4}/g) || [];
    return ["MTB", ...groups].join("-");
  }
  return /^[a-f0-9]{32}$/i.test(compact) ? compact.toLowerCase() : raw;
};

// UI copy for a resolved-but-not-acceptable invite, keyed by effective status.
const PATIENT_CLOSED = { title: "This invitation is no longer open", note: "Ask your study doctor." };
const STATE_INFO: Record<string, { icon: React.ReactNode; title: string; note: string; tone: string }> = {
  expired: { icon: <Clock size={18} color={colors.accent} />, title: "This invitation has expired", note: "Ask the person who invited you to send it again. After that, this same code works here.", tone: colors.accent },
  cancelled: { icon: <XCircle size={18} color={colors.destructive} />, title: "This invitation was cancelled", note: "Ask the person who invited you for a new one.", tone: colors.destructive },
  accepted: { icon: <CheckCircle2 size={18} color={colors.success} />, title: "Already accepted", note: "This invitation has already been accepted. You can sign in to your account.", tone: colors.success },
};

export default function JoinInvite() {
  const router = useRouter();
  // Filled in when the person came by the link in the invitation.
  const { code: linked } = useLocalSearchParams<{ code?: string }>();
  const [code, setCode] = useState(() => normalizeInviteCode(linked || ""));
  const [codeFocused, setCodeFocused] = useState(false);
  const [phase, setPhase] = useState<"idle" | "loading" | "resolved" | "error" | "account">("idle");
  const [invite, setInvite] = useState<ResolvedInvite | null>(null);
  const [errorMsg, setErrorMsg] = useState("");
  const [fromLink, setFromLink] = useState(false);

  const canVerify = code.trim().length >= 4;
  const isAccepted = phase === "resolved" && invite?.status === "accepted";

  const onCodeChange = (t: string) => {
    // A letter changed in the middle stays as typed: putting the dashes back would move the cursor to the end.
    const middle = !!code && !t.startsWith(code) && !code.startsWith(t) && Math.abs(t.length - code.length) <= 1;
    const read = middle ? t : normalizeInviteCode(t);
    setCode(read);
    setFromLink(t.includes("/") && /^MTB-/.test(read));
    if (phase !== "idle") { setPhase("idle"); setInvite(null); setErrorMsg(""); }
  };

  const verify = async () => {
    const token = normalizeInviteCode(code);
    if (token.length < 4) return;
    setPhase("loading");
    setInvite(null);
    setErrorMsg("");
    try {
      const res = await api.get<ResolvedInvite>(`/invitations/${encodeURIComponent(token)}`);
      if (res.data.status === "pending" && res.data.has_account) {
        setInvite(res.data);
        setPhase("account");
        return;
      }
      if (res.data.status === "pending") {
        setPhase("idle");
        holdInvite({ ...res.data, token, role: res.data.role || "patient" });
        router.push({
          pathname: "/(auth)/register",
          params: { role: res.data.role || "patient", invited: "1" },
        });
        return;
      }
      setInvite(res.data);
      setPhase("resolved");
    } catch (e) {
      const status = (e as AxiosError)?.response?.status;
      setErrorMsg(
        status === 404
          ? "We couldn't find an invitation for that code. Double-check it with the person who invited you."
          : status === 429
            ? "Too many codes tried. Please wait a minute and try again."
            : status === 409      // the study takes no new patients
            ? errorText(e, "This invitation cannot be used now. Contact your study team.")
            : "Something went wrong while checking this code. Please try again in a moment."
      );
      setPhase("error");
    }
  };

  const checked = useRef(false);
  useEffect(() => {
    if (!linked || checked.current) return;
    checked.current = true;
    void verify();
  }); // once, for the code that came with the link

  const stateInfo = phase === "resolved" && invite && invite.status !== "pending"
    ? { ...STATE_INFO[invite.status], ...(invite.status === "cancelled" && invite.role === "patient" ? PATIENT_CLOSED : {}) } : null;

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: colors.background }} edges={["top", "bottom"]}>
      <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : "height"} style={{ flex: 1 }}>
        <AuthHeader
          eyebrow="Join with an invitation"
          title="Enter your invite"
          subtitle="Type or paste the code you got by SMS or email from the person who invited you."
          onBack={() => (router.canGoBack() ? router.back() : router.replace("/(auth)/welcome"))}
        />

        <ScrollView contentContainerStyle={{ paddingHorizontal: spacing.lg, paddingTop: spacing.sm, paddingBottom: spacing.lg }} keyboardShouldPersistTaps="handled" showsVerticalScrollIndicator={false}>
          {/* Code entry */}
          <Rise delay={160}>
            <View style={s.card}>
              <View style={{ flexDirection: "row", alignItems: "center", gap: 8, marginBottom: 12 }}>
                <View style={s.iconBadge}><Ticket size={14} color={colors.primary} /></View>
                <Eyebrow color={colors.mutedFg}>Invitation code</Eyebrow>
              </View>
              <TextInput
                value={code}
                onChangeText={onCodeChange}
                onFocus={() => setCodeFocused(true)}
                onBlur={() => setCodeFocused(false)}
                autoCapitalize="characters"
                autoCorrect={false}
                // Android puts the caret after the placeholder text, so a centered field
                // shows it far right. Dropping the placeholder on focus re-centers the caret.
                placeholder={codeFocused ? "" : "Enter invitation code"}
                accessibilityLabel="Invitation code"
                placeholderTextColor={colors.mutedFg + "66"}
                style={s.codeInput}
              />
              {fromLink && phase === "idle" && <Small testID="invite-from-link" color={colors.success} style={{ textAlign: "center", marginTop: 8 }}>Code found in your link.</Small>}
              {phase !== "resolved" && (
                <Pressable testID="invite-check" onPress={verify} disabled={!canVerify || phase === "loading"} style={[s.next, canVerify ? { backgroundColor: colors.secondary } : { backgroundColor: colors.surface }]}>
                  {phase === "loading" ? (
                    <ActivityIndicator size="small" color={colors.primary} />
                  ) : (
                    <Text style={{ fontFamily: fonts.bold, fontSize: 14, color: canVerify ? colors.primary : colors.mutedFg }}>Check invite</Text>
                  )}
                </Pressable>
              )}
            </View>
          </Rise>

          {/* Error state (not found / network / accept failure) */}
          {phase === "error" && (
            <Rise delay={40}>
              <View style={s.errorCard}>
                <AlertCircle size={18} color={colors.destructive} />
                <Small color={colors.destructive} style={{ flex: 1, lineHeight: 19 }}>{errorMsg}</Small>
              </View>
            </Rise>
          )}

          {/* Resolved but not acceptable (expired / cancelled / accepted) */}
          {stateInfo && (
            <Rise delay={40}>
              <View style={[s.stateCard, { borderColor: stateInfo.tone + "40", backgroundColor: stateInfo.tone + "12" }]}>
                <View style={{ flexDirection: "row", alignItems: "center", gap: 8, marginBottom: 6 }}>
                  {stateInfo.icon}
                  <Body weight="700" style={{ fontSize: 15, color: stateInfo.tone }}>{stateInfo.title}</Body>
                </View>
                <Small style={{ lineHeight: 19 }}>{stateInfo.note}</Small>
                {invite && (invite.org || invite.role) ? (
                  <Small style={{ marginTop: 8 }}>Invite for {roleLabel(invite.role)}{invite.org ? ` · ${invite.org}` : ""}</Small>
                ) : null}
              </View>
            </Rise>
          )}

        </ScrollView>

        {isAccepted && (
          <View style={s.footer}>
            <Springy onPress={() => router.push("/(auth)/sign-in")} style={[s.cta, { backgroundColor: colors.primary }]}>
              <Text style={{ fontFamily: fonts.bold, fontSize: 15, color: colors.primaryFg }}>Go to sign in</Text>
              <ArrowRight size={16} color={colors.primaryFg} />
            </Springy>
          </View>
        )}
      </KeyboardAvoidingView>
      {phase === "account" && (
        <BlurCard
          testID="invite-has-account"
          icon={UserCheck}
          title="You already have an account"
          message={`Sign in to join this new study${invite?.org ? ` at ${invite.org}` : ""}. The invitation is waiting on your Home page.`}
          actions={[{ label: "Sign In", go: () => { setPhase("idle"); router.push("/(auth)/sign-in"); } }, { label: "Close", go: () => setPhase("idle") }]}
          onBack={() => setPhase("idle")}
        />
      )}
    </SafeAreaView>
  );
}

const s = StyleSheet.create({
  card: { borderRadius: radii.xl, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card, padding: spacing.md + 4 },
  iconBadge: { width: 28, height: 28, borderRadius: 999, backgroundColor: colors.secondary, alignItems: "center", justifyContent: "center" },
  codeInput: { borderRadius: radii.md, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.background, paddingHorizontal: 16, paddingVertical: 14, textAlign: "center", fontFamily: fonts.mono, fontSize: 16, letterSpacing: 2, color: colors.foreground },
  next: { marginTop: 12, paddingVertical: 12, borderRadius: radii.pill, alignItems: "center", justifyContent: "center" },
  errorCard: { flexDirection: "row", alignItems: "flex-start", gap: 10, marginTop: spacing.lg, borderRadius: radii.lg, borderWidth: 1, borderColor: colors.destructive + "40", backgroundColor: colors.destructive + "12", padding: spacing.md },
  stateCard: { marginTop: spacing.lg, borderRadius: radii.xl, borderWidth: 1, padding: spacing.md + 4 },
  footer: { paddingHorizontal: spacing.lg, paddingVertical: spacing.md, borderTopWidth: 1, borderTopColor: colors.border, backgroundColor: colors.background },
  cta: { flexDirection: "row", gap: 8, paddingVertical: 15, borderRadius: radii.pill, alignItems: "center", justifyContent: "center" },
});
