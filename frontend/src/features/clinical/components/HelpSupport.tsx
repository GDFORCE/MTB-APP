// Help & Support on one page: write to support, your requests with the replies, common questions, phone and email.
//   GET/POST /support/tickets · POST /support/tickets/{id}/messages · GET /faq?audience=staff|hospital|sponsor · GET /app/config
import { useReconnect } from "@/src/hooks/use-reconnect";
import React, { useCallback, useEffect, useRef, useState } from "react";
import { ActivityIndicator, AppState, BackHandler, KeyboardAvoidingView, Linking, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from "react-native";
import { AlertTriangle, ChevronDown, ChevronRight, Mail, MessageCircle, Phone, Send } from "lucide-react-native";
import { api } from "@/src/api/client";
import { useAuth } from "@/src/auth/AuthContext";
import { Body, Small } from "@/src/components/ui";
import { colors, fonts, spacing } from "@/src/theme/tokens";

type Note = { at?: string; text: string; mine?: boolean };
type Ticket = { id: string; ticket_id?: string; subject?: string; description?: string; category?: string; status?: string; created_at?: string; notes?: Note[] };
type Faq = { q: string; a: string };
const TOPICS = ["App problem", "Signing in", "Visits or schedule", "Notifications", "Something else"];
const CONTACT = { support_email: "support@mytrialboard.app", support_phone: "", support_hours: "Mon – Fri, 9:00 AM – 6:00 PM" };
const SHOWN = 3;
const REFRESH_MS = 20000;
const DONE = ["Resolved", "Closed"];
const topicName = (category?: string) => category === "conversation_report" ? "Reported chat" : category;
const look = ({ status, notes }: Ticket) => status === "Closed" ? { label: "Closed", color: colors.mutedFg } : DONE.includes(status || "") ? { label: "Solved", color: colors.success }
  : status === "In Progress" || notes?.some((note) => !note.mine) ? { label: "In progress", color: "#8F5500" } : { label: "Sent", color: colors.primary };
const when = (value?: string, time = false) => {
  const date = value ? new Date(value) : null;
  if (!date || Number.isNaN(date.getTime())) return "";
  return date.toLocaleDateString("en-GB", { day: "numeric", month: "short" }) + (time ? `, ${date.toLocaleTimeString("en-GB", { hour: "2-digit", minute: "2-digit" })}` : "");
};
const errorText = (error: any, fallback: string) => typeof error?.response?.data?.detail === "string" ? error.response.data.detail : fallback;

// `at` changes when a new notice opens the same request again.
export type HelpView = { name: "home" } | { name: "write" } | { name: "ticket"; id: string; at?: string };

export function HelpSupport({ view, setView }: { view: HelpView; setView: (view: HelpView) => void }) {
  const [tickets, setTickets] = useState<Ticket[] | null>(null);
  const [faqs, setFaqs] = useState<Faq[]>([]);
  const [contact, setContact] = useState<{ support_email?: string; support_phone?: string; support_hours?: string }>({});
  const [failed, setFailed] = useState(false);
  const [open, setOpen] = useState<number | null>(null);
  const [all, setAll] = useState(false);

  const { user } = useAuth();
  const audience = user?.role === "sponsor" || user?.role === "cro" ? "sponsor"
    : user?.role === "site" || user?.role === "smo" ? "hospital" : "staff";     // they add patients elsewhere and record no visits

  const loadTickets = useCallback(async () => {
    try { setTickets((await api.get<Ticket[]>("/support/tickets")).data); setFailed(false); } catch { setFailed(true); }
  }, []);
  useEffect(() => {
    void loadTickets();
    api.get<Faq[]>("/faq", { params: { audience } }).then((r) => setFaqs(r.data)).catch(() => undefined);
    api.get("/app/config").then((r) => setContact(r.data || {})).catch(() => setContact(CONTACT));
  }, [loadTickets, audience]);
  useReconnect(loadTickets);

  // A reply shows by itself: when a request is opened, while it stays open, and when the app comes back.
  const openId = view.name === "ticket" ? view.id : "";
  const openedAt = view.name === "ticket" ? view.at : undefined;
  useEffect(() => {
    if (!openId) return;
    void loadTickets();
    const timer = setInterval(() => { if (AppState.currentState === "active") void loadTickets(); }, REFRESH_MS);
    return () => clearInterval(timer);
  }, [openId, openedAt, loadTickets]);
  useEffect(() => {
    const sub = AppState.addEventListener("change", (state) => { if (state === "active") void loadTickets(); });
    return () => sub.remove();
  }, [loadTickets]);

  // The phone's own back button goes to the list first, like the arrow at the top.
  const inside = view.name !== "home";
  useEffect(() => {
    if (!inside) return;
    const sub = BackHandler.addEventListener("hardwareBackPress", () => { setView({ name: "home" }); return true; });
    return () => sub.remove();
  }, [inside, setView]);

  if (view.name === "write") return <WriteForm onSent={(sent) => { setTickets((list) => [sent, ...(list || []).filter((item) => item.id !== sent.id)]); setView({ name: "ticket", id: sent.id }); }} />;
  if (view.name === "ticket") {
    const ticket = tickets?.find((item) => item.id === view.id);
    if (ticket) return <Conversation key={ticket.id} ticket={ticket} onChanged={(next) => setTickets((list) => (list || []).map((item) => item.id === next.id ? next : item))} />;
    return (
      <View style={s.page}>
        {failed ? <Retry onPress={loadTickets} text="Couldn’t load this request." />
          : !tickets ? <ActivityIndicator color={colors.primary} style={{ marginTop: 24 }} />
          : <Small style={{ textAlign: "center", marginTop: 24 }}>This request can’t be found.</Small>}
      </View>
    );
  }

  const shown = all ? tickets || [] : (tickets || []).slice(0, SHOWN);
  return (
    <ScrollView contentContainerStyle={s.page}>
      <Pressable testID="help-write" accessibilityRole="button" onPress={() => setView({ name: "write" })} style={s.hero}>
        <View style={s.heroIcon}><MessageCircle size={22} color={colors.white} /></View>
        <View style={{ flex: 1 }}>
          <Body weight="700" color={colors.white} style={{ fontSize: 16 }}>Write to support</Body>
          <Small color="rgba(255,255,255,0.78)" style={{ marginTop: 1 }}>Tell us what went wrong</Small>
        </View>
        <ChevronRight size={20} color={colors.white} />
      </Pressable>

      {failed && !tickets ? <Retry onPress={loadTickets} text="Couldn’t load your requests." /> : !tickets ? <ActivityIndicator color={colors.primary} style={{ marginVertical: 24 }} /> : tickets.length ? (
        <>
          <View style={s.between}>
            <Body weight="700" style={s.section}>Your requests</Body>
            {tickets.length > SHOWN ? <Pressable testID="help-all" hitSlop={8} onPress={() => setAll(!all)}><Small weight="700" color={colors.primary}>{all ? "Show less" : `See all ${tickets.length}`}</Small></Pressable> : null}
          </View>
          <View style={s.card}>
            {shown.map((item, index) => {
              const state = look(item), last = item.notes?.[item.notes.length - 1];
              return (
                <Pressable key={item.id} testID={`help-ticket-${item.id}`} accessibilityRole="button" onPress={() => setView({ name: "ticket", id: item.id })} style={[s.row, index > 0 && s.line]}>
                  <View style={{ flex: 1, minWidth: 0 }}>
                    <Body weight="600" numberOfLines={1}>{item.subject || "Support request"}</Body>
                    <Small numberOfLines={1} style={{ marginTop: 2 }}>{last && !last.mine ? `Reply: ${last.text}` : `Sent ${when(item.created_at)}`}</Small>
                  </View>
                  <Text style={[s.pill, { color: state.color, backgroundColor: `${state.color}14` }]}>{state.label}</Text>
                </Pressable>
              );
            })}
          </View>
        </>
      ) : null}

      {faqs.length ? (
        <>
          <Body weight="700" style={s.section}>Common questions</Body>
          <View style={s.card}>
            {faqs.map((faq, index) => (
              <Pressable key={faq.q} testID={`help-faq-${index}`} accessibilityRole="button" accessibilityState={{ expanded: open === index }} onPress={() => setOpen(open === index ? null : index)} style={[s.faq, index > 0 && s.line]}>
                <View style={[s.between, { gap: 12 }]}>
                  <Body weight="600" style={{ flex: 1 }}>{faq.q}</Body>
                  <ChevronDown size={18} color={colors.mutedFg} style={{ transform: [{ rotate: open === index ? "180deg" : "0deg" }] }} />
                </View>
                {open === index ? <Text style={s.answer}>{faq.a}</Text> : null}
              </Pressable>
            ))}
          </View>
        </>
      ) : null}

      {contact.support_phone || contact.support_email ? (
        <>
          <Body weight="700" style={s.section}>Call or email</Body>
          <View style={s.card}>
            {contact.support_phone ? <Reach icon={Phone} testID="help-call" title={contact.support_phone} sub={contact.support_hours} go={`tel:${contact.support_phone.replace(/[^+\d]/g, "")}`} /> : null}
            {contact.support_email ? <Reach icon={Mail} testID="help-email" title={contact.support_email} go={`mailto:${contact.support_email}`} line={!!contact.support_phone} /> : null}
          </View>
        </>
      ) : null}
    </ScrollView>
  );
}

function Retry({ text, onPress }: { text: string; onPress: () => Promise<void> }) {
  return <Pressable testID="help-retry" accessibilityRole="button" onPress={() => void onPress()} style={[s.card, s.failed]}><AlertTriangle size={18} color="#8F5500" /><Small style={{ flex: 1 }}>{text}</Small><Small weight="700" color={colors.primary}>Try again</Small></Pressable>;
}

function Reach({ icon: Icon, title, sub, go, line, testID }: { icon: typeof Phone; title: string; sub?: string; go: string; line?: boolean; testID: string }) {
  return (
    <Pressable testID={testID} accessibilityRole="link" onPress={() => { Linking.openURL(go).catch(() => undefined); }} style={[s.row, line && s.line]}>
      <View style={s.icon}><Icon size={18} color={colors.primary} /></View>
      <View style={{ flex: 1, minWidth: 0 }}><Body weight="600" numberOfLines={1}>{title}</Body>{sub ? <Small style={{ marginTop: 1 }}>{sub}</Small> : null}</View>
      <ChevronRight size={18} color={colors.mutedFg} />
    </Pressable>
  );
}

function WriteForm({ onSent }: { onSent: (ticket: Ticket) => void }) {
  const [topic, setTopic] = useState("");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const ready = !!topic && text.trim().length >= 10;
  const send = async () => {
    if (!ready || busy) return;
    setBusy(true); setError("");
    const words = text.trim(), first = words.split("\n")[0];
    try {
      const response = await api.post("/support/tickets", { category: topic, subject: first.length > 70 ? `${first.slice(0, 69).trimEnd()}…` : first, description: words });
      onSent(response.data);
    } catch (sendError) { setError(errorText(sendError, "Couldn’t send. Check your internet and try again.")); setBusy(false); }
  };
  return (
    <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : "height"} style={{ flex: 1 }}>
      <ScrollView contentContainerStyle={s.page} keyboardShouldPersistTaps="handled">
        <Body weight="700" style={[s.section, { marginTop: 0 }]}>What is it about?</Body>
        <View style={s.topics}>
          {TOPICS.map((item) => (
            <Pressable key={item} testID={`help-topic-${item}`} accessibilityRole="button" accessibilityState={{ selected: topic === item }} disabled={busy} onPress={() => setTopic(item)} style={[s.topic, topic === item && s.topicOn]}>
              <Small weight="700" color={topic === item ? colors.white : colors.mutedFg}>{item}</Small>
            </Pressable>
          ))}
        </View>
        <Body weight="700" style={s.section}>What happened?</Body>
        <TextInput testID="help-text" value={text} onChangeText={(value) => { setText(value); setError(""); }} editable={!busy} multiline maxLength={2000} placeholder="What were you doing, and what did you see?" placeholderTextColor={colors.mutedFg} style={s.input} />
        <Small style={{ marginTop: 8 }}>Please don’t write patient names or health details here.</Small>
        {error ? <View testID="help-error" style={s.error}><AlertTriangle size={16} color={colors.destructive} /><Small color={colors.destructive} style={{ flex: 1 }}>{error}</Small></View> : null}
      </ScrollView>
      <View style={s.footer}>
        <Pressable testID="help-send" accessibilityRole="button" disabled={!ready || busy} onPress={() => void send()} style={[s.main, !ready && s.off]}>
          {busy ? <ActivityIndicator color={colors.white} /> : <Body weight="700" color={ready ? colors.white : colors.mutedFg}>Send</Body>}
        </Pressable>
      </View>
    </KeyboardAvoidingView>
  );
}

function Conversation({ ticket, onChanged }: { ticket: Ticket; onChanged: (ticket: Ticket) => void }) {
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const scroll = useRef<ScrollView>(null);
  const state = look(ticket), done = DONE.includes(ticket.status || "");
  const send = async () => {
    if (!text.trim() || busy) return;
    setBusy(true); setError("");
    try { onChanged((await api.post<Ticket>(`/support/tickets/${ticket.id}/messages`, { text: text.trim() })).data); setText(""); }
    catch (sendError) { setError(errorText(sendError, "Couldn’t send. Check your internet and try again.")); }
    finally { setBusy(false); }
  };
  const bubble = (key: string, mine: boolean, words: string, at?: string) => (
    <View key={key} style={[s.bubble, mine ? s.mine : s.theirs]}>
      {mine ? null : <Small weight="700" color={colors.primary} style={{ marginBottom: 3 }}>MTB support</Small>}
      <Text selectable style={[s.words, mine && { color: colors.white }]}>{words}</Text>
      <Small color={mine ? "rgba(255,255,255,0.7)" : colors.mutedFg} style={s.time}>{when(at, true)}</Small>
    </View>
  );
  return (
    <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : "height"} style={{ flex: 1 }}>
      <ScrollView ref={scroll} contentContainerStyle={s.page} keyboardShouldPersistTaps="handled" onContentSizeChange={() => scroll.current?.scrollToEnd({ animated: false })}>
        <View style={[s.card, { paddingVertical: 14, marginBottom: 16 }]}>
          <View style={[s.between, { gap: 10 }]}>
            <Small style={{ flex: 1 }}>{[topicName(ticket.category), when(ticket.created_at)].filter(Boolean).join(" · ")}</Small>
            <Text style={[s.pill, { color: state.color, backgroundColor: `${state.color}14` }]}>{state.label}</Text>
          </View>
          <Small selectable style={{ marginTop: 4 }}>{ticket.ticket_id}</Small>
        </View>
        {bubble("first", true, ticket.description || ticket.subject || "", ticket.created_at)}
        {(ticket.notes || []).map((note, index) => bubble(String(index), !!note.mine, note.text, note.at))}
        {!ticket.notes?.length && !done ? <Small style={{ textAlign: "center", marginTop: 14 }}>We got your message. You’ll get a notification when we reply.</Small> : null}
        {done ? <Small style={{ textAlign: "center", marginTop: 14 }}>{ticket.status === "Closed" ? "This request is closed." : "This request is solved."} Writing again reopens it.</Small> : null}
        {error ? <View testID="help-error" style={s.error}><AlertTriangle size={16} color={colors.destructive} /><Small color={colors.destructive} style={{ flex: 1 }}>{error}</Small></View> : null}
      </ScrollView>
      <View style={[s.footer, { flexDirection: "row", alignItems: "flex-end", gap: 10 }]}>
        <TextInput testID="help-reply" value={text} onChangeText={(value) => { setText(value); setError(""); }} editable={!busy} multiline maxLength={2000} placeholder="Write a reply" placeholderTextColor={colors.mutedFg} style={s.reply} />
        <Pressable testID="help-reply-send" accessibilityRole="button" accessibilityLabel="Send" disabled={!text.trim() || busy} onPress={() => void send()} style={[s.send, !text.trim() && s.off]}>
          {busy ? <ActivityIndicator color={colors.white} /> : <Send size={19} color={text.trim() ? colors.white : colors.mutedFg} />}
        </Pressable>
      </View>
    </KeyboardAvoidingView>
  );
}

const s = StyleSheet.create({
  page: { padding: spacing.md, paddingBottom: 40 },
  hero: { flexDirection: "row", alignItems: "center", gap: 14, padding: 16, borderRadius: 20, backgroundColor: colors.primary },
  heroIcon: { width: 44, height: 44, borderRadius: 22, alignItems: "center", justifyContent: "center", backgroundColor: "rgba(255,255,255,0.18)" },
  section: { marginTop: 22, marginBottom: 10, fontSize: 16 },
  between: { flexDirection: "row", alignItems: "center", justifyContent: "space-between" },
  card: { paddingHorizontal: 16, borderRadius: 18, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card },
  failed: { flexDirection: "row", alignItems: "center", gap: 10, minHeight: 54, marginTop: 16 },
  row: { minHeight: 68, flexDirection: "row", alignItems: "center", gap: 12, paddingVertical: 10 },
  line: { borderTopWidth: 1, borderTopColor: colors.border },
  pill: { overflow: "hidden", paddingHorizontal: 10, paddingVertical: 5, borderRadius: 999, fontFamily: fonts.semibold, fontSize: 12 },
  faq: { minHeight: 54, justifyContent: "center", paddingVertical: 14 },
  answer: { marginTop: 8, fontFamily: fonts.regular, fontSize: 14, lineHeight: 21, color: colors.mutedFg },
  icon: { width: 40, height: 40, borderRadius: 13, alignItems: "center", justifyContent: "center", backgroundColor: colors.secondary },
  topics: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
  topic: { minHeight: 42, paddingHorizontal: 16, borderRadius: 999, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card, alignItems: "center", justifyContent: "center" },
  topicOn: { backgroundColor: colors.primary, borderColor: colors.primary },
  input: { minHeight: 150, padding: 14, borderRadius: 16, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card, color: colors.foreground, fontFamily: fonts.regular, fontSize: 15, lineHeight: 22, textAlignVertical: "top" },
  error: { flexDirection: "row", gap: 8, marginTop: 14, padding: 12, borderRadius: 12, backgroundColor: colors.destructive + "10" },
  footer: { padding: 14, borderTopWidth: 1, borderTopColor: colors.border, backgroundColor: colors.card },
  main: { minHeight: 50, borderRadius: 999, alignItems: "center", justifyContent: "center", backgroundColor: colors.primaryDeep },
  off: { backgroundColor: colors.border },
  bubble: { maxWidth: "84%", marginBottom: 10, paddingHorizontal: 14, paddingVertical: 11, borderRadius: 18 },
  mine: { alignSelf: "flex-end", borderBottomRightRadius: 5, backgroundColor: colors.primary },
  theirs: { alignSelf: "flex-start", borderBottomLeftRadius: 5, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card },
  words: { fontFamily: fonts.regular, fontSize: 15, lineHeight: 21, color: colors.foreground },
  time: { marginTop: 4, fontSize: 11, alignSelf: "flex-end" },
  reply: { flex: 1, minWidth: 0, minHeight: 46, maxHeight: 120, paddingHorizontal: 16, paddingVertical: 12, borderRadius: 23, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.background, color: colors.foreground, fontFamily: fonts.regular, fontSize: 15 },
  send: { width: 46, height: 46, borderRadius: 23, alignItems: "center", justifyContent: "center", backgroundColor: colors.primary },
});
