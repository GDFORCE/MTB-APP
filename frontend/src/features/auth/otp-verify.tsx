import React, { useCallback, useEffect, useRef, useState } from "react";
import { View, Text, TextInput, StyleSheet, ScrollView, Pressable, KeyboardAvoidingView, Platform, Animated, Easing, Keyboard, BackHandler } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { useRouter } from "expo-router";
import { BlurView } from "expo-blur";
import { LinearGradient } from "expo-linear-gradient";
import { Mail, Smartphone, Clock, Check, CircleHelp } from "lucide-react-native";
import { colors, spacing, radii, fonts, dawnGradient } from "@/src/theme/tokens";
import { Eyebrow, Small } from "@/src/components/ui";
import { AuthHeader } from "@/src/components/AuthHeader";
import { Rise } from "@/src/components/Rise";
import { Springy } from "@/src/components/Springy";
import { api } from "@/src/api/client";
import { CodeInput } from "@/src/components/CodeInput";
import { openKeyboard } from "@/src/lib/openKeyboard";
import { splitE164 } from "@/src/data/countries";
import { registrationEnded, restartRegistration } from "@/src/features/auth/restartRegistration";

export const OTP_LEN = 6;
const MAX_RESEND = 3;
const EXPIRED = "This code has expired. Tap Resend to get a new one.";

/** When a code ends on this phone's clock, from the seconds the server says are left; "" when it did not say. */
export function codeExpiry(secondsLeft?: number): string {
  return secondsLeft == null ? "" : String(Date.now() + secondsLeft * 1000);
}

// Keep the country code visible, mask the middle: "+91 ••••••3210".
export function maskPhone(full: string): string {
  if (!full.replace(/\D/g, "")) return full;
  const { country, national } = splitE164(full);
  const last4 = national.slice(-4);
  return `+${country.dial} ${"•".repeat(Math.max(0, national.length - 4))}${last4}`;
}
// Keep first + last of the local part, domain visible: "j•••e@example.com".
export function maskEmail(email: string): string {
  const [local, domain] = email.split("@");
  if (!domain) return email;
  if (local.length <= 2) return `${local[0]}•@${domain}`;
  return `${local[0]}${"•".repeat(Math.min(local.length - 2, 4))}${local[local.length - 1]}@${domain}`;
}

function OtpCells({ inputRef: ref, channel, destination, value, onChange }: { inputRef: React.RefObject<TextInput | null>; channel: "phone" | "email"; destination: string; value: string; onChange: (v: string) => void }) {
  const digits = value.split("");
  const complete = value.length === OTP_LEN;
  const Icon = channel === "phone" ? Smartphone : Mail;
  return (
    <View style={s.block}>
      <View style={s.blockHead}>
        <View style={s.channelChip}>
          <Icon size={15} color={colors.primary} />
        </View>
        <View style={{ flex: 1 }}>
          <Text style={s.channelText}>{channel === "phone" ? "Phone" : "Email"}</Text>
          <Text style={s.dest} numberOfLines={1}>{destination}</Text>
        </View>
        {complete ? (
          <View style={s.doneChip}>
            <Check size={13} color={colors.success} strokeWidth={3} />
          </View>
        ) : (
          <Text style={s.progressCount}>{value.length}/{OTP_LEN}</Text>
        )}
      </View>
      <View style={s.cells}>
        {Array.from({ length: OTP_LEN }).map((_, i) => {
          const filled = i < digits.length;
          const isCursor = i === digits.length;
          return (
            <View key={i} style={[s.cell, filled ? s.cellFilled : isCursor ? s.cellCursor : null]}>
              <Text style={s.cellText}>{digits[i] || ""}</Text>
            </View>
          );
        })}
        <CodeInput inputRef={ref} length={OTP_LEN} value={value} onChangeText={onChange} />
      </View>
    </View>
  );
}

/**
 * Sunrise countdown rule — the resend cooldown drains as a dawn-gradient
 * track (mirrors the header's step progress and the password-strength bar),
 * so the whole registration flow shares one motion language.
 */
function CooldownTrack({ timeLeft, total }: { timeLeft: number; total: number }) {
  const fill = useRef(new Animated.Value(timeLeft / total)).current;
  useEffect(() => {
    Animated.timing(fill, {
      toValue: Math.max(0, timeLeft / total),
      duration: 1000,
      easing: Easing.linear,
      useNativeDriver: false,
    }).start();
  }, [fill, timeLeft, total]);
  return (
    <View style={s.track}>
      <Animated.View style={{ height: "100%", width: fill.interpolate({ inputRange: [0, 1], outputRange: ["0%", "100%"] }) }}>
        <LinearGradient
          colors={dawnGradient as any}
          start={{ x: 0, y: 0 }}
          end={{ x: 1, y: 0 }}
          style={{ flex: 1, borderRadius: 3 }}
        />
      </Animated.View>
    </View>
  );
}

function SupportLink({ onPress }: { onPress: () => void }) {
  return (
    <Pressable testID="code-contact-support" onPress={onPress} accessibilityRole="link" hitSlop={8} style={({ pressed }) => [s.support, pressed && { opacity: 0.6 }]}>
      <CircleHelp size={15} color={colors.primary} />
      <Small color={colors.primary} weight="700">Contact Support</Small>
    </Pressable>
  );
}

/** Why no code can be used now, on a small card over the blurred screen. Drawn in the page, not in a
 *  Modal: Android can only blur what is in the same window. */
function BlockedPopup({ title, message, countdown, action, onAction, onSupport, onBack }: { title: string; message: string; countdown?: string; action: string; onAction: () => void; onSupport?: () => void; onBack: () => void }) {
  useEffect(() => {
    Keyboard.dismiss();
    const back = BackHandler.addEventListener("hardwareBackPress", () => { onBack(); return true; });
    return () => back.remove();
  }, [onBack]);
  return (
    <View testID="code-blocked" style={[StyleSheet.absoluteFill, s.popupLayer]} accessibilityViewIsModal>
      <BlurView intensity={35} tint="dark" experimentalBlurMethod="dimezisBlurView" style={StyleSheet.absoluteFill} />
      <View style={s.popup}>
        <Text style={s.popupTitle}>{title}</Text>
        <Small style={{ textAlign: "center", lineHeight: 20 }}>{message}</Small>
        {!!countdown && <Text style={s.popupTime}>{countdown}</Text>}
        <Pressable accessibilityRole="button" onPress={onAction} style={({ pressed }) => [s.popupAction, pressed && { opacity: 0.8 }]}>
          <Small color={colors.primaryFg} weight="700">{action}</Small>
        </Pressable>
        {onSupport && <SupportLink onPress={onSupport} />}
      </View>
    </View>
  );
}

export type OtpVerifyResult = { verified: boolean; [key: string]: any };

export function OtpVerifyScreen({
  channel,
  destination,
  registrationId,
  cooldownSeconds,
  codeExpiresAt = 0,
  undelivered = false,
  resendsUsed = 0,
  resendWaitUntil = 0,
  screensToForm,
  step,
  totalSteps,
  restartRoute,
  onVerified,
}: {
  channel: "phone" | "email";
  destination: string;
  registrationId: string;
  /** Seconds before the "Resend" option appears — 60 for SMS, 120 for email. */
  cooldownSeconds: number;
  /** When the code that was sent stops working (0 = not known, so no countdown is shown). */
  codeExpiresAt?: number;
  /** The code could not be sent when registration started: it can be sent again at once. */
  undelivered?: boolean;
  /** Resends used before this screen was opened again, and until when no new code can be asked for. */
  resendsUsed?: number;
  resendWaitUntil?: number;
  /** How many screens back the registration form is. */
  screensToForm: number;
  step: number;
  totalSteps: number;
  restartRoute: "/(auth)/join-invite" | "/(auth)/entity-type";
  onVerified: (data: OtpVerifyResult) => void;
}) {
  const router = useRouter();
  const invalid = !registrationId;

  const inputRef = useRef<TextInput>(null);
  const [otp, setOtp] = useState("");
  const [timeLeft, setTimeLeft] = useState(undelivered ? 0 : cooldownSeconds);
  const [resendCount, setResendCount] = useState(resendsUsed % MAX_RESEND);
  const [resending, setResending] = useState(false);
  const [resendResult, setResendResult] = useState<{ ok: boolean; text: string } | undefined>();
  // This code can no longer be used (too many wrong tries, or too old); a new one can.
  const [codeEnded, setCodeEnded] = useState(false);
  const [expiresAt, setExpiresAt] = useState(undelivered ? 0 : codeExpiresAt);
  // After the last resend: when a new code can be asked for again.
  const [waitUntil, setWaitUntil] = useState(resendWaitUntil);
  const [clock, setClock] = useState(() => Date.now());
  const [registrationMissing, setRegistrationMissing] = useState(false);
  const [err, setErr] = useState(undelivered ? `The code could not be sent to your ${channel}. Tap Resend to try again.` : "");
  const [loading, setLoading] = useState(false);
  // Done: coming back to this screen only offers to go on.
  const [verified, setVerified] = useState(false);

  useEffect(() => {
    if (timeLeft <= 0) return;
    const t = setTimeout(() => setTimeLeft((x) => x - 1), 1000);
    return () => clearTimeout(t);
  }, [timeLeft]);

  // Read from the clock each second, so it is still right after the app was in the background.
  const secondsTo = (time: number) => Math.max(0, Math.ceil((time - clock) / 1000));
  const secondsLeft = secondsTo(expiresAt);
  const waitLeft = secondsTo(waitUntil);
  const running = (!!expiresAt && !codeEnded) || !!waitUntil;
  useEffect(() => {
    if (!running) return;
    const tick = () => {
      const time = Date.now();
      setClock(time);
      if (waitUntil && time >= waitUntil) { setWaitUntil(0); setResendCount(0); setResendResult(undefined); }
      if (expiresAt && !codeEnded && time >= expiresAt) { setCodeEnded(true); setOtp(""); setResendResult(undefined); setErr(EXPIRED); }
    };
    tick();
    const t = setInterval(tick, 1000);
    return () => clearInterval(t);
  }, [running, expiresAt, codeEnded, waitUntil]);

  const goBack = useCallback(() => router.back(), [router]);
  // Opened on top, so coming back finds the same screen and countdown.
  const contactSupport = () => router.push("/(auth)/help-support");
  const formatTime = (sec: number) => `${Math.floor(sec / 60)}:${(sec % 60).toString().padStart(2, "0")}`;
  const cooldownDone = timeLeft <= 0;
  // A code that ended needs a new one now, not after the wait.
  const mayResend = cooldownDone || codeEnded;
  const canResend = mayResend && !waitUntil && !resending;
  const complete = otp.length === OTP_LEN;

  const noMoreCodes = codeEnded && !!waitUntil;
  const blocked = invalid || registrationMissing || noMoreCodes;
  const blockedTitle = invalid
    ? "Verification unavailable"
    : registrationMissing
      ? "Registration session ended"
      : "Maximum resend limit reached";
  const blockedCopy = invalid
    ? "Please start registration again so we can verify your contact details."
    : registrationMissing
      ? "This registration was left open too long. Restart to get a new code. The details you filled in are kept."
      : `You have used all ${MAX_RESEND} resends. You can ask for a new code in`;

  const verify = async () => {
    if (!complete || blocked || codeEnded || loading) return;
    setLoading(true); setErr("");
    try {
      const body: any = { registration_id: registrationId };
      body[`${channel}_otp`] = otp;
      // The backend either accepts this channel's code and returns 200 (this
      // channel is now verified — `verified` reflects whether EVERY required
      // channel is done, not just this one), or rejects it and throws, caught
      // below. There is no partial-success shape to check here.
      const { data } = await api.post("/auth/register/verify", body);
      setExpiresAt(0); // used: coming back to this screen must not show it as expired
      setWaitUntil(0);
      setVerified(true);
      setResendResult(undefined);
      onVerified(data);
    } catch (e: any) {
      const detail = String(e?.response?.data?.detail || "");
      const normalized = detail.toLowerCase();
      if (registrationEnded(e)) {
        setRegistrationMissing(true);
      } else if (e?.response?.status === 429 || normalized.includes("expired")) {
        setCodeEnded(true);
        setOtp("");
        setResendResult(undefined);
        setErr(e?.response?.status === 429
          ? "Too many incorrect tries with this code. Tap Resend to get a new one."
          : EXPIRED);
      } else {
        setErr(detail || "Could not verify the code. Please try again.");
        // A wrong code is emptied, or the full boxes take no new digits.
        if (normalized.includes("incorrect")) { setOtp(""); openKeyboard(inputRef.current); }
      }
    } finally {
      setLoading(false);
    }
  };

  const resend = async () => {
    if (!canResend) return;
    setErr("");
    setResending(true);
    setResendResult(undefined);
    try {
      const { data } = await api.post("/auth/register/resend", {
        registration_id: registrationId,
        channel,
      });
      const nextCount = Number(data?.resend_count || resendCount + 1);
      setResendCount(nextCount);
      setWaitUntil(Number(codeExpiry(data?.resend_wait || undefined)) || 0);
      setResendResult({ ok: true, text: `New code sent to your ${channel}.` });
      setTimeLeft(cooldownSeconds);
      setOtp("");
      setCodeEnded(false);
      setExpiresAt(Number(codeExpiry(data?.expires_in)) || 0);
      openKeyboard(inputRef.current);
    } catch (e: any) {
      const detail = String(e?.response?.data?.detail || "Could not resend the code.");
      const wait = Number(e?.response?.headers?.["retry-after"]);
      if (wait > 0) { setResendCount(MAX_RESEND); setWaitUntil(Date.now() + wait * 1000); return; }
      if (registrationEnded(e)) setRegistrationMissing(true);
      setResendResult({ ok: false, text: detail });
    } finally {
      setResending(false);
    }
  };

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: colors.background }} edges={["top", "bottom"]}>
      <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : "height"} style={{ flex: 1 }}>
        <AuthHeader
          eyebrow={`Step ${step} of ${totalSteps}`}
          title={channel === "phone" ? "Verify your phone number" : "Verify your email"}
          subtitle={invalid || verified ? undefined : `Enter the code we sent to ${destination} — this keeps your account secure.`}
          onBack={goBack}
          step={step}
          totalSteps={totalSteps}
        />

        <ScrollView contentContainerStyle={s.content} keyboardShouldPersistTaps="handled" showsVerticalScrollIndicator={false}>
          <Rise delay={200}>
            <View style={s.otpPanel}>
              <OtpCells inputRef={inputRef} channel={channel} destination={destination} value={otp} onChange={(code) => { if (verified) return; setOtp(code); setErr(""); }} />
              {!!expiresAt && !codeEnded && (
                <View style={s.expiry}>
                  <Clock size={14} color={secondsLeft <= 60 ? colors.destructive : colors.mutedFg} />
                  <Small color={secondsLeft <= 60 ? colors.destructive : colors.mutedFg}>Code expires in</Small>
                  <Text style={[s.expiryTime, secondsLeft <= 60 && { color: colors.destructive }]}>{formatTime(secondsLeft)}</Text>
                </View>
              )}
            </View>
          </Rise>

          <Rise delay={400}>
            <View style={s.metaCard}>
              {verified ? (
                <View style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>
                  <Check size={14} color={colors.success} strokeWidth={3} />
                  <Small color={colors.success}>{`Your ${channel === "phone" ? "phone number" : "email"} is verified.`}</Small>
                </View>
              ) : waitUntil ? (
                <>
                  <View style={s.metaHead}>
                    <View style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>
                      <Clock size={15} color={colors.mutedFg} />
                      <Eyebrow color={colors.mutedFg}>New code available in</Eyebrow>
                    </View>
                    <Text style={s.countdown}>{formatTime(waitLeft)}</Text>
                  </View>
                  <Small>{`Maximum resend limit reached: you have used all ${MAX_RESEND} resends.${codeEnded ? "" : " The last code we sent still works."}`}</Small>
                  <SupportLink onPress={contactSupport} />
                </>
              ) : mayResend ? (
                <View style={s.resendItem}>
                  <View style={{ flex: 1 }}>
                    <Small weight="700">Didn't get the code?</Small>
                    <Small color={colors.mutedFg}>{resendCount}/{MAX_RESEND} resends used</Small>
                  </View>
                  <Pressable
                    onPress={resend}
                    disabled={!canResend}
                    hitSlop={8}
                    style={[s.resendBtn, canResend && s.resendBtnActive]}
                  >
                    <Small style={{
                      fontFamily: fonts.bold,
                      fontSize: 13,
                      color: canResend ? colors.primary : colors.mutedFg + "80",
                    }}>
                      {resending ? "Sending…" : "Resend"}
                    </Small>
                  </Pressable>
                </View>
              ) : (
                <>
                  <View style={s.metaHead}>
                    <View style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>
                      <Clock size={15} color={colors.mutedFg} />
                      <Eyebrow color={colors.mutedFg}>Resend available in</Eyebrow>
                    </View>
                    <Text style={s.countdown}>{formatTime(timeLeft)}</Text>
                  </View>
                  <CooldownTrack timeLeft={timeLeft} total={cooldownSeconds} />
                </>
              )}
              {!!resendResult && (
                <View style={s.resendResult}>
                  {resendResult.ok && <Check size={14} color={colors.success} strokeWidth={3} />}
                  <Small color={resendResult.ok ? colors.success : colors.destructive} style={{ flex: 1 }}>{resendResult.text}</Small>
                </View>
              )}
            </View>
          </Rise>

          {err && !blocked ? <Small color={colors.destructive} style={{ marginTop: 14, textAlign: "center" }}>{err}</Small> : null}
        </ScrollView>

        <View style={s.footer}>
          <Springy onPress={verify} disabled={!complete || blocked || codeEnded} style={[s.cta, !complete || blocked || codeEnded ? { backgroundColor: colors.surface } : { backgroundColor: colors.primary }]}>
            <Text style={{ fontFamily: fonts.bold, fontSize: 15, color: !complete || blocked || codeEnded ? colors.mutedFg : colors.primaryFg }}>{loading ? "Verifying…" : verified ? "Continue" : "Verify OTP"}</Text>
          </Springy>
        </View>
      </KeyboardAvoidingView>
      {blocked && (
        <BlockedPopup
          title={blockedTitle}
          message={blockedCopy}
          countdown={noMoreCodes && !registrationMissing ? formatTime(waitLeft) : undefined}
          action={noMoreCodes && !registrationMissing ? `Change ${channel === "phone" ? "phone number" : "email"}` : "Restart registration"}
          onAction={() => restartRegistration(router, screensToForm, restartRoute)}
          onSupport={noMoreCodes && !registrationMissing ? contactSupport : undefined}
          onBack={goBack}
        />
      )}
    </SafeAreaView>
  );
}

const s = StyleSheet.create({
  content: { flexGrow: 1, paddingHorizontal: spacing.lg, paddingTop: spacing.md, paddingBottom: spacing.lg },
  otpPanel: { borderRadius: radii.xl, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card, padding: spacing.md, shadowColor: colors.foreground, shadowOpacity: 0.06, shadowRadius: 12, shadowOffset: { width: 0, height: 4 }, elevation: 2 },
  block: { width: "100%" },
  blockHead: { flexDirection: "row", alignItems: "center", gap: 10, marginBottom: 12 },
  channelChip: { width: 34, height: 34, borderRadius: 999, backgroundColor: colors.secondary + "88", alignItems: "center", justifyContent: "center" },
  channelText: { fontFamily: fonts.semibold, fontSize: 11, letterSpacing: 0.8, textTransform: "uppercase", color: colors.mutedFg },
  dest: { marginTop: 1, fontFamily: fonts.mono, fontSize: 13, color: colors.foreground, fontVariant: ["tabular-nums"] },
  doneChip: { width: 24, height: 24, borderRadius: 999, backgroundColor: colors.success + "1F", alignItems: "center", justifyContent: "center" },
  progressCount: { fontFamily: fonts.mono, fontSize: 12, color: colors.mutedFg + "B0" },
  cells: { flexDirection: "row", gap: 7 },
  cell: { flex: 1, height: 52, borderRadius: radii.md, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.background, alignItems: "center", justifyContent: "center" },
  cellFilled: { borderColor: colors.primary, backgroundColor: colors.secondary + "55" },
  cellCursor: { borderColor: colors.accent, borderWidth: 1.5, backgroundColor: colors.card },
  cellText: { fontFamily: fonts.mono, fontSize: 20, color: colors.foreground },
  expiry: { flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 6, marginTop: 14 },
  expiryTime: { fontFamily: fonts.mono, fontSize: 14, color: colors.foreground, fontVariant: ["tabular-nums"] },
  metaCard: { marginTop: spacing.lg, borderRadius: radii.lg, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card, padding: spacing.md },
  metaHead: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", marginBottom: 12 },
  countdown: { fontFamily: fonts.mono, fontSize: 15, color: colors.foreground, fontVariant: ["tabular-nums"] },
  track: { height: 6, borderRadius: 3, backgroundColor: colors.surface, overflow: "hidden" },
  resendItem: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 12 },
  resendResult: { flexDirection: "row", alignItems: "center", gap: 6, marginTop: 12 },
  resendBtn: { paddingHorizontal: 16, paddingVertical: 8, borderRadius: radii.pill, alignItems: "center" },
  resendBtnActive: { backgroundColor: colors.secondary },
  support: { flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 6, marginTop: 14 },
  popupLayer: { zIndex: 20, elevation: 20, alignItems: "center", justifyContent: "center", padding: 28 },
  popup: { width: "100%", maxWidth: 340, borderRadius: radii.xl, backgroundColor: colors.card, padding: 22, alignItems: "center", shadowColor: colors.foreground, shadowOpacity: 0.25, shadowRadius: 30, shadowOffset: { width: 0, height: 14 }, elevation: 14 },
  popupTitle: { fontFamily: fonts.heading, fontSize: 18, color: colors.foreground, textAlign: "center", marginBottom: 6 },
  popupTime: { marginTop: 8, fontFamily: fonts.mono, fontSize: 28, color: colors.foreground, fontVariant: ["tabular-nums"] },
  popupAction: { marginTop: 18, minHeight: 42, paddingHorizontal: 20, borderRadius: radii.pill, backgroundColor: colors.primary, alignItems: "center", justifyContent: "center" },
  footer: { paddingHorizontal: spacing.lg, paddingVertical: spacing.md, borderTopWidth: 1, borderTopColor: colors.border, backgroundColor: colors.background },
  cta: { paddingVertical: 15, borderRadius: radii.pill, alignItems: "center", justifyContent: "center" },
});
