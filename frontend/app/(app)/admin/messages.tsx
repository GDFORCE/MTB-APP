// ADM-14 — Messages: write a message to many people, and the log of what was sent.
//
// Live, admin-gated endpoints (backend/admin_routes.py · MESSAGES):
//   recipient count . GET  /admin/messages/recipient-count?target=   (preview, no send)
//   send ............ POST /admin/messages {type,subject,body,target,scheduleAt}
//   sent list ....... GET  /admin/messages?box=sent
//   cancel .......... POST /admin/messages/{id}/cancel              (scheduled only)
//   who to pick ..... GET  /admin/messages/targets?kind=&q=
//
// The recipient preview resolves the audience live (before sending) so the admin
// sees exactly how many users a target expression reaches. Targets are built as
// "all" | "<kind>:<value>" (role/entity/org/site/trial/user) — the same grammar
// the backend resolves.
import React, { useCallback, useEffect, useRef, useState } from "react";
import {
  View, ScrollView, Pressable, StatusBar, Text as RNText, Modal, Animated,
 StyleSheet, ActivityIndicator, Switch,
} from "react-native";
import { RefreshControl } from "@/src/components/RefreshControl";
import { SafeAreaView } from "react-native-safe-area-context";
import { LinearGradient } from "expo-linear-gradient";
import {
  Menu, RefreshCcw, Send, Users, AlertTriangle,
} from "lucide-react-native";
import { api } from "@/src/api/client";
import { BlurCard } from "@/src/components/BlurCard";
import { colors as C, fonts } from "@/src/theme/tokens";
import { useAdminDrawer } from "./_layout";
import { Loading, ErrorCard, EmptyCard, Toast, Input, st } from "./users";

const errMsg = (e: any, fb: string): string => e?.response?.data?.detail || fb;

const MSG_TYPES = [
  { key: "general", label: "General" },
  { key: "compliance", label: "Compliance" },
  { key: "system", label: "System" },
  { key: "targeted", label: "Targeted" },
  { key: "urgent", label: "Urgent" },
];
const TARGET_KINDS = [
  { key: "all", label: "All users", needsValue: false },
  { key: "role", label: "By role", needsValue: true },
  { key: "entity", label: "By entity", needsValue: true },
  { key: "org", label: "By organization", needsValue: true },
  { key: "site", label: "By site", needsValue: true },
  { key: "trial", label: "By trial", needsValue: true },
  { key: "user", label: "Individual", needsValue: true },
];
const ROLE_VALUES = ["sponsor", "cro", "smo", "site", "pi", "crc", "patient", "admin"];
const ENTITY_VALUES = ["sponsor", "cro", "smo", "site"];

type Broadcast = {
  id: string; type?: string; subject?: string; body?: string; target?: string;
  status?: string; sent_at?: string; scheduleAt?: string | null; created_at?: string;
  recipients_count?: number; read_count?: number;
};
function typeMeta(t?: string): { fg: string; bg: string } {
  switch (t) {
    case "compliance": return { fg: C.warning, bg: "rgba(178,106,0,0.15)" };
    case "system":
    case "urgent": return { fg: C.destructive, bg: "rgba(194,48,48,0.12)" };
    case "targeted": return { fg: C.info, bg: "rgba(45,108,181,0.12)" };
    default: return { fg: C.mutedFg, bg: C.surface };
  }
}
function statusMeta(s?: string): { fg: string; bg: string } {
  switch (s) {
    case "scheduled": return { fg: C.info, bg: "rgba(45,108,181,0.12)" };
    case "sent": return { fg: C.success, bg: "rgba(30,122,70,0.15)" };
    default: return { fg: C.mutedFg, bg: C.surface };
  }
}
function fmtDateTime(iso?: string | null): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return isNaN(d.getTime()) ? "—" : d.toLocaleString([], { day: "2-digit", month: "short", hour: "2-digit", minute: "2-digit" });
}

export default function AdminMessages() {
  const { open } = useAdminDrawer();
  const [tab, setTab] = useState<"compose" | "sent">("compose");

  const [toast, setToast] = useState("");
  const toastAnim = useRef(new Animated.Value(0)).current;
  const toastTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const showToast = useCallback((msg: string) => {
    setToast(msg);
    Animated.timing(toastAnim, { toValue: 1, duration: 180, useNativeDriver: true }).start();
    if (toastTimer.current) clearTimeout(toastTimer.current);
    toastTimer.current = setTimeout(() => {
      Animated.timing(toastAnim, { toValue: 0, duration: 220, useNativeDriver: true }).start(() => setToast(""));
    }, 2600);
  }, [toastAnim]);
  useEffect(() => () => { if (toastTimer.current) clearTimeout(toastTimer.current); }, []);

  const [stopping, setStopping] = useState<Broadcast | null>(null);
  const [stopBusy, setStopBusy] = useState(false);
  const [sent, setSent] = useState<Broadcast[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);

  const loadSent = useCallback(async () => {
    setError(null);
    try {
      const res = await api.get("/admin/messages", { params: { box: "sent" } });
      setSent(Array.isArray(res.data) ? res.data : []);
    } catch (e) {
      setError(errMsg(e, "Couldn't load messages. Pull to retry."));
    } finally { setLoading(false); }
  }, []);
  useEffect(() => { loadSent(); }, [loadSent]);
  const onRefresh = async () => { setRefreshing(true); await loadSent(); setRefreshing(false); };

  const stop = async (m: Broadcast) => {
    setStopBusy(true);
    try { await api.post(`/admin/messages/${m.id}/cancel`); showToast("Message cancelled. Nobody will get it."); }
    catch (e) { showToast(errMsg(e, "Couldn't cancel this message")); }
    finally { setStopBusy(false); setStopping(null); void loadSent(); }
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

        <View style={{ marginTop: -20, paddingHorizontal: 16 }}>
          <View style={mg.tabs}>
            {([["compose", "Compose"], ["sent", "Sent"]] as const).map(([k, label]) => (
              <Pressable key={k} onPress={() => setTab(k)} style={[mg.tab, tab === k && mg.tabActive]}>
                <RNText style={[mg.tabTxt, tab === k && mg.tabTxtActive]}>{label}</RNText>
              </Pressable>
            ))}
          </View>

          {tab === "compose" && <Compose showToast={showToast} onSent={() => { setTab("sent"); loadSent(); }} />}

          {tab === "sent" && (
            loading ? <Loading label="Loading sent messages…" />
              : error ? <ErrorCard message={error} onRetry={loadSent} />
              : sent.length === 0 ? <View style={{ marginTop: 14 }}><EmptyCard message="No broadcasts sent yet." /></View>
              : (
                <View style={{ gap: 10, marginTop: 14 }}>
                  {sent.map((m) => {
                    const tm = typeMeta(m.type); const sm = statusMeta(m.status);
                    const total = m.recipients_count || 0;
                    return (
                      <View key={m.id} style={st.card}>
                        <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", marginBottom: 6 }}>
                          <View style={[mg.pill, { backgroundColor: tm.bg }]}><RNText style={[mg.pillTxt, { color: tm.fg }]}>{m.type || "general"}</RNText></View>
                          <View style={[mg.pill, { backgroundColor: sm.bg }]}><RNText style={[mg.pillTxt, { color: sm.fg }]}>{m.status || "sent"}</RNText></View>
                        </View>
                        <RNText style={mg.sentSubject}>{m.subject}</RNText>
                        <RNText style={mg.sentMeta}>{targetWords(m)} · {total} recipient{total === 1 ? "" : "s"} · {fmtDateTime(m.sent_at || m.scheduleAt)}</RNText>
                        <View style={mg.sentFooter}>
                          <RNText style={mg.sentStat}>{m.status === "scheduled" ? "Waiting for its time" : m.status === "cancelled" ? "Not sent" : `Read ${m.read_count || 0}/${total}`}</RNText>
                          {m.status === "scheduled" && <Pressable testID={`cancel-message-${m.id}`} hitSlop={8} onPress={() => setStopping(m)}><RNText style={[mg.sentStat, { color: C.destructive, fontFamily: fonts.semibold }]}>Cancel message</RNText></Pressable>}
                        </View>
                      </View>
                    );
                  })}
                </View>
              )
          )}

        </View>
      </ScrollView>

      {stopping ? <BlurCard testID="ask-cancel-message" icon={AlertTriangle} tone={C.destructive} title="Cancel this message?" busy={stopBusy} onBack={() => setStopping(null)}
        message={`“${stopping.subject}” will not be sent to ${stopping.recipients_count === 1 ? "its 1 person" : `its ${stopping.recipients_count || 0} people`}.`}
        actions={[{ label: "Yes, cancel it", tone: C.destructive, go: () => void stop(stopping) }, { label: "Keep it", go: () => setStopping(null) }]} /> : null}
      <Toast text={toast} anim={toastAnim} />
    </View>
  );
}

/** Who a message went to, in words: "role:pi" and a trial's id say nothing to a person. */
function targetWords(m: Broadcast) {
  const [kind, ...rest] = (m.target || "all").split(":");
  const value = rest.join(":");
  return kind === "all" ? "Everyone" : kind === "role" ? `Role ${value.toUpperCase()}` : kind === "entity" ? `All ${value.toUpperCase()} organizations`
    : kind === "trial" ? "One trial" : kind === "user" ? "One person" : value;
}

type Target = { value: string; label: string; sub?: string };
/** Organizations, sites, trials or people, found by typing a few letters and picked from a list. */
function TargetPicker({ kind, picked, onPick }: { kind: string; picked: Target | null; onPick: (t: Target | null) => void }) {
  const [find, setFind] = useState("");
  const [rows, setRows] = useState<Target[] | null>(null);
  const [error, setError] = useState("");
  useEffect(() => {
    if (picked) return;
    let on = true;
    const timer = setTimeout(async () => {
      try { const r = await api.get<Target[]>("/admin/messages/targets", { params: { kind, q: find.trim() } }); if (on) { setRows(r.data); setError(""); } }
      catch (e) { if (on) { setRows([]); setError(errMsg(e, "Couldn't load the list")); } }
    }, 300);
    return () => { on = false; clearTimeout(timer); };
  }, [kind, find, picked]);
  if (picked) return (
    <View style={[mg.pick, { borderWidth: 1, borderColor: C.primary, borderRadius: 12, marginTop: 8 }]}>
      <View style={{ flex: 1, minWidth: 0 }}><RNText style={mg.pickName}>{picked.label}</RNText>{!!picked.sub && <RNText style={mg.hint} numberOfLines={1}>{picked.sub}</RNText>}</View>
      <Pressable testID="target-change" hitSlop={10} onPress={() => onPick(null)}><RNText style={[mg.hint, { color: C.primary, fontFamily: fonts.semibold }]}>Change</RNText></Pressable>
    </View>
  );
  const what = kind === "trial" ? "protocol ID or title" : kind === "user" ? "name, email or organization" : "name";
  return (
    <View style={{ marginTop: 8, gap: 6 }}>
      <Input testID="target-search" value={find} onChangeText={setFind} autoCapitalize="none" placeholder={`Search by ${what}`} />
      {rows === null ? <ActivityIndicator color={C.primary} /> : error || !rows.length ? <RNText style={[mg.hint, !!error && { color: C.destructive }]}>{error || "Nothing found. Try other letters."}</RNText> : (
        <View style={mg.pickList}>
          {rows.map((r, i) => (
            <Pressable key={r.value} testID={`target-${i}`} accessibilityRole="button" onPress={() => onPick(r)} style={({ pressed }) => [mg.pick, i > 0 && mg.pickLine, pressed && { opacity: 0.6 }]}>
              <View style={{ flex: 1, minWidth: 0 }}><RNText style={mg.pickName} numberOfLines={1}>{r.label}</RNText>{!!r.sub && <RNText style={mg.hint} numberOfLines={1}>{r.sub}</RNText>}</View>
            </Pressable>
          ))}
          {rows.length >= 20 && <RNText style={[mg.hint, { padding: 10 }]}>Type more letters to see others.</RNText>}
        </View>
      )}
    </View>
  );
}

/** "2026-07-15 09:00" on this phone's clock; null when it is not a real time still to come. */
function laterTime(text: string): Date | null {
  const d = /^\d{4}-\d{2}-\d{2}[ T]\d{1,2}:\d{2}$/.test(text.trim()) ? new Date(text.trim().replace(/[ T](\d):/, " 0$1:").replace(" ", "T")) : null;
  return d && !isNaN(d.getTime()) && d.getTime() > Date.now() ? d : null;
}

function Compose({ showToast, onSent }: { showToast: (m: string) => void; onSent: () => void }) {
  const [type, setType] = useState("general");
  const [subject, setSubject] = useState("");
  const [body, setBody] = useState("");
  const [kind, setKind] = useState("all");
  const [value, setValue] = useState("");
  const [picked, setPicked] = useState<Target | null>(null);
  const [scheduled, setScheduled] = useState(false);
  const [scheduleAt, setScheduleAt] = useState("");
  const [count, setCount] = useState<number | null>(null);
  const [counting, setCounting] = useState(false);
  const [confirmOpen, setConfirmOpen] = useState(false);
  const [sending, setSending] = useState(false);

  const kindMeta = TARGET_KINDS.find((k) => k.key === kind)!;
  const targetReady = !kindMeta.needsValue || value.trim().length > 0;
  const targetExpr = kind === "all" ? "all" : `${kind}:${value.trim()}`;
  const at = scheduled ? laterTime(scheduleAt) : null;
  const nobody = targetReady && !counting && count === 0;
  const canSend = subject.trim().length > 0 && body.trim().length > 0 && targetReady && !nobody && (!scheduled || !!at);

  // Live recipient preview (debounced) — resolves the audience without sending.
  useEffect(() => {
    if (!targetReady) { setCount(null); return; }
    let cancelled = false;
    setCounting(true);
    const t = setTimeout(async () => {
      try {
        const res = await api.get("/admin/messages/recipient-count", { params: { target: targetExpr } });
        if (!cancelled) setCount(res.data?.count ?? null);
      } catch {
        if (!cancelled) setCount(null);
      } finally { if (!cancelled) setCounting(false); }
    }, 400);
    return () => { cancelled = true; clearTimeout(t); };
  }, [targetExpr, targetReady]);

  const send = async () => {
    setSending(true);
    try {
      const payload: any = { type, subject: subject.trim(), body: body.trim(), target: targetExpr };
      if (at) payload.scheduleAt = at.toISOString();
      const res = await api.post("/admin/messages", payload);
      setConfirmOpen(false);
      showToast(res.data?.status === "scheduled" ? "Broadcast scheduled" : `Broadcast sent to ${res.data?.recipients_count ?? count ?? 0} users`);
      setSubject(""); setBody(""); setValue(""); setPicked(null); setKind("all"); setScheduled(false); setScheduleAt("");
      onSent();
    } catch (e) {
      setConfirmOpen(false);
      showToast(errMsg(e, "Couldn't send broadcast"));
    } finally { setSending(false); }
  };

  return (
    <View style={[st.card, { marginTop: 14, gap: 14 }]}>
      <Field label="Message type">
        <View style={mg.chipWrap}>
          {MSG_TYPES.map((m) => (
            <Pressable key={m.key} onPress={() => setType(m.key)} style={[st.chip, type === m.key && st.chipActive]}>
              <RNText style={[st.chipTxt, type === m.key && st.chipTxtActive]}>{m.label}</RNText>
            </Pressable>
          ))}
        </View>
      </Field>

      <Field label="Subject / title">
        <Input value={subject} onChangeText={(v) => setSubject(v.slice(0, 120))} placeholder="Short headline" />
        <RNText style={mg.counter}>{subject.length}/120</RNText>
      </Field>

      <Field label="Message body">
        <Input value={body} onChangeText={(v) => setBody(v.slice(0, 2000))} placeholder="Full message content…" multiline style={{ height: 120 }} />
        <RNText style={mg.counter}>{body.length}/2000</RNText>
      </Field>

      <Field label="Recipients — target level">
        <View style={mg.chipWrap}>
          {TARGET_KINDS.map((k) => (
            <Pressable key={k.key} onPress={() => { setKind(k.key); setValue(""); setPicked(null); }} style={[st.chip, kind === k.key && st.chipActive]}>
              <RNText style={[st.chipTxt, kind === k.key && st.chipTxtActive]}>{k.label}</RNText>
            </Pressable>
          ))}
        </View>
        {kind === "role" && (
          <View style={[mg.chipWrap, { marginTop: 8 }]}>
            {ROLE_VALUES.map((r) => (
              <Pressable key={r} onPress={() => setValue(r)} style={[mg.subChip, value === r && mg.subChipActive]}>
                <RNText style={[mg.subChipTxt, value === r && mg.subChipTxtActive]}>{r}</RNText>
              </Pressable>
            ))}
          </View>
        )}
        {kind === "entity" && (
          <View style={[mg.chipWrap, { marginTop: 8 }]}>
            {ENTITY_VALUES.map((r) => (
              <Pressable key={r} onPress={() => setValue(r)} style={[mg.subChip, value === r && mg.subChipActive]}>
                <RNText style={[mg.subChipTxt, value === r && mg.subChipTxtActive]}>{r}</RNText>
              </Pressable>
            ))}
          </View>
        )}
        {(kind === "org" || kind === "site" || kind === "trial" || kind === "user") && (
          <TargetPicker key={kind} kind={kind} picked={picked} onPick={(t) => { setPicked(t); setValue(t?.value || ""); }} />
        )}
        <View testID="recipient-count" style={[mg.previewBox, nobody && { backgroundColor: "rgba(194,48,48,0.08)" }]}>
          <Users size={14} color={nobody ? C.destructive : C.info} />
          {counting ? <ActivityIndicator size="small" color={C.info} />
            : <RNText style={[mg.previewTxt, nobody && { color: C.destructive }]}>{nobody ? "Nobody matches this choice, so nothing can be sent." : targetReady ? `This message will reach ${count ?? "—"} user${count === 1 ? "" : "s"}.` : "Choose a target value to preview recipients."}</RNText>}
        </View>
      </Field>

      <Pressable onPress={() => setScheduled(!scheduled)} style={st.switchRow}>
        <RNText style={st.switchLabel}>Schedule for later</RNText>
        <Switch value={scheduled} onValueChange={setScheduled} trackColor={{ true: C.primary, false: C.border }} thumbColor={C.white} />
      </Pressable>
      {scheduled && (
        <View style={{ gap: 6 }}>
          <Input value={scheduleAt} onChangeText={setScheduleAt} autoCapitalize="none" placeholder="2026-07-15 09:00" />
          <RNText style={mg.hint}>{scheduleAt.trim() && !at ? "Type a time still to come, like 2026-07-15 09:00." : "Year-month-day and time, on your phone's clock."}</RNText>
        </View>
      )}

      <Pressable onPress={canSend ? () => setConfirmOpen(true) : undefined} style={[mg.sendBtn, { opacity: canSend ? 1 : 0.5 }]}>
        <Send size={16} color={C.primaryFg} /><RNText style={mg.sendBtnTxt}>{scheduled ? "Schedule broadcast" : "Send broadcast"}</RNText>
      </Pressable>

      <Modal visible={confirmOpen} transparent animationType="fade" onRequestClose={() => setConfirmOpen(false)}>
        <View style={mg.confirmOverlay}>
          <View style={mg.confirmCard}>
            <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
              <AlertTriangle size={18} color={C.warning} />
              <RNText style={mg.confirmTitle}>Confirm {scheduled ? "schedule" : "send"}</RNText>
            </View>
            <RNText style={mg.confirmBody}>
              You are about to {scheduled ? "schedule" : "send"} a {MSG_TYPES.find((m) => m.key === type)?.label} message to {count ?? "—"} user{count === 1 ? "" : "s"}. This action cannot be undone.
            </RNText>
            <View style={{ flexDirection: "row", gap: 10 }}>
              <Pressable onPress={() => setConfirmOpen(false)} style={[st.cancelBtn, { flex: 1 }]}><RNText style={st.cancelBtnTxt}>Cancel</RNText></Pressable>
              <Pressable onPress={sending ? undefined : send} style={[st.confirmBtn, { flex: 1, backgroundColor: C.primary, opacity: sending ? 0.6 : 1 }]}>
                {sending ? <ActivityIndicator color={C.primaryFg} size="small" /> : <RNText style={st.confirmBtnTxt}>Confirm</RNText>}
              </Pressable>
            </View>
          </View>
        </View>
      </Modal>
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
            <RNText style={st.heroTitle} numberOfLines={1}>Messages</RNText>
          </View>
          <Pressable testID="messages-refresh" onPress={onRefresh} style={st.iconBtn} hitSlop={8}><RefreshCcw size={18} color={C.primaryFg} /></Pressable>
        </View>
        <RNText style={st.heroSub}>Write to everyone, or to one group, and see how many people it reaches before you send.</RNText>
      </SafeAreaView>
    </LinearGradient>
  );
}

function Field({ label, children }: { label: string; children: React.ReactNode }) {
  return <View style={{ gap: 6 }}><RNText style={st.fieldLabel}>{label}</RNText>{children}</View>;
}

const mg = StyleSheet.create({
  pickList: { borderWidth: 1, borderColor: C.border, borderRadius: 12, overflow: "hidden" },
  pick: { flexDirection: "row", alignItems: "center", gap: 10, paddingHorizontal: 12, paddingVertical: 9 },
  pickLine: { borderTopWidth: 1, borderTopColor: C.border },
  pickName: { fontFamily: fonts.semibold, fontSize: 13, color: C.foreground },
  tabs: { flexDirection: "row", gap: 8, marginTop: 16, backgroundColor: C.surface, borderRadius: 12, padding: 4 },
  tab: { flex: 1, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 5, paddingVertical: 9, borderRadius: 9 },
  tabActive: { backgroundColor: C.card },
  tabTxt: { fontFamily: fonts.medium, fontSize: 13, color: C.mutedFg },
  tabTxtActive: { color: C.primary, fontFamily: fonts.bold },

  chipWrap: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
  subChip: { paddingHorizontal: 12, height: 30, borderRadius: 999, backgroundColor: C.surface, borderWidth: 1, borderColor: C.border, alignItems: "center", justifyContent: "center" },
  subChipActive: { backgroundColor: C.secondary, borderColor: C.secondary },
  subChipTxt: { fontFamily: fonts.medium, fontSize: 12, color: C.mutedFg },
  subChipTxtActive: { color: C.secondaryFg },
  counter: { fontFamily: fonts.regular, fontSize: 11, color: C.mutedFg, textAlign: "right" },
  hint: { fontFamily: fonts.regular, fontSize: 11, color: C.mutedFg },
  previewBox: { flexDirection: "row", alignItems: "center", gap: 8, backgroundColor: "rgba(45,108,181,0.08)", borderRadius: 10, padding: 10, marginTop: 8 },
  previewTxt: { flex: 1, fontFamily: fonts.medium, fontSize: 12, color: C.info },

  sendBtn: { flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 8, height: 50, borderRadius: 14, backgroundColor: C.primary },
  sendBtnTxt: { fontFamily: fonts.bold, fontSize: 15, color: C.primaryFg },

  pill: { flexDirection: "row", alignItems: "center", gap: 4, paddingHorizontal: 8, height: 20, borderRadius: 10, justifyContent: "center" },
  pillTxt: { fontFamily: fonts.bold, fontSize: 10, textTransform: "uppercase" },
  sentSubject: { fontFamily: fonts.semibold, fontSize: 14, color: C.foreground, marginTop: 2 },
  sentMeta: { fontFamily: fonts.regular, fontSize: 11, color: C.mutedFg, marginTop: 2 },
  sentFooter: { flexDirection: "row", alignItems: "center", gap: 12, marginTop: 8 },
  sentStat: { fontFamily: fonts.medium, fontSize: 11, color: C.mutedFg },


  confirmOverlay: { flex: 1, backgroundColor: "rgba(15,27,45,0.45)", alignItems: "center", justifyContent: "center", padding: 24 },
  confirmCard: { width: "100%", maxWidth: 400, backgroundColor: C.background, borderRadius: 20, padding: 20, gap: 14 },
  confirmTitle: { fontFamily: fonts.heading, fontSize: 17, color: C.foreground },
  confirmBody: { fontFamily: fonts.regular, fontSize: 13, color: C.mutedFg, lineHeight: 19 },
});
