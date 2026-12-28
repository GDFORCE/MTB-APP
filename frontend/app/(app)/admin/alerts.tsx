// ADM-11 — System alerts.
//
// Live, admin-gated endpoints (backend/admin_routes.py · SYSTEM ALERTS):
//   list ........ GET  /admin/alerts?status&severity
//   notify ...... POST /admin/alerts/{id}/notify-user  the notice written for the person, once
//   again ....... POST /admin/alerts/{id}/again        a reminder or a protocol reading once more (a reading is paid)
//   resolve ..... POST /admin/alerts/{id}/resolve   {note?}
//
// One alert for each problem (backend/system_alerts.py): how often, when last. It closes by itself when the same thing
// works later. Active alerts and the history come from the same list, split by status.
import React, { useCallback, useEffect, useState } from "react";
import {
  View, ScrollView, Pressable, StatusBar, Text as RNText, TextInput, Platform, KeyboardAvoidingView, ActivityIndicator, StyleSheet,
} from "react-native";
import { Modal } from "@/src/components/Modal";
import { RefreshControl } from "@/src/components/RefreshControl";
import { SafeAreaView } from "react-native-safe-area-context";
import { LinearGradient } from "expo-linear-gradient";
import {
  RefreshCcw, RotateCw, X, AlertTriangle, Bell, ArrowUpRight, CheckCircle2, Phone,
  ChevronDown, ChevronUp,
} from "lucide-react-native";
import { useRouter, type Href } from "expo-router";
import { api } from "@/src/api/client";
import { BlurCard } from "@/src/components/BlurCard";
import { setAlertCount } from "@/src/features/admin/alertCount";
import { alertAbout, alertPlace } from "@/src/features/admin/words";
import { useLive } from "@/src/hooks/use-live";
import { colors as C, fonts } from "@/src/theme/tokens";
import { MenuButton } from "./_layout";
import { Loading, ErrorCard, EmptyCard, st } from "./users";
import { MessageLayer } from "@/src/components/MessageLayer";
import { useReconnect } from "@/src/hooks/use-reconnect";
import { refused, say } from "@/src/lib/messages";

type Alert = {
  id: string; type?: string; description?: string; why?: string; severity?: string; status?: string; timestamp?: string;
  /** How often, and when last. */
  count?: number; last_at?: string;
  /** Whom it concerns; a patient by number only, with the hospital to call. */
  person?: string; organization?: string; subject?: string; trial?: string; hospital?: string; hospital_phone?: string;
  /** Tried by the app itself, and what MTB may start once more. */
  tries?: number; again?: "reminder" | "reading" | null;
  notice?: string; can_tell?: boolean; user_notified_at?: string;
  place?: { route: string; params?: Record<string, string> } | null;
  resolved_at?: string; resolved_by?: string; closed_itself?: boolean; resolution_note?: string;
};

const errMsg = (e: any, fb: string): string => e?.response?.data?.detail || fb;

function sevColors(sev?: string): { fg: string; bg: string } {
  switch ((sev || "").toLowerCase()) {
    case "critical":
    case "high": return { fg: C.destructive, bg: "rgba(194,48,48,0.12)" };
    case "medium": return { fg: C.warning, bg: "rgba(178,106,0,0.15)" };
    default: return { fg: C.info, bg: "rgba(45,108,181,0.12)" };
  }
}
function fmtDateTime(iso?: string): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return isNaN(d.getTime()) ? "—" : d.toLocaleString();
}
export default function AdminAlerts() {
  const router = useRouter();
  const [alerts, setAlerts] = useState<Alert[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [historyOpen, setHistoryOpen] = useState(false);
  const [busyId, setBusyId] = useState<string | null>(null);
  const [resolving, setResolving] = useState<Alert | null>(null);
  const [telling, setTelling] = useState<Alert | null>(null);
  const [paying, setPaying] = useState<Alert | null>(null);      // a protocol reading costs money: asked first

  const load = useCallback(async () => {
    setError(null);
    try {
      const res = await api.get("/admin/alerts");
      const rows: Alert[] = Array.isArray(res.data) ? res.data : [];
      setAlerts(rows);
      setAlertCount(rows.filter((a) => a.status !== "resolved").length);
    } catch (e) {
      setError(errMsg(e, "Couldn't load alerts. Pull to retry."));
    } finally { setLoading(false); }
  }, []);
  useLive(load, 30_000);
  useReconnect(load);
  const onRefresh = async () => { setRefreshing(true); await load(); setRefreshing(false); };

  const active = alerts.filter((a) => a.status !== "resolved");
  const resolved = alerts.filter((a) => a.status === "resolved");
  const hasHigh = active.some((a) => ["high", "critical"].includes((a.severity || "").toLowerCase()));
  const tiles = [
    { label: "Active", value: active.length, fg: C.primary },
    { label: "Critical / high", value: active.filter((a) => ["high", "critical"].includes((a.severity || "").toLowerCase())).length, fg: C.destructive },
    { label: "Medium / low", value: active.filter((a) => !["high", "critical"].includes((a.severity || "").toLowerCase())).length, fg: C.warning },
    { label: "Resolved", value: resolved.length, fg: C.success },
  ];

  const tell = async (a: Alert) => {
    setTelling(null);
    setBusyId(a.id);
    try {
      await api.post(`/admin/alerts/${a.id}/notify-user`);
      say(`${a.person} was told.`);
    } catch (e) {
      refused(errMsg(e, "The notice was not sent. Check the internet and try again."));
    } finally { await load(); setBusyId(null); }
  };

  const again = async (a: Alert) => {
    setPaying(null);
    setBusyId(a.id);
    try {
      say((await api.post(`/admin/alerts/${a.id}/again`)).data.message);
    } catch (e) {
      refused(errMsg(e, "It was not started. Check the internet and try again."));
    } finally { await load(); setBusyId(null); }
  };

  const resolve = async (a: Alert, note: string) => {
    setBusyId(a.id);
    try {
      await api.post(`/admin/alerts/${a.id}/resolve`, { note });
      setResolving(null);
      say(`${a.type || "Alert"} resolved`);
      await load();
    } catch (e) {
      refused(errMsg(e, "Couldn't resolve alert"));
    } finally { setBusyId(null); }
  };

  return (
    <View style={{ flex: 1, backgroundColor: C.background }}>
      <StatusBar barStyle="light-content" backgroundColor={C.primaryDeep} />
      <ScrollView
        contentContainerStyle={{ paddingBottom: 40 }}
        showsVerticalScrollIndicator={false}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={onRefresh} tintColor={C.primary} />}
      >
        <Hero onRefresh={onRefresh} count={loading || error ? "–" : active.length} />
        {loading ? (
          <Loading label="Loading alerts…" />
        ) : error ? (
          <ErrorCard message={error} onRetry={load} />
        ) : (
          <View style={{ marginTop: -20, paddingHorizontal: 16 }}>
            <View style={st.tileGrid}>
              {tiles.map((t) => (
                <View key={t.label} style={st.tile}>
                  <RNText style={[st.tileValue, { color: t.fg }]}>{t.value}</RNText>
                  <RNText style={st.tileLabel}>{t.label}</RNText>
                </View>
              ))}
            </View>

            {hasHigh && (
              <View style={al.warnBanner}>
                <AlertTriangle size={15} color={C.primaryFg} />
                <RNText style={al.warnTxt}>These problems need you. An alert closes by itself when the same thing works later.</RNText>
              </View>
            )}

            <RNText style={al.sectionTitle}>Active alerts</RNText>
            {active.length === 0 ? (
              <View style={al.allClear}>
                <CheckCircle2 size={18} color={C.success} />
                <RNText style={al.allClearTxt}>All clear — no active alerts</RNText>
              </View>
            ) : (
              <View style={{ gap: 10 }}>
                {active.map((a) => {
                  const sc = sevColors(a.severity);
                  const busy = busyId === a.id;
                  return (
                    <View key={a.id} testID={`alert-${a.id}`} style={[st.card, { padding: 14 }]}>
                      <View style={{ flexDirection: "row", alignItems: "flex-start", gap: 8 }}>
                        <View style={[al.dot, { backgroundColor: sc.fg }]} />
                        <View style={{ flex: 1, minWidth: 0 }}>
                          <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 8 }}>
                            <RNText style={al.alertId}>{a.id.slice(0, 8)}</RNText>
                            <View style={[st.badge, { backgroundColor: sc.bg }]}>
                              <RNText style={[st.badgeTxt, { color: sc.fg, textTransform: "capitalize" }]}>{a.severity || "low"}</RNText>
                            </View>
                          </View>
                          {!!a.type && <View style={[st.rolePill, { alignSelf: "flex-start", marginTop: 4 }]}><RNText style={st.rolePillTxt}>{a.type}</RNText></View>}
                          <RNText style={al.desc}>{a.description}</RNText>
                          {!!a.why && <RNText style={al.why}>{a.why}</RNText>}
                          <RNText style={al.meta}>{[alertAbout(a), fmtDateTime(a.last_at || a.timestamp)].filter(Boolean).join(" · ")}</RNText>
                          {(a.tries ?? 0) > 1 && <RNText style={al.meta}>Tried {a.tries} times</RNText>}
                          {(a.count ?? 1) > 1 && <RNText style={al.meta}>{a.count} times since {fmtDateTime(a.timestamp)}</RNText>}
                          {!!a.hospital_phone && (
                            <View style={al.phone}><Phone size={12} color={C.mutedFg} /><RNText style={[al.meta, { marginTop: 0 }]}>{a.hospital}: {a.hospital_phone}</RNText></View>
                          )}
                          {!!a.user_notified_at && <RNText style={al.told}>{a.person} was told on {fmtDateTime(a.user_notified_at)}.</RNText>}
                        </View>
                      </View>
                      <View style={al.actionGrid}>
                        {!!a.place && <ActBtn label={alertPlace(a)} icon={ArrowUpRight} solid disabled={busy} onPress={() => router.push({ pathname: a.place!.route, params: a.place!.params } as Href)} />}
                        {!!a.again && <ActBtn label="Try again" icon={RotateCw} disabled={busy} onPress={() => a.again === "reading" ? setPaying(a) : void again(a)} />}
                        {!!a.can_tell && <ActBtn label="Notify user" icon={Bell} disabled={busy} onPress={() => setTelling(a)} />}
                        <ActBtn label="Resolve" icon={CheckCircle2} tone={C.success} solid disabled={busy} onPress={() => setResolving(a)} />
                      </View>
                    </View>
                  );
                })}
              </View>
            )}

            {/* Alert history */}
            <Pressable onPress={() => setHistoryOpen((v) => !v)} style={al.historyHeader}>
              <RNText style={al.sectionTitleInline}>Alert history ({resolved.length})</RNText>
              {historyOpen ? <ChevronUp size={18} color={C.mutedFg} /> : <ChevronDown size={18} color={C.mutedFg} />}
            </Pressable>
            {historyOpen && (
              resolved.length === 0 ? (
                <EmptyCard message="No resolved alerts yet." />
              ) : (
                <View style={{ gap: 8 }}>
                  {resolved.map((h) => (
                    <View key={h.id} style={[st.card, { padding: 12 }]}>
                      <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
                        <RNText style={al.alertId}>{h.type || h.id.slice(0, 8)}</RNText>
                        <View style={[st.badge, { backgroundColor: "rgba(30,122,70,0.15)" }]}>
                          <RNText style={[st.badgeTxt, { color: C.success }]}>Resolved</RNText>
                        </View>
                      </View>
                      <RNText style={al.histNote}>{h.description}</RNText>
                      {!!alertAbout(h) && <RNText style={al.histNote}>About: {alertAbout(h)}</RNText>}
                      <RNText style={al.meta}>{fmtDateTime(h.resolved_at)} · {h.closed_itself ? "Closed by itself" : h.resolved_by || "MTB"}{(h.count ?? 1) > 1 ? ` · ${h.count} times` : ""}</RNText>
                      {!!h.resolution_note && <RNText style={al.histNote}>{h.resolution_note}</RNText>}
                    </View>
                  ))}
                </View>
              )
            )}
          </View>
        )}
      </ScrollView>

      <ResolveSheet alert={resolving} busy={busyId === resolving?.id} onClose={() => setResolving(null)} onConfirm={resolve} />
      {paying ? <BlurCard testID="ask-pay" icon={RotateCw} title="Read the protocol again?" onBack={() => setPaying(null)}
        message="This costs money: the AI service is paid for what is still to be read. What was read already is kept and not paid again."
        actions={[{ label: "Read again", go: () => void again(paying) }, { label: "Cancel", go: () => setPaying(null) }]} /> : null}
      {telling ? <BlurCard testID="ask-tell" icon={Bell} title={`Tell ${telling.person}?`} onBack={() => setTelling(null)} message={`They get this notice: “${telling.notice}”`}
        actions={[{ label: "Send", go: () => void tell(telling) }, { label: "Cancel", go: () => setTelling(null) }]} /> : null}
    </View>
  );
}

function Hero({ onRefresh, count }: { onRefresh: () => void; count: number | string }) {
  return (
    <LinearGradient colors={[C.primary, C.primaryDeep] as any} start={{ x: 0, y: 0 }} end={{ x: 1, y: 1 }} style={st.hero}>
      <SafeAreaView edges={["top"]}>
        <View style={st.heroTop}>
          <MenuButton />
          <View style={{ flex: 1, minWidth: 0 }}>
            <RNText style={st.eyebrow} numberOfLines={1}>PLATFORM ADMIN</RNText>
            <RNText style={st.heroTitle} numberOfLines={1}>System alerts</RNText>
          </View>
          <Pressable testID="alerts-refresh" onPress={onRefresh} style={st.iconBtn} hitSlop={8}><RefreshCcw size={18} color={C.primaryFg} /></Pressable>
        </View>
        <RNText style={st.heroSub}>Written by itself when something fails · {count} active.</RNText>
      </SafeAreaView>
    </LinearGradient>
  );
}

function ActBtn({ label, icon: Icon, tone, solid, disabled, onPress }: { label: string; icon: any; tone?: string; solid?: boolean; disabled?: boolean; onPress: () => void }) {
  const color = tone || C.primary;
  return (
    <Pressable onPress={disabled ? undefined : onPress}
      style={[al.actBtn, solid ? { backgroundColor: color } : { borderWidth: 1, borderColor: color + "44", backgroundColor: C.card }, disabled && { opacity: 0.5 }]}>
      <Icon size={13} color={solid ? C.primaryFg : color} />
      <RNText style={[al.actTxt, { color: solid ? C.primaryFg : color }]} numberOfLines={1}>{label}</RNText>
    </Pressable>
  );
}

function ResolveSheet({ alert, busy, onClose, onConfirm }: { alert: Alert | null; busy: boolean; onClose: () => void; onConfirm: (a: Alert, note: string) => void }) {
  const [note, setNote] = useState("");
  useEffect(() => { setNote(""); }, [alert?.id]);
  return (
    <Modal visible={!!alert} transparent animationType="slide" onRequestClose={onClose}>
      <View style={al.overlay}>
        <Pressable style={{ flex: 1 }} onPress={onClose} />
        <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : undefined}>
          <View style={al.sheet}>
            <View style={al.sheetHeader}>
              <RNText style={al.sheetTitle}>Resolve alert</RNText>
              <Pressable onPress={onClose} hitSlop={10} style={al.sheetClose}><X size={18} color={C.mutedFg} /></Pressable>
            </View>
            {alert && (
              <View style={{ gap: 12 }}>
                <RNText style={al.desc}>{alert.description}</RNText>
                <RNText style={al.fieldLabel}>Resolution note (optional, logged)</RNText>
                <TextInput value={note} onChangeText={setNote} placeholder="What resolved this?" placeholderTextColor="rgba(85,98,117,0.5)"
                  multiline style={[st.card, al.input]} />
                <View style={{ flexDirection: "row", gap: 10 }}>
                  <Pressable onPress={onClose} style={[al.cancelBtn, { flex: 1 }]}><RNText style={al.cancelTxt}>Cancel</RNText></Pressable>
                  <Pressable onPress={busy ? undefined : () => onConfirm(alert, note.trim())} style={[al.confirmBtn, { flex: 1, opacity: busy ? 0.5 : 1 }]}>
                    {busy ? <ActivityIndicator color={C.primaryFg} size="small" /> : <RNText style={al.confirmTxt}>Confirm resolve</RNText>}
                  </Pressable>
                </View>
              </View>
            )}
          </View>
        </KeyboardAvoidingView>
      </View>
      <MessageLayer inWindow />
    </Modal>
  );
}

const al = StyleSheet.create({
  warnBanner: { flexDirection: "row", alignItems: "center", gap: 8, backgroundColor: C.destructive, borderRadius: 12, padding: 12, marginTop: 16 },
  warnTxt: { flex: 1, fontFamily: fonts.medium, fontSize: 12, color: C.primaryFg },
  sectionTitle: { fontFamily: fonts.heading, fontSize: 15, color: C.primary, marginTop: 18, marginBottom: 10 },
  sectionTitleInline: { fontFamily: fonts.heading, fontSize: 15, color: C.primary },
  allClear: { flexDirection: "row", alignItems: "center", gap: 8, backgroundColor: "rgba(30,122,70,0.10)", borderRadius: 14, borderWidth: 1, borderColor: "rgba(30,122,70,0.25)", padding: 14 },
  allClearTxt: { fontFamily: fonts.semibold, fontSize: 13, color: C.success },
  dot: { width: 8, height: 8, borderRadius: 4, marginTop: 5 },
  alertId: { fontFamily: fonts.bold, fontSize: 12, color: C.foreground },
  desc: { fontFamily: fonts.regular, fontSize: 13, color: C.foreground, marginTop: 6, lineHeight: 19 },
  why: { fontFamily: fonts.regular, fontSize: 12, color: C.mutedFg, marginTop: 4, lineHeight: 17 },
  phone: { flexDirection: "row", alignItems: "center", gap: 6, marginTop: 6 },
  told: { fontFamily: fonts.medium, fontSize: 11, color: C.success, marginTop: 6 },
  meta: { fontFamily: fonts.regular, fontSize: 10, color: C.mutedFg, marginTop: 6 },
  histNote: { fontFamily: fonts.regular, fontSize: 12, color: C.foreground, marginTop: 4 },
  actionGrid: { flexDirection: "row", flexWrap: "wrap", gap: 8, marginTop: 12 },
  actBtn: { flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 5, height: 34, borderRadius: 999, paddingHorizontal: 12, minWidth: "47%", flexGrow: 1 },
  actTxt: { fontFamily: fonts.bold, fontSize: 12 },
  historyHeader: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", backgroundColor: C.card, borderRadius: 14, borderWidth: 1, borderColor: C.border, padding: 14, marginTop: 18, marginBottom: 10 },
  overlay: { flex: 1, backgroundColor: "rgba(15,27,45,0.45)", justifyContent: "flex-end" },
  sheet: { backgroundColor: C.background, borderTopLeftRadius: 24, borderTopRightRadius: 24, paddingHorizontal: 18, paddingTop: 16, paddingBottom: 28 },
  sheetHeader: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", marginBottom: 14 },
  sheetTitle: { fontFamily: fonts.display, fontSize: 20, color: C.foreground },
  sheetClose: { width: 34, height: 34, borderRadius: 17, backgroundColor: C.surface, alignItems: "center", justifyContent: "center" },
  fieldLabel: { fontFamily: fonts.semibold, fontSize: 12, color: C.foreground },
  input: { height: 84, textAlignVertical: "top", paddingHorizontal: 14, paddingVertical: 12, fontFamily: fonts.regular, fontSize: 14, color: C.foreground },
  cancelBtn: { paddingVertical: 14, borderRadius: 999, backgroundColor: C.surface, alignItems: "center", justifyContent: "center" },
  cancelTxt: { fontFamily: fonts.bold, fontSize: 15, color: C.mutedFg },
  confirmBtn: { paddingVertical: 14, borderRadius: 999, backgroundColor: C.success, alignItems: "center", justifyContent: "center" },
  confirmTxt: { fontFamily: fonts.bold, fontSize: 15, color: C.primaryFg },
});
