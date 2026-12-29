import { ContactMark } from "@/src/features/account/ContactMark";
import { useReconnect } from "@/src/hooks/use-reconnect";
import React, { useCallback, useEffect, useState } from "react";
import {
  View, Text, ScrollView, Pressable, Switch, TextInput, StyleSheet, KeyboardAvoidingView, Platform, ActivityIndicator, StatusBar, AppState, Linking,
} from "react-native";
import { Modal } from "@/src/components/Modal";
import { SafeAreaView } from "react-native-safe-area-context";
import { useRouter, useLocalSearchParams } from "expo-router";
import {
  ChevronLeft, ChevronRight, Lock, AlertTriangle, Eye, EyeOff,
  Check, X, MessageCircle, Mail, Phone, Clock, BarChart2, Building2, FlaskConical,
  Download, FileText as FileTextIcon, FileSpreadsheet, ShieldCheck, UserRound,
  Bell, CalendarDays, Smartphone,
} from "lucide-react-native";
import { colors, spacing, radii, fonts } from "@/src/theme/tokens";
import { Eyebrow, Body, Small } from "@/src/components/ui";
import { Rise } from "@/src/components/Rise";
import { OfflineSign } from "@/src/components/OfflineSign";
import { Springy } from "@/src/components/Springy";
import { useAuth } from "@/src/auth/AuthContext";
import { changePassword, passwordLocked, useForgotPassword, useWhenLocked } from "@/src/auth/changePassword";
import { errorText } from "@/src/api/errorText";
import { CurrentPasswordInput } from "@/src/components/CurrentPasswordInput";
import { registerForPush } from "@/src/notifications";
import { api } from "@/src/api/client";
import { downloadFile } from "@/src/lib/downloadFile";
import * as PhoneNotifications from "expo-notifications";
import { ReportPopup, type ReportChoice, type ReportPatient, type ReportTrial } from "@/src/features/clinical/components/ReportPopup";
import { LegalDocuments } from "@/src/features/clinical/components/LegalDocuments";
import { HelpSupport, type HelpView } from "@/src/features/clinical/components/HelpSupport";
import { cleanEmail, emailProblem } from "@/src/lib/email";
import { sanitizeName } from "@/src/lib/validators";
import { refused, say } from "@/src/lib/messages";
import { MessageAnchor } from "@/src/components/MessageLayer";

// ── Password strength rules (mirrors patient profile) ─────────────────────────
const passwordRules = [
  { label: "8 or more characters", test: (p: string) => Array.from(p).length >= 8 },
  { label: "A capital letter (A-Z)", test: (p: string) => /[A-Z]/.test(p) },
  { label: "A small letter (a-z)", test: (p: string) => /[a-z]/.test(p) },
  { label: "A number (0-9)", test: (p: string) => /[0-9]/.test(p) },
  { label: "A symbol (! @ # $ %)", test: (p: string) => /[^A-Za-z0-9]/.test(p) },
];

const ENTITY_TYPES = ["Sponsor", "CRO", "SMO", "Site / Hospital"];

// Independent of the OTP's own validity — just a per-channel cooldown that
// stops the Resend button from being spammed against the API.
const RESEND_COOLDOWN_SEC = { phone: 60, email: 120 } as const;
const MAX_CONTACT_RESENDS = 3;

// ── Shared header (plum dawn bar) ─────────────────────────────────────────────
function SubHeader({ eyebrow, title, onBack, rightLabel, onRight }: {
  eyebrow: string; title: string; onBack?: () => void; rightLabel?: string; onRight?: () => void;
}) {
  const router = useRouter();
  return (
    <View style={{ backgroundColor: colors.primaryDeep }}>
      <SafeAreaView edges={["top"]}>
        <View style={h.row}>
          <Pressable testID="profile-back" onPress={onBack || (() => router.back())} hitSlop={10} style={h.back}>
            <ChevronLeft size={22} color={colors.primaryFg} />
          </Pressable>
          <View style={{ flex: 1, minWidth: 0 }}>
            <Text style={h.eyebrow}>{eyebrow.toUpperCase()}</Text>
            <Text style={h.title} numberOfLines={1}>{title}</Text>
          </View>
          <OfflineSign />
          {rightLabel ? (
            <Springy onPress={onRight} style={h.rightBtn}><Small weight="700" color={colors.primaryFg}>{rightLabel}</Small></Springy>
          ) : null}
        </View>
      </SafeAreaView>
      <MessageAnchor />
    </View>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return (
    <View style={{ marginBottom: spacing.md }}>
      <Text style={p.fieldLabel}>{label}</Text>
      {children}
    </View>
  );
}

// ══════════════════════════════════════════════════════════════════════════════
//  EDIT PROFILE  — PATCH /auth/me (name), OTP flow for phone/email
// ══════════════════════════════════════════════════════════════════════════════
function EditProfile() {
  const router = useRouter();
  const { refresh } = useAuth();
  const [prof, setProf] = useState({ fullName: "", phone: "", email: "" });
  const [entity, setEntity] = useState({ type: "Site / Hospital", orgName: "—", orgAddress: "—", role: "" });
  const [loaded, setLoaded] = useState({ phone: "", email: "" });
  const [saving, setSaving] = useState(false);
  const [loading, setLoading] = useState(true);
  const [attempt, setAttempt] = useState(0);
  const [loadError, setLoadError] = useState(false);
  const [saveError, setSaveError] = useState("");
  const [emailError, setEmailError] = useState("");
  const [nameError, setNameError] = useState("");
  const [phoneError, setPhoneError] = useState("");

  type OtpItem = { field: "email" | "phone"; value: string };
  const [otp, setOtp] = useState<{ open: boolean; field: "email" | "phone"; value: string; code: string; step: "password" | "sending" | "code" | "failed"; error: string; busy: boolean }>(
    { open: false, field: "email", value: "", code: "", step: "sending", error: "", busy: false });
  const [otpQueue, setOtpQueue] = useState<OtpItem[]>([]);
  const [contactPassword, setContactPassword] = useState("");
  const [resendSeconds, setResendSeconds] = useState(0);
  const [resendCount, setResendCount] = useState(0);
  const [showResendCount, setShowResendCount] = useState(false);

  useEffect(() => {
    if (!otp.open || resendSeconds <= 0) return;
    const timer = setInterval(() => setResendSeconds(current => Math.max(0, current - 1)), 1000);
    return () => clearInterval(timer);
  }, [otp.open, resendSeconds]);

  // Flash the attempt count for 5s on entry and whenever it changes or the
  // resend cooldown just opened up, instead of leaving it on screen always.
  const resendReady = resendSeconds === 0;
  useEffect(() => {
    if (!otp.open) return;
    setShowResendCount(true);
    const timer = setTimeout(() => setShowResendCount(false), 5000);
    return () => clearTimeout(timer);
  }, [otp.open, resendCount, resendReady]);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      setLoading(true); setLoadError(false);
      try {
        const me = (await api.get("/auth/me")).data;
        if (cancelled) return;
        setProf({ fullName: me.full_name || "", phone: (me.phone || "").replace(/^\+91\s?/, ""), email: me.email || "" });
        setLoaded({ phone: me.phone || "", email: me.email || "" });
        const role = ({
          sponsor: "Sponsor",
          cro: "CRO",
          pi: "PI",
          crc: "Research Team",
          smo: me.org_admin ? "SMO" : "Office staff",
          site: me.org_admin ? "Site Admin" : "Office staff",
        } as Record<string, string>)[me.role] || me.role || "Member";
        setEntity(e => ({ ...e, orgName: me.organization || "—", role }));
        if (me.organization) {
          try {
            const r = await api.get("/organizations", { params: { search: me.organization } });
            const match = (r.data || []).find((o: any) => o.name === me.organization) || (r.data || [])[0];
            if (!cancelled && match) setEntity(e => ({ ...e, orgAddress: match.address || "—", type: ORG_TYPE_LABEL[match.type] || e.type }));
          } catch {}
        }
      } catch { if (!cancelled) setLoadError(true); }
      finally { if (!cancelled) setLoading(false); }
    })();
    return () => { cancelled = true; };
  }, [attempt]);
  useReconnect(useCallback(() => { if (loadError) setAttempt((n) => n + 1); }, [loadError]));

  const beginOtpQueue = (queue: OtpItem[]) => {
    if (!queue.length) { router.back(); return; }
    setOtpQueue(queue);
    // A new email or phone can take over the account, so the password is asked first.
    setContactPassword("");
    setOtp({ open: true, field: queue[0].field, value: queue[0].value, code: "", step: "password", error: "", busy: false });
  };
  const forgotPassword = useForgotPassword();
  const startContact = async (item: OtpItem) => {
    setOtp({ open: true, field: item.field, value: item.value, code: "", step: "sending", error: "", busy: true });
    setResendCount(0);
    setResendSeconds(RESEND_COOLDOWN_SEC[item.field]);
    try {
      await api.post("/auth/change-contact/start", { field: item.field, value: item.value, current_password: contactPassword || undefined });
      setOtp(o => ({ ...o, step: "code", busy: false }));
    } catch (e: any) {
      if (passwordLocked(e)) { cancelOtp(); forgotPassword(); return; }
      // No code was sent, so no code is asked for.
      setOtp(o => ({ ...o, step: contactPassword ? "password" : "failed", busy: false, error: errorText(e, "Could not send the verification code.") }));
    }
  };
  const resendContact = async () => {
    if (resendSeconds > 0 || resendCount >= MAX_CONTACT_RESENDS || otp.busy) return;
    setOtp(o => ({ ...o, code: "", error: "", busy: true }));
    try {
      await api.post("/auth/change-contact/start", { field: otp.field, value: otp.value, current_password: contactPassword || undefined });
      setResendCount(c => c + 1);
      setResendSeconds(RESEND_COOLDOWN_SEC[otp.field]);
      setOtp(o => ({ ...o, busy: false }));
    } catch (e: any) {
      setOtp(o => ({ ...o, busy: false, error: errorText(e, "Could not resend the verification code.") }));
    }
  };
  const verifyContact = async () => {
    setOtp(o => ({ ...o, busy: true, error: "" }));
    try {
      await api.post("/auth/change-contact/verify", { code: otp.code });
      const { field, value } = otp;
      setLoaded(l => ({ ...l, [field]: value }));
      if (field === "email") setProf(pp => ({ ...pp, email: value }));
      else setProf(pp => ({ ...pp, phone: value.replace(/^\+91\s?/, "") }));
      await refresh();
      const rest = otpQueue.slice(1);
      setOtpQueue(rest);
      if (rest.length) startContact(rest[0]);
      else { setContactPassword(""); setOtp(o => ({ ...o, open: false, busy: false })); router.back(); }
    } catch (e: any) {
      setOtp(o => ({ ...o, busy: false, error: errorText(e, "Incorrect code. Please try again.") }));
    }
  };
  const asksCode = otp.step === "code" || otp.step === "sending";
  const dialogReady = !otp.busy && (asksCode ? otp.code.length === 6 : otp.step === "failed" || contactPassword.length > 0);
  const dialogLabel = otp.step === "sending" ? "Sending…" : asksCode ? (otp.busy ? "Verifying…" : "Verify") : otp.step === "failed" ? "Try again" : "Send code";
  const dialogAction = () => asksCode ? verifyContact() : startContact(otpQueue[0]);
  const cancelOtp = () => { setContactPassword(""); setOtp(o => ({ ...o, open: false })); setOtpQueue([]); setResendSeconds(0); setResendCount(0); };

  // The status belongs to the saved value, so it is hidden while a different one is being typed.
  const savedPhoneShown = !!loaded.phone && prof.phone.replace(/\D/g, "") === loaded.phone.replace(/^\+91\s?/, "").replace(/\D/g, "");
  const savedEmailShown = !!loaded.email && cleanEmail(prof.email) === loaded.email.trim().toLowerCase();

  const save = async () => {
    const newEmail = cleanEmail(prof.email);
    const loadedEmail = (loaded.email || "").trim().toLowerCase();
    const problem = newEmail && newEmail !== loadedEmail ? emailProblem(newEmail) : "";
    // An emptied field is said here and nothing is sent: a saved phone or email can be changed, never removed.
    const noEmail = !newEmail && !!loadedEmail ? "You cannot remove your email" : problem;
    const noPhone = !prof.phone.replace(/\D/g, "") && !!loaded.phone ? "You cannot remove your phone" : "";
    const noName = prof.fullName.trim() ? "" : "Name is required";
    setEmailError(noEmail); setPhoneError(noPhone); setNameError(noName);
    if (noEmail || noPhone || noName) return;
    setSaving(true); setSaveError("");
    try {
      const newPhoneDigits = prof.phone.replace(/\D/g, "");
      const loadedPhoneDigits = (loaded.phone || "").replace(/^\+91\s?/, "").replace(/\D/g, "");
      const newPhone = newPhoneDigits ? "+91" + newPhoneDigits : "";
      await api.patch("/auth/me", { full_name: prof.fullName });
      await refresh();
      const queue: OtpItem[] = [];
      if (newEmail && newEmail !== loadedEmail) queue.push({ field: "email", value: newEmail });
      if (newPhoneDigits && newPhoneDigits !== loadedPhoneDigits) queue.push({ field: "phone", value: newPhone });
      if (queue.length) beginOtpQueue(queue);
      else router.back();
    } catch (e: any) {
      setSaveError(e?.response?.data?.detail || "Could not save your changes. Please try again.");
    } finally { setSaving(false); }
  };

  return (
    <View style={p.container}>
      <StatusBar barStyle="light-content" backgroundColor={colors.primaryDeep} />
      <SubHeader eyebrow="Account" title="Edit Profile" />
      <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : undefined} style={{ flex: 1 }}>
        <ScrollView contentContainerStyle={p.body} keyboardShouldPersistTaps="handled">
          {loading ? (
            <View style={{ alignItems: "center", paddingVertical: 24, gap: 10 }}>
              <ActivityIndicator color={colors.primary} />
              <Small color={colors.mutedFg}>Loading your profile…</Small>
            </View>
          ) : null}
          {loadError ? (
            <View style={[p.warn, { marginBottom: spacing.md }]}>
              <AlertTriangle size={14} color={colors.warning} />
              <Small color={colors.warning} style={{ flex: 1, fontSize: 12 }}>Couldn’t load your profile. Some details may be missing.</Small>
            </View>
          ) : null}
          {!loading && (
            <Rise delay={25}>
              <View style={p.editIntro}>
                <View style={p.editIntroIcon}><UserRound size={21} color={colors.primary} /></View>
                <View style={{ flex: 1 }}>
                  <Body weight="600">Keep your profile current</Body>
                  <Small style={{ marginTop: 2, lineHeight: 17 }}>Your name updates immediately. Verified contact changes use a quick OTP check.</Small>
                </View>
              </View>
            </Rise>
          )}

          <Rise delay={55}>
            <View style={p.editCard}>
              <View style={p.editSectionHead}>
                <View style={[p.editSectionIcon, { backgroundColor: colors.primary + "14" }]}><UserRound size={16} color={colors.primary} /></View>
                <View><Eyebrow color={colors.primary}>PERSONAL DETAILS</Eyebrow><Small style={{ marginTop: 1 }}>How your name appears across the app</Small></View>
              </View>
              <Field label="Full Name *">
                <TextInput testID="edit-full-name" value={prof.fullName} onChangeText={v => { setProf({ ...prof, fullName: sanitizeName(v) }); setNameError(""); }} placeholder="Enter your full name" placeholderTextColor={colors.mutedFg + "88"} style={p.editInput} />
                {nameError ? <Small color={colors.destructive} style={{ marginTop: 6 }}>{nameError}</Small> : null}
              </Field>
            </View>
          </Rise>

          <Rise delay={105}>
            <View style={[p.editCard, { marginTop: 14 }]}>
              <View style={p.editSectionHead}>
                <View style={[p.editSectionIcon, { backgroundColor: colors.info + "14" }]}><ShieldCheck size={16} color={colors.info} /></View>
                <View><Eyebrow color={colors.info}>VERIFIED CONTACT</Eyebrow><Small style={{ marginTop: 1 }}>Used for sign-in and account recovery</Small></View>
              </View>
              <Field label="Phone Number">
                <View style={p.phoneRow}>
                  <View style={p.editPrefix}><Text style={p.prefixText}>+91</Text></View>
                  <TextInput testID="edit-phone" value={prof.phone} onChangeText={v => { setProf({ ...prof, phone: v }); setPhoneError(""); }} keyboardType="phone-pad" style={[p.editInput, { flex: 1 }]} />
                </View>
                {phoneError ? <Small color={colors.destructive} style={{ marginTop: 6 }}>{phoneError}</Small> : null}
                {savedPhoneShown && <View style={p.contactStatus}><ContactMark field="phone" /></View>}
              </Field>
              <Field label="Email ID">
                <TextInput testID="edit-email" value={prof.email} onChangeText={v => { setProf({ ...prof, email: v }); setEmailError(""); }} keyboardType="email-address" autoCapitalize="none" style={p.editInput} />
                {emailError ? <Small color={colors.destructive} style={{ marginTop: 6 }}>{emailError}</Small> : null}
                {savedEmailShown && <View style={p.contactStatus}><ContactMark field="email" /></View>}
              </Field>
              <View style={p.otpNote}><ShieldCheck size={14} color={colors.warning} /><Small color={colors.mutedFg} style={{ flex: 1, lineHeight: 17 }}>Changing phone or email requires OTP verification before it is saved.</Small></View>
            </View>
          </Rise>

          <Rise delay={155}>
            <View style={[p.editCard, { marginTop: 14 }]}>
              <View style={p.editSectionHead}>
                <View style={[p.editSectionIcon, { backgroundColor: colors.accent + "18" }]}><Building2 size={16} color={colors.accent} /></View>
                <View style={{ flex: 1, minWidth: 0 }}><Eyebrow color={colors.accent}>ORGANIZATION</Eyebrow><Small style={{ marginTop: 1 }}>Checked by MyTrialBoard. Send a request to change it.</Small></View>
              </View>
              {[
                { label: "Entity Type", val: entity.type },
                { label: "Organization", val: entity.orgName },
                { label: "Org. Address", val: entity.orgAddress },
                { label: "Role", val: entity.role },
              ].map((row, index) => (
                <View key={row.label} style={[p.lockedRow, index > 0 && p.lockedBorder]}>
                  <View style={{ flex: 1, paddingRight: 10 }}><Small>{row.label}</Small><Body weight="600" style={{ marginTop: 2, fontSize: 13 }}>{row.val}</Body></View>
                  <View style={p.lockBadge}><Lock size={12} color={colors.mutedFg} /></View>
                </View>
              ))}
              <Springy onPress={() => router.replace("/(app)/clinical/profile/entity-change")} style={p.linkBtn}><Building2 size={15} color={colors.primary} /><Small color={colors.primary} weight="700">Fix organization details</Small></Springy>
            </View>
          </Rise>
          {saveError ? <Small color={colors.destructive} style={{ marginTop: spacing.md }}>{saveError}</Small> : null}
        </ScrollView>
        <View style={p.footer}>
          <Springy onPress={save} disabled={saving} style={[p.cta, { backgroundColor: colors.primaryDeep }]}>
            <Text style={p.ctaText}>{saving ? "Saving…" : "Save Changes"}</Text>
          </Springy>
        </View>
      </KeyboardAvoidingView>

      {/* Contact-change OTP verification */}
      <Modal visible={otp.open} transparent animationType="fade" onRequestClose={cancelOtp}>
        <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : undefined} style={{ flex: 1 }}>
          <View style={p.dialogOverlay}>
            <Pressable style={StyleSheet.absoluteFill} onPress={otp.busy ? undefined : cancelOtp} />
            <View style={p.dialog}>
              <View style={[p.iconCircle, { backgroundColor: colors.primary + "1A", marginBottom: 12 }]}>
                {otp.field === "email" ? <Mail size={22} color={colors.primary} /> : <Phone size={22} color={colors.primary} />}
              </View>
              <Text style={{ fontFamily: fonts.heading, fontSize: 18, color: colors.foreground, marginBottom: 6 }}>{otp.step === "password" ? "Change" : "Verify"} your {otp.field === "email" ? "email" : "phone"}</Text>
              <Small style={{ marginBottom: 16, lineHeight: 20 }}>
                {otp.step === "sending" ? "Sending a verification code…"
                  : otp.step === "code" ? `Enter the 6-digit code sent to ${otp.value}.`
                  : otp.step === "failed" ? "The code was not sent."
                  : `Enter your password to change your ${otp.field === "email" ? "email" : "phone number"} to ${otp.value}.`}
              </Small>
              {(otp.step === "sending" || otp.step === "code") && (
                <TextInput
                  value={otp.code}
                  onChangeText={v => setOtp(o => ({ ...o, code: v.replace(/\D/g, "").slice(0, 6), error: "" }))}
                  keyboardType="number-pad" placeholder="000000" placeholderTextColor={colors.mutedFg + "99"}
                  editable={otp.step === "code" && !otp.busy}
                  style={[p.input, { textAlign: "center", letterSpacing: 8, fontSize: 20, marginBottom: 10 }]}
                />
              )}
              {otp.step === "password" && (
                <CurrentPasswordInput value={contactPassword} disabled={otp.busy}
                  onChange={v => { setContactPassword(v); setOtp(o => ({ ...o, error: "" })); }}
                  onSubmit={() => { if (contactPassword) startContact(otpQueue[0]); }} />
              )}
              {otp.error ? <Small color={colors.destructive} style={{ marginBottom: 10 }}>{otp.error}</Small> : null}
              {otp.step === "code" && (
                <>
                  <Pressable
                    onPress={resendContact}
                    disabled={resendSeconds > 0 || resendCount >= MAX_CONTACT_RESENDS || otp.busy}
                    style={[p.resend, (resendSeconds > 0 || resendCount >= MAX_CONTACT_RESENDS) && { opacity: 0.45 }]}
                  >
                    <Small color={colors.primary} weight="700">
                      {resendSeconds > 0
                        ? `Resend code in ${Math.floor(resendSeconds / 60)}:${String(resendSeconds % 60).padStart(2, "0")}`
                        : "Resend code"}
                    </Small>
                  </Pressable>
                  {showResendCount && (
                    <Small style={p.resendCount}>{resendCount}/{MAX_CONTACT_RESENDS} resend attempts used</Small>
                  )}
                </>
              )}
              <View style={{ flexDirection: "row", gap: 12 }}>
                <Springy onPress={cancelOtp} style={[p.dialogBtn, { borderWidth: 1, borderColor: colors.border }]}><Small weight="700" color={colors.foreground}>Cancel</Small></Springy>
                <Springy onPress={dialogAction} disabled={!dialogReady} style={[p.dialogBtn, { backgroundColor: dialogReady ? colors.primaryDeep : colors.surface }]}>
                  <Small weight="700" color={dialogReady ? colors.primaryFg : colors.mutedFg}>{dialogLabel}</Small>
                </Springy>
              </View>
            </View>
          </View>
        </KeyboardAvoidingView>
      </Modal>
    </View>
  );
}

// ══════════════════════════════════════════════════════════════════════════════
//  ORGANIZATION DETAILS  — asks the MTB team to correct the organization name or
//  type. Sent as a support ticket; nothing changes until an admin acts on it.
// ══════════════════════════════════════════════════════════════════════════════
const ORG_CHANGE_CATEGORY = "Organization Change";
type OrgField = "name" | "type";

function EntityChange() {
  const router = useRouter();
  const [current, setCurrent] = useState({ type: "", name: "" });
  const [field, setField] = useState<OrgField>("name");
  const [newValue, setNewValue] = useState("");
  const [note, setNote] = useState("");
  const [pending, setPending] = useState<any | null>(null);
  const [refused, setRefused] = useState<any | null>(null);      // the last request, closed by support in the past 30 days
  const [sentId, setSentId] = useState("");
  const [sending, setSending] = useState(false);
  const [sendError, setSendError] = useState("");
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);
  const [attempt, setAttempt] = useState(0);

  useEffect(() => {
    let cancelled = false;
    (async () => {
      setLoading(true); setLoadError(false);
      try {
        const [meRes, ticketRes] = await Promise.all([api.get("/auth/me"), api.get("/support/tickets").catch(() => ({ data: [] }))]);
        const name = meRes.data.organization || "";
        let type = "";
        if (name) {
          try {
            const r = await api.get("/organizations", { params: { search: name } });
            // Only an exact match: another organization's type must never be shown as theirs.
            const match = (r.data || []).find((o: any) => o.name === name);
            type = match ? ORG_TYPE_LABEL[match.type] || "" : "";
          } catch {}
        }
        if (cancelled) return;
        setCurrent({ name, type });
        const asked = (ticketRes.data || []).filter((t: any) => t.category === ORG_CHANGE_CATEGORY);      // the newest first
        setPending(asked.find((t: any) => !["Resolved", "Closed"].includes(t.status)) || null);
        setRefused(asked[0]?.status === "Closed" && Date.now() - Date.parse(asked[0].updated_at || asked[0].created_at) < 30 * 86400000 ? asked[0] : null);
      } catch { if (!cancelled) setLoadError(true); }
      finally { if (!cancelled) setLoading(false); }
    })();
    return () => { cancelled = true; };
  }, [attempt]);
  useReconnect(useCallback(() => { if (loadError) setAttempt((n) => n + 1); }, [loadError]));

  const isType = field === "type";
  const label = isType ? "Organization type" : "Organization name";
  const from = isType ? current.type : current.name;
  const to = newValue.trim();
  const canSend = !!to && to !== from && !sending;

  const pick = (next: OrgField) => { if (next !== field) { setField(next); setNewValue(""); setSendError(""); } };

  const send = async () => {
    if (!canSend) return;
    setSending(true); setSendError("");
    try {
      const r = await api.post("/support/tickets", {
        category: ORG_CHANGE_CATEGORY,
        subject: `${label}: change to ${to}`,
        description: [`What to change: ${label}`, `Now: ${from || "Not set"}`, `Change to: ${to}`, note.trim() ? `Note: ${note.trim()}` : ""].filter(Boolean).join("\n"),
      });
      setSentId(r.data.ticket_id || r.data.id || "");
    } catch (e: any) {
      const detail = e?.response?.data?.detail;
      setSendError(typeof detail === "string" ? detail : "Couldn’t send your request. Check your internet and try again.");
    } finally { setSending(false); }
  };

  if (sentId) return (
    <View style={p.container}>
      <StatusBar barStyle="light-content" backgroundColor={colors.primaryDeep} />
      <SubHeader eyebrow="Account" title="Organization Details" />
      <ScrollView contentContainerStyle={[p.body, { flexGrow: 1, justifyContent: "center", alignItems: "center", paddingBottom: spacing.xl }]}>
        <View style={p.successCircle}><Check size={32} color={colors.success} /></View>
        <Text style={o.sentTitle}>Request sent</Text>
        <Small style={o.sentText}>Our team will check it. Nothing changes until they approve.</Small>
        <View style={[o.card, { alignSelf: "stretch", marginTop: spacing.lg }]}>
          <Small>{label}</Small>
          <Body weight="600" style={{ marginTop: 2 }}>{to}</Body>
          <View style={o.line} />
          <Small>Request number</Small>
          <Text style={o.ticketId}>{sentId}</Text>
        </View>
        <Small style={[o.sentText, { marginTop: spacing.md }]}>Follow it in Help & Support › Your requests.</Small>
      </ScrollView>
      <View style={p.footer}>
        <Springy testID="org-change-done" onPress={() => router.back()} style={[p.cta, { backgroundColor: colors.primaryDeep }]}><Text style={p.ctaText}>Done</Text></Springy>
      </View>
    </View>
  );

  return (
    <View style={p.container}>
      <StatusBar barStyle="light-content" backgroundColor={colors.primaryDeep} />
      <SubHeader eyebrow="Account" title="Organization Details" />
      <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : undefined} style={{ flex: 1 }}>
        <ScrollView contentContainerStyle={[p.body, { paddingBottom: spacing.xl }]} keyboardShouldPersistTaps="handled">
          {loading ? (
            <View style={{ alignItems: "center", paddingVertical: 48, gap: 10 }}><ActivityIndicator color={colors.primary} /><Small>Loading your organization…</Small></View>
          ) : loadError ? (
            <View style={[o.card, { alignItems: "center", gap: 12, paddingVertical: 28 }]}>
              <AlertTriangle size={24} color={colors.warning} />
              <Body weight="600">Couldn’t load your organization</Body>
              <Springy testID="org-change-retry" onPress={() => setAttempt(n => n + 1)} style={[p.cta, { backgroundColor: colors.primaryDeep, paddingHorizontal: spacing.xl }]}><Text style={p.ctaText}>Try again</Text></Springy>
            </View>
          ) : (
            <>
              <View style={[o.card, { flexDirection: "row", alignItems: "center", gap: 14 }]}>
                <View style={o.orgIcon}><Building2 size={24} color={colors.primary} /></View>
                <View style={{ flex: 1, minWidth: 0 }}>
                  <Small>Your organization</Small>
                  <Text style={o.orgName}>{current.name || "Not set"}</Text>
                  <Small>{current.type || "Type not set"}</Small>
                </View>
              </View>

              {pending ? (
                <View testID="org-change-pending" style={o.pending}>
                  <Clock size={20} color={colors.warning} style={{ marginTop: 1 }} />
                  <View style={{ flex: 1, minWidth: 0 }}>
                    <Body weight="600">Your request is being checked</Body>
                    <Small style={{ marginTop: 4, lineHeight: 20 }}>{pending.subject}</Small>
                    <Small style={{ marginTop: 4 }}>{pending.ticket_id}</Small>
                  </View>
                </View>
              ) : (
                <>
                  {refused ? <Small testID="org-change-closed" style={{ marginTop: spacing.md, lineHeight: 20 }}>{`Your request ${refused.ticket_id || ""} was closed by our team. You can read their answer in Help & Support.`}</Small> : null}
                  <Text style={o.question}>What is wrong?</Text>
                  <View style={o.segment}>
                    {([["name", "Name"], ["type", "Type"]] as [OrgField, string][]).map(([key, text]) => (
                      <Pressable key={key} testID={`org-change-${key}`} accessibilityRole="button" accessibilityState={{ selected: field === key }} onPress={() => pick(key)} style={[o.segmentItem, field === key && o.segmentOn]}>
                        <Text style={[o.segmentText, field === key && { color: colors.primary, fontFamily: fonts.bold }]}>{text}</Text>
                      </Pressable>
                    ))}
                  </View>

                  <Text style={o.question}>{isType ? "What is the correct type?" : "What is the correct name?"}</Text>
                  {isType ? (
                    <View style={[o.card, { paddingVertical: 0 }]}>
                      {ENTITY_TYPES.filter(t => t !== current.type).map((t, i) => {
                        const on = newValue === t;
                        return (
                          <Pressable key={t} accessibilityRole="radio" accessibilityState={{ checked: on }} onPress={() => setNewValue(t)} style={[o.option, i > 0 && o.optionLine]}>
                            <Body weight={on ? "700" : "500"} color={on ? colors.primary : colors.foreground} style={{ flex: 1 }}>{t}</Body>
                            <View style={[p.radio, { borderColor: on ? colors.primary : colors.input }]}>{on ? <View style={p.radioDot} /> : null}</View>
                          </Pressable>
                        );
                      })}
                    </View>
                  ) : (
                    <TextInput testID="org-change-value" value={newValue} onChangeText={setNewValue} maxLength={160} placeholder="Type the full name" placeholderTextColor={colors.mutedFg} style={o.input} />
                  )}

                  <Text style={o.question}>Add a note <Text style={o.optional}>(optional)</Text></Text>
                  <TextInput testID="org-change-note" value={note} onChangeText={setNote} maxLength={500} multiline placeholder="Anything our team should know" placeholderTextColor={colors.mutedFg} style={[o.input, { minHeight: 84, textAlignVertical: "top" }]} />
                  {sendError ? <View style={o.error}><AlertTriangle size={16} color={colors.destructive} /><Small color={colors.destructive} style={{ flex: 1 }}>{sendError}</Small></View> : null}
                </>
              )}
            </>
          )}
        </ScrollView>
        {!loading && !loadError && !pending ? (
          <View style={p.footer}>
            <Small style={{ textAlign: "center", marginBottom: 10 }}>Nothing changes until our team approves.</Small>
            <Springy testID="org-change-send" onPress={send} disabled={!canSend} style={[p.cta, { backgroundColor: canSend || sending ? colors.primaryDeep : colors.border }]}>
              <Text style={[p.ctaText, !(canSend || sending) && { color: colors.mutedFg }]}>{sending ? "Sending…" : "Send Request"}</Text>
            </Springy>
          </View>
        ) : null}
      </KeyboardAvoidingView>
    </View>
  );
}

const o = StyleSheet.create({
  card: { backgroundColor: colors.card, borderRadius: 18, borderWidth: 1, borderColor: colors.border, padding: spacing.md },
  orgIcon: { width: 52, height: 52, borderRadius: 16, alignItems: "center", justifyContent: "center", backgroundColor: colors.secondary },
  orgName: { fontFamily: fonts.bold, fontSize: 18, color: colors.foreground, marginVertical: 2 },
  question: { fontFamily: fonts.semibold, fontSize: 15, color: colors.foreground, marginTop: 22, marginBottom: 10 },
  optional: { fontFamily: fonts.regular, color: colors.mutedFg },
  segment: { flexDirection: "row", backgroundColor: colors.border, borderRadius: 14, padding: 4 },
  segmentItem: { flex: 1, minHeight: 44, borderRadius: 11, alignItems: "center", justifyContent: "center" },
  segmentOn: { backgroundColor: colors.card },
  segmentText: { fontFamily: fonts.semibold, fontSize: 15, color: colors.mutedFg },
  option: { flexDirection: "row", alignItems: "center", gap: 12, minHeight: 54 },
  optionLine: { borderTopWidth: 1, borderTopColor: colors.border },
  input: { minHeight: 52, backgroundColor: colors.card, borderWidth: 1, borderColor: colors.input, borderRadius: 14, paddingHorizontal: 14, paddingVertical: 13, fontSize: 15, color: colors.foreground, fontFamily: fonts.regular },
  pending: { flexDirection: "row", gap: 12, marginTop: spacing.md, padding: spacing.md, borderRadius: 18, borderWidth: 1, borderColor: colors.warning + "40", backgroundColor: colors.warning + "12" },
  prefRow: { flexDirection: "row", alignItems: "center", gap: 12, minHeight: 68, paddingVertical: 12 },
  prefIcon: { width: 38, height: 38, borderRadius: 12, alignItems: "center", justifyContent: "center", backgroundColor: colors.secondary },
  forgot: { alignSelf: "flex-start", marginTop: 12 },
  rules: { gap: 9, marginTop: 18 },
  rule: { flexDirection: "row", alignItems: "center", gap: 10 },
  match: { flexDirection: "row", alignItems: "center", gap: 6, marginTop: 10 },
  error: { flexDirection: "row", alignItems: "center", gap: 8, marginTop: spacing.md, padding: 12, borderRadius: 14, backgroundColor: colors.destructive + "12" },
  sentTitle: { fontFamily: fonts.bold, fontSize: 22, color: colors.foreground, marginTop: spacing.md },
  sentText: { textAlign: "center", lineHeight: 20, marginTop: 6 },
  ticketId: { fontFamily: fonts.mono, fontSize: 14, color: colors.primaryDeep, marginTop: 4 },
  line: { height: 1, backgroundColor: colors.border, marginVertical: 12 },
});

// ══════════════════════════════════════════════════════════════════════════════
//  CHANGE PASSWORD  — POST /auth/change-password
// ══════════════════════════════════════════════════════════════════════════════
type PwField = "current" | "next" | "confirm";

function ChangePassword() {
  const router = useRouter();
  const { user } = useAuth();
  const [pw, setPw] = useState<Record<PwField, string>>({ current: "", next: "", confirm: "" });
  const [show, setShow] = useState<Record<PwField, boolean>>({ current: false, next: false, confirm: false });
  const [err, setErr] = useState("");
  const [saving, setSaving] = useState(false);
  const [done, setDone] = useState(false);

  const strong = passwordRules.every(r => r.test(pw.next));
  const same = strong && pw.next === pw.current;
  const match = pw.next === pw.confirm;
  const canUpdate = !!pw.current && strong && !same && match && !saving;
  const forgot = useForgotPassword();
  const onlyForgot = useCallback(() => forgot(true), [forgot]);
  useWhenLocked(true, onlyForgot);

  const submit = async () => {
    if (!canUpdate) return;
    setSaving(true); setErr("");
    try {
      await changePassword(pw.current, pw.next);
      setPw({ current: "", next: "", confirm: "" });
      setDone(true);
    } catch (e: any) {
      if (passwordLocked(e)) { onlyForgot(); return; }
      const detail = e?.response?.data?.detail;
      setErr(typeof detail === "string" ? detail : "Couldn’t change your password. Check your internet and try again.");
    } finally { setSaving(false); }
  };

  if (done) return (
    <View style={p.container}>
      <StatusBar barStyle="light-content" backgroundColor={colors.primaryDeep} />
      <SubHeader eyebrow="Account" title="Change Password" />
      <View style={{ flex: 1, alignItems: "center", justifyContent: "center", padding: spacing.lg }}>
        <View style={p.successCircle}><Check size={32} color={colors.success} /></View>
        <Text style={o.sentTitle}>Password changed</Text>
        <Small style={o.sentText}>You are still signed in here. All your other phones and computers were signed out.</Small>
      </View>
      <View style={p.footer}>
        <Springy testID="password-done" onPress={() => router.back()} style={[p.cta, { backgroundColor: colors.primaryDeep }]}><Text style={p.ctaText}>Done</Text></Springy>
      </View>
    </View>
  );

  const input = (key: PwField, label: string, placeholder: string) => (
    <>
      <Text style={o.question}>{label}</Text>
      <View>
        <TextInput
          testID={`password-${key}`} accessibilityLabel={label} value={pw[key]} onChangeText={v => { setPw(c => ({ ...c, [key]: v })); setErr(""); }}
          secureTextEntry={!show[key]} autoCapitalize="none" autoCorrect={false}
          autoComplete={key === "current" ? "current-password" : "new-password"}
          placeholder={placeholder} placeholderTextColor={colors.mutedFg} style={[o.input, { paddingRight: 52 }]}
        />
        <Pressable accessibilityRole="button" accessibilityLabel={show[key] ? "Hide password" : "Show password"} onPress={() => setShow(c => ({ ...c, [key]: !c[key] }))} hitSlop={8} style={p.eye}>
          {show[key] ? <EyeOff size={20} color={colors.mutedFg} /> : <Eye size={20} color={colors.mutedFg} />}
        </Pressable>
      </View>
    </>
  );

  return (
    <View style={p.container}>
      <StatusBar barStyle="light-content" backgroundColor={colors.primaryDeep} />
      <SubHeader eyebrow="Account" title="Change Password" />
      <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : undefined} style={{ flex: 1 }}>
        <ScrollView contentContainerStyle={[p.body, { paddingTop: 0, paddingBottom: spacing.xl }]} keyboardShouldPersistTaps="handled">
          {input("current", "Current password", "Enter your current password")}
          <Pressable testID="password-forgot" accessibilityRole="link" hitSlop={8} style={o.forgot}
            onPress={() => router.push({ pathname: "/(auth)/forgot-password", params: { contact: user?.email || user?.phone || "" } })}>
            <Small color={colors.primary} weight="700">Forgot current password?</Small>
          </Pressable>

          {input("next", "New password", "Enter a new password")}
          {same ? <Small color={colors.destructive} style={{ marginTop: 10 }}>You used this password before. Please choose another one.</Small> : null}

          {input("confirm", "Type the new password again", "Enter it once more")}
          {pw.confirm ? (
            <View style={o.match}>
              {match ? <Check size={16} color={colors.success} /> : <X size={16} color={colors.destructive} />}
              <Small color={match ? colors.success : colors.destructive} weight="700">{match ? "Passwords match" : "Passwords do not match"}</Small>
            </View>
          ) : null}
          {err ? <View testID="password-error" style={o.error}><AlertTriangle size={16} color={colors.destructive} /><Small color={colors.destructive} style={{ flex: 1 }}>{err}</Small></View> : null}
          <View style={o.rules}>
            {passwordRules.map(r => {
              const met = r.test(pw.next);
              return (
                <View key={r.label} accessible accessibilityLabel={`${r.label}: ${met ? "done" : "needed"}`} style={o.rule}>
                  <View style={[p.ruleDot, met ? { backgroundColor: colors.success } : { borderWidth: 1.5, borderColor: colors.input }]}>{met ? <Check size={12} color={colors.white} strokeWidth={3} /> : null}</View>
                  <Small color={met ? colors.foreground : colors.mutedFg}>{r.label}</Small>
                </View>
              );
            })}
          </View>
        </ScrollView>
        <View style={p.footer}>
          <Small style={{ textAlign: "center", marginBottom: 10 }}>When you save, all your other phones and computers are signed out.</Small>
          <Springy testID="password-save" onPress={submit} disabled={!canUpdate} style={[p.cta, { backgroundColor: canUpdate || saving ? colors.primaryDeep : colors.border }]}>
            <Text style={[p.ctaText, !(canUpdate || saving) && { color: colors.mutedFg }]}>{saving ? "Changing…" : "Change Password"}</Text>
          </Springy>
        </View>
      </KeyboardAvoidingView>
    </View>
  );
}

// ══════════════════════════════════════════════════════════════════════════════
//  NOTIFICATIONS  — GET/PATCH /preferences (allow-listed keys only)
// ══════════════════════════════════════════════════════════════════════════════
type PushState = "ok" | "ask" | "blocked";

/** Whether this phone lets the app show notifications. Web has none, so nothing is asked there. */
async function phonePushState(): Promise<PushState> {
  if (Platform.OS === "web") return "ok";
  const current = await PhoneNotifications.getPermissionsAsync();
  return current.granted ? "ok" : current.canAskAgain ? "ask" : "blocked";
}

function Notifications() {
  const { user } = useAuth();
  const forSponsor = ["sponsor", "cro"].includes(user?.role || "");
  const [prefs, setPrefs] = useState<Record<string, boolean> | null>(null);
  const [loadError, setLoadError] = useState(false);
  const [attempt, setAttempt] = useState(0);
  const [saving, setSaving] = useState<string | null>(null);
  const [saveError, setSaveError] = useState(false);
  const [phone, setPhone] = useState<PushState>("ok");

  useEffect(() => {
    let cancelled = false;
    setLoadError(false);
    api.get("/preferences")
      .then(r => { if (!cancelled) setPrefs(r.data || {}); })
      .catch(() => { if (!cancelled) setLoadError(true); });
    return () => { cancelled = true; };
  }, [attempt]);
  useReconnect(useCallback(() => { if (loadError) setAttempt((n) => n + 1); }, [loadError]));

  // Checked again when the app comes back to the front: the person may have just allowed it in the phone's settings.
  useEffect(() => {
    const check = () => { phonePushState().then(setPhone).catch(() => undefined); };
    check();
    const sub = AppState.addEventListener("change", s => { if (s === "active") check(); });
    return () => sub.remove();
  }, []);

  const allowOnPhone = async () => {
    if (phone === "blocked") { await Linking.openSettings().catch(() => undefined); return; }
    await registerForPush();
    setPhone(await phonePushState().catch(() => phone));
  };

  const toggle = async (key: string) => {
    if (!prefs || saving) return;
    const value = prefs[key] === false;
    setSaving(key); setSaveError(false); setPrefs({ ...prefs, [key]: value });
    try { await api.patch("/preferences", { [key]: value }); }
    catch { setPrefs(prefs); setSaveError(true); }
    finally { setSaving(null); }
  };

  const push = prefs?.notifications_push !== false;
  const email = prefs?.notifications_email !== false;
  // Visit and message notices only go to the phone; the other two are also emailed (notify_service.STAFF_EMAIL_CODES).
  const channels = [
    { key: "notifications_push", icon: Smartphone, label: "Phone notifications", desc: push ? "Shown on your phone" : "Off. Safety alerts won’t show on your phone either.", usable: true },
    { key: "notifications_email", icon: Mail, label: "Email", desc: "Safety alerts, summaries and protocol results", usable: true },
  ];
  const everyKind = [
    { key: "visit_push", icon: CalendarDays, label: "Visits", desc: "Tomorrow’s visits, overdue visits, dates to enter", usable: push },
    { key: "pi_messages", icon: MessageCircle, label: "Messages", desc: "New chat messages", usable: push },
    { key: "trial_updates", icon: FlaskConical, label: "Trials", desc: forSponsor ? "Protocol results, sites that joined, trial access" : "New patients, protocol results, new schedules", usable: push || email },
    { key: "system_notifs", icon: Bell, label: "Summaries and reminders", desc: "Daily and weekly summary, answers needed, pending invitations", usable: push || email },
  ];
  // A sponsor or CRO gets no notices about visits and no summaries. One they had turned off stays here, to turn on again.
  const kinds = everyKind.filter((kind) => !forSponsor || ["pi_messages", "trial_updates"].includes(kind.key) || prefs?.[kind.key] === false);
  const rows = (items: typeof kinds) => (
    <View style={[o.card, { paddingVertical: 0 }]}>
      {items.map((it, i) => (
        <View key={it.key} style={[o.prefRow, i > 0 && o.optionLine]}>
          <View style={[o.prefIcon, !it.usable && { backgroundColor: colors.surface }]}><it.icon size={19} color={it.usable ? colors.primary : colors.mutedFg} /></View>
          <View style={{ flex: 1, minWidth: 0 }}>
            <Body weight="600" color={it.usable ? colors.foreground : colors.mutedFg}>{it.label}</Body>
            <Small style={{ marginTop: 2 }}>{it.usable ? it.desc : "Turn on phone notifications to get these"}</Small>
          </View>
          <Switch testID={`pref-${it.key}`} accessibilityLabel={it.label} value={it.usable && prefs?.[it.key] !== false} disabled={!it.usable || saving !== null} onValueChange={() => toggle(it.key)} trackColor={{ true: colors.primary, false: colors.input }} thumbColor={colors.white} />
        </View>
      ))}
    </View>
  );

  return (
    <View style={p.container}>
      <StatusBar barStyle="light-content" backgroundColor={colors.primaryDeep} />
      <SubHeader eyebrow="Account" title="Notifications" />
      <ScrollView contentContainerStyle={[p.body, { paddingBottom: spacing.xl }]}>
        {loadError ? (
          <View style={[o.card, { alignItems: "center", gap: 12, paddingVertical: 28 }]}>
            <AlertTriangle size={24} color={colors.warning} />
            <Body weight="600">Couldn’t load your settings</Body>
            <Springy testID="prefs-retry" onPress={() => setAttempt(n => n + 1)} style={[p.cta, { backgroundColor: colors.primaryDeep, paddingHorizontal: spacing.xl }]}><Text style={p.ctaText}>Try again</Text></Springy>
          </View>
        ) : !prefs ? (
          <View style={{ alignItems: "center", paddingVertical: 48, gap: 10 }}><ActivityIndicator color={colors.primary} /><Small>Loading your settings…</Small></View>
        ) : (
          <>
            {push && phone !== "ok" ? (
              <View testID="phone-blocked" style={[o.pending, { marginTop: 0, marginBottom: spacing.md }]}>
                <AlertTriangle size={20} color={colors.warning} style={{ marginTop: 1 }} />
                <View style={{ flex: 1, minWidth: 0 }}>
                  <Body weight="600">Your phone is blocking notifications</Body>
                  <Small style={{ marginTop: 4, lineHeight: 20 }}>Allow them for this app, or nothing will show.</Small>
                  <Pressable testID="phone-allow" accessibilityRole="button" onPress={allowOnPhone} hitSlop={10} style={{ marginTop: 10, alignSelf: "flex-start" }}>
                    <Small color={colors.primary} weight="700">{phone === "blocked" ? "Open phone settings" : "Allow notifications"}</Small>
                  </Pressable>
                </View>
              </View>
            ) : null}
            {saveError ? <View testID="prefs-error" style={[o.error, { marginTop: 0, marginBottom: spacing.md }]}><AlertTriangle size={16} color={colors.destructive} /><Small color={colors.destructive} style={{ flex: 1 }}>Couldn’t save that change. Check your internet and try again.</Small></View> : null}
            <Text style={[o.question, { marginTop: 0 }]}>How we reach you</Text>
            {rows(channels)}
            <Text style={o.question}>What we tell you about</Text>
            {rows(kinds)}
            <Small style={{ textAlign: "center", marginTop: spacing.md }}>Changes save by themselves.</Small>
          </>
        )}
      </ScrollView>
    </View>
  );
}

// ══════════════════════════════════════════════════════════════════════════════
//  REPORTS  — role-scoped generation (POST /reports/generate) with audit-logged
//  downloads. Data is limited to the caller's real trial relationships and
//  Sponsor/CRO exports stay de-identified server-side.
// ══════════════════════════════════════════════════════════════════════════════
type RoleReportType = "visit-list" | "next-30-days" | "enrolment-summary" | "visit-compliance" | "patient-status";
type RoleReport = {
  id: string; type: string; name?: string; format?: string; rows?: number;
  created_at?: string; download_url?: string;
};

function Reports() {
  const router = useRouter();
  const { user } = useAuth();
  // `patients`: a file with patients in it, so it asks what it is for.
  const CARDS: { key: RoleReportType; label: string; desc: string; tint: string; patients?: boolean }[] = [
    { key: "visit-list", label: "Visit list", desc: "Planned day, real day, days late, reason", tint: colors.primary, patients: true },
    { key: "next-30-days", label: "Next 30 days", desc: "What is coming, for one or all patients", tint: colors.warning, patients: true },
    { key: "enrolment-summary", label: "Enrolment Summary", desc: "Enrolled vs target with per-status breakdown", tint: colors.info },
    { key: "visit-compliance", label: "Visit Compliance", desc: "Completed, upcoming, overdue & missed visits", tint: colors.success },
    { key: "patient-status", label: "Patient Status", desc: "Subjects by trial with current status", tint: colors.violet, patients: true },
  ];
  const [format, setFormat] = useState<"pdf" | "xlsx">("pdf");
  const [generating, setGenerating] = useState<RoleReportType | null>(null);
  const [recent, setRecent] = useState<RoleReport[]>([]);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState(false);
  const [downloading, setDownloading] = useState<string | null>(null);
  const [trials, setTrials] = useState<ReportTrial[]>([]);
  const [hospitals, setHospitals] = useState<string[]>([]);
  const [patients, setPatients] = useState<ReportPatient[]>([]);
  const [configuring, setConfiguring] = useState<RoleReportType | null>(null);
  const [trialsFailed, setTrialsFailed] = useState(false);
  const [popupError, setPopupError] = useState("");

  const loadRecent = async () => {
    setLoadError(false);
    try {
      const res = await api.get("/reports/recent");
      setRecent(Array.isArray(res.data) ? res.data : []);
    } catch { setLoadError(true); }
    finally { setLoading(false); }
  };
  const loadOptions = async () => {
    setTrialsFailed(false);
    try {
      const res = await api.get<ReportTrial[]>("/reports/options");
      setTrials(Array.isArray(res.data) ? res.data : []);
      const places = await api.get<string[]>("/reports/hospitals");
      setHospitals(Array.isArray(places.data) ? places.data : []);
      const people = await api.get<ReportPatient[]>("/reports/patients");
      setPatients(Array.isArray(people.data) ? people.data : []);
    } catch { setTrialsFailed(true); }
  };
  useEffect(() => { void loadRecent(); void loadOptions(); }, []);
  useReconnect(useCallback(() => { void loadRecent(); void loadOptions(); }, []));     // eslint-disable-line react-hooks/exhaustive-deps

  const generate = async (type: RoleReportType, choice: ReportChoice) => {
    setGenerating(type); setPopupError("");
    try {
      const res = await api.post("/reports/generate", {
        type, format: choice.format, why: choice.why, patient_ids: choice.patients, trial_ids: choice.trialIds, hospitals: choice.hospitals, date_from: choice.from || null, date_to: choice.to || null,
      });
      setConfiguring(null);
      void loadRecent();
      if (res.data?.rows) await download(res.data);       // opens the file at once; it also stays in the list below
      else refused("Nothing to show for these trials and dates, so the report is empty.");
    } catch (e: any) {
      const detail = e?.response?.data?.detail;
      setPopupError(typeof detail === "string" ? detail : "Couldn't generate the report. Check your internet and try again.");
    } finally { setGenerating(null); }
  };

  const download = async (rep: RoleReport) => {
    setDownloading(rep.id);
    try {
      const filename = rep.name || `report.${rep.format || "pdf"}`;
      const mime = rep.format === "xlsx"
        ? "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet"
        : "application/pdf";
      await downloadFile(`/reports/${rep.id}/download`, filename, mime);
      say("Your report is ready. A copy is in Recent Reports below.");
    } catch (e: any) {
      // The server's own message is not readable here: a file request answers in bytes.
      const gone = e?.response?.status === 404 || e?.response?.status === 410;
      refused(gone ? "This file is no longer available. Please make the report again."
        : "Couldn't open the file. It is in Recent Reports below: tap the download button to try again.");
    } finally { setDownloading(null); }
  };

  return (
    <View style={p.container}>
      <StatusBar barStyle="light-content" backgroundColor={colors.primaryDeep} />
      <SubHeader eyebrow="Insights" title="Reports" />
      <ScrollView contentContainerStyle={p.body}>
        {/* Format choice */}
        <Rise delay={20}>
          <View style={{ flexDirection: "row", gap: 8, marginBottom: spacing.md }}>
            {(["pdf", "xlsx"] as const).map((f) => {
              const on = format === f;
              const Icon = f === "pdf" ? FileTextIcon : FileSpreadsheet;
              return (
                <Pressable
                  key={f}
                  testID={`report-format-${f}`}
                  onPress={() => setFormat(f)}
                  style={{
                    flexDirection: "row", alignItems: "center", gap: 6,
                    paddingHorizontal: 14, paddingVertical: 8, borderRadius: radii.pill,
                    borderWidth: 1, borderColor: on ? colors.primary : colors.border,
                    backgroundColor: on ? colors.primary + "14" : colors.card,
                  }}
                >
                  <Icon size={14} color={on ? colors.primary : colors.mutedFg} />
                  <Small weight="700" color={on ? colors.primary : colors.mutedFg}>{f === "pdf" ? "PDF" : "Excel"}</Small>
                </Pressable>
              );
            })}
          </View>
        </Rise>

        {CARDS.map((r, i) => (
          <Rise key={r.key} delay={40 + i * 60}>
            <Pressable
              testID={`report-generate-${r.key}`}
              onPress={generating ? undefined : () => setConfiguring(r.key)}
              style={[p.card, { marginBottom: spacing.sm, flexDirection: "row", alignItems: "center", gap: 12, opacity: generating && generating !== r.key ? 0.55 : 1 }]}
            >
              <View style={[p.iconTile, { backgroundColor: r.tint + "1A" }]}><BarChart2 size={20} color={r.tint} /></View>
              <View style={{ flex: 1, minWidth: 0 }}>
                <Body weight="600">{r.label}</Body>
                <Small style={{ marginTop: 2 }}>{r.desc}</Small>
              </View>
              {generating === r.key
                ? <ActivityIndicator size="small" color={colors.primary} />
                : r.patients ? <Small weight="700" color={colors.primary}>PDF · Excel</Small>
                : <ChevronRight size={16} color={colors.mutedFg} />}
            </Pressable>
          </Rise>
        ))}


        {user?.org_admin ? (
          <Pressable testID="open-downloads" accessibilityRole="button" onPress={() => router.push("/(app)/org-admin/downloads" as any)}
            style={[p.card, { marginTop: spacing.sm, flexDirection: "row", alignItems: "center", gap: 12 }]}>
            <View style={[p.iconTile, { backgroundColor: colors.primary + "12" }]}><Download size={18} color={colors.primary} /></View>
            <View style={{ flex: 1, minWidth: 0 }}><Body weight="600">Downloads</Body><Small style={{ marginTop: 2 }}>Who took a file with patients, and what for</Small></View>
            <ChevronRight size={16} color={colors.mutedFg} />
          </Pressable>
        ) : null}

        {/* Recent reports */}
        <Eyebrow color={colors.mutedFg} style={{ marginTop: spacing.lg, marginBottom: spacing.sm }}>RECENT REPORTS</Eyebrow>
        {loading ? (
          <ActivityIndicator color={colors.primary} style={{ marginVertical: spacing.md }} />
        ) : loadError ? (
          <View style={p.warn}>
            <AlertTriangle size={14} color={colors.warning} />
            <Small color={colors.warning} style={{ flex: 1, fontSize: 12 }}>Couldn&apos;t load your recent reports.</Small>
            <Pressable onPress={() => { setLoading(true); loadRecent(); }} hitSlop={8}>
              <Small weight="700" color={colors.primary}>Retry</Small>
            </Pressable>
          </View>
        ) : recent.length === 0 ? (
          <Small color={colors.mutedFg}>No reports generated yet. Generate one above to download it.</Small>
        ) : (
          recent.map((rep) => (
            <View key={rep.id} style={[p.card, { marginBottom: spacing.xs, flexDirection: "row", alignItems: "center", gap: 12 }]}>
              <View style={[p.iconTile, { backgroundColor: colors.primary + "12" }]}>
                {rep.format === "xlsx" ? <FileSpreadsheet size={18} color={colors.primary} /> : <FileTextIcon size={18} color={colors.primary} />}
              </View>
              <View style={{ flex: 1, minWidth: 0 }}>
                <Body weight="600" numberOfLines={1}>{rep.name || rep.type}</Body>
                <Small style={{ marginTop: 2 }}>{`${(rep.format || "pdf").toUpperCase()} · ${rep.rows ?? 0} rows`}</Small>
              </View>
              <Pressable
                testID={`report-download-${rep.id}`}
                onPress={downloading ? undefined : () => download(rep)}
                hitSlop={6}
                style={{ width: 38, height: 38, borderRadius: 12, backgroundColor: colors.surface, alignItems: "center", justifyContent: "center" }}
              >
                {downloading === rep.id
                  ? <ActivityIndicator size="small" color={colors.primary} />
                  : <Download size={17} color={colors.primary} />}
              </Pressable>
            </View>
          ))
        )}
      </ScrollView>
      {configuring ? (
        <ReportPopup
          key={configuring} datesLabel={configuring === "next-30-days" ? "" : configuring === "patient-status" || configuring === "enrolment-summary" ? "Enrolment dates" : "Visit dates"}
          ofPatients={CARDS.find((card) => card.key === configuring)!.patients} patients={configuring === "next-30-days" ? patients : undefined}
          trialsFailed={trialsFailed} onRetryTrials={() => void loadOptions()} title={CARDS.find((card) => card.key === configuring)!.patients ? `Download “${CARDS.find((card) => card.key === configuring)!.label}”` : CARDS.find((card) => card.key === configuring)!.label} format={format} trials={trials} hospitals={hospitals}
          today={new Date().toLocaleDateString("sv-SE")} busy={!!generating} error={popupError}
          onClose={() => { setConfiguring(null); setPopupError(""); }} onGenerate={(choice) => void generate(configuring, choice)}
        />
      ) : null}
    </View>
  );
}

// ══════════════════════════════════════════════════════════════════════════════
//  TERMS & PRIVACY  — GET /legal/{terms|privacy}
// ══════════════════════════════════════════════════════════════════════════════
function Tnc() {
  return (
    <View style={p.container}>
      <StatusBar barStyle="light-content" backgroundColor={colors.primaryDeep} />
      <SubHeader eyebrow="Legal" title="Terms & Privacy" />
      <LegalDocuments />
    </View>
  );
}

// ══════════════════════════════════════════════════════════════════════════════
//  HELP & SUPPORT  — see HelpSupport.tsx
// ══════════════════════════════════════════════════════════════════════════════
function Help() {
  // A support notice opens its request (`ticket`); `at` differs for each notice.
  const { ticket, at } = useLocalSearchParams<{ ticket?: string; at?: string }>();
  const [view, setView] = useState<HelpView>(ticket ? { name: "ticket", id: ticket, at } : { name: "home" });
  useEffect(() => { if (ticket) setView({ name: "ticket", id: ticket, at }); }, [ticket, at]);
  return (
    <View style={p.container}>
      <StatusBar barStyle="light-content" backgroundColor={colors.primaryDeep} />
      <SubHeader
        eyebrow={view.name === "home" ? "Support" : "Help & Support"} title={view.name === "write" ? "Write to support" : view.name === "ticket" ? "Your request" : "Help & Support"}
        onBack={view.name === "home" ? undefined : () => setView({ name: "home" })}
      />
      <HelpSupport view={view} setView={setView} />
    </View>
  );
}

// ── Unknown slug fallback ─────────────────────────────────────────────────────
function NotFound() {
  const router = useRouter();
  return (
    <View style={p.container}>
      <StatusBar barStyle="light-content" backgroundColor={colors.primaryDeep} />
      <SubHeader eyebrow="Profile" title="Not found" />
      <View style={{ flex: 1, alignItems: "center", justifyContent: "center", padding: spacing.xl, gap: spacing.md }}>
        <FlaskConical size={28} color={colors.mutedFg} />
        <Small style={{ textAlign: "center" }}>This section isn’t available.</Small>
        <Springy onPress={() => router.back()} style={[p.cta, { backgroundColor: colors.primaryDeep, paddingHorizontal: spacing.xl }]}><Text style={p.ctaText}>Go back</Text></Springy>
      </View>
    </View>
  );
}

const ORG_TYPE_LABEL: Record<string, string> = { sponsor: "Sponsor", cro: "CRO", smo: "SMO", site: "Site / Hospital" };

// ══════════════════════════════════════════════════════════════════════════════
//  Router — picks the sub-screen from the [slug] segment
// ══════════════════════════════════════════════════════════════════════════════
export default function ProfileSubScreen() {
  const params = useLocalSearchParams<{ slug?: string }>();
  const slug = String(params.slug || "edit");
  switch (slug) {
    case "edit": return <EditProfile />;
    case "entity-change": return <EntityChange />;
    case "change-password": return <ChangePassword />;
    case "notifications": return <Notifications />;
    case "reports": return <Reports />;
    case "tnc": return <Tnc />;
    case "help": return <Help />;
    default: return <NotFound />;
  }
}

const h = StyleSheet.create({
  row: { flexDirection: "row", alignItems: "center", gap: 12, paddingHorizontal: spacing.md, paddingTop: 6, paddingBottom: 14 },
  back: { width: 36, height: 36, borderRadius: 18, alignItems: "center", justifyContent: "center" },
  eyebrow: { color: colors.overlay25, fontFamily: fonts.semibold, fontSize: 11, letterSpacing: 1.4 },
  title: { color: colors.primaryFg, fontFamily: fonts.display, fontSize: 20, letterSpacing: -0.4 },
  rightBtn: { backgroundColor: colors.overlay20, borderRadius: 999, paddingHorizontal: 14, paddingVertical: 7 },
});

const p = StyleSheet.create({
  container: { flex: 1, backgroundColor: colors.background },
  body: { padding: spacing.md, paddingBottom: spacing.xxl + 72 },
  card: { backgroundColor: colors.card, borderRadius: radii.lg, borderWidth: 1, borderColor: colors.border, padding: spacing.md },
  editIntro: { flexDirection: "row", alignItems: "center", gap: 12, marginBottom: 14, padding: 13, borderRadius: 16, borderWidth: 1, borderColor: colors.primary + "28", backgroundColor: colors.primary + "0A" },
  editIntroIcon: { width: 42, height: 42, borderRadius: 14, alignItems: "center", justifyContent: "center", backgroundColor: colors.card, borderWidth: 1, borderColor: colors.border },
  editCard: { backgroundColor: colors.card, borderRadius: 20, borderWidth: 1, borderColor: colors.border, paddingHorizontal: 15, paddingTop: 15, paddingBottom: 2 },
  editSectionHead: { flexDirection: "row", alignItems: "center", gap: 10, marginBottom: 16 },
  editSectionIcon: { width: 34, height: 34, borderRadius: 11, alignItems: "center", justifyContent: "center" },
  editInput: { minHeight: 47, backgroundColor: colors.background, borderWidth: 1, borderColor: colors.border, borderRadius: 14, paddingHorizontal: 14, paddingVertical: 11, fontSize: 14, color: colors.foreground, fontFamily: fonts.regular },
  contactStatus: { flexDirection: "row", alignItems: "center", gap: 5, marginTop: 8 },
  phoneRow: { flexDirection: "row", gap: 8 },
  editPrefix: { minWidth: 58, minHeight: 47, alignItems: "center", justifyContent: "center", borderRadius: 14, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surface },
  prefixText: { color: colors.foreground, fontFamily: fonts.semibold, fontSize: 14 },
  otpNote: { flexDirection: "row", alignItems: "flex-start", gap: 8, marginBottom: 14, marginTop: -2, padding: 10, borderRadius: 13, borderWidth: 1, borderColor: colors.warning + "35", backgroundColor: colors.warning + "10" },
  lockedRow: { flexDirection: "row", alignItems: "center", minHeight: 56, paddingVertical: 9 },
  lockedBorder: { borderTopWidth: 1, borderTopColor: colors.border + "99" },
  lockBadge: { width: 28, height: 28, borderRadius: 9, alignItems: "center", justifyContent: "center", backgroundColor: colors.surface },
  iconTile: { width: 40, height: 40, borderRadius: radii.md, alignItems: "center", justifyContent: "center" },
  iconCircle: { width: 44, height: 44, borderRadius: 22, alignItems: "center", justifyContent: "center" },
  iconSm: { width: 30, height: 30, borderRadius: 15, alignItems: "center", justifyContent: "center" },
  fieldLabel: { fontFamily: fonts.semibold, fontSize: 12, color: colors.mutedFg, marginBottom: 6, textTransform: "uppercase", letterSpacing: 0.6 },
  input: { backgroundColor: colors.background, borderWidth: 1, borderColor: colors.border, borderRadius: radii.md, paddingHorizontal: 14, paddingVertical: 12, fontSize: 15, color: colors.foreground, fontFamily: fonts.regular },
  prefix: { paddingHorizontal: 14, justifyContent: "center", borderRadius: radii.md, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surface },
  warn: { flexDirection: "row", alignItems: "flex-start", gap: 8, marginTop: 8, backgroundColor: colors.warning + "14", borderWidth: 1, borderColor: colors.warning + "33", borderRadius: radii.md, padding: 10 },
  linkBtn: { flexDirection: "row", alignItems: "center", gap: 8, marginTop: 6, paddingTop: 12, borderTopWidth: 1, borderTopColor: colors.border + "99" },
  chip: { paddingHorizontal: 12, paddingVertical: 10, borderRadius: 999, alignItems: "center" },
  selectRow: { flexDirection: "row", alignItems: "center", gap: 12, borderWidth: 1, borderColor: colors.border, borderRadius: radii.md, paddingHorizontal: 14, paddingVertical: 12, backgroundColor: colors.card },
  radio: { width: 20, height: 20, borderRadius: 10, borderWidth: 2, alignItems: "center", justifyContent: "center" },
  radioDot: { width: 10, height: 10, borderRadius: 5, backgroundColor: colors.primary },
  eye: { position: "absolute", right: 12, top: 0, bottom: 0, justifyContent: "center" },
  ruleDot: { width: 18, height: 18, borderRadius: 9, alignItems: "center", justifyContent: "center" },
  successCircle: { width: 64, height: 64, borderRadius: 32, backgroundColor: colors.success + "26", alignItems: "center", justifyContent: "center" },
  statusTag: { paddingHorizontal: 8, paddingVertical: 3, borderRadius: 999 },
  footer: { paddingHorizontal: spacing.md, paddingTop: spacing.md, paddingBottom: Platform.OS === "android" ? spacing.xl : spacing.md, borderTopWidth: 1, borderTopColor: colors.border, backgroundColor: colors.background },
  cta: { paddingVertical: 15, borderRadius: radii.pill, alignItems: "center", justifyContent: "center" },
  ctaText: { fontFamily: fonts.bold, fontSize: 15, color: colors.primaryFg },
  dialogOverlay: { flex: 1, backgroundColor: colors.black + "80", alignItems: "center", justifyContent: "center", padding: spacing.xl },
  dialog: { backgroundColor: colors.card, borderRadius: 28, padding: spacing.lg, width: "100%", maxWidth: 320 },
  dialogBtn: { flex: 1, paddingVertical: 12, borderRadius: radii.md, alignItems: "center" },
  resend: { alignItems: "center", paddingVertical: 6, marginBottom: 4 },
  resendCount: { textAlign: "center", fontSize: 10, marginBottom: 10 },
});
