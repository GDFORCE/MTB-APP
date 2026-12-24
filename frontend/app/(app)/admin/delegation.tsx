// ADM — Requests of hospitals and SMOs to add their own trials.
//
//   list ........... GET  /admin/org-delegation-requests
//   decide ......... POST /admin/org-delegation-requests/{id}/approve | reject   {reason}
//
// The "Admin tasks" half (handing MTB admin work to another person) was removed on 2026-12-24 (owner): it gave the
// person no access. Its server routes (/admin/delegations) are still there, unused; the screen is in git (4bd00e5).
import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  View, ScrollView, Pressable, StyleSheet, StatusBar, Text as RNText, TextInput,
  ActivityIndicator, Modal, Animated, Platform, KeyboardAvoidingView,
} from "react-native";
import { RefreshControl } from "@/src/components/RefreshControl";
import { SafeAreaView } from "react-native-safe-area-context";
import { LinearGradient } from "expo-linear-gradient";
import {
  Menu, RefreshCcw, X, AlertTriangle, ChevronRight, Building2, CheckCircle2, XCircle,
} from "lucide-react-native";
import { api } from "@/src/api/client";
import { colors as C, fonts } from "@/src/theme/tokens";
import { useAdminDrawer } from "./_layout";

const W = { w15: "rgba(255,255,255,0.15)", w20: "rgba(255,255,255,0.20)", w55: "rgba(255,255,255,0.55)", w70: "rgba(255,255,255,0.70)" };
const errMsg = (e: any, fb: string): string => e?.response?.data?.detail || fb;

type OrgDelegationRequest = {
  id: string; org_id: string; org_name?: string; requester_name?: string;
  reason?: string; status?: "pending" | "approved" | "rejected";
  created_at?: string; decided_at?: string; decider_name?: string;
  decision_reason?: string;
};

const REQUEST_STATUS_FILTERS = [{ key: "all", label: "All" }, { key: "pending", label: "Pending" }, { key: "approved", label: "Approved" }, { key: "rejected", label: "Rejected" }];

function fmtDate(iso?: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return isNaN(d.getTime()) ? String(iso) : d.toLocaleDateString();
}
function statusColors(s?: string): { fg: string; bg: string } {
  switch (s) {
    case "approved": return { fg: C.success, bg: "rgba(30,122,70,0.15)" };
    case "pending": return { fg: C.warning, bg: "rgba(178,106,0,0.15)" };
    case "rejected": return { fg: C.destructive, bg: "rgba(194,48,48,0.12)" };
    default: return { fg: C.mutedFg, bg: C.surface };
  }
}

export default function AdminDelegation() {
  const { open } = useAdminDrawer();
  const [requests, setRequests] = useState<OrgDelegationRequest[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [statusFilter, setStatusFilter] = useState("all");

  const [selectedRequest, setSelectedRequest] = useState<OrgDelegationRequest | null>(null);
  const [busy, setBusy] = useState(false);

  const { toast, toastAnim, showToast } = useToast();

  const load = useCallback(async () => {
    setError(null);
    try {
      const { data } = await api.get("/admin/org-delegation-requests");
      setRequests(Array.isArray(data) ? data : []);
    } catch (e) {
      setError(errMsg(e, "Couldn't load the requests. Pull to retry."));
    } finally {
      setLoading(false);
    }
  }, []);
  useEffect(() => { load(); }, [load]);
  const onRefresh = async () => { setRefreshing(true); await load(); setRefreshing(false); };

  const filteredRequests = useMemo(
    () => requests.filter((request) => statusFilter === "all" || (request.status || "pending") === statusFilter),
    [requests, statusFilter],
  );
  const tiles = useMemo(() => [
    { label: "Total", value: requests.length },
    { label: "Pending", value: requests.filter((request) => (request.status || "pending") === "pending").length },
    { label: "Approved", value: requests.filter((request) => request.status === "approved").length },
  ], [requests]);

  const decideRequest = async (request: OrgDelegationRequest, decision: "approve" | "reject", reason: string) => {
    setBusy(true);
    try {
      await api.post(`/admin/org-delegation-requests/${request.id}/${decision}`, { reason });
      showToast(`${request.org_name || "The organization"} ${decision === "approve" ? "can now add its own trials" : "was told the request is rejected"}`);
      setSelectedRequest(null);
      await load();
    } catch (e) {
      showToast(errMsg(e, `Couldn't ${decision} the request`));
    } finally {
      setBusy(false);
    }
  };

  return (
    <View style={{ flex: 1, backgroundColor: C.background }}>
      <StatusBar barStyle="light-content" backgroundColor={C.primaryDeep} />
      <ScrollView
        contentContainerStyle={{ paddingBottom: 40 }}
        showsVerticalScrollIndicator={false}
        keyboardShouldPersistTaps="handled"
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={C.primary} />}
      >
        <Hero onMenu={open} onRefresh={onRefresh} />

        {loading ? (
          <Loading label="Loading requests…" />
        ) : error ? (
          <ErrorCard message={error} onRetry={load} />
        ) : (
          <View style={{ marginTop: -20, paddingHorizontal: 16 }}>
            <View style={st.tileGrid}>
              {tiles.map((t) => (
                <View key={t.label} style={st.tile}>
                  <RNText style={st.tileValue}>{t.value}</RNText>
                  <RNText style={st.tileLabel}>{t.label}</RNText>
                </View>
              ))}
            </View>

            <ChipRow chips={REQUEST_STATUS_FILTERS} value={statusFilter} onChange={setStatusFilter} />
            <RNText style={st.countLine}>{filteredRequests.length} of {requests.length} requests</RNText>

            {filteredRequests.length === 0 ? (
              <EmptyCard message="No requests here. When a hospital or SMO asks to add its own trials, it shows up on this page." />
            ) : (
              <View style={{ gap: 10 }}>
                {filteredRequests.map((request) => {
                  const sc = statusColors(request.status);
                  return (
                    <Pressable key={request.id} testID={`org-delegation-request-${request.id}`} onPress={() => setSelectedRequest(request)} style={st.row}>
                      <View style={[st.avatar, { backgroundColor: "rgba(27,95,193,0.10)" }]}>
                        <Building2 size={19} color={C.primary} />
                      </View>
                      <View style={{ flex: 1, minWidth: 0 }}>
                        <RNText style={st.rowName} numberOfLines={1}>{request.org_name || "Organization"}</RNText>
                        <RNText style={st.rowSub} numberOfLines={1}>Requested by {request.requester_name || "organization administrator"}</RNText>
                        <RNText style={st.rowSub} numberOfLines={1}>{fmtDate(request.created_at)}</RNText>
                      </View>
                      <View style={{ alignItems: "flex-end", gap: 6 }}>
                        <View style={[st.badge, { backgroundColor: sc.bg }]}>
                          <RNText style={[st.badgeTxt, { color: sc.fg }]}>{request.status || "pending"}</RNText>
                        </View>
                        <ChevronRight size={16} color="rgba(85,98,117,0.4)" />
                      </View>
                    </Pressable>
                  );
                })}
              </View>
            )}
          </View>
        )}
      </ScrollView>

      <OrgRequestSheet
        request={selectedRequest}
        busy={busy}
        onClose={() => setSelectedRequest(null)}
        onDecision={decideRequest}
      />

      <Toast text={toast} anim={toastAnim} />
    </View>
  );
}

function Hero({ onMenu, onRefresh }: { onMenu: () => void; onRefresh: () => void }) {
  return (
    <LinearGradient colors={[C.primary, C.primaryDeep] as any} start={{ x: 0, y: 0 }} end={{ x: 1, y: 1 }} style={st.hero}>
      <SafeAreaView edges={["top"]}>
        <View style={st.heroTop}>
          <Pressable testID="admin-menu" onPress={onMenu} style={st.iconBtn} hitSlop={8}><Menu size={20} color={C.primaryFg} /></Pressable>
          <View style={{ flex: 1, minWidth: 0 }}>
            <RNText style={st.eyebrow} numberOfLines={1}>PLATFORM ADMIN</RNText>
            <RNText style={st.heroTitle} numberOfLines={1}>Trial requests</RNText>
          </View>
          <Pressable testID="delegation-refresh" onPress={onRefresh} style={st.iconBtn} hitSlop={8}><RefreshCcw size={18} color={C.primaryFg} /></Pressable>
        </View>
        <RNText style={st.heroSub}>Hospitals and SMOs that ask to add their own trials.</RNText>
        <View style={{ height: 14 }} />
      </SafeAreaView>
    </LinearGradient>
  );
}

function OrgRequestSheet({ request, busy, onClose, onDecision }: {
  request: OrgDelegationRequest | null;
  busy: boolean;
  onClose: () => void;
  onDecision: (request: OrgDelegationRequest, decision: "approve" | "reject", reason: string) => void;
}) {
  const [reason, setReason] = useState("");
  useEffect(() => {
    setReason("");
  }, [request?.id]);

  return (
    <Sheet open={!!request} onClose={onClose} title="Trial creation request">
      {request ? (
        <View style={{ gap: 14 }}>
          <View style={{ flexDirection: "row", alignItems: "center", gap: 12 }}>
            <View style={[st.avatar, { width: 52, height: 52, borderRadius: 17, backgroundColor: "rgba(27,95,193,0.10)" }]}>
              <Building2 size={22} color={C.primary} />
            </View>
            <View style={{ flex: 1, minWidth: 0 }}>
              <RNText style={st.sheetName} numberOfLines={2}>{request.org_name || "Organization"}</RNText>
              <RNText style={st.rowSub}>Requested {fmtDate(request.created_at)}</RNText>
            </View>
            {(() => {
              const sc = statusColors(request.status);
              return (
                <View style={[st.badge, { backgroundColor: sc.bg }]}>
                  <RNText style={[st.badgeTxt, { color: sc.fg }]}>{request.status || "pending"}</RNText>
                </View>
              );
            })()}
          </View>

          <InfoRow label="Requested by" value={request.requester_name || "Organization administrator"} />
          <View style={st.block}>
            <RNText style={st.blockLabel}>Business justification</RNText>
            <RNText style={st.blockBody}>{request.reason || "No justification supplied."}</RNText>
          </View>

          {request.status === "pending" ? (
            <>
              <FormField label="Decision note (required when rejecting)">
                <Input
                  testID="org-delegation-decision-reason"
                  value={reason}
                  onChangeText={setReason}
                  placeholder="Record the approval conditions or rejection reason…"
                  multiline
                />
              </FormField>
              <View style={{ flexDirection: "row", gap: 10 }}>
                <Pressable
                  testID="org-delegation-reject"
                  disabled={busy || reason.trim().length < 5}
                  onPress={() => onDecision(request, "reject", reason.trim())}
                  style={[st.decisionBtn, { borderColor: "rgba(194,48,48,0.35)" }, (busy || reason.trim().length < 5) && st.disabled]}
                >
                  <XCircle size={16} color={C.destructive} />
                  <RNText style={[st.decisionBtnTxt, { color: C.destructive }]}>Reject</RNText>
                </Pressable>
                <Pressable
                  testID="org-delegation-approve"
                  disabled={busy}
                  onPress={() => onDecision(request, "approve", reason.trim())}
                  style={[st.decisionBtn, { backgroundColor: C.success, borderColor: C.success }, busy && st.disabled]}
                >
                  {busy ? <ActivityIndicator color={C.primaryFg} size="small" /> : <CheckCircle2 size={16} color={C.primaryFg} />}
                  <RNText style={[st.decisionBtnTxt, { color: C.primaryFg }]}>Approve</RNText>
                </Pressable>
              </View>
            </>
          ) : (
            <>
              <InfoRow label="Decided by" value={request.decider_name || "Platform administrator"} />
              <InfoRow label="Decision date" value={fmtDate(request.decided_at)} />
              {request.decision_reason ? (
                <View style={st.block}>
                  <RNText style={st.blockLabel}>Decision note</RNText>
                  <RNText style={st.blockBody}>{request.decision_reason}</RNText>
                </View>
              ) : null}
            </>
          )}
        </View>
      ) : null}
    </Sheet>
  );
}

// ── Shared primitives (kept in-file: this screen owns only its own module) ────
function useToast() {
  const [toast, setToast] = useState("");
  const toastAnim = useRef(new Animated.Value(0)).current;
  const timer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const showToast = useCallback((msg: string) => {
    setToast(msg);
    Animated.timing(toastAnim, { toValue: 1, duration: 180, useNativeDriver: true }).start();
    if (timer.current) clearTimeout(timer.current);
    timer.current = setTimeout(() => {
      Animated.timing(toastAnim, { toValue: 0, duration: 220, useNativeDriver: true }).start(() => setToast(""));
    }, 2600);
  }, [toastAnim]);
  useEffect(() => () => { if (timer.current) clearTimeout(timer.current); }, []);
  return { toast, toastAnim, showToast };
}
function Sheet({ open, onClose, title, children }: { open: boolean; onClose: () => void; title: string; children: React.ReactNode }) {
  return (
    <Modal visible={open} transparent animationType="slide" onRequestClose={onClose}>
      <View style={st.sheetOverlay}>
        <Pressable style={{ flex: 1 }} onPress={onClose} />
        <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : undefined} style={{ maxHeight: "88%" }}>
          <View style={st.sheet}>
            <View style={st.sheetHeader}>
              <RNText style={st.sheetTitle}>{title}</RNText>
              <Pressable onPress={onClose} hitSlop={10} style={st.sheetClose}><X size={18} color={C.mutedFg} /></Pressable>
            </View>
            <ScrollView showsVerticalScrollIndicator={false} keyboardShouldPersistTaps="handled" contentContainerStyle={{ paddingBottom: 24 }}>
              {children}
            </ScrollView>
          </View>
        </KeyboardAvoidingView>
      </View>
    </Modal>
  );
}
function Input(props: React.ComponentProps<typeof TextInput>) {
  return <TextInput placeholderTextColor="rgba(85,98,117,0.5)" {...props} style={[st.input, props.multiline && { height: 90, textAlignVertical: "top" }, props.style]} />;
}
function FormField({ label, children }: { label: string; children: React.ReactNode }) {
  return <View style={{ gap: 6 }}><RNText style={st.fieldLabel}>{label}</RNText>{children}</View>;
}
function InfoRow({ label, value }: { label: string; value: string }) {
  return (
    <View style={st.infoRow}>
      <View style={{ flex: 1, minWidth: 0 }}>
        <RNText style={st.infoLabel}>{label}</RNText>
        <RNText style={st.infoValue}>{value}</RNText>
      </View>
    </View>
  );
}
function ChipRow({ chips, value, onChange }: { chips: { key: string; label: string }[]; value: string; onChange: (v: string) => void }) {
  return (
    <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: 8, paddingRight: 8 }} style={{ marginTop: 14 }}>
      {chips.map((c) => (
        <Pressable key={c.key} onPress={() => onChange(c.key)} style={[st.chip, value === c.key && st.chipActive]}>
          <RNText style={[st.chipTxt, value === c.key && st.chipTxtActive]}>{c.label}</RNText>
        </Pressable>
      ))}
    </ScrollView>
  );
}
function Loading({ label }: { label: string }) {
  return <View style={{ paddingTop: 60, alignItems: "center" }}><ActivityIndicator color={C.primary} /><RNText style={st.loadingTxt}>{label}</RNText></View>;
}
function ErrorCard({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <View style={{ padding: 16, marginTop: 12 }}>
      <View style={[st.card, { borderColor: "rgba(194,48,48,0.30)" }]}>
        <View style={{ flexDirection: "row", alignItems: "center", gap: 10 }}>
          <View style={st.errIcon}><AlertTriangle size={20} color={C.destructive} /></View>
          <RNText style={{ flex: 1, color: C.foreground, fontFamily: fonts.semibold, fontSize: 13 }}>{message}</RNText>
        </View>
        <Pressable onPress={onRetry} style={st.retryBtn}><RefreshCcw size={15} color={C.primary} /><RNText style={{ color: C.primary, fontFamily: fonts.bold, fontSize: 13 }}>Retry</RNText></Pressable>
      </View>
    </View>
  );
}
function EmptyCard({ message }: { message: string }) {
  return <View style={[st.card, { marginTop: 8 }]}><RNText style={st.emptyText}>{message}</RNText></View>;
}
function Toast({ text, anim }: { text: string; anim: Animated.Value }) {
  if (text === "") return null;
  return (
    <Animated.View pointerEvents="none" style={[st.toast, { opacity: anim, transform: [{ translateY: anim.interpolate({ inputRange: [0, 1], outputRange: [20, 0] }) }] }]}>
      <RNText style={st.toastTxt}>{text}</RNText>
    </Animated.View>
  );
}

const st = StyleSheet.create({
  hero: { paddingHorizontal: 16, paddingTop: 8, paddingBottom: 40, borderBottomLeftRadius: 24, borderBottomRightRadius: 24 },
  heroTop: { flexDirection: "row", alignItems: "center", gap: 10, marginTop: 8 },
  eyebrow: { color: W.w55, fontFamily: fonts.semibold, fontSize: 11, letterSpacing: 1.5 },
  heroTitle: { color: C.primaryFg, fontFamily: fonts.display, fontSize: 24, marginTop: 2 },
  heroSub: { color: W.w70, fontFamily: fonts.regular, fontSize: 13, marginTop: 12 },
  iconBtn: { width: 42, height: 42, borderRadius: 21, backgroundColor: W.w15, alignItems: "center", justifyContent: "center", borderWidth: 1, borderColor: W.w20 },

  tileGrid: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
  tile: { width: "31%", flexGrow: 1, backgroundColor: C.card, borderRadius: 14, borderWidth: 1, borderColor: C.border, paddingVertical: 12, paddingHorizontal: 12 },
  tileValue: { fontFamily: fonts.display, fontSize: 22, color: C.primary, fontVariant: ["tabular-nums"] },
  tileLabel: { fontFamily: fonts.regular, fontSize: 11, color: C.mutedFg, marginTop: 2 },

  countLine: { fontFamily: fonts.regular, fontSize: 12, color: C.mutedFg, marginTop: 14, marginBottom: 10 },

  row: { flexDirection: "row", alignItems: "center", gap: 12, backgroundColor: C.card, borderRadius: 16, borderWidth: 1, borderColor: C.border, padding: 12 },
  avatar: { width: 42, height: 42, borderRadius: 14, backgroundColor: C.secondary, alignItems: "center", justifyContent: "center" },
  rowName: { fontFamily: fonts.semibold, fontSize: 14, color: C.foreground },
  rowSub: { fontFamily: fonts.regular, fontSize: 12, color: C.mutedFg, marginTop: 1 },
  badge: { flexDirection: "row", alignItems: "center", gap: 4, paddingHorizontal: 8, height: 22, borderRadius: 11, justifyContent: "center" },
  badgeTxt: { fontFamily: fonts.bold, fontSize: 11, textTransform: "capitalize" },

  card: { backgroundColor: C.card, borderRadius: 18, borderWidth: 1, borderColor: C.border, paddingHorizontal: 16, paddingVertical: 16 },
  emptyText: { fontFamily: fonts.regular, fontSize: 13, color: C.mutedFg, paddingVertical: 20, textAlign: "center" },
  loadingTxt: { color: C.mutedFg, fontFamily: fonts.regular, fontSize: 13, marginTop: 12 },
  errIcon: { width: 40, height: 40, borderRadius: 12, backgroundColor: "rgba(194,48,48,0.12)", alignItems: "center", justifyContent: "center" },
  retryBtn: { flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 6, marginTop: 12, paddingVertical: 10, borderRadius: 999, backgroundColor: C.surface },

  sheetOverlay: { flex: 1, backgroundColor: "rgba(15,27,45,0.45)", justifyContent: "flex-end" },
  sheet: { backgroundColor: C.background, borderTopLeftRadius: 24, borderTopRightRadius: 24, paddingHorizontal: 18, paddingTop: 16, flexShrink: 1 },
  sheetHeader: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", marginBottom: 14 },
  sheetTitle: { fontFamily: fonts.display, fontSize: 20, color: C.foreground },
  sheetClose: { width: 34, height: 34, borderRadius: 17, backgroundColor: C.surface, alignItems: "center", justifyContent: "center" },
  sheetName: { fontFamily: fonts.heading, fontSize: 17, color: C.foreground },

  infoRow: { flexDirection: "row", alignItems: "center", gap: 12, backgroundColor: C.surface, borderRadius: 12, padding: 12 },
  infoLabel: { fontFamily: fonts.regular, fontSize: 11, color: C.mutedFg },
  infoValue: { fontFamily: fonts.medium, fontSize: 14, color: C.foreground, marginTop: 1 },
  block: { backgroundColor: C.surface, borderRadius: 12, padding: 12, gap: 4 },
  blockLabel: { fontFamily: fonts.semibold, fontSize: 11, color: C.mutedFg, textTransform: "uppercase", letterSpacing: 0.6 },
  blockBody: { fontFamily: fonts.regular, fontSize: 13, color: C.foreground, lineHeight: 19 },

  fieldLabel: { fontFamily: fonts.semibold, fontSize: 12, color: C.foreground },
  input: { backgroundColor: C.card, borderRadius: 12, borderWidth: 1, borderColor: C.border, paddingHorizontal: 14, paddingVertical: 12, fontFamily: fonts.regular, fontSize: 14, color: C.foreground },

  chip: { paddingHorizontal: 14, height: 34, borderRadius: 999, backgroundColor: C.card, borderWidth: 1, borderColor: C.border, alignItems: "center", justifyContent: "center" },
  chipActive: { backgroundColor: C.primary, borderColor: C.primary },
  chipTxt: { fontFamily: fonts.medium, fontSize: 12, color: C.mutedFg },
  chipTxtActive: { color: C.primaryFg },

  decisionBtn: { flex: 1, minHeight: 46, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 7, borderRadius: 999, borderWidth: 1, backgroundColor: C.card },
  decisionBtnTxt: { fontFamily: fonts.bold, fontSize: 13 },
  disabled: { opacity: 0.45 },

  toast: { position: "absolute", left: 16, right: 16, bottom: 28, backgroundColor: C.foreground, borderRadius: 14, paddingVertical: 14, paddingHorizontal: 16 },
  toastTxt: { color: C.primaryFg, fontFamily: fonts.medium, fontSize: 13, textAlign: "center" },
});
