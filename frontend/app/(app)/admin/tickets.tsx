// ADM-10 — Support-ticket triage.
//
// Live, admin-gated endpoints (backend/admin_routes.py · TICKETS):
//   list ....... GET   /admin/tickets?status&category&search
//   detail ..... GET   /admin/tickets/{id}
//   add note ... POST  /admin/tickets/{id}/notes   {text}
//   patch ...... PATCH /admin/tickets/{id}          {status?, priority?}
//
// Every row is a real ticket; the ticket owner is notified server-side when a
// note is added or the status changes. Patient reporters are pseudonymized
// upstream. Filters run client-side over the fetched list for snappiness.
import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  View, ScrollView, Pressable, StatusBar, Text as RNText, TextInput, Platform, KeyboardAvoidingView, StyleSheet,
} from "react-native";
import { Modal } from "@/src/components/Modal";
import { RefreshControl } from "@/src/components/RefreshControl";
import { SafeAreaView } from "react-native-safe-area-context";
import { LinearGradient } from "expo-linear-gradient";
import {
  RefreshCcw, X, User, MessageSquare, ChevronRight, Send, Clock,
} from "lucide-react-native";
import { useLocalSearchParams } from "expo-router";
import { api } from "@/src/api/client";
import { colors as C, fonts } from "@/src/theme/tokens";
import { MenuButton } from "./_layout";
import { Loading, ErrorCard, EmptyCard, SearchBar, ChipRow, st } from "./users";
import { MessageLayer } from "@/src/components/MessageLayer";
import { useReconnect } from "@/src/hooks/use-reconnect";
import { refused, say } from "@/src/lib/messages";
import { errorText } from "@/src/api/errorText";
import { bypassApiCache, unreachable } from "@/src/api/cache";
import { agoWords } from "@/src/features/admin/words";
import { useLive } from "@/src/hooks/use-live";

type Note = { by?: string; from_user?: boolean; at?: string; text?: string };
type Ticket = {
  id: string; ticket_id?: string; subject?: string; description?: string;
  category?: string; status?: string; priority?: string; created_at?: string;
  updated_at?: string; notes?: Note[]; userType?: string;
  /** The sender wrote after MTB last answered or opened the ticket. */
  new_answer_at?: string | null;
  user?: { id?: string; name?: string; email?: string; role?: string };
};

const STATUS_FILTERS = [
  { key: "all", label: "All" }, { key: "Open", label: "Open" },
  { key: "In Progress", label: "In progress" }, { key: "Resolved", label: "Resolved" },
  { key: "Closed", label: "Closed" },
];
const STATUS_OPTIONS = ["Open", "In Progress", "Resolved", "Closed"] as const;

const errMsg = errorText;
const topic = (category?: string) => category === "conversation_report" ? "Chat report" : category || "General";

function statusColors(status?: string): { fg: string; bg: string } {
  switch (status) {
    case "Open": return { fg: C.destructive, bg: "rgba(194,48,48,0.12)" };
    case "In Progress": return { fg: C.warning, bg: "rgba(178,106,0,0.15)" };
    case "Resolved": return { fg: C.success, bg: "rgba(30,122,70,0.15)" };
    case "Closed": return { fg: C.mutedFg, bg: C.surface };
    default: return { fg: C.mutedFg, bg: C.surface };
  }
}
function fmtDateTime(iso?: string): string {
  if (!iso) return "—";
  const d = new Date(iso);
  return isNaN(d.getTime()) ? "—" : d.toLocaleString();
}

export default function AdminTickets() {
  const [tickets, setTickets] = useState<Ticket[]>([]);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [search, setSearch] = useState("");
  const [statusFilter, setStatusFilter] = useState("all");
  const [selected, setSelected] = useState<Ticket | null>(null);
  const [busy, setBusy] = useState(false);

  const load = useCallback(async () => {
    setError(null);
    try {
      const res = await api.get("/admin/tickets");
      setTickets(Array.isArray(res.data) ? res.data : []);
    } catch (e) {
      setError(errMsg(e, "Couldn't load tickets. Pull to retry."));
    } finally { setLoading(false); }
  }, []);
  const onRefresh = async () => { setRefreshing(true); bypassApiCache(); await load(); setRefreshing(false); };

  // Global-search deep link: /admin/tickets?focus=<id> opens that exact record.
  // `reply` names a new reply on it, so the same ticket opens again with the reply.
  const { focus, reply } = useLocalSearchParams<{ focus?: string; reply?: string }>();
  // Reload when a notification names another ticket: it may be newer than the list on screen.
  const [loadedFor, setLoadedFor] = useState("");
  useEffect(() => { load().finally(() => setLoadedFor(`${focus}:${reply}`)); }, [load, focus, reply]);
  useReconnect(load);
  useLive(load);
  const consumedFocus = useRef<string | null>(null);
  useEffect(() => {
    if (!focus || typeof focus !== "string" || loadedFor !== `${focus}:${reply}` || loadedFor === consumedFocus.current) return;
    const hit = tickets.find((t) => t.id === focus);
    if (hit) { consumedFocus.current = loadedFor; openTicket(hit); }
  }, [focus, reply, loadedFor, tickets]);

  /** Opening it takes the "New answer" mark away, for every MTB admin. */
  const openTicket = (t: Ticket) => {
    setSelected(t);
    if (!t.new_answer_at) return;
    setTickets((prev) => prev.map((x) => (x.id === t.id ? { ...x, new_answer_at: null } : x)));
    api.post(`/admin/tickets/${t.id}/seen`).catch(() => undefined);
  };

  const filtered = useMemo(() => {
    const q = search.trim().toLowerCase();
    return tickets.filter((t) => {
      const matchesSearch = !q ||
        (t.subject || "").toLowerCase().includes(q) ||
        (t.ticket_id || "").toLowerCase().includes(q) ||
        (t.user?.name || "").toLowerCase().includes(q);
      const matchesStatus = statusFilter === "all" || (t.status || "Open") === statusFilter;
      return matchesSearch && matchesStatus;
    });
  }, [tickets, search, statusFilter]);

  const tiles = useMemo(() => [
    { label: "Open", value: tickets.filter((t) => t.status === "Open").length },
    { label: "In progress", value: tickets.filter((t) => t.status === "In Progress").length },
    { label: "Resolved", value: tickets.filter((t) => t.status === "Resolved").length },
    { label: "Total", value: tickets.length },
  ], [tickets]);

  const changeStatus = async (t: Ticket, status: string) => {
    setBusy(true);
    try {
      const res = await api.patch(`/admin/tickets/${t.id}`, { status });
      const fresh: Ticket = res.data || { ...t, status };
      setTickets((prev) => prev.map((x) => (x.id === t.id ? fresh : x)));
      setSelected((prev) => (prev && prev.id === t.id ? fresh : prev));
      say(`Ticket set to ${status}`);
    } catch (e) {
      refused(errMsg(e, "Couldn't update status"));
    } finally { setBusy(false); }
  };

  /** "" when it was sent, else why not. `key` is the same when it is sent again, so the sender never gets it twice. */
  const addNote = async (t: Ticket, text: string, key: string): Promise<string> => {
    setBusy(true);
    try {
      const { data } = await api.post(`/admin/tickets/${t.id}/notes`, { text, client_id: key });
      const add = (x: Ticket): Ticket => (x.id === t.id ? { ...x, notes: [...(x.notes || []), data.note], updated_at: data.note?.at, new_answer_at: null } : x);
      setTickets((prev) => [...prev.filter((x) => x.id === t.id), ...prev.filter((x) => x.id !== t.id)].map(add));
      setSelected((prev) => (prev ? add(prev) : prev));
      say("Response sent");
      return "";
    } catch (e) {
      return unreachable(e) ? "Not sent. Check the internet and press Send again." : errMsg(e, "Not sent. Please press Send again.");
    } finally { setBusy(false); }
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
        <Hero onRefresh={onRefresh} count={loading || error ? "–" : tickets.length} />
        {loading ? (
          <Loading label="Loading tickets…" />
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
            <SearchBar value={search} onChange={setSearch} placeholder="Search ticket ID, subject or user…" />
            <ChipRow label="STATUS" chips={STATUS_FILTERS} value={statusFilter} onChange={setStatusFilter} />
            <RNText style={st.countLine}>{filtered.length} of {tickets.length} tickets</RNText>
            {filtered.length === 0 ? (
              <EmptyCard message="No tickets match the current filters." />
            ) : (
              <View style={{ gap: 10 }}>
                {filtered.map((t) => {
                  const sc = statusColors(t.status);
                  return (
                    <Pressable key={t.id} testID={`ticket-${t.id}`} onPress={() => openTicket(t)} style={st.row}>
                      <View style={{ flex: 1, minWidth: 0 }}>
                        <RNText style={st.rowName} numberOfLines={1}>{t.subject || "—"}</RNText>
                        <RNText style={st.rowSub} numberOfLines={1}>{t.ticket_id || t.id} · {topic(t.category)}</RNText>
                        {!!t.new_answer_at && <View testID={`new-answer-${t.id}`} style={ts.newAnswer}><RNText style={ts.newAnswerTxt}>New answer · {agoWords(t.new_answer_at)}</RNText></View>}
                        <View style={{ flexDirection: "row", alignItems: "center", gap: 6, marginTop: 4 }}>
                          <User size={12} color={C.mutedFg} />
                          <RNText style={st.rowOrg} numberOfLines={1}>{t.user?.name || "—"}</RNText>
                          {!!t.user?.role && <View style={st.rolePill}><RNText style={st.rolePillTxt}>{t.user.role}</RNText></View>}
                        </View>
                      </View>
                      <View style={{ alignItems: "flex-end", gap: 6 }}>
                        <View style={[st.badge, { backgroundColor: sc.bg }]}>
                          <RNText style={[st.badgeTxt, { color: sc.fg }]}>{t.status || "Open"}</RNText>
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

      <TicketSheet
        ticket={selected} busy={busy}
        onClose={() => setSelected(null)}
        onChangeStatus={changeStatus}
        onAddNote={addNote}
      />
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
            <RNText style={st.heroTitle} numberOfLines={1}>Issue tracker</RNText>
          </View>
          <Pressable testID="tickets-refresh" onPress={onRefresh} style={st.iconBtn} hitSlop={8}><RefreshCcw size={18} color={C.primaryFg} /></Pressable>
        </View>
        <RNText style={st.heroSub}>Receive, track, action and close all user-reported issues. {count} total.</RNText>
      </SafeAreaView>
    </LinearGradient>
  );
}

function TicketSheet({ ticket, busy, onClose, onChangeStatus, onAddNote }: {
  ticket: Ticket | null; busy: boolean; onClose: () => void;
  onChangeStatus: (t: Ticket, status: string) => void;
  onAddNote: (t: Ticket, text: string, key: string) => Promise<string>;
}) {
  // What was typed stays with its ticket until it is sent, also when the sheet was closed in between.
  const [drafts, setDrafts] = useState<Record<string, { text: string; key: string }>>({});
  const [failed, setFailed] = useState("");
  useEffect(() => { setFailed(""); }, [ticket?.id]);
  const draft = (ticket && drafts[ticket.id]) || { text: "", key: "" };
  const reply = draft.text;
  const setReply = (text: string) => {
    setFailed("");
    if (ticket) setDrafts((all) => ({ ...all, [ticket.id]: { text, key: `${Date.now()}-${Math.random().toString(36).slice(2)}` } }));
  };
  const send = async () => {
    if (!ticket) return;
    const { id } = ticket;
    setFailed("");
    const why = await onAddNote(ticket, reply.trim(), draft.key);
    setFailed(why);
    if (!why) setDrafts(({ [id]: _sent, ...rest }) => rest);
  };
  const sc = statusColors(ticket?.status);
  return (
    <Sheet open={!!ticket} onClose={onClose} title="Ticket details">
      {ticket && (
        <View style={{ gap: 14 }}>
          <View style={ts.infoCard}>
            <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between" }}>
              <RNText style={st.rowSub}>{ticket.ticket_id || ticket.id}</RNText>
              <View style={[st.badge, { backgroundColor: sc.bg }]}>
                <RNText style={[st.badgeTxt, { color: sc.fg }]}>{ticket.status || "Open"}</RNText>
              </View>
            </View>
            <RNText style={ts.subject}>{ticket.subject || "—"}</RNText>
            <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
              <User size={14} color={C.mutedFg} />
              <RNText style={st.rowSub}>{ticket.user?.name || "—"}</RNText>
              {!!ticket.user?.role && <View style={st.rolePill}><RNText style={st.rolePillTxt}>{ticket.user.role}</RNText></View>}
            </View>
            <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
              <MessageSquare size={14} color={C.mutedFg} />
              <RNText style={st.rowSub}>{topic(ticket.category)}</RNText>
            </View>
          </View>

          <View>
            <RNText style={ts.sectionLabel}>Description</RNText>
            <View style={ts.descBox}><RNText style={ts.descTxt}>{ticket.description || "—"}</RNText></View>
          </View>

          <View>
            <RNText style={ts.sectionLabel}>Activity</RNText>
            <View style={{ gap: 8 }}>
              <View style={ts.activityRow}>
                <Clock size={13} color={C.mutedFg} />
                <RNText style={ts.activityTxt}><RNText style={{ fontFamily: fonts.semibold }}>{ticket.user?.name || "User"}</RNText> created ticket</RNText>
                <RNText style={ts.activityTime}>{fmtDateTime(ticket.created_at)}</RNText>
              </View>
              {(ticket.notes || []).map((n, i) => (
                <View key={i} style={[ts.activityRow, !n.from_user && { backgroundColor: "rgba(45,108,181,0.08)" }]}>
                  <View style={{ flex: 1, minWidth: 0 }}>
                    <RNText style={ts.activityTxt}><RNText style={{ fontFamily: fonts.semibold, color: C.primary }}>{n.from_user ? ticket.user?.name || "User" : n.by || "Admin"}</RNText>: {n.text}</RNText>
                    <RNText style={ts.activityTime}>{fmtDateTime(n.at)}</RNText>
                  </View>
                </View>
              ))}
            </View>
          </View>

          <View>
            <RNText style={ts.sectionLabel}>Change status</RNText>
            <View style={st.chipWrap}>
              {STATUS_OPTIONS.map((s) => (
                <Pressable key={s} disabled={busy} onPress={() => onChangeStatus(ticket, s)}
                  style={[st.chip, ticket.status === s && st.chipActive, busy && { opacity: 0.5 }]}>
                  <RNText style={[st.chipTxt, ticket.status === s && st.chipTxtActive]}>{s}</RNText>
                </Pressable>
              ))}
            </View>
          </View>

          {ticket.status !== "Closed" && (
            <View style={{ gap: 10 }}>
              <RNText style={ts.sectionLabel}>Reply (the sender sees this)</RNText>
              <TextInput
                testID="ticket-reply" value={reply} onChangeText={setReply} editable={!busy}
                placeholder="Reply to the reporter…" placeholderTextColor="rgba(85,98,117,0.5)"
                multiline style={[st.input, { height: 84, textAlignVertical: "top" }]}
              />
              {!!failed && <RNText testID="reply-error" style={ts.failed}>{failed}</RNText>}
              <Pressable
                testID="ticket-send" onPress={busy || !reply.trim() ? undefined : () => void send()}
                style={[ts.sendBtn, { opacity: busy || !reply.trim() ? 0.5 : 1 }]}>
                <Send size={15} color={C.primaryFg} />
                <RNText style={ts.sendTxt}>Send response</RNText>
              </Pressable>
            </View>
          )}
        </View>
      )}
    </Sheet>
  );
}

function Sheet({ open, onClose, title, children }: { open: boolean; onClose: () => void; title: string; children: React.ReactNode }) {
  return (
    <Modal visible={open} transparent animationType="slide" onRequestClose={onClose}>
      <View style={st2.overlay}>
        <Pressable style={{ flex: 1 }} onPress={onClose} />
        <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : undefined} style={{ maxHeight: "88%" }}>
          <View style={st2.sheet}>
            <View style={st2.sheetHeader}>
              <RNText style={st2.sheetTitle}>{title}</RNText>
              <Pressable onPress={onClose} hitSlop={10} style={st2.sheetClose}><X size={18} color={C.mutedFg} /></Pressable>
            </View>
            <ScrollView showsVerticalScrollIndicator={false} keyboardShouldPersistTaps="handled" contentContainerStyle={{ paddingBottom: 24 }}>
              {children}
            </ScrollView>
          </View>
        </KeyboardAvoidingView>
      </View>
      <MessageLayer inWindow />
    </Modal>
  );
}

const st2 = StyleSheet.create({
  overlay: { flex: 1, backgroundColor: "rgba(15,27,45,0.45)", justifyContent: "flex-end" },
  sheet: { backgroundColor: C.background, borderTopLeftRadius: 24, borderTopRightRadius: 24, paddingHorizontal: 18, paddingTop: 16, flexShrink: 1 },
  sheetHeader: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", marginBottom: 14 },
  sheetTitle: { fontFamily: fonts.display, fontSize: 20, color: C.foreground },
  sheetClose: { width: 34, height: 34, borderRadius: 17, backgroundColor: C.surface, alignItems: "center", justifyContent: "center" },
});

const ts = StyleSheet.create({
  infoCard: { backgroundColor: C.surface, borderRadius: 14, padding: 14, gap: 8 },
  subject: { fontFamily: fonts.heading, fontSize: 16, color: C.foreground },
  sectionLabel: { fontFamily: fonts.semibold, fontSize: 12, color: C.foreground, marginBottom: 8 },
  descBox: { backgroundColor: C.card, borderRadius: 12, borderWidth: 1, borderColor: C.border, padding: 12 },
  descTxt: { fontFamily: fonts.regular, fontSize: 13, color: C.mutedFg, lineHeight: 19 },
  activityRow: { flexDirection: "row", alignItems: "center", gap: 8, backgroundColor: C.surface, borderRadius: 10, padding: 10 },
  activityTxt: { flex: 1, fontFamily: fonts.regular, fontSize: 12, color: C.foreground },
  activityTime: { fontFamily: fonts.regular, fontSize: 10, color: C.mutedFg, marginTop: 2 },
  failed: { fontFamily: fonts.medium, fontSize: 13, color: C.destructive },
  newAnswer: { alignSelf: "flex-start", marginTop: 5, borderRadius: 999, paddingHorizontal: 10, paddingVertical: 3, backgroundColor: "rgba(45,108,181,0.12)" },
  newAnswerTxt: { fontFamily: fonts.bold, fontSize: 12, color: C.primary },
  sendBtn: { flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 8, paddingVertical: 13, borderRadius: 999, backgroundColor: C.primary },
  sendTxt: { fontFamily: fonts.bold, fontSize: 14, color: C.primaryFg },
});
