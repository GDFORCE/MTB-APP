import React, { useState } from "react";
import { View, TextInput, StyleSheet, ScrollView, Pressable, KeyboardAvoidingView, Platform } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { useRouter } from "expo-router";
import { Eye, EyeOff, ArrowLeft, Lock } from "lucide-react-native";
import { colors, spacing, radii } from "@/src/theme/tokens";
import { Eyebrow, H1, Small, Button } from "@/src/components/ui";
import { MtbLogo } from "@/src/components/MtbLogo";
import { BlurCard } from "@/src/components/BlurCard";
import { SoftBackground } from "@/src/components/SoftBackground";
import { signedOutQuietly } from "@/src/auth/quiet";
import { useAuth } from "@/src/auth/AuthContext";
import { cleanEmail } from "@/src/lib/email";
import { errorText } from "@/src/api/errorText";

// A little darker than the usual teal, to stay readable on the coloured glow.
const TEAL = "#07695F";

export default function SignIn() {
  const router = useRouter();
  const { signIn } = useAuth();
  const [email, setEmail] = useState("");
  const [password, setPassword] = useState("");
  const [showPw, setShowPw] = useState(false);
  const [error, setError] = useState("");
  // The account may not be used: suspended, or removed from its organization.
  const [closed, setClosed] = useState("");
  const [loading, setLoading] = useState(false);
  const [quiet] = useState(signedOutQuietly);

  const submit = async () => {
    const missing = !email.trim() ? "Enter your email or phone." : !password ? "Enter your password." : "";
    if (missing) { setError(missing); return; }
    setLoading(true); setError("");
    try { await signIn(cleanEmail(email), password); }
    catch (e: any) {
      const text = errorText(e, "Sign in did not work. Please try again.");
      if (e?.response?.headers?.["x-account-closed"]) setClosed(text); else setError(text);
    }
    finally { setLoading(false); }
  };

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: colors.background }} edges={["top", "bottom"]}>
      <SoftBackground />
      <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : "height"} style={{ flex: 1 }}>
        <ScrollView contentContainerStyle={s.container} keyboardShouldPersistTaps="handled">
          <Pressable testID="signin-back" accessibilityLabel="Back" onPress={() => (router.canGoBack() ? router.back() : router.replace("/(auth)/welcome"))} hitSlop={12} style={s.back}><ArrowLeft size={22} color={colors.foreground} /></Pressable>
          <View style={{ alignItems: "center", marginTop: spacing.md }}>
            <MtbLogo size={64} />
            <Eyebrow color={TEAL} style={{ marginTop: spacing.md }}>My Trial Board</Eyebrow>
            <H1 style={{ marginTop: 6 }}>Welcome back.</H1>
            <Small testID="signin-line" style={{ marginTop: 6, textAlign: "center" }}>{quiet ? "You were signed out because the app was not used for 15 minutes." : "Sign in to open your trial board"}</Small>
          </View>

          <View style={{ marginTop: spacing.xl }}>
            <Small color={colors.foreground} style={{ marginBottom: 6, fontWeight: "600" as any }}>Email or Phone</Small>
            <TextInput
              testID="signin-email"
              value={email}
              onChangeText={setEmail}
              autoCapitalize="none"
              keyboardType="default"
              textContentType="username"
              autoComplete="email"
              importantForAutofill="yes"
              accessibilityLabel="Email or phone"
              style={s.input}
            />

            <Small color={colors.foreground} style={{ marginBottom: 6, marginTop: spacing.md, fontWeight: "600" as any }}>Password</Small>
            <View style={{ position: "relative" }}>
              <TextInput
                testID="signin-password"
                value={password}
                onChangeText={setPassword}
                secureTextEntry={!showPw}
                textContentType="password"
                autoComplete="current-password"
                importantForAutofill="yes"
                style={[s.input, { paddingRight: 48 }]}
              />
              <Pressable testID="toggle-password" onPress={() => setShowPw(!showPw)} style={s.eye}>
                {showPw ? <EyeOff size={20} color={colors.mutedFg} /> : <Eye size={20} color={colors.mutedFg} />}
              </Pressable>
            </View>
            {error ? <Small color={colors.destructive} style={{ marginTop: 8 }}>{error}</Small> : null}

            <View style={s.loginOptions}>
              <Pressable onPress={() => router.push("/(auth)/forgot-password")} hitSlop={8}>
                <Small color={TEAL} style={{ fontWeight: "700" as any }}>Forgot?</Small>
              </Pressable>
            </View>
          </View>

          <View style={{ marginTop: spacing.xl, gap: spacing.md }}>
            <Button testID="signin-submit-button" onPress={submit} loading={loading}>Sign In</Button>
            <Pressable
              testID="signin-contact-support"
              onPress={() => router.push("/(auth)/login-support")}
              hitSlop={8}
            >
              <Small color={colors.primary} style={{ textAlign: "center", fontWeight: "700" as any }}>
                Having trouble signing in? Contact Support
              </Small>
            </Pressable>
            <Pressable onPress={() => router.push("/(auth)/entity-type")}>
              <Small color={colors.mutedFg} style={{ textAlign: "center" }}>Don’t have an account? <Small color={colors.primary} style={{ fontWeight: "700" as any }}>Sign Up</Small></Small>
            </Pressable>
          </View>
        </ScrollView>
      </KeyboardAvoidingView>
      {!!closed && (
        <BlurCard
          testID="account-closed"
          icon={Lock}
          tone={colors.destructive}
          title={/removed/i.test(closed) ? "You no longer have access" : /organization/i.test(closed) ? "Organization suspended" : "Account suspended"}
          message={closed}
          actions={[...(/removed/i.test(closed) ? [] : [{ label: "Contact Support", go: () => { setClosed(""); router.push("/(auth)/login-support"); } }]), { label: /removed/i.test(closed) ? "OK" : "Close", go: () => setClosed("") }]}
          onBack={() => setClosed("")}
        />
      )}
    </SafeAreaView>
  );
}

const s = StyleSheet.create({
  container: { padding: spacing.lg, paddingTop: spacing.md, paddingBottom: spacing.xxl, flexGrow: 1 },
  back: { width: 40, height: 40, alignItems: "center", justifyContent: "center" },
  input: { backgroundColor: colors.card, borderWidth: 1, borderColor: colors.border, borderRadius: radii.md, paddingHorizontal: 14, paddingVertical: 12, fontSize: 15, color: colors.foreground },
  eye: { position: "absolute", right: 12, top: 12 },
  loginOptions: { marginTop: spacing.md, flexDirection: "row", alignItems: "center", justifyContent: "flex-end" },
});
