// Shared pieces of the organization screens: the organization's types, sheets and form fields, ownership transfer,
// editing a trial and asking for one. The Organization admin page itself is src/features/org-admin/.
//
// Everything is wired to the live org endpoints in backend/org_routes.py. All
// patient data arrives already masked (SUBJ-xxx + initials) — the consoles
// never see raw PII. Dawn design tokens only; no new palette.

import { useReconnect } from "@/src/hooks/use-reconnect";
import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  View, ScrollView, Pressable, StyleSheet, Text as RNText, TextInput, ActivityIndicator, Platform, KeyboardAvoidingView,
} from "react-native";
import { Modal } from "@/src/components/Modal";
import { LinearGradient } from "expo-linear-gradient";
import { X, Check, UserMinus, Users, ArrowRightLeft, Stamp, RefreshCcw, AlertTriangle } from "lucide-react-native";
import { KindOfTrial, type TrialKind } from "@/src/components/KindOfTrial";
import { colors as C, dawnGradient, fonts } from "@/src/theme/tokens";
import { api } from "@/src/api/client";
import { useAuth } from "@/src/auth/AuthContext";
import { roleOne } from "@/src/features/org-admin/model";
import { choicesOf, firstPick, settled, whoGetsWhat, type HandoverPick, type HandoverPlan } from "@/src/features/org-admin/handover";
import { HandoverChoices } from "@/src/features/org-admin/HandoverChoices";
import { fetchWaitingTransfer, WaitingTransfer, type Transfer } from "@/src/features/org-admin/WaitingTransfer";
import { MessageLayer } from "@/src/components/MessageLayer";
import { refused, say } from "@/src/lib/messages";

const W = { w10: "rgba(255,255,255,0.10)", w15: "rgba(255,255,255,0.15)", w20: "rgba(255,255,255,0.20)", w60: "rgba(255,255,255,0.60)", w70: "rgba(255,255,255,0.70)", w75: "rgba(255,255,255,0.75)" };

export const errMsg = (e: any, fb: string): string => e?.response?.data?.detail || fb;

// ── shared helpers ───────────────────────────────────────────────────────────
export const stripTitle = (n: string) => (n || "").replace(/^(Dr\.|Mr\.|Ms\.|Mrs\.)\s/, "");
export const initialsOf = (n: string): string => {
  const p = stripTitle(n).trim().split(/\s+/);
  return ((p[0]?.[0] || "") + (p[1]?.[0] || "")).toUpperCase() || "?";
};
const AVATAR_TONES: { bg: string; fg: string }[] = [
  { bg: "rgba(45,108,181,0.15)", fg: C.info }, { bg: "rgba(11,128,116,0.15)", fg: C.accent },
  { bg: "rgba(94,77,178,0.15)", fg: C.violet }, { bg: "rgba(30,122,70,0.15)", fg: C.success },
  { bg: "rgba(178,106,0,0.20)", fg: C.warning }, { bg: "rgba(27,95,193,0.12)", fg: C.primary },
];
export const avatarTone = (n: string) => {
  let h = 0;
  for (let i = 0; i < (n || "").length; i++) h = (h * 31 + n.charCodeAt(i)) >>> 0;
  return AVATAR_TONES[h % AVATAR_TONES.length];
};

// ── shared types (mirror backend/org_routes.py shapes) ───────────────────────
export type MemberStatus = "active" | "invited" | "invite_expired" | "deactivated" | "rejected";
export interface OrgMember {
  id: string;
  /** Set on someone who is invited and has not joined yet. */
  invitation_id?: string;
  name: string;
  email?: string;
  designation?: string;
  role: string;
  /** Where the person works, as one line; ``sites`` are the hospitals one by one. */
  site?: string;
  sites?: string[];
  department?: string;
  admin: boolean;
  status: MemberStatus;
  you?: boolean;
  /** Patients this PI or coordinator looks after. */
  patients?: number;
  /** Invited as the administrator: they become it once they join. */
  will_be_admin?: boolean;
  /** Not joined yet: since when they are invited. */
  invited_at?: string | null;
}

/** `plain_name`: as typed; `name` has the place behind it when two hospitals of the network have the same name. */
export interface OrgSite { id: string; name: string; plain_name?: string; address?: string }

export interface OrgSubject { subject: string; initials?: string; status?: string; enrolled_date?: string }
export interface OrgVisit {
  visit_number?: number;
  name?: string;
  day_offset?: number | null;
  day_end?: number | null;
  hour_offset?: number | null;
  hour_end?: number | null;
  hour_offset_basis?: "absolute" | "within_day" | null;
  relative_to?: string | null;
  relative_offset_days?: number | null;
  source_day_label?: string | null;
  source_timing_label?: string | null;
  anchor_study_day?: 0 | 1 | null;
  includes_day_zero?: boolean | null;
  window_days?: number;
  window_before?: number | null;
  window_after?: number | null;
}
export interface OrgTrial {
  id: string;
  title?: string;
  protocol_id?: string;
  phase?: string;
  condition?: string;
  status?: string;
  archived?: boolean;
  duration?: string | null;
  drug?: string | null;
  ctri_number?: string | null;
  trial_kind?: TrialKind;
  cdsco_number?: string | null;
  recruitment_status?: string | null;
  accessLevel: "full" | "restricted";
  /** Another organization's trial, open because our people have patients in it: only those patients are given. */
  ownPatientsOnly?: boolean;
  createdBy?: string;
  enrolled?: number;
  /** Of this organization's own people; at an SMO also per hospital, and those of no one clear hospital. */
  ownEnrolled?: number;
  enrolledAt?: Record<string, number>;
  unclearHospital?: number;
  target?: number | null;
  target_enrollment?: number | null;
  sponsor?: string;
  cro?: string;
  pis?: { id: string; name?: string; organization?: string }[];
  crcs?: { id: string; name?: string; organization?: string }[];
  accessStatus?: "full" | "restricted";
  permissions?: {
    canViewDetails?: boolean;
    canEdit?: boolean;
    canArchive?: boolean;
    canManageDocuments?: boolean;
  };
  documentCount?: number;
  updatedAt?: string;
  updatedBy?: { id?: string; name?: string };
  sites?: string[];
  schedule?: OrgVisit[];
  subjects?: OrgSubject[];
}

// ── org-context resolver ─────────────────────────────────────────────────────
// The org endpoints are keyed by orgId, but the signed-in user only carries the
// org *name*. Resolve id + type from the public directory, then route.
export type OrgType = "sponsor" | "cro" | "smo" | "site" | string;

export function consoleRouteForType(type?: OrgType): string {
  switch ((type || "").toLowerCase()) {
    case "smo": return "/(app)/org-admin/smo";
    case "site": return "/(app)/org-admin/site";
    default: return "/(app)/org-admin/sponsor"; // sponsor + cro
  }
}

export function useOrgContext(enabled = true) {
  const { user } = useAuth();
  const [orgId, setOrgId] = useState<string | null>(null);
  const [orgType, setOrgType] = useState<OrgType | null>(null);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);

  const resolve = useCallback(async () => {
    if (!enabled) {
      setOrgId(null);
      setOrgType(null);
      setError(null);
      setLoading(false);
      return;
    }
    const name = (user?.organization || "").trim();
    setLoading(true);
    setOrgId(null);
    setOrgType(null);
    setError(null);
    if (!name) { setLoading(false); setError("Your account is not linked to an organization."); return; }
    try {
      const r = await api.get("/organizations", { params: { search: name } });
      const list: any[] = Array.isArray(r.data) ? r.data : [];
      const match = list.find((o) => (o.name || "").trim() === name) || list[0];
      if (!match) { setError("Organization not found in the directory."); return; }
      setOrgId(match.id);
      setOrgType(match.type);
    } catch (e) {
      setError(errMsg(e, "Couldn't resolve your organization."));
    } finally {
      setLoading(false);
    }
  }, [enabled, user?.organization]);

  useEffect(() => { resolve(); }, [resolve]);
  // Only when it was not found yet: a form that is open must not close.
  useReconnect(useCallback(() => { if (error) void resolve(); }, [error, resolve]));
  return { orgId, orgType, orgName: user?.organization || "", loading, error, retry: resolve };
}

// ── Toast ────────────────────────────────────────────────────────────────────

// ── low-level primitives ─────────────────────────────────────────────────────
export function Sheet({ open, onClose, title, children }: { open: boolean; onClose: () => void; title: string; children: React.ReactNode }) {
  return (
    <Modal visible={open} transparent animationType="slide" onRequestClose={onClose}>
      <View style={k.sheetOverlay}>
        <Pressable style={{ flex: 1 }} onPress={onClose} />
        <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : undefined} style={{ maxHeight: "88%" }}>
          <View style={k.sheet}>
            <View style={k.sheetHeader}>
              <RNText style={k.sheetTitle}>{title}</RNText>
              <Pressable onPress={onClose} hitSlop={10} style={k.sheetClose}><X size={18} color={C.mutedFg} /></Pressable>
            </View>
            <ScrollView showsVerticalScrollIndicator={false} keyboardShouldPersistTaps="handled" contentContainerStyle={{ paddingBottom: 28 }}>
              {children}
            </ScrollView>
          </View>
        </KeyboardAvoidingView>
      </View>
      <MessageLayer inWindow />
    </Modal>
  );
}

export function Field({ label, required, children }: { label: string; required?: boolean; children: React.ReactNode }) {
  return (
    <View style={{ gap: 6 }}>
      <RNText style={k.fieldLabel}>{label}{required && <RNText style={{ color: C.accent }}> *</RNText>}</RNText>
      {children}
    </View>
  );
}

export function KitInput(props: React.ComponentProps<typeof TextInput>) {
  return <TextInput placeholderTextColor="rgba(85,98,117,0.5)" {...props} style={[k.input, props.multiline && { height: 78, textAlignVertical: "top" }, props.style]} />;
}

export function PrimaryButton({ label, onPress, disabled, loading, gradient = true, bg }: { label: string; onPress: () => void; disabled?: boolean; loading?: boolean; gradient?: boolean; bg?: string }) {
  const inner = loading ? <ActivityIndicator color={C.primaryFg} size="small" /> : <RNText style={k.primaryBtnTxt}>{label}</RNText>;
  if (gradient && !disabled) {
    return (
      <Pressable onPress={disabled || loading ? undefined : onPress} style={{ borderRadius: 999, overflow: "hidden" }}>
        <LinearGradient colors={dawnGradient as any} start={{ x: 0, y: 0 }} end={{ x: 1, y: 0 }} style={k.primaryBtn}>{inner}</LinearGradient>
      </Pressable>
    );
  }
  return (
    <Pressable onPress={disabled || loading ? undefined : onPress} style={[k.primaryBtn, { backgroundColor: disabled ? C.surface : (bg || C.primary) }]}>
      {loading ? <ActivityIndicator color={C.primaryFg} size="small" /> : <RNText style={[k.primaryBtnTxt, disabled && { color: C.mutedFg }]}>{label}</RNText>}
    </Pressable>
  );
}

export function Loading({ label }: { label?: string }) {
  return <View style={{ paddingTop: 48, alignItems: "center" }}><ActivityIndicator color={C.primary} />{!!label && <RNText style={k.loadingTxt}>{label}</RNText>}</View>;
}
export function ErrorCard({ message, onRetry }: { message: string; onRetry?: () => void }) {
  return (
    <View style={[k.card, { borderColor: "rgba(194,48,48,0.30)", marginTop: 12 }]}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: 10 }}>
        <View style={k.errIcon}><AlertTriangle size={20} color={C.destructive} /></View>
        <RNText style={{ flex: 1, color: C.foreground, fontFamily: fonts.semibold, fontSize: 13 }}>{message}</RNText>
      </View>
      {onRetry && <Pressable onPress={onRetry} style={k.retryBtn}><RefreshCcw size={15} color={C.primary} /><RNText style={{ color: C.primary, fontFamily: fonts.bold, fontSize: 13 }}>Retry</RNText></Pressable>}
    </View>
  );
}
export function EmptyCard({ icon: Icon, title, subtitle }: { icon?: any; title: string; subtitle?: string }) {
  return (
    <View style={[k.card, { alignItems: "center", paddingVertical: 30, borderStyle: "dashed" }]}>
      {Icon && <View style={k.emptyIcon}><Icon size={22} color={C.mutedFg} /></View>}
      <RNText style={k.emptyTitle}>{title}</RNText>
      {!!subtitle && <RNText style={k.emptySub}>{subtitle}</RNText>}
    </View>
  );
}

// ── TransferOwnershipSheet ───────────────────────────────────────────────────
// Backend records a PENDING transfer + notifies the successor, who accepts
// out-of-band. So the ceremony collects successor → reason → handover → review,
// then proposes it. We never fabricate the acceptance.
type After = "keep" | "deactivate" | "remove";
const AFTER: { key: After; title: string; sub: string; review: string }[] = [
  { key: "keep", title: "Stay in the team, without admin rights", sub: "You keep your work and your patients.", review: "Stays in the team, without admin rights" },
  { key: "deactivate", title: "Deactivate my account", sub: "You can no longer sign in.", review: "Account deactivated" },
  { key: "remove", title: "Remove me from the organization", sub: "You can no longer sign in. Your work stays in the records.", review: "Removed from organization" },
];
const REASONS = ["Resignation", "Role change", "Extended leave"];
export function TransferOwnershipSheet({ open, members, fromName, path, preset, onClose, onSubmit }: {
  open: boolean; members: OrgMember[]; fromName: string; preset?: OrgMember | null;
  /** The administrator's own address on the server (/org/{id}/members/{id}): what they look after is read there. */
  path: string;
  onClose: () => void; onSubmit: (successorId: string, reason: string, handover: After, choices?: ReturnType<typeof choicesOf>) => Promise<void>;
}) {
  const eligible = useMemo(() => members.filter((m) => m.status === "active" && !m.admin && !m.you && !m.id.startsWith("invite:")), [members]);
  const [step, setStep] = useState(0);
  const [pick, setPick] = useState<OrgMember | null>(null);
  const [reason, setReason] = useState(REASONS[0]);
  const [note, setNote] = useState("");
  const [handover, setHandover] = useState<After>("keep");
  const [plan, setPlan] = useState<HandoverPlan | null>(null);
  const [given, setGiven] = useState<HandoverPick>({ to: {}, off: [] });
  const [busy, setBusy] = useState(false);
  const [err, setErr] = useState<string | null>(null);

  useEffect(() => {
    if (open) { setStep(0); setPick(preset ?? null); setReason(REASONS[0]); setNote(""); setHandover("keep"); setPlan(null); setErr(null); setBusy(false); }
  }, [open, preset]);

  const reasonLine = `Role transfer due to ${reason.toLowerCase()}${note.trim() ? ` — ${note.trim()}` : ""}`;
  // Only an account that is closed hands over patients, and only when it has some.
  const leaves = handover !== "keep", hasWork = leaves && !!plan?.groups.length;
  const steps = ["Successor", "Reason", "Account", ...(hasWork ? ["Patients"] : []), "Propose"];
  const at = steps[step];
  const canNext = at === "Successor" ? !!pick : at === "Patients" ? !!plan && settled(plan, given, true) : true;
  const next = async () => {
    setErr(null);
    if (at !== "Account" || !leaves) { setStep(step + 1); return; }
    setBusy(true);
    try {
      const r = await api.get<HandoverPlan>(`${path}/handover`, { params: { leaving: true } });
      setPlan(r.data); setGiven(firstPick(r.data)); setStep(step + 1);
    } catch (e) { setErr(errMsg(e, "Couldn't check your patients. Please try again.")); }
    finally { setBusy(false); }
  };

  const submit = async () => {
    if (!pick) return;
    setBusy(true); setErr(null);
    try {
      await onSubmit(pick.id, reasonLine, handover, hasWork && plan ? choicesOf(plan, given, true) : undefined);
      onClose();
    } catch (e) {
      setErr(errMsg(e, "Couldn't propose the transfer."));
    } finally { setBusy(false); }
  };

  return (
    <Sheet open={open} onClose={onClose} title="Transfer ownership">
      <View style={{ flexDirection: "row", gap: 4, marginBottom: 16 }}>
        {steps.map((s, i) => (
          <View key={s} style={{ flex: 1, alignItems: "center", gap: 4 }}>
            <View style={[k.stepDot, i < step ? { backgroundColor: C.accent } : i === step ? { backgroundColor: C.primary } : { backgroundColor: C.surface }]}>
              {i < step ? <Check size={12} color={C.primaryFg} /> : <RNText style={[k.stepDotTxt, i === step && { color: C.primaryFg }]}>{i + 1}</RNText>}
            </View>
            <RNText style={[k.stepLabel, i === step && { color: C.accent }]}>{s}</RNText>
          </View>
        ))}
      </View>

      {at === "Successor" && (
        <View style={{ gap: 8 }}>
          <RNText style={k.helpTxt}>Choose the active member who takes over as organization admin.</RNText>
          {eligible.length === 0 && <RNText style={k.centerMuted}>No eligible active members.</RNText>}
          {eligible.map((m) => {
            const on = pick?.id === m.id; const tone = avatarTone(m.name);
            return (
              <Pressable key={m.id} onPress={() => setPick(m)} style={[k.pickRow, on && { borderColor: C.accent, backgroundColor: "rgba(11,128,116,0.08)" }]}>
                <View style={[k.avatar, { backgroundColor: tone.bg }]}><RNText style={[k.avatarTxt, { color: tone.fg }]}>{initialsOf(m.name)}</RNText></View>
                <View style={{ flex: 1, minWidth: 0 }}>
                  <RNText style={k.rowName} numberOfLines={1}>{stripTitle(m.name)}</RNText>
                  <RNText style={k.rowSub} numberOfLines={1}>{roleOne(m.role)}{m.site ? ` · ${m.site}` : ""}</RNText>
                </View>
                <View style={[k.radio, on && { borderColor: C.accent, backgroundColor: C.accent }]}>{on && <Check size={12} color={C.primaryFg} />}</View>
              </Pressable>
            );
          })}
        </View>
      )}

      {at === "Reason" && (
        <View style={{ gap: 12 }}>
          <RNText style={k.helpTxt}>The system records why ownership is moving. This lands in the audit trail.</RNText>
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
            {REASONS.map((r) => (
              <Pressable key={r} onPress={() => setReason(r)} style={[k.chip, reason === r && k.chipActive]}>
                <RNText style={[k.chipTxt, reason === r && k.chipTxtActive]}>{r}</RNText>
              </Pressable>
            ))}
          </View>
          <Field label="Add context (optional)"><KitInput value={note} onChangeText={setNote} multiline placeholder="e.g. Last working day 30 June" /></Field>
          <View style={k.recordCard}>
            <RNText style={k.recordEyebrow}>WILL BE RECORDED AS</RNText>
            <RNText style={k.recordTxt}>“{reasonLine}”</RNText>
          </View>
        </View>
      )}

      {at === "Account" && (
        <View style={{ gap: 10 }}>
          <RNText style={k.helpTxt}>What happens to your own account?</RNText>
          {AFTER.map((o) => {
            const on = handover === o.key;
            const Icon = o.key === "keep" ? Users : UserMinus;
            return (
              <Pressable key={o.key} testID={`after-${o.key}`} accessibilityRole="radio" accessibilityState={{ checked: on }} aria-checked={on} onPress={() => { setHandover(o.key); setPlan(null); }} style={[k.pickRow, on && { borderColor: C.accent, backgroundColor: "rgba(11,128,116,0.08)" }]}>
                <View style={[k.avatar, { backgroundColor: on ? "rgba(11,128,116,0.16)" : C.surface, borderRadius: 12 }]}><Icon size={18} color={on ? C.accent : C.mutedFg} /></View>
                <View style={{ flex: 1, minWidth: 0 }}>
                  <RNText style={k.rowName}>{o.title}</RNText>
                  <RNText style={k.rowSub}>{o.sub}</RNText>
                </View>
                <View style={[k.radio, on && { borderColor: C.accent, backgroundColor: C.accent }]}>{on && <Check size={12} color={C.primaryFg} />}</View>
              </Pressable>
            );
          })}
        </View>
      )}

      {at === "Patients" && plan ? <HandoverChoices name={fromName} plan={plan} pick={given} leaving onChange={setGiven} /> : null}

      {at === "Propose" && pick && (
        <View style={{ gap: 12 }}>
          <View style={k.reviewCard}>
            <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 12 }}>
              <View style={[k.avatar, { opacity: 0.6, backgroundColor: avatarTone(fromName).bg }]}><RNText style={[k.avatarTxt, { color: avatarTone(fromName).fg }]}>{initialsOf(fromName)}</RNText></View>
              <ArrowRightLeft size={16} color={C.accent} />
              <View style={[k.avatar, { borderWidth: 2, borderColor: C.accent, backgroundColor: avatarTone(pick.name).bg }]}><RNText style={[k.avatarTxt, { color: avatarTone(pick.name).fg }]}>{initialsOf(pick.name)}</RNText></View>
            </View>
            <RNText style={k.reviewNames}>{stripTitle(fromName)} → {stripTitle(pick.name)}</RNText>
            <View style={{ borderTopWidth: 1, borderTopColor: C.border, marginTop: 12, paddingTop: 10, gap: 5 }}>
              <RNText style={k.reviewLine}><RNText style={k.reviewKey}>Reason: </RNText>{reasonLine}</RNText>
              <RNText style={k.reviewLine}><RNText style={k.reviewKey}>Outgoing admin: </RNText>{AFTER.find((o) => o.key === handover)?.review}</RNText>
              {hasWork && plan ? whoGetsWhat(plan, given).map((line) => <RNText key={line} testID="who-gets-what" style={k.reviewLine}>{line}</RNText>) : null}
              <RNText style={k.reviewLine}><RNText style={k.reviewKey}>Acceptance: </RNText>Pending — {stripTitle(pick.name)} must accept before it takes effect</RNText>
            </View>
          </View>
          <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 6 }}>
            <Stamp size={12} color={C.mutedFg} /><RNText style={k.auditFooter}>This transfer is written to the audit trail permanently</RNText>
          </View>
        </View>
      )}

      {err ? <RNText style={[k.errText, { marginTop: 12 }]}>{err}</RNText> : null}
      <View style={{ flexDirection: "row", gap: 10, marginTop: 18 }}>
        {step > 0 && <Pressable onPress={() => { setStep(step - 1); setErr(null); }} style={k.backBtn}><RNText style={k.backBtnTxt}>Back</RNText></Pressable>}
        <View style={{ flex: 1 }}>
          <PrimaryButton
            label={at === "Propose" ? "Propose transfer" : "Continue"}
            disabled={!canNext}
            loading={busy}
            onPress={() => { if (at === "Propose") void submit(); else void next(); }}
          />
        </View>
      </View>
    </Sheet>
  );
}

// ── TeamRoster ───────────────────────────────────────────────────────────────
/** Ownership action shown in the Organization Members area for the signed-in org admin. */
export function OwnershipTransferCard({ adminLabel = "Org Admin" }: {
  adminLabel?: string;
}) {
  const { user } = useAuth();
  const { orgId, loading: orgLoading, error: orgError } = useOrgContext();
  const [open, setOpen] = useState(false);
  const [members, setMembers] = useState<OrgMember[]>([]);
  const [membersError, setMembersError] = useState<string | null>(null);
  const [waiting, setWaiting] = useState<Transfer | null>(null);

  const loadMembers = useCallback(async () => {
    if (!orgId) return;
    setMembersError(null);
    try {
      const [response, transfer] = await Promise.all([api.get(`/org/${orgId}/members`), fetchWaitingTransfer(orgId)]);
      setWaiting(transfer);
      setMembers(Array.isArray(response.data) ? response.data : []);
    } catch (error) {
      setMembersError(errMsg(error, "Couldn't load eligible organization members."));
    }
  }, [orgId]);

  useEffect(() => {
    if (user?.org_admin && orgId) void loadMembers();
  }, [user?.org_admin, orgId, loadMembers]);

  if (!user?.org_admin) return null;
  if (waiting) {
    return (
      <>
        <View style={{ marginTop: 16, marginBottom: 14 }}>
          <WaitingTransfer transfer={waiting} you={waiting.from_user === user.id} onCancelled={async () => { await loadMembers(); say("Request cancelled."); }} />
        </View>
      </>
    );
  }

  const beginTransfer = () => {
    const error = orgError || membersError;
    if (error) { refused(error); return; }
    if (orgLoading || !orgId) {
      refused("Your organization is still loading. Please try again.");
      return;
    }
    setOpen(true);
  };

  const submitTransfer = async (
    successorId: string,
    reason: string,
    handover: After,
    choices?: ReturnType<typeof choicesOf>,
  ) => {
    if (!orgId) throw new Error("Organization unavailable");
    await api.post(`/org/${orgId}/ownership-transfer`, {
      successor_id: successorId,
      reason,
      handover,
      choices,
    });
    say("Ownership transfer proposed. It waits for the new administrator's answer.");
    await loadMembers();
  };

  return (
    <>
      <Pressable
        accessibilityRole="button"
        accessibilityLabel="Transfer organization ownership"
        testID="team-transfer-ownership"
        onPress={beginTransfer}
        style={({ pressed }) => [k.transferCard, pressed && { opacity: 0.82 }]}
      >
        <LinearGradient
          colors={[C.primary, C.primaryDeep] as any}
          start={{ x: 0, y: 0 }}
          end={{ x: 1, y: 1 }}
          style={StyleSheet.absoluteFill}
        />
        <View style={k.transferCardIcon}>
          <ArrowRightLeft size={20} color={C.primaryFg} />
        </View>
        <View style={{ flex: 1, minWidth: 0 }}>
          <RNText style={k.transferCardTitle}>Transfer ownership</RNText>
          <RNText style={k.transferCardSub}>
            Hand the {adminLabel} role to another active member — reason, handover and audit included.
          </RNText>
        </View>
      </Pressable>
      <TransferOwnershipSheet
        open={open}
        members={members}
        fromName={user.full_name || "You"}
        path={`/org/${orgId}/members/${user.id}`}
        onClose={() => setOpen(false)}
        onSubmit={submitTransfer}
      />
    </>
  );
}

const TRIAL_STATUSES = ["active", "completed", "terminated"] as const;

/** The trial's own details, changed by the organization that owns it. */
const MOST_PATIENTS = 1000000;
export function EditTrialSheet({ trial, orgId, onClose, onSaved }: { trial: OrgTrial; orgId: string; onClose: () => void; onSaved: () => void }) {
  const goal = trial.target ?? trial.target_enrollment;
  const [form, setForm] = useState({
    title: trial.title || "", phase: trial.phase || "", condition: trial.condition || "", drug: trial.drug || "", ctri: trial.ctri_number || "", kind: (trial.trial_kind || "") as TrialKind, cdsco: trial.cdsco_number || "",
    duration: trial.duration || "", target: typeof goal === "number" ? String(goal) : "",
    recruitment: trial.recruitment_status || "", status: trial.status || "active",
  });
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const set = (change: Partial<typeof form>) => { setForm({ ...form, ...change }); setError(""); };
  const tooMany = Number(form.target.trim()) > MOST_PATIENTS;
  const save = async () => {
    const target = form.target.trim();
    if (!form.title.trim()) { setError("Enter the trial's title."); return; }
    if (tooMany) return;
    if (target && !/^\d+$/.test(target)) { setError("Enter the number of patients as a whole number."); return; }
    setSaving(true); setError("");
    try {
      // An emptied field is sent empty, so that it is really cleared.
      const body = { title: form.title.trim(), phase: form.phase.trim(), condition: form.condition.trim(), drug: form.drug.trim(), ctri_number: form.ctri.trim(), trial_kind: form.kind, cdsco_number: form.cdsco.trim(), status: form.status, duration: form.duration.trim(),
        recruitment_status: form.recruitment.trim(), target_enrollment: target ? Number(target) : null };
      await api.patch(`/org/${orgId}/trials/${trial.id}`, body);
      onSaved();
    } catch (e) { setError(errMsg(e, "Couldn't save the changes.")); setSaving(false); }
  };
  return (
    <Sheet open onClose={saving ? () => undefined : onClose} title={`Edit ${trial.protocol_id || "trial"}`}>
      <View style={{ gap: 14 }}>
        <Field label="Title" required><KitInput testID="trial-title" value={form.title} onChangeText={(v) => set({ title: v })} multiline maxLength={300} placeholder="Trial title" /></Field>
        <View style={{ flexDirection: "row", gap: 12 }}>
          <View style={{ flex: 1 }}><Field label="Phase"><KitInput testID="trial-phase" value={form.phase} onChangeText={(v) => set({ phase: v })} maxLength={60} placeholder="e.g. Phase 2" /></Field></View>
          <View style={{ flex: 1 }}><Field label="Condition"><KitInput testID="trial-condition" value={form.condition} onChangeText={(v) => set({ condition: v })} maxLength={300} placeholder="e.g. Asthma" /></Field></View>
        </View>
        <View style={{ flexDirection: "row", gap: 12 }}>
          <View style={{ flex: 1 }}><Field label="Drug"><KitInput testID="trial-drug" value={form.drug} onChangeText={(v) => set({ drug: v })} maxLength={300} placeholder="Study drug" /></Field></View>
          <View style={{ flex: 1 }}><Field label="CTRI number *"><KitInput testID="trial-ctri" value={form.ctri} onChangeText={(v) => set({ ctri: v })} maxLength={60} placeholder="Can be added later" /></Field></View>
        </View>
        <KindOfTrial kind={form.kind} cdsco={form.cdsco} onChange={(kind, cdsco) => set({ kind, cdsco })} />
        <Field label="Patients planned"><KitInput testID="trial-target" value={form.target} onChangeText={(v) => set({ target: v })} placeholder="e.g. 120" keyboardType="number-pad" maxLength={12} style={tooMany ? { borderColor: C.destructive } : undefined} />
          {tooMany ? <RNText testID="trial-target-problem" style={k.errText}>At most {MOST_PATIENTS.toLocaleString("en-US")} patients.</RNText> : null}</Field>
        <Field label="How long the trial runs"><KitInput value={form.duration} onChangeText={(v) => set({ duration: v })} maxLength={120} placeholder="e.g. 24 months" /></Field>
        <Field label="Recruitment"><KitInput value={form.recruitment} onChangeText={(v) => set({ recruitment: v })} maxLength={60} placeholder="e.g. Recruiting" /></Field>
        <Field label="Status">
          <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
            {TRIAL_STATUSES.map((x) => (
              <Pressable key={x} accessibilityRole="button" accessibilityState={{ selected: form.status === x }} onPress={() => set({ status: x })} style={[k.chip, form.status === x && k.chipActive]}>
                <RNText style={[k.chipTxt, form.status === x && k.chipTxtActive, { textTransform: "capitalize" }]}>{x}</RNText>
              </Pressable>
            ))}
          </View>
        </Field>
        {error ? <RNText style={k.errText}>{error}</RNText> : null}
        <PrimaryButton label="Save changes" loading={saving} disabled={tooMany} onPress={save} gradient={false} />
      </View>
    </Sheet>
  );
}

export const k = StyleSheet.create({

  sheetOverlay: { flex: 1, backgroundColor: "rgba(15,27,45,0.45)", justifyContent: "flex-end" },
  sheet: { backgroundColor: C.background, borderTopLeftRadius: 24, borderTopRightRadius: 24, paddingHorizontal: 18, paddingTop: 16, flexShrink: 1 },
  sheetHeader: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", marginBottom: 14 },
  sheetTitle: { fontFamily: fonts.display, fontSize: 20, color: C.foreground },
  sheetClose: { width: 34, height: 34, borderRadius: 17, backgroundColor: C.surface, alignItems: "center", justifyContent: "center" },

  fieldLabel: { fontFamily: fonts.semibold, fontSize: 13, color: C.foreground },
  input: { backgroundColor: C.card, borderRadius: 12, borderWidth: 1, borderColor: C.border, paddingHorizontal: 14, paddingVertical: 12, fontFamily: fonts.regular, fontSize: 14, color: C.foreground },
  helpTxt: { fontFamily: fonts.regular, fontSize: 13, color: C.mutedFg, lineHeight: 18 },
  centerMuted: { fontFamily: fonts.regular, fontSize: 13, color: C.mutedFg, textAlign: "center", paddingVertical: 24 },
  errText: { fontFamily: fonts.medium, fontSize: 13, color: C.destructive },

  primaryBtn: { paddingVertical: 14, borderRadius: 999, alignItems: "center", justifyContent: "center" },
  primaryBtnTxt: { fontFamily: fonts.bold, fontSize: 15, color: C.primaryFg },
  backBtn: { paddingHorizontal: 22, paddingVertical: 14, borderRadius: 999, borderWidth: 1, borderColor: C.border, alignItems: "center", justifyContent: "center" },
  backBtnTxt: { fontFamily: fonts.bold, fontSize: 14, color: C.mutedFg },

  card: { backgroundColor: C.card, borderRadius: 18, borderWidth: 1, borderColor: C.border, paddingHorizontal: 16, paddingVertical: 16 },
  loadingTxt: { color: C.mutedFg, fontFamily: fonts.regular, fontSize: 13, marginTop: 12 },
  errIcon: { width: 40, height: 40, borderRadius: 12, backgroundColor: "rgba(194,48,48,0.12)", alignItems: "center", justifyContent: "center" },
  retryBtn: { flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 6, marginTop: 12, paddingVertical: 10, borderRadius: 999, backgroundColor: C.surface },
  emptyIcon: { width: 48, height: 48, borderRadius: 24, backgroundColor: C.surface, alignItems: "center", justifyContent: "center", marginBottom: 12 },
  emptyTitle: { fontFamily: fonts.heading, fontSize: 15, color: C.foreground },
  emptySub: { fontFamily: fonts.regular, fontSize: 13, color: C.mutedFg, marginTop: 4, textAlign: "center", paddingHorizontal: 16, lineHeight: 18 },

  transferCard: { flexDirection: "row", alignItems: "center", gap: 14, borderRadius: 22, padding: 16, overflow: "hidden", marginTop: 16, marginBottom: 14 },
  transferCardIcon: { width: 44, height: 44, borderRadius: 16, backgroundColor: W.w15, alignItems: "center", justifyContent: "center", borderWidth: 1, borderColor: W.w20 },
  transferCardTitle: { fontFamily: fonts.heading, fontSize: 15, color: C.primaryFg },
  transferCardSub: { fontFamily: fonts.regular, fontSize: 13, color: W.w70, marginTop: 2, lineHeight: 18 },

  auditFooter: { fontFamily: fonts.regular, fontSize: 12, color: C.mutedFg },

  stepDot: { width: 24, height: 24, borderRadius: 12, alignItems: "center", justifyContent: "center" },
  stepDotTxt: { fontFamily: fonts.bold, fontSize: 11, color: C.mutedFg },
  stepLabel: { fontFamily: fonts.semibold, fontSize: 11, color: C.mutedFg, letterSpacing: 0.4, textTransform: "uppercase" },

  chip: { paddingHorizontal: 14, height: 34, borderRadius: 999, backgroundColor: C.card, borderWidth: 1, borderColor: C.border, alignItems: "center", justifyContent: "center" },
  chipActive: { backgroundColor: C.primary, borderColor: C.primary },
  chipTxt: { fontFamily: fonts.medium, fontSize: 13, color: C.mutedFg },
  chipTxtActive: { color: C.primaryFg },

  recordCard: { borderRadius: 12, borderWidth: 1, borderColor: "rgba(11,128,116,0.40)", borderStyle: "dashed", backgroundColor: "rgba(11,128,116,0.06)", padding: 12 },
  recordEyebrow: { fontFamily: fonts.semibold, fontSize: 11, letterSpacing: 1.2, color: C.accent },
  recordTxt: { fontFamily: fonts.regular, fontSize: 13, color: C.foreground, fontStyle: "italic", marginTop: 4, lineHeight: 18 },

  reviewCard: { backgroundColor: C.card, borderRadius: 18, borderWidth: 1, borderColor: C.border, padding: 16 },
  reviewNames: { fontFamily: fonts.semibold, fontSize: 14, color: C.foreground, textAlign: "center", marginTop: 12 },
  reviewLine: { fontFamily: fonts.regular, fontSize: 13, color: C.mutedFg, lineHeight: 18 },
  reviewKey: { fontFamily: fonts.semibold, color: C.foreground },

  pickRow: { flexDirection: "row", alignItems: "center", gap: 12, backgroundColor: C.card, borderRadius: 16, borderWidth: 1, borderColor: C.border, padding: 12 },
  avatar: { width: 40, height: 40, borderRadius: 20, alignItems: "center", justifyContent: "center" },
  avatarTxt: { fontFamily: fonts.bold, fontSize: 13 },
  rowName: { fontFamily: fonts.semibold, fontSize: 14, color: C.foreground },
  rowSub: { fontFamily: fonts.regular, fontSize: 13, color: C.mutedFg, marginTop: 1 },
  radio: { width: 20, height: 20, borderRadius: 10, borderWidth: 1, borderColor: C.border, alignItems: "center", justifyContent: "center" },

});
