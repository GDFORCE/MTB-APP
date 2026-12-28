// Real-time messaging: conversation list + thread view over the live
// /conversations HTTP contracts and the authenticated WebSocket.
//
// Reliability model (approved Messages states):
//   • initial load has real loading / error+retry / empty states;
//   • the socket reports connecting / online / offline, reconnects with
//     exponential backoff, and resyncs conversations + the open thread after
//     every reconnect (messages missed while offline are recovered);
//   • sends are optimistic — a pending bubble appears immediately, failures
//     stay in the thread as "Not sent" with tap-to-retry / long-press-discard;
//   • send stays disabled without text; HTTP sending works even while the
//     socket is down, so the offline banner never blocks output silently.
import { errorText } from "@/src/api/errorText";
import React, { useCallback, useEffect, useRef, useState } from "react";
import { View, ScrollView, TextInput, Pressable, StyleSheet, FlatList, BackHandler, KeyboardAvoidingView, Platform, ActivityIndicator, StatusBar, AppState, Image } from "react-native";
import { Modal } from "@/src/components/Modal";
import { SafeAreaView } from "react-native-safe-area-context";
import { useFocusEffect, useLocalSearchParams, useRouter } from "expo-router";
import { ChevronLeft, Send, WifiOff, RefreshCcw, AlertTriangle, Pin, BellOff, SquarePen, Users, X, Search, Archive, Paperclip, Camera as CameraIcon, Smile, FileText, Image as ImageIcon, Mic, Square, Check, CheckCheck, MoreVertical, ShieldCheck, Play, Pause } from "lucide-react-native";
import * as ImagePicker from "expo-image-picker";
import * as DocumentPicker from "expo-document-picker";
import { colors, spacing, radii, shadows, fonts } from "@/src/theme/tokens";
import { OfflineSign } from "@/src/components/OfflineSign";
import { MessageAnchor } from "@/src/components/MessageLayer";
import { Eyebrow, H1, Body, Small, Card } from "@/src/components/ui";
import { useAuth } from "@/src/auth/AuthContext";
import { api, tokenStore, wsUrl } from "@/src/api/client";
import { animateNextLayout } from "@/src/lib/motion";
import { uploadFile, downloadFile, fetchFileUri, PickedAsset } from "@/src/lib/upload";
import { canTryAgain, howFar, photoName, whyNotOpened, whyNotSent } from "@/src/lib/uploadRules";
import { useStayWhile } from "@/src/auth/StillThere";
import { useAudioRecorder, useAudioRecorderState, RecordingPresets, AudioModule, setAudioModeAsync, useAudioPlayer, useAudioPlayerStatus } from "expo-audio";
import { NewChat } from "@/src/features/chat/NewChat";
import { ClosedChat, type ClosedFor } from "@/src/features/chat/ClosedChat";
import { GoneChatCard, goneChat, type GoneChat } from "@/src/features/chat/GoneChat";
import { roleLine, roleName } from "@/src/features/chat/roleNames";
import { PatientBottomNav } from "@/src/features/patient/components/PatientBottomNav";
import { SponsorBottomNav } from "@/src/features/sponsor/components/SponsorBottomNav";
import { PiBottomNav } from "@/src/features/clinical/components/PiBottomNav";
import { refused } from "@/src/lib/messages";

// What was typed and not sent, per person and chat: it waits there until it is sent. Only while the app runs.
const drafts = new Map<string, string>();
type FileOnItsWay = { chatId: string; to: string; name: string; sent: number; total: number };

const QUICK_EMOJI = ["👍", "❤️", "😂", "🙏", "👏", "✅", "🎉", "😊"];

const AVATAR_THEMES = [
  { bg: colors.primary + "1F", fg: colors.primary, ring: colors.primary + "26" },
  { bg: colors.info + "26", fg: colors.info, ring: colors.info + "26" },
  { bg: colors.violet + "26", fg: colors.violet, ring: colors.violet + "26" },
  { bg: colors.accent + "3D", fg: colors.accent, ring: colors.accent + "40" },
  { bg: colors.success + "26", fg: colors.success, ring: colors.success + "26" },
  { bg: colors.warning + "38", fg: colors.warning, ring: colors.warning + "33" },
];
const SUPPORT_AVATAR_THEME = { bg: colors.destructive + "24", fg: colors.destructive, ring: colors.destructive + "26" };
function avatarTheme(id: string) {
  let hash = 0;
  for (let i = 0; i < id.length; i++) hash = (hash * 31 + id.charCodeAt(i)) >>> 0;
  return AVATAR_THEMES[hash % AVATAR_THEMES.length];
}

function stripTitle(name: string): string {
  return name.replace(/^(Dr\.|Mr\.|Ms\.)\s/, "");
}

// On-brand sender-name colours for group bubbles (reference senderPalette).
const SENDER_PALETTE = [colors.info, colors.violet, colors.accent, colors.warning, colors.success, colors.destructive];
function senderColor(name: string): string {
  let hash = 0;
  for (let i = 0; i < name.length; i++) hash = (hash * 31 + name.charCodeAt(i)) >>> 0;
  return SENDER_PALETTE[hash % SENDER_PALETTE.length];
}

function fmtDuration(secs: number): string {
  return `${Math.floor(secs / 60)}:${String(secs % 60).padStart(2, "0")}`;
}

// Inbox preview text for a message — mirrors the backend's stored preview
// so optimistic/WS updates don't blank attachment previews (content is "").
function previewFor(msg: any): string {
  if (msg?.content) return msg.content;
  if (msg?.type === "image") return "📷 Photo";
  if (msg?.type === "document") return `📄 ${msg?.attachment?.name || "Document"}`;
  if (msg?.type === "voice") return "🎤 Voice message";
  return msg?.content || "";
}

function formatRowTimestamp(iso?: string): string {
  if (!iso) return "";
  const date = new Date(iso);
  const now = new Date();
  const startOfToday = new Date(now.getFullYear(), now.getMonth(), now.getDate());
  const startOfDate = new Date(date.getFullYear(), date.getMonth(), date.getDate());
  const dayDiff = Math.round((startOfToday.getTime() - startOfDate.getTime()) / 86400000);
  if (dayDiff <= 0) return date.toLocaleTimeString([], { hour: "numeric", minute: "2-digit" });
  if (dayDiff === 1) return "Yesterday";
  if (dayDiff < 7) return `${dayDiff}d ago`;
  return date.toLocaleDateString([], { month: "short", day: "numeric" });
}

function formatSize(bytes?: number): string {
  if (!bytes) return "";
  if (bytes < 1024) return `${bytes} B`;
  if (bytes < 1024 * 1024) return `${(bytes / 1024).toFixed(1)} KB`;
  return `${(bytes / (1024 * 1024)).toFixed(1)} MB`;
}

function dayLabel(iso: string): string {
  const day = new Date(iso);
  const today = new Date();
  if (day.toDateString() === today.toDateString()) return "Today";
  today.setDate(today.getDate() - 1);
  if (day.toDateString() === today.toDateString()) return "Yesterday";
  return day.toLocaleDateString([], { month: "short", day: "numeric", year: "numeric" });
}

type Connection = "connecting" | "online" | "offline";
const PAGE_SIZE = 50;
const RECENT_THREAD_LIMIT = 10;

function sortMessages(a: any, b: any) {
  return Date.parse(a.created_at) - Date.parse(b.created_at) || (a.id < b.id ? -1 : a.id > b.id ? 1 : 0);
}

function mergeMessages(previous: any[], incoming: any[]) {
  const rows = new Map(previous.map(row => [row.id, row]));
  for (const row of incoming) {
    if (row.client_id) rows.delete(row.client_id);
    const existing = rows.get(row.id);
    rows.set(row.id, { ...row, type: row.message_type || row.type, read_by: { ...existing?.read_by, ...row.read_by } });
  }
  return [...rows.values()].sort(sortMessages);
}

function VoiceBubble({ fileId, duration, mine }: { fileId: string; duration?: number; mine: boolean }) {
  const [uri, setUri] = useState<string | null>(null);
  const [loadingUri, setLoadingUri] = useState(false);
  const player = useAudioPlayer(uri || undefined);
  const status = useAudioPlayerStatus(player);
  const playing = !!status?.playing;
  const total = status?.duration || duration || 0;
  const elapsed = playing || (status?.currentTime ?? 0) > 0 ? status?.currentTime ?? 0 : total;
  const progress = total > 0 ? Math.min(1, (status?.currentTime ?? 0) / total) : 0;
  // Auto-start once the file URI is ready; reset to the start when it finishes so Play shows again.
  useEffect(() => { if (uri) player.play(); }, [uri]);
  useEffect(() => { if (status?.didJustFinish) { player.pause(); player.seekTo(0); } }, [status?.didJustFinish]);
  const toggle = async () => {
    if (!uri) {
      setLoadingUri(true);
      try { setUri(await fetchFileUri(fileId)); }
      catch (e) { refused("Couldn't play this voice message.", { detail: whyNotOpened(e) }); }
      finally { setLoadingUri(false); }
      return;
    }
    if (playing) player.pause();
    else { if (progress >= 1) player.seekTo(0); player.play(); }
  };
  const fg = mine ? colors.primaryFg : colors.primary;
  const track = mine ? colors.overlay25 : colors.border;
  const fill = mine ? colors.card : colors.primary;
  return (
    <Pressable testID={`voice-${fileId}`} onPress={toggle} style={{ flexDirection: "row", alignItems: "center", gap: 10, paddingVertical: 2 }}>
      {loadingUri ? <ActivityIndicator size="small" color={fg} style={{ width: 24 }} /> : playing ? <Pause size={24} color={fg} /> : <Play size={24} color={fg} />}
      <View style={{ height: 4, width: 112, borderRadius: 2, backgroundColor: track, overflow: "hidden" }}>
        <View style={{ height: 4, width: `${Math.max(3, progress * 100)}%`, borderRadius: 2, backgroundColor: fill }} />
      </View>
      <Small color={mine ? colors.primaryFg + "B3" : colors.mutedFg} style={{ fontSize: 11, fontFamily: fonts.mono }}>{fmtDuration(Math.round(elapsed))}</Small>
    </Pressable>
  );
}

export default function Chat() {
  const { user } = useAuth();
  return <ChatScreen key={user?.id} user={user} />;
}

function ChatScreen({ user }: { user: ReturnType<typeof useAuth>["user"] }) {
  const router = useRouter();
  const params = useLocalSearchParams<{ conversationId?: string; participantId?: string; compose?: string }>();
  const [convs, setConvs] = useState<any[]>([]);
  const [active, setActive] = useState<any | null>(null);
  const [messages, setMessages] = useState<any[]>([]);
  const [text, setText] = useState("");
  const [typing, setTyping] = useState(false);
  const [sending, setSending] = useState(false);
  const [error, setError] = useState("");
  const [gone, setGone] = useState<GoneChat | null>(null);   // opened from an alert, but they are not in this chat any more
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [threadLoading, setThreadLoading] = useState(false);
  const [showThreadSpinner, setShowThreadSpinner] = useState(false);
  const [threadError, setThreadError] = useState("");
  const [connection, setConnection] = useState<Connection>("connecting");
  const [directoryLoaded, setDirectoryLoaded] = useState(false);
  const [filter, setFilter] = useState<"all" | "unread" | "groups" | "archived">("all");
  const [details, setDetails] = useState<any | null>(null);
  const [flagBusy, setFlagBusy] = useState(false);
  const [flagError, setFlagError] = useState("");
  // One file at a time goes out, while the person goes on writing.
  const [file, setFile] = useState<FileOnItsWay | null>(null);
  const [fileError, setFileError] = useState<{ chatId: string; text: string; again?: () => void } | null>(null);
  const fileRef = useRef<AbortController | null>(null);
  const [composeOpen, setComposeOpen] = useState(params.compose === "1");
  const [attachMenuOpen, setAttachMenuOpen] = useState(false);
  const [inboxMenuOpen, setInboxMenuOpen] = useState(false);
  const [threadMenuOpen, setThreadMenuOpen] = useState(false);
  // Search in the open conversation: null = closed; looks through the messages loaded so far.
  const [threadSearch, setThreadSearch] = useState<string | null>(null);
  const [emojiRowOpen, setEmojiRowOpen] = useState(false);
  const audioRecorder = useAudioRecorder(RecordingPresets.HIGH_QUALITY);
  const recorderState = useAudioRecorderState(audioRecorder);
  const [recording, setRecording] = useState(false);
  const [recordingTime, setRecordingTime] = useState(0);
  useStayWhile(recording);
  const recordStartRef = useRef<number>(0);
  const recordTimerRef = useRef<ReturnType<typeof setInterval> | null>(null);
  const recordChatRef = useRef<string | null>(null);     // the chat being recorded for, also while the microphone starts
  const wsRef = useRef<WebSocket | null>(null);
  const reconnectTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const reconnectAttempts = useRef(0);
  const autoOpenedRef = useRef("");   // the chat or person this screen was asked to open and did
  const activeIdRef = useRef<string | undefined>(undefined);
  const listRef = useRef<FlatList>(null);
  const threadVersion = useRef(0);
  const historyCursor = useRef<string | null>(null);
  const inboxCursor = useRef<string | null>(null);
  const inboxPaging = useRef(false);
  const [olderLoading, setOlderLoading] = useState(false);
  const [hasOlder, setHasOlder] = useState(false);
  const [olderError, setOlderError] = useState(false);
  const [hasMoreInbox, setHasMoreInbox] = useState(false);
  const [inboxPageError, setInboxPageError] = useState(false);
  const [inboxSearch, setInboxSearch] = useState("");
  const [photo, setPhoto] = useState<{ id: string; name: string; uri?: string } | null>(null);
  useEffect(() => {
    const id = photo?.id;
    if (!id) return;
    let open = true;
    let preview: string | undefined;
    fetchFileUri(id).then(uri => {
      if (!open) {
        if (Platform.OS === "web") URL.revokeObjectURL(uri);
        return;
      }
      preview = uri;
      setPhoto(previous => previous?.id === id ? { ...previous, uri } : previous);
    }).catch((e) => {
      if (open) { setPhoto(null); refused("Couldn't open photo.", { detail: whyNotOpened(e) }); }
    });
    return () => { open = false; if (preview && Platform.OS === "web") URL.revokeObjectURL(preview); };
  }, [photo?.id]);
  const typingAt = useRef(0);
  const typingTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const readTimer = useRef<ReturnType<typeof setTimeout> | null>(null);
  const pendingRead = useRef<any>(null);
  const newestMessage = useRef<any>(null);
  const recentThreads = useRef(new Map<string, any[]>());
  const unsent = useRef(new Map<string, any>());
  const inboxIds = useRef(new Set<string>());
  const activeId = active?.id;
  useEffect(() => {
    const confirmed = messages.filter(row => !row.pending && !row.failed);
    newestMessage.current = confirmed[confirmed.length - 1];
    if (!activeId || activeIdRef.current !== activeId || threadLoading || threadError) return;
    const threads = recentThreads.current;
    threads.delete(activeId);
    if (threads.size === RECENT_THREAD_LIMIT) threads.delete(threads.keys().next().value!);
    threads.set(activeId, confirmed.slice(-PAGE_SIZE));
  }, [activeId, messages, threadLoading, threadError]);
  useEffect(() => {
    if (!threadLoading || messages.length) return;
    const timer = setTimeout(() => setShowThreadSpinner(true), 350);
    return () => clearTimeout(timer);
  }, [activeId, messages.length, threadLoading]);
  useEffect(() => { inboxIds.current = new Set(convs.map(row => row.id)); }, [convs]);
  const seenEvents = useRef(new Set<string>());
  const userId = user?.id;

  const loadDirectory = useCallback(async (silent = false) => {
    if (!silent) { setLoading(true); setLoadError(""); }
    try {
      // A quiet refresh without internet keeps what is on screen: it may be newer than the list kept on the phone.
      const { data } = await api.get("/conversations", { params: { limit: PAGE_SIZE }, ...(silent ? { lastKept: false } as object : {}) });
      const last = data[data.length - 1];
      if (!silent || !inboxCursor.current) inboxCursor.current = last ? `${last.updated_at}|${last.id}` : null;
      if (!silent) setHasMoreInbox(data.length === PAGE_SIZE);
      else if (data.length === PAGE_SIZE) setHasMoreInbox(true);
      setConvs(prev => {
        if (!silent || data.length < PAGE_SIZE) return data;
        const newest = new Map(data.map((row: any) => [row.id, row]));
        return [...data, ...prev.filter(row => !newest.has(row.id) && Date.parse(row.updated_at) <= Date.parse(last.updated_at))];
      });
      setLoadError("");
    } catch (e) {
      if (!silent) setLoadError(errorText(e, "Couldn't load your messages. Check your connection and retry."));
    } finally {
      setLoading(false);
      setDirectoryLoaded(true);
    }
  }, []);

  const loadMoreInbox = async () => {
    if (!hasMoreInbox || !inboxCursor.current || inboxPaging.current) return;
    inboxPaging.current = true;
    setInboxPageError(false);
    try {
      const { data } = await api.get("/conversations", { params: { limit: PAGE_SIZE, before: inboxCursor.current } });
      const last = data[data.length - 1];
      if (last) inboxCursor.current = `${last.updated_at}|${last.id}`;
      setHasMoreInbox(data.length === PAGE_SIZE);
      setConvs(prev => {
        const existing = new Set(prev.map(row => row.id));
        return [...prev, ...data.filter((row: any) => !existing.has(row.id))];
      });
    } catch { setInboxPageError(true); }
    finally { inboxPaging.current = false; }
  };

  const markRead = useCallback((row: any) => {
    if (!row || row.sender_id === userId || AppState.currentState === "background") return;
    if (!pendingRead.current || pendingRead.current.conversation_id !== row.conversation_id || sortMessages(pendingRead.current, row) < 0) pendingRead.current = row;
    if (readTimer.current) return;
    readTimer.current = setTimeout(() => {
      const latest = pendingRead.current;
      pendingRead.current = null;
      readTimer.current = null;
      if (!latest || activeIdRef.current !== latest.conversation_id) return;
      api.post(`/conversations/${latest.conversation_id}/read`, undefined, { params: { through: latest.id } }).catch(() => {});
    }, 450);
  }, [userId]);

  // Re-sync the open thread (used after a reconnect so nothing is missed).
  const resyncActive = useCallback(async () => {
    const id = activeIdRef.current;
    if (!id) return;
    const version = threadVersion.current;
    const previousNewest = newestMessage.current;
    try {
      const { data } = await api.get(`/conversations/${id}/messages`, { params: { limit: PAGE_SIZE } });
      if (threadVersion.current !== version) return;
      const first = data[0];
      const resetHistory = !historyCursor.current || (first && previousNewest && sortMessages(previousNewest, first) < 0);
      if (resetHistory || !first) {
        historyCursor.current = first ? `${first.created_at}|${first.id}` : null;
        setHasOlder(data.length === PAGE_SIZE);
      }
      setMessages(prev => mergeMessages(prev.filter(m => m.pending || m.failed || (first && (!resetHistory || sortMessages(m, first) >= 0))), data));
      markRead([...data].reverse().find(row => row.sender_id !== userId));
      setThreadError("");
    } catch (err: any) {
      if (threadVersion.current !== version) return;
      if ([401, 403, 404].includes(err?.response?.status)) {
        recentThreads.current.delete(id);
        historyCursor.current = null;
        setHasOlder(false);
        setMessages([]);
      }
      const over = goneChat(err);
      if (over) {      // removed, or deleted, while it was open: say so, over the list of chats
        activeIdRef.current = undefined;
        threadVersion.current += 1;
        setThreadLoading(false);
        setThreadSearch(null);
        setActive(null);
        setConvs(prev => prev.filter(c => c.id !== id));
        setGone(over);
        return;
      }
      setThreadError("Couldn't load this conversation.");
    }
  }, [markRead, userId]);

  const loadOlder = async () => {
    const id = activeIdRef.current;
    if (!id || !historyCursor.current || olderLoading) return;
    const version = threadVersion.current;
    const before = historyCursor.current;
    setOlderLoading(true);
    setOlderError(false);
    try {
      const { data } = await api.get(`/conversations/${id}/messages`, { params: { limit: PAGE_SIZE, before } });
      if (threadVersion.current !== version || historyCursor.current !== before) return;
      if (data.length) historyCursor.current = `${data[0].created_at}|${data[0].id}`;
      setHasOlder(data.length === PAGE_SIZE);
      setMessages(prev => mergeMessages(prev, data));
    } catch { if (threadVersion.current === version) setOlderError(true); }
    finally { if (threadVersion.current === version) setOlderLoading(false); }
  };

  // ── WebSocket with exponential-backoff reconnect ──
  useEffect(() => {
    if (!userId) return;
    let stopped = false;
    let heartbeat: ReturnType<typeof setInterval> | undefined;
    let lastResponse = 0;
    let foreground = AppState.currentState !== "background";
    let syncTimer: ReturnType<typeof setTimeout> | undefined;
    seenEvents.current.clear();
    unsent.current.clear();
    loadDirectory();

    const sync = () => {
      if (syncTimer || !foreground) return;
      syncTimer = setTimeout(() => {
        syncTimer = undefined;
        loadDirectory(true);
        resyncActive();
      }, 350);
    };
    const connect = async () => {
      if (!foreground || stopped || wsRef.current) return;
      const t = await tokenStore.get("access_token");
      if (!t || stopped || !foreground || wsRef.current) return;
      setConnection("connecting");
      const ws = new WebSocket(wsUrl(t));
      wsRef.current = ws;
      ws.onopen = () => {
        if (stopped || wsRef.current !== ws) return;
        reconnectAttempts.current = 0;
        lastResponse = Date.now();
        setConnection("online");
        sync();
        heartbeat = setInterval(() => {
          if (Date.now() - lastResponse > 55000) ws.close();
          else if (ws.readyState === WebSocket.OPEN) ws.send(JSON.stringify({ type: "ping" }));
        }, 20000);
      };
      ws.onmessage = (e) => {
        if (stopped || wsRef.current !== ws) return;
        lastResponse = Date.now();
        try {
          const data = JSON.parse(e.data);
          if (data.type === "message") {
            if (seenEvents.current.has(data.id)) return;
            if (data.sender_id === userId && data.client_id) unsent.current.delete(data.client_id);
            seenEvents.current.add(data.id);
            if (seenEvents.current.size > 500) seenEvents.current.delete(seenEvents.current.values().next().value!);
            if (!inboxIds.current.has(data.conversation_id)) sync();
            const viewing = data.conversation_id === activeIdRef.current && foreground;
            if (viewing) {
              setMessages(prev => mergeMessages(prev, [data]));
              if (data.sender_id !== userId) setTyping(false);       // it has come: nobody is typing it any more
              markRead(data);
            }
            setConvs(prev => prev.map(c => c.id !== data.conversation_id || c.last_message_id === data.id ? c : {
              ...c,
              ...(Date.parse(data.created_at) >= Date.parse(c.last_message_at || c.updated_at) ? {
                updated_at: Date.parse(data.created_at) >= Date.parse(c.updated_at) ? data.created_at : c.updated_at,
                last_message_at: data.created_at, last_message_id: data.id,
                last_message: previewFor({ ...data, type: data.message_type || data.type }),
                last_sender_id: data.sender_id, last_read: false,
              } : {}),
              unread_count: viewing ? 0 : (c.unread_count || 0) + (data.sender_id === userId ? 0 : 1),
            }));
          } else if (data.type === "typing" && data.conversation_id === activeIdRef.current && data.user_id !== userId) {
            if (typingTimer.current) clearTimeout(typingTimer.current);
            setTyping(true);
            typingTimer.current = setTimeout(() => setTyping(false), 2500);
          } else if (data.type === "read") {
            setConvs(prev => prev.map(c => {
              if (c.id !== data.conversation_id) return c;
              if (data.user_id === userId && !data.through) return { ...c, unread_count: 0 };
              if (data.user_id !== userId && !c.is_group && c.last_sender_id === userId
                && (!data.through || c.last_message_id === data.through.id)) return { ...c, last_read: true };
              return c;
            }));
            if (data.conversation_id === activeIdRef.current) {
              setMessages(prev => prev.map(m => m.sender_id === userId && data.user_id !== userId && !m.pending
                && (!data.through || sortMessages(m, data.through) <= 0)
                ? { ...m, read_by: { ...(m.read_by || {}), [data.user_id]: data.read_at } }
                : m));
            }
          } else if (data.type === "sync" || data.type === "conversations:changed") {
            sync();
            if (data.type === "conversations:changed") void refreshActiveRef.current();
          }
        } catch { /* Ignore malformed events. */ }
      };
      ws.onclose = async (event) => {
        if (wsRef.current !== ws) return;
        wsRef.current = null;
        if (heartbeat) clearInterval(heartbeat);
        if (stopped || !foreground) return;
        setConnection("offline");
        if (event.code === 4001 || event.code === 1008 || reconnectAttempts.current === 2) {
          await api.get("/auth/me").catch(() => {});
        }
        if (stopped || !foreground) return;
        const delay = Math.min(30000, 1500 * 2 ** reconnectAttempts.current) * (0.75 + Math.random() * 0.5);
        reconnectAttempts.current += 1;
        reconnectTimer.current = setTimeout(connect, delay);
      };
      ws.onerror = () => { try { ws.close(); } catch {} };
    };
    const stopSocket = () => {
      if (reconnectTimer.current) clearTimeout(reconnectTimer.current);
      if (heartbeat) clearInterval(heartbeat);
      const ws = wsRef.current;
      wsRef.current = null;
      if (ws) ws.close();
    };
    connect();
    const appState = AppState.addEventListener("change", state => {
      if (state === "background") {
        foreground = false;
        stopSocket();
      } else if (state === "active" && !foreground) {
        foreground = true;
        connect();
        sync();
      }
    });
    const fallback = setInterval(() => {
      if (!foreground) return;
      sync();
    }, 45000 + Math.random() * 15000);

    return () => {
      stopped = true;
      appState.remove();
      stopSocket();
      clearInterval(fallback);
      if (syncTimer) clearTimeout(syncTimer);
      if (typingTimer.current) clearTimeout(typingTimer.current);
      if (readTimer.current) clearTimeout(readTimer.current);
      readTimer.current = null;
      pendingRead.current = null;
    };
  }, [userId, loadDirectory, markRead, resyncActive]);

  // The open chat's name and members can change while it is open: on its info page, or by somebody else.
  const refreshActive = useCallback(async () => {
    const id = activeIdRef.current;
    if (!id) return;
    try {
      const { data } = await api.get(`/conversations/${id}`);
      if (activeIdRef.current === id) setActive((now: any) => now?.id === id ? { ...now, ...data, closed: data.closed, other_participant: now.other_participant } : now);
    } catch { /* the chat stays as it is; opening or writing says what is wrong */ }
  }, []);
  useFocusEffect(useCallback(() => { void refreshActive(); }, [refreshActive]));
  const refreshActiveRef = useRef(refreshActive);
  refreshActiveRef.current = refreshActive;

  const openConv = useCallback(async (c: any) => {
    const switched = activeIdRef.current !== c.id;
    const version = ++threadVersion.current;
    activeIdRef.current = c.id;
    if (switched) {
      const cached = recentThreads.current.get(c.id) || [];
      const pending = [...unsent.current.values()].filter(row => row.conversation_id === c.id);
      setMessages(mergeMessages(cached, pending));
      setText(drafts.get(`${userId}|${c.id}`) || "");
      historyCursor.current = null;
      newestMessage.current = null;
      setHasOlder(false);
    }
    setTyping(false);
    if (typingTimer.current) clearTimeout(typingTimer.current);
    setError(""); setThreadError("");
    setOlderError(false);
    setOlderLoading(false);
    setActive(c);
    setShowThreadSpinner(false);
    setThreadLoading(true);
    setConvs(prev => prev.map(x => x.id === c.id ? { ...x, unread_count: 0 } : x));
    await resyncActive();
    if (threadVersion.current === version) setThreadLoading(false);
  }, [resyncActive, userId]);
  useEffect(() => {
    if (!activeId) return;
    const key = `${userId}|${activeId}`;
    if (text) drafts.set(key, text); else drafts.delete(key);
  }, [activeId, text, userId]);

  const startWith = useCallback(async (otherId: string) => {
    const r = await api.post("/conversations", { participant_ids: [otherId] });
    const c = r.data;
    const { data: detail } = await api.get(`/conversations/${c.id}`);
    const enriched = { ...detail, other_participant: detail.participants?.find((p: any) => p.id === otherId) };
    setConvs(prev => [enriched, ...prev.filter(row => row.id !== c.id)]);
    await openConv(enriched);
  }, [openConv]);

  useEffect(() => {
    const asked = `${params.conversationId || ""}|${params.participantId || ""}`;
    if (!directoryLoaded || autoOpenedRef.current === asked) return;
    const requestedConversation = params.conversationId
      ? convs.find((conversation) => conversation.id === params.conversationId)
      : null;
    const requestedParticipant = String(params.participantId || "").trim();
    const existingDirect = requestedParticipant
      ? convs.find((conversation) => !conversation.is_group && (   // never a group they are both in: others would read it
          conversation.other_participant?.id === requestedParticipant
          || conversation.participant_ids?.includes(requestedParticipant)
        ))
      : null;
    if (!requestedConversation && !requestedParticipant && !params.conversationId) return;
    autoOpenedRef.current = asked;
    if (requestedConversation || existingDirect) {
      openConv(requestedConversation || existingDirect);
      return;
    }
    if (!requestedParticipant && params.conversationId) {
      api.get(`/conversations/${params.conversationId}`).then(({ data }) => {
        openConv({ ...data, other_participant: data.participants?.find((p: any) => p.id !== userId) });
      }).catch((e) => { const chat = goneChat(e); if (chat) setGone(chat); else setError("Could not open the requested conversation."); });
      return;
    }
    startWith(requestedParticipant).catch((e: any) => {
      setError(e?.response?.data?.detail || "Could not open the requested conversation.");
    });
  }, [convs, directoryLoaded, openConv, params.conversationId, params.participantId, startWith, userId]);

  // ── Optimistic send with persistent failed-message retry ──
  const applySent = useCallback((id: string, row: any) => {
    setConvs(prev => prev.map(c => {
      if (c.id !== id || c.last_message_id === row.id || Date.parse(c.last_message_at || "") > Date.parse(row.created_at)) return c;
      return { ...c, updated_at: row.created_at, last_message_at: row.created_at, last_message_id: row.id,
        last_message: previewFor({ ...row, type: row.message_type || row.type }), last_sender_id: row.sender_id, last_read: false };
    }));
  }, []);

  const sendContent = useCallback(async (content: string, reuseLocalId?: string) => {
    if (!active) return;
    const localId = reuseLocalId || `local-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`;
    const optimistic = {
      id: localId, content, sender_id: userId, conversation_id: active.id,
      created_at: new Date().toISOString(), pending: true, failed: false,
    };
    unsent.current.set(localId, optimistic);
    setMessages(prev => {
      const without = prev.filter(m => m.id !== localId);
      return [...without, optimistic];
    });
    setTimeout(() => listRef.current?.scrollToOffset({ offset: 0, animated: true }), 50);
    setSending(true);
    try {
      const response = await api.post(`/conversations/${active.id}/messages`, { content, client_id: localId });
      unsent.current.delete(localId);
      if (activeIdRef.current === active.id) setMessages(prev => mergeMessages(prev.filter(m => m.id !== localId), [response.data]));
      applySent(active.id, response.data);
    } catch (e: any) {
      if (e?.response?.status === 403 && activeIdRef.current === active.id) {
        // A patient's doctor or coordinator changed while this was typed: the chat says who to write to now.
        if (user?.role === "patient" && !active.is_group) void refreshActiveRef.current(); else setError(e.response.data?.detail || "");
      }
      if (unsent.current.has(localId)) {
        const failed = { ...optimistic, pending: false, failed: true };
        unsent.current.set(localId, failed);
        if (activeIdRef.current === active.id) setMessages(prev => prev.map(m => m.id === localId ? failed : m));
      }
    } finally {
      setSending(false);
    }
  }, [active, applySent, user?.role, userId]);

  // A photo, a document or a voice message, for the chat it was chosen in, whatever is open when it arrives.
  const sendFile = async (asset: PickedAsset, type: "image" | "document" | "voice", chat: any, more: { duration?: number } = {}, key = `file-${Date.now()}-${Math.random().toString(36).slice(2, 7)}`) => {
    if (fileRef.current) return;
    const stop = new AbortController();
    fileRef.current = stop;
    setFileError(null);
    setFile({ chatId: chat.id, to: chat.title || chat.other_participant?.full_name || "another chat", name: type === "voice" ? "Voice message" : asset.name, sent: 0, total: 0 });
    try {
      const uploaded = await uploadFile(asset, { scopeType: "conversation", scopeId: chat.id },
        { signal: stop.signal, onProgress: (sent, total) => setFile((now) => now && { ...now, sent, total }) });
      const { data } = await api.post(`/conversations/${chat.id}/messages`, {
        content: "", type, client_id: key,
        attachment: { file_id: uploaded.id, name: uploaded.name, size: uploaded.size, content_type: uploaded.content_type, ...more },
      });
      if (activeIdRef.current === chat.id) {
        setMessages(prev => mergeMessages(prev, [data]));
        setTimeout(() => listRef.current?.scrollToOffset({ offset: 0, animated: true }), 50);
      }
      applySent(chat.id, data);
    } catch (e: any) {
      const words = whyNotSent(e, true);
      if (!words) return;                                    // cancelled
      if (activeIdRef.current !== chat.id) refused(`${type === "voice" ? "Your voice message" : asset.name} was not sent.`, { detail: words });
      setFileError({ chatId: chat.id, text: words, again: canTryAgain(e) ? () => void sendFileRef.current(asset, type, chat, more, key) : undefined });
    } finally {
      fileRef.current = null;
      setFile(null);
    }
  };
  const sendFileRef = useRef(sendFile);
  sendFileRef.current = sendFile;

  const pickAndSendImage = async (fromCamera: boolean) => {
    const chat = active;
    if (!chat || fileRef.current) return;
    const perm = fromCamera ? await ImagePicker.requestCameraPermissionsAsync() : await ImagePicker.requestMediaLibraryPermissionsAsync();
    if (!perm.granted) { refused(fromCamera ? "Camera access is required to take a photo." : "Photo library access is required."); return; }
    const result = fromCamera
      ? await ImagePicker.launchCameraAsync({ quality: 0.7 })
      : await ImagePicker.launchImageLibraryAsync({ quality: 0.7, mediaTypes: ["images"] });
    if (result.canceled || !result.assets?.length) return;
    const a = result.assets[0];
    await sendFile({ uri: a.uri, name: photoName(a.fileName, a.mimeType), mimeType: a.mimeType || "image/jpeg", size: a.fileSize, file: (a as any).file }, "image", chat);
  };

  const pickAndSendDocument = async () => {
    const chat = active;
    if (!chat || fileRef.current) return;
    const result = await DocumentPicker.getDocumentAsync({
      type: ["application/pdf", "application/vnd.openxmlformats-officedocument.wordprocessingml.document", "image/png", "image/jpeg"],
      copyToCacheDirectory: true,
    });
    if (result.canceled || !result.assets?.length) return;
    const a = result.assets[0];
    const name = a.name || "document";
    await sendFile({ uri: a.uri, name, mimeType: a.mimeType, file: (a as any).file, size: a.size }, /\.(png|jpe?g)$/i.test(name) ? "image" : "document", chat);
  };

  const startRecording = async () => {
    const chatId = active?.id;
    if (!chatId || recordChatRef.current || fileRef.current) return;
    recordChatRef.current = chatId;
    try {
      const status = await AudioModule.requestRecordingPermissionsAsync();
      if (!status.granted) {
        recordChatRef.current = null;
        refused("Microphone access is required to record a voice message.");
        return;
      }
      // An iPhone records only while the app has asked for it.
      await setAudioModeAsync({ allowsRecording: true, playsInSilentMode: true });
      await audioRecorder.prepareToRecordAsync();
      if (recordChatRef.current !== chatId) { await stopRecorder(); return; }     // they left the chat meanwhile
      audioRecorder.record();
    } catch {
      recordChatRef.current = null;
      await stopRecorder();
      refused("Couldn't record.", { detail: "The microphone did not start. Close other apps that use it and try again." });
      return;
    }
    setAttachMenuOpen(false); setEmojiRowOpen(false);
    recordStartRef.current = Date.now();
    setRecordingTime(0);
    if (recordTimerRef.current) clearInterval(recordTimerRef.current);
    recordTimerRef.current = setInterval(() => setRecordingTime(t => t + 1), 1000);
    setRecording(true);
  };

  /** Stops the microphone; the phone plays sound as usual again. Never fails: there may be nothing to stop. */
  const stopRecorder = async () => {
    try { await audioRecorder.stop(); } catch { /* it was not recording */ }
    try { await setAudioModeAsync({ allowsRecording: false, playsInSilentMode: true }); } catch { /* keep the sound as it is */ }
  };

  const stopAndSendRecording = async () => {
    const chat = active;
    const chatId = recordChatRef.current;      // the chat it was recorded for, whatever is open now
    recordChatRef.current = null;
    const durationSec = Math.round((Date.now() - recordStartRef.current) / 1000);
    setRecording(false);
    if (recordTimerRef.current) { clearInterval(recordTimerRef.current); recordTimerRef.current = null; }
    setRecordingTime(0);
    await stopRecorder();
    const uri = audioRecorder.uri;
    if (!uri || !chatId || chat?.id !== chatId || durationSec < 1) return;
    await sendFile({ uri, name: `voice-${Date.now()}.m4a`, mimeType: "audio/m4a" }, "voice", chat, { duration: durationSec });
  };

  const cancelRecording = async () => {
    recordChatRef.current = null;
    setRecording(false);
    if (recordTimerRef.current) { clearInterval(recordTimerRef.current); recordTimerRef.current = null; }
    setRecordingTime(0);
    await stopRecorder();
  };
  // Leaving the chat, for another one or another screen, throws the recording away: it is never sent to someone else.
  const dropRecording = useRef(cancelRecording);
  dropRecording.current = cancelRecording;
  useEffect(() => () => { if (recordChatRef.current) void dropRecording.current(); }, [activeId]);
  useFocusEffect(useCallback(() => () => { if (recordChatRef.current) void dropRecording.current(); }, []));

  const send = async () => {
    const content = text.trim();
    if (!content || !active || sending) return;
    setError("");
    setText("");
    await sendContent(content);
  };

  const onType = (v: string) => {
    setText(v);
    const ws = wsRef.current;
    if (v.trim() && ws && ws.readyState === WebSocket.OPEN && active && Date.now() - typingAt.current > 1800) {
      typingAt.current = Date.now();
      ws.send(JSON.stringify({ type: "typing", conversation_id: active.id }));
    }
  };

  // Per-user pin/mute via POST /conversations/{id}/flags (member-gated).
  const setFlags = async (c: any, flags: { pinned?: boolean; muted?: boolean; archived?: boolean }) => {
    setFlagBusy(true); setFlagError("");
    try {
      const r = await api.post(`/conversations/${c.id}/flags`, flags);
      animateNextLayout();
      setConvs(prev => prev.map(x => x.id === c.id ? { ...x, pinned: r.data.pinned, muted: r.data.muted, archived: r.data.archived } : x));
      setDetails((prev: any) => prev && prev.id === c.id ? { ...prev, pinned: r.data.pinned, muted: r.data.muted, archived: r.data.archived } : prev);
    } catch (e: any) {
      const over = goneChat(e);
      setFlagError(over ? `${over.title}.` : "We could not change this. Check your internet and try again.");
    } finally { setFlagBusy(false); }
  };

  const markAllRead = async () => {
    const unread = convs.filter(c => (c.unread_count || 0) > 0);
    setInboxMenuOpen(false);
    if (!unread.length) return;
    setConvs(prev => prev.map(c => ({ ...c, unread_count: 0 })));
    try {
      await Promise.all(unread.map(c => api.post(`/conversations/${c.id}/read`)));
    } catch {
      setError("Couldn't mark every conversation as read. Try again.");
      loadDirectory(true);
    }
  };

  const toList = () => { activeIdRef.current = undefined; threadVersion.current += 1; setThreadSearch(null); setAttachMenuOpen(false); setEmojiRowOpen(false); setActive(null); };
  // The phone's Back closes what is open in the chat first, then goes to the list of chats, as the arrow does.
  const goBack = useRef(toList);
  goBack.current = () => {
    if (attachMenuOpen) setAttachMenuOpen(false);
    else if (emojiRowOpen) setEmojiRowOpen(false);
    else if (threadSearch !== null) setThreadSearch(null);
    else toList();
  };
  useFocusEffect(useCallback(() => {
    if (!activeId) return;
    const listener = BackHandler.addEventListener("hardwareBackPress", () => { goBack.current(); return true; });
    return () => listener.remove();
  }, [activeId]));

  const isPatient = user?.role === "patient";
  const isSponsorLike = user?.role === "sponsor" || user?.role === "cro";
  const isClinical = user?.role === "pi"
    || user?.role === "crc"
    || user?.role === "smo"
    || user?.role === "site";
  const clinicalNavRole = user?.role === "crc"
    ? "crc"
    : user?.role === "site"
      ? "site"
      : user?.role === "smo"
        ? "smo"
        : "pi";
  const inboxRole = (roleName(user) || "Secure inbox").toUpperCase();
  const inboxEyebrow = user?.organization
    ? `${inboxRole} · ${user.organization.toUpperCase()}`
    : inboxRole;

  const unarchivedConvs = convs.filter(c => !c.archived);
  const archivedConvs = convs.filter(c => c.archived);
  const unreadTotal = unarchivedConvs.reduce((sum, c) => sum + (c.unread_count || 0), 0);
  const visibleConvs = (filter === "archived" ? archivedConvs : unarchivedConvs)
    .filter(c => filter === "all" || filter === "archived" ? true : filter === "unread" ? (c.unread_count || 0) > 0 : !!c.is_group)
    .filter(c => !inboxSearch.trim() || `${c.title || c.other_participant?.full_name || ""} ${c.last_message || ""}`.toLowerCase().includes(inboxSearch.trim().toLowerCase()))
    .sort((a, b) => Number(!!b.pinned) - Number(!!a.pinned) || Date.parse(b.updated_at) - Date.parse(a.updated_at));

  const connectionBanner = connection === "offline" ? (
    <View testID="chat-connection-banner" style={s.offlineBanner} accessibilityLiveRegion="polite">
      <WifiOff size={13} color={colors.warning} />
      <Small color={colors.warning} style={{ flex: 1, fontSize: 12 }}>
        You&apos;re offline — reconnecting… New messages will sync automatically.
      </Small>
    </View>
  ) : null;

  // ── New chat ──
  if (!active && composeOpen) {
    return (
      <NewChat
        role={user?.role}
        onClose={() => { setComposeOpen(false); void loadDirectory(true); }}
        onPerson={(id) => {
          setComposeOpen(false);
          startWith(id).catch((e: any) => setError(e?.response?.data?.detail || "Couldn't start this conversation."));
        }}
        onGroup={async (made) => {
          const { data } = await api.get("/conversations", { params: { limit: PAGE_SIZE } }).catch(() => ({ data: [] as any[] }));
          if (data.length) setConvs(data);
          setComposeOpen(false);
          await openConv(data.find((row: any) => row.id === made.id) || made);
        }}
      />
    );
  }

  // ── Conversation list view ──
  if (!active) {
    return (
      <SafeAreaView style={{ flex: 1, backgroundColor: colors.background }} edges={["top"]}>
        <StatusBar barStyle="light-content" backgroundColor={colors.primaryDeep} />
        <View style={s.header}>
          <View style={{ flex: 1 }}>
            <Eyebrow color={colors.primaryFg + "A3"} numberOfLines={1}>{inboxEyebrow}</Eyebrow>
            <H1 color={colors.primaryFg} style={{ fontSize: 20 }}>Messages</H1>
          </View>
          <OfflineSign size={32} />
          <Pressable testID="chat-compose" onPress={() => setComposeOpen(true)} hitSlop={10} style={s.headerIconBtn} accessibilityLabel="New message">
            <SquarePen size={20} color={colors.primaryFg} />
          </Pressable>
          <Pressable testID="chat-menu" onPress={() => setInboxMenuOpen(true)} hitSlop={10} style={s.headerIconBtn} accessibilityLabel="More options">
            <MoreVertical size={20} color={colors.primaryFg} />
          </Pressable>
        </View>
        {connectionBanner}
        <MessageAnchor />
        {!loading && !loadError && (
          <View style={s.inboxSearch}>
            <Search size={18} color={colors.mutedFg} />
            <TextInput value={inboxSearch} onChangeText={setInboxSearch} placeholder="Search conversations"
              placeholderTextColor={colors.mutedFg} style={s.inboxSearchInput} accessibilityLabel="Search conversations" />
            {!!inboxSearch && <Pressable hitSlop={10} onPress={() => setInboxSearch("")} accessibilityLabel="Clear search"><X size={18} color={colors.mutedFg} /></Pressable>}
          </View>
        )}
        {!loading && !loadError && (
          <View style={s.filterRow}>
            {([
              { key: "all", label: "All", count: 0 },
              { key: "unread", label: "Unread", count: unreadTotal },
              { key: "groups", label: "Groups", count: 0 },
            ] as { key: "all" | "unread" | "groups"; label: string; count: number }[]).map(f => {
              const on = filter === f.key;
              return (
                <Pressable key={f.key} testID={`chat-filter-${f.key}`} onPress={() => { animateNextLayout(); setFilter(f.key); }} style={[s.filterChip, on && s.filterChipOn]}>
                  <Small color={on ? colors.primaryFg : colors.mutedFg} style={on ? { fontFamily: fonts.medium } : undefined}>
                    {f.label}{f.count ? ` ${f.count}` : ""}
                  </Small>
                </Pressable>
              );
            })}
          </View>
        )}
        {!loading && !loadError && (
          <Pressable testID="chat-filter-archived" onPress={() => { animateNextLayout(); setFilter(filter === "archived" ? "all" : "archived"); }} style={s.archivedRow}>
            <Archive size={17} color={colors.primary} />
            <Body weight={filter === "archived" ? "700" : "400"} style={{ flex: 1, marginLeft: 12, fontSize: 12.5 }} color={filter === "archived" ? colors.primary : colors.foreground}>Archived</Body>
            <Small color={colors.mutedFg} style={{ fontSize: 10.5 }}>{archivedConvs.length}</Small>
          </Pressable>
        )}
        {loading ? (
          <View style={{ flex: 1, alignItems: "center", justifyContent: "center", gap: 10 }}>
            <ActivityIndicator color={colors.primary} />
            <Small color={colors.mutedFg}>Loading your messages…</Small>
          </View>
        ) : loadError ? (
          <View style={{ padding: spacing.md }}>
            <Card>
              <View style={{ flexDirection: "row", alignItems: "center", gap: 10 }}>
                <AlertTriangle size={18} color={colors.destructive} />
                <Body weight="600" style={{ flex: 1 }}>{loadError}</Body>
              </View>
              <Pressable testID="chat-retry" onPress={() => loadDirectory()} style={s.retryBtn}>
                <RefreshCcw size={14} color={colors.primary} />
                <Small weight="700" color={colors.primary}>Retry</Small>
              </Pressable>
            </Card>
          </View>
        ) : (
        <FlatList
          data={visibleConvs}
          keyExtractor={c => c.id}
          contentContainerStyle={{ paddingBottom: isPatient || isSponsorLike || isClinical ? 120 : spacing.xxl }}
          keyboardShouldPersistTaps="handled"
          refreshing={false}
          onRefresh={() => loadDirectory()}
          ListHeaderComponent={error ? <Small color={colors.destructive} style={{ margin: spacing.md }}>{error}</Small> : null}
          ListFooterComponent={hasMoreInbox ? (
            <Pressable onPress={loadMoreInbox} style={[s.retryBtn, { marginHorizontal: spacing.md }]} accessibilityRole="button">
              <Small color={colors.primary} weight="700">{inboxPageError ? "Retry loading chats" : "Load more chats"}</Small>
            </Pressable>
          ) : null}
          ListEmptyComponent={<View style={s.emptyInbox}><Small color={colors.mutedFg}>No chats found</Small></View>}
          renderItem={({ item: c }) => {
            const other = c.other_participant;
            const name = c.title || other?.full_name || "Conversation";
            const isSupport = !c.is_group && other?.role === "admin";
            const lastFromSelf = !!c.last_sender_id && c.last_sender_id === userId;
            const lastSenderName = !lastFromSelf && c.is_group && c.last_sender_id
              ? stripTitle(((c.participants || []).find((p: any) => p.id === c.last_sender_id)?.full_name) || "")
              : "";
            const prefix = lastFromSelf ? "You: " : lastSenderName ? `${lastSenderName}: ` : "";
            const isUnread = (c.unread_count || 0) > 0;
            const timestamp = formatRowTimestamp(c.updated_at);
            const theme = isSupport ? SUPPORT_AVATAR_THEME : avatarTheme(c.id);
            return (
              <Pressable key={c.id} testID={`conv-${c.id}`} onPress={() => openConv(c)} onLongPress={() => { setFlagError(""); setDetails(c); }} style={[s.convRow, isUnread && { backgroundColor: colors.primary + "09" }]}>
                <View style={[s.listAvatar, { backgroundColor: theme.bg, borderColor: theme.ring }]}>
                  {c.is_group
                    ? <Users size={22} color={theme.fg} />
                    : isSupport
                      ? <ShieldCheck size={22} color={theme.fg} />
                      : <Body weight="700" color={theme.fg}>{other?.avatar_initials || "?"}</Body>}
                </View>
                <View style={s.convRowContent}>
                  <View style={{ flexDirection: "row", alignItems: "baseline", gap: 8 }}>
                    <Body weight={isUnread ? "700" : "600"} style={{ flex: 1, fontSize: 15 }} numberOfLines={1}>{name}</Body>
                    {timestamp ? <Small color={isUnread ? colors.primary : colors.mutedFg} style={{ fontSize: 9.5, fontFamily: isUnread ? fonts.bold : fonts.regular }}>{timestamp}</Small> : null}
                  </View>
                  <View style={{ flexDirection: "row", alignItems: "center", gap: 8, marginTop: 4 }}>
                    <View style={{ flexDirection: "row", alignItems: "center", gap: 4, flex: 1, minWidth: 0 }}>
                      {lastFromSelf && !!c.last_message && <CheckCheck size={12} color={c.last_read ? colors.accent : colors.mutedFg + "99"} />}
                      <Small numberOfLines={1} color={isUnread ? colors.foreground + "BF" : colors.mutedFg} style={{ flexShrink: 1, fontSize: 12, fontFamily: isUnread ? fonts.medium : fonts.regular }}>
                        {prefix ? <Small color={colors.foreground + "A6"} style={{ fontFamily: fonts.medium }}>{prefix}</Small> : null}
                        {c.last_message || "Start chatting"}
                      </Small>
                    </View>
                    <View style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>
                      {c.pinned ? <Pin size={11} color={colors.mutedFg + "99"} style={{ transform: [{ rotate: "-45deg" }] }} /> : null}
                      {c.muted ? <BellOff size={11} color={colors.mutedFg} /> : null}
                      {c.unread_count > 0 && (
                        <View style={[s.badge, c.muted && { backgroundColor: colors.mutedFg }]}>
                          <Small color={colors.primaryFg} style={{ fontSize: 8.5, fontFamily: fonts.bold }}>{c.unread_count}</Small>
                        </View>
                      )}
                    </View>
                  </View>
                </View>
              </Pressable>
            );
          }}
        />
        )}

        {/* Inbox overflow menu (kebab in the header) */}
        <Modal visible={inboxMenuOpen} transparent animationType="fade" onRequestClose={() => setInboxMenuOpen(false)}>
          <Pressable style={s.menuOverlay} onPress={() => setInboxMenuOpen(false)}>
            <View style={s.menuCard}>
              <Pressable
                testID="chat-menu-mark-read"
                onPress={markAllRead}
                style={s.menuRow}
              >
                <Body weight="600">Mark all as read</Body>
              </Pressable>
              <Pressable
                testID="chat-menu-notifications"
                onPress={() => {
                  setInboxMenuOpen(false);
                  // Chat pushes follow the person's notification settings (push on/off): open them.
                  if (isPatient) router.push({ pathname: "/(app)/patient/profile", params: { section: "notification-prefs" } });
                  else router.push("/(app)/clinical/profile/notifications");
                }}
                style={[s.menuRow, { borderTopWidth: 1, borderTopColor: colors.border }]}
              >
                <Body weight="600">Notification settings</Body>
              </Pressable>
              <Pressable
                testID="chat-menu-archived"
                onPress={() => { setInboxMenuOpen(false); animateNextLayout(); setFilter(filter === "archived" ? "all" : "archived"); }}
                style={[s.menuRow, { borderTopWidth: 1, borderTopColor: colors.border }]}
              >
                <Body weight="600">Archived chats</Body>
              </Pressable>
            </View>
          </Pressable>
        </Modal>

        {/* Conversation / group details + pin/mute (long-press a conversation) */}
        <Modal visible={!!details} transparent animationType="slide" onRequestClose={() => setDetails(null)}>
          <View style={s.modalOverlay}>
            <Pressable style={{ flex: 1 }} onPress={() => setDetails(null)} />
            {details && (
              <View style={s.modalSheet}>
                <View style={{ flexDirection: "row", alignItems: "center", marginBottom: spacing.sm }}>
                  <Body weight="700" style={{ flex: 1 }}>{details.title || details.other_participant?.full_name || "Conversation"}</Body>
                  <Pressable onPress={() => setDetails(null)} hitSlop={10}><X size={18} color={colors.mutedFg} /></Pressable>
                </View>
                {details.is_group ? (
                  <>
                    <Eyebrow style={{ marginBottom: 6 }}>{(details.participants || []).length} members</Eyebrow>
                    <ScrollView style={{ maxHeight: 260 }}>
                      {(details.participants || []).map((p: any) => (
                        <View key={p.id} style={{ flexDirection: "row", alignItems: "center", paddingVertical: 8, gap: 10 }}>
                          <View style={[s.avatar, { width: 34, height: 34, borderRadius: 17 }]}><Small weight="700" color={colors.primary}>{p.avatar_initials || "?"}</Small></View>
                          <View style={{ flex: 1, minWidth: 0 }}>
                            <Body weight="600" numberOfLines={1}>{p.full_name}{p.id === userId ? " (you)" : ""}</Body>
                            <Small numberOfLines={1}>{roleLine(p)}</Small>
                          </View>
                          {p.is_online && <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: colors.success }} />}
                        </View>
                      ))}
                    </ScrollView>
                  </>
                ) : details.other_participant ? (
                  <Small style={{ marginBottom: 4 }}>
                    {roleLine(details.other_participant)}
                  </Small>
                ) : null}
                <View style={{ flexDirection: "row", gap: 10, marginTop: spacing.md }}>
                  <Pressable
                    testID="conv-pin-toggle"
                    disabled={flagBusy}
                    onPress={() => setFlags(details, { pinned: !details.pinned })}
                    style={[s.flagBtn, details.pinned && s.flagBtnOn]}
                  >
                    <Pin size={14} color={details.pinned ? colors.primaryFg : colors.primary} />
                    <Small weight="700" color={details.pinned ? colors.primaryFg : colors.primary}>{details.pinned ? "Unpin" : "Pin"}</Small>
                  </Pressable>
                  <Pressable
                    testID="conv-mute-toggle"
                    disabled={flagBusy}
                    onPress={() => setFlags(details, { muted: !details.muted })}
                    style={[s.flagBtn, details.muted && s.flagBtnOn]}
                  >
                    <BellOff size={14} color={details.muted ? colors.primaryFg : colors.primary} />
                    <Small weight="700" color={details.muted ? colors.primaryFg : colors.primary}>{details.muted ? "Unmute" : "Mute"}</Small>
                  </Pressable>
                </View>
                <Pressable
                  testID="conv-archive-toggle"
                  disabled={flagBusy}
                  onPress={() => setFlags(details, { archived: !details.archived })}
                  style={[s.flagBtn, { marginTop: 10 }, details.archived && s.flagBtnOn]}
                >
                  <Archive size={14} color={details.archived ? colors.primaryFg : colors.primary} />
                  <Small weight="700" color={details.archived ? colors.primaryFg : colors.primary}>{details.archived ? "Unarchive" : "Archive"}</Small>
                </Pressable>
                {!!flagError && <View testID="conv-flag-error" style={[s.redBox, { marginTop: 12 }]}><Small color={colors.destructive}>{flagError}</Small></View>}
                <Pressable onPress={() => { const c = details; setDetails(null); openConv(c); }} style={[s.flagBtn, { marginTop: 10, borderColor: colors.border }]}>
                  <Small weight="700" color={colors.foreground}>Open conversation</Small>
                </Pressable>
              </View>
            )}
          </View>
        </Modal>

        {/* Role tab bar — inbox only; threads hide it, matching the reference. */}
        {isPatient && <PatientBottomNav active="messages" />}
        {isSponsorLike && <SponsorBottomNav active="chat" unreadMessages={unreadTotal} />}
        {isClinical && (
          <PiBottomNav
            active="messages"
            calendarRole={clinicalNavRole}
            role={clinicalNavRole}
          />
        )}
        {gone && <GoneChatCard chat={gone} onClose={() => setGone(null)} />}
      </SafeAreaView>
    );
  }

  // ── Active conversation view ──
  const other = active.other_participant;
  // What was typed for somebody who no longer looks after the patient goes along to the new chat, where it is sent by hand.
  const failedHere = () => [...unsent.current.values()].filter((m) => m.conversation_id === active.id && m.failed && !m.attachment);
  const unsentText = () => [...failedHere().map((m) => m.content), text.trim()].filter(Boolean).join("\n");
  const writeTo = async (next: NonNullable<ClosedFor["next"]>) => {
    const typed = unsentText(), sentBefore = failedHere();
    setSending(true); setError("");
    try {
      await startWith(next.id);
      sentBefore.forEach((m) => unsent.current.delete(m.id));
      setText(typed);
    } catch (e: any) { setError(e?.response?.data?.detail || "Couldn't open that chat. Check your internet and try again."); }
    finally { setSending(false); }
  };
  const memberCount = (active.participants || []).length;
  const onlineCount = (active.participants || []).filter((p: any) => p.is_online).length;
  const isThreadSupport = !active.is_group && other?.role === "admin";
  const joinedNames = active.is_group
    ? (active.participants || []).map((p: any) => (p.id === userId ? "You" : stripTitle(p.full_name || ""))).join(", ")
    : "";
  const groupSubline = joinedNames && joinedNames.length <= 60 ? joinedNames : `${memberCount} ${memberCount === 1 ? "member" : "members"}`;
  const subline = connection === "offline"
    ? "reconnecting…"
    : typing
      ? "typing…"
      : active.is_group
        ? `${groupSubline}${onlineCount ? ` · ${onlineCount} online` : ""}`
        : roleName(other) || "Direct message";
  const searchWords = threadSearch?.trim().toLowerCase() || "";
  const shownMessages = searchWords
    ? messages.filter((m) => `${previewFor(m)} ${m?.sender_name || ""}`.toLowerCase().includes(searchWords))
    : messages;
  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: colors.background }} edges={["top", "bottom"]}>
      <Modal visible={!!photo} onRequestClose={() => setPhoto(null)} animationType="fade">
        <SafeAreaView style={{ flex: 1, backgroundColor: colors.primaryDeep }}>
          <View style={s.header}>
            <Pressable onPress={() => setPhoto(null)} style={s.headerIconBtn} accessibilityLabel="Close photo">
              <X size={24} color={colors.primaryFg} />
            </Pressable>
            <Body color={colors.primaryFg} numberOfLines={1} style={{ marginLeft: 12, flex: 1 }}>{photo?.name}</Body>
          </View>
          {photo?.uri ? <Image source={{ uri: photo.uri }} resizeMode="contain" style={{ flex: 1 }} />
            : <ActivityIndicator color={colors.primaryFg} style={{ flex: 1 }} />}
        </SafeAreaView>
      </Modal>
      <StatusBar barStyle="light-content" backgroundColor={colors.primaryDeep} />
      <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : "height"} style={{ flex: 1 }}>
        <View style={s.header}>
          <Pressable testID="chat-back" onPress={toList} hitSlop={12}><ChevronLeft size={24} color={colors.primaryFg} /></Pressable>
          <Pressable testID="chat-header-info" onPress={() => router.push({ pathname: "/(app)/conversation/[id]", params: { id: active.id } })} style={{ flexDirection: "row", alignItems: "center", flex: 1 }}>
            <View style={s.threadAvatar}>
              {active.is_group
                ? <Users size={20} color={colors.primaryFg} />
                : isThreadSupport
                  ? <ShieldCheck size={20} color={colors.primaryFg} />
                  : <Body weight="700" color={colors.primaryFg}>{other?.avatar_initials || "?"}</Body>}
            </View>
            <View style={{ flex: 1, marginLeft: 12 }}>
              <Body weight="600" color={colors.primaryFg} numberOfLines={1}>{active.title || other?.full_name || "Conversation"}</Body>
              <Small color={colors.primaryFg + "B3"} numberOfLines={1} style={{ fontSize: 12 }}>{subline}</Small>
            </View>
          </Pressable>
          <Pressable testID="chat-thread-menu" onPress={() => setThreadMenuOpen(true)} hitSlop={10} style={{ marginLeft: 8 }}>
            <MoreVertical size={20} color={colors.primaryFg} />
          </Pressable>
        </View>
        {connectionBanner}
        <MessageAnchor />
        {threadSearch !== null && (
          <View style={[s.inboxSearch, { marginBottom: 8 }]}>
            <Search size={18} color={colors.mutedFg} />
            <TextInput testID="chat-thread-search" value={threadSearch} onChangeText={setThreadSearch} autoFocus
              placeholder="Search in this conversation" placeholderTextColor={colors.mutedFg}
              style={s.inboxSearchInput} accessibilityLabel="Search in this conversation" />
            <Pressable hitSlop={10} onPress={() => setThreadSearch(null)} accessibilityLabel="Close search"><X size={18} color={colors.mutedFg} /></Pressable>
          </View>
        )}

        <FlatList
          key={active.id}
          ref={listRef}
          inverted
          data={[...shownMessages].reverse()}
          keyExtractor={(m) => m.id}
          style={{ backgroundColor: colors.surface }}
          contentContainerStyle={{ padding: spacing.md, gap: 8 }}
          maintainVisibleContentPosition={{ minIndexForVisible: 0, autoscrollToTopThreshold: 60 }}
          ListFooterComponent={hasOlder ? (
            <Pressable onPress={loadOlder} disabled={olderLoading} style={s.historyButton} accessibilityRole="button">
              {olderLoading ? <ActivityIndicator color={colors.primary} /> : <Small color={colors.primary} weight="700">{olderError ? "Retry loading messages" : "Load earlier messages"}</Small>}
            </Pressable>
          ) : null}
          ListEmptyComponent={threadError ? null : threadLoading ? (
            showThreadSpinner ? <ActivityIndicator color={colors.primary} accessibilityLabel="Loading messages" /> : null
          ) : (
            <View style={{ alignItems: "center", paddingTop: spacing.xl }}>
              <Small color={colors.mutedFg}>{threadSearch?.trim() ? "No loaded message matches. Load earlier messages to search further back." : "No messages yet — say hello."}</Small>
            </View>
          )}
          renderItem={({ item, index }) => {
            const older = shownMessages[shownMessages.length - index - 2];
            const showDay = !older || new Date(older.created_at).toDateString() !== new Date(item.created_at).toDateString();
            const mine = item.sender_id === user?.id;
            const senderName = active.is_group && !mine
              ? (active.participants || []).find((p: any) => p.id === item.sender_id)?.full_name
              : null;
            const recipients = (active.participant_ids || []).filter((id: string) => id !== userId);
            const isRead = mine && recipients.length > 0 && recipients.every((id: string) => item.read_by?.[id]);
            const bubble = (
              <View style={[s.bubble, mine ? s.bubbleMine : s.bubbleOther, item.failed && s.bubbleFailed]}>
                {senderName ? <Small style={{ marginBottom: 2, fontFamily: fonts.bold, fontSize: 12 }} color={senderColor(senderName)}>{senderName}</Small> : null}
                {item.attachment ? (
                  item.type === "voice" ? (
                    <VoiceBubble fileId={item.attachment.file_id} duration={item.attachment.duration} mine={mine} />
                  ) : item.type === "image" ? (
                    <Pressable
                      testID={`attachment-${item.id}`}
                      onPress={() => setPhoto({ id: item.attachment.file_id, name: item.attachment.name })}
                      style={[s.imageBox, { backgroundColor: mine ? colors.overlay10 : colors.surface }]}
                    >
                      <CameraIcon size={32} color={mine ? colors.primaryFg + "99" : colors.mutedFg + "B3"} />
                      <Small color={mine ? colors.primaryFg + "B3" : colors.mutedFg} style={{ fontSize: 12 }} numberOfLines={1}>{item.attachment.name}</Small>
                    </Pressable>
                  ) : (
                    <Pressable
                      testID={`attachment-${item.id}`}
                      onPress={() => downloadFile({ id: item.attachment.file_id, name: item.attachment.name, content_type: item.attachment.content_type }).catch((e) => refused("Couldn't open this file.", { detail: whyNotOpened(e) }))}
                      style={[s.docBox, { backgroundColor: mine ? colors.overlay20 : colors.surface }]}
                    >
                      <FileText size={28} color={mine ? colors.primaryFg + "CC" : colors.destructive} />
                      <View style={{ minWidth: 0, flexShrink: 1 }}>
                        <Small numberOfLines={1} color={mine ? colors.primaryFg : colors.foreground} style={{ fontSize: 12, fontFamily: fonts.semibold }}>{item.attachment.name}</Small>
                        {item.attachment.size ? (
                          <Small color={mine ? colors.primaryFg + "99" : colors.mutedFg} style={{ fontSize: 10 }}>{formatSize(item.attachment.size)} · Tap to open</Small>
                        ) : null}
                      </View>
                    </Pressable>
                  )
                ) : (
                  <Body color={mine ? colors.primaryFg : colors.foreground}>{item.content}</Body>
                )}
                <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "flex-end", gap: 4, marginTop: 3 }}>
                  <Small color={mine ? colors.primaryFg + "B3" : colors.mutedFg + "B3"} style={{ fontSize: 10 }}>
                    {item.pending
                      ? "Sending…"
                      : item.failed
                        ? "Not sent"
                        : new Date(item.created_at).toLocaleTimeString([], { hour: "numeric", minute: "2-digit" })}
                  </Small>
                  {mine && !item.pending && !item.failed && (
                    isRead
                      ? <CheckCheck size={13} color={colors.primaryFg} />
                      : <Check size={13} color={colors.primaryFg + "B3"} />
                  )}
                </View>
              </View>
            );
            if (!item.failed && !showDay) return bubble;
            return (
              <View style={{ gap: 8 }}>
                {showDay && <Small style={s.historyButton} color={colors.mutedFg}>{dayLabel(item.created_at)}</Small>}
                {!item.failed ? bubble : (
              <Pressable
                testID={`retry-msg-${item.id}`}
                onPress={() => sendContent(item.content, item.id)}
                onLongPress={() => {
                  unsent.current.delete(item.id);
                  setMessages(prev => prev.filter(m => m.id !== item.id));
                }}
              >
                {bubble}
                <Small color={colors.destructive} style={{ alignSelf: "flex-end", marginTop: 2, fontSize: 10 }}>
                  Tap to retry · long-press to discard
                </Small>
              </Pressable>
                )}
              </View>
            );
          }}
        />
        {threadError ? (
          <View style={s.threadError}>
            <AlertTriangle size={16} color={colors.destructive} />
            <Small style={{ flex: 1 }} color={colors.destructive}>{threadError}</Small>
            <Pressable testID="thread-retry" onPress={() => openConv(active)} accessibilityRole="button" hitSlop={8}>
              <Small weight="700" color={colors.primary}>Retry</Small>
            </Pressable>
          </View>
        ) : null}

        {emojiRowOpen && (
          <View style={s.emojiRow}>
            {QUICK_EMOJI.map((e) => (
              <Pressable key={e} testID={`emoji-${e}`} onPress={() => setText((t) => t + e)} style={{ padding: 6 }}>
                <Body style={{ fontSize: 22 }}>{e}</Body>
              </Pressable>
            ))}
          </View>
        )}
        {recording && (
          <View style={s.recordingBar}>
            <View style={{ flexDirection: "row", alignItems: "center", gap: 12 }}>
              <View style={{ width: 12, height: 12, borderRadius: 6, backgroundColor: colors.destructive }} />
              <Small color={colors.destructive} style={{ fontFamily: fonts.mono, fontSize: 13 }}>Recording… {fmtDuration(recordingTime)}</Small>
            </View>
            <View style={{ flexDirection: "row", alignItems: "center", gap: 18 }}>
              <Pressable testID="chat-recording-cancel" onPress={cancelRecording} hitSlop={10}>
                <Small color={colors.mutedFg} style={{ fontFamily: fonts.bold, fontSize: 13 }}>Cancel</Small>
              </Pressable>
              <Pressable testID="chat-recording-stop" onPress={stopAndSendRecording} hitSlop={10} style={s.recordingSend}>
                <Send size={15} color={colors.primaryFg} />
                <Small color={colors.primaryFg} style={{ fontFamily: fonts.bold, fontSize: 13 }}>Send</Small>
              </Pressable>
            </View>
          </View>
        )}
        {attachMenuOpen && !recording && (
          <View style={s.attachRow}>
            <Pressable testID="attach-document" onPress={() => { setAttachMenuOpen(false); void pickAndSendDocument(); }} style={s.attachOption}>
              <View style={[s.attachCircle, { backgroundColor: colors.destructive + "1A" }]}><FileText size={20} color={colors.destructive} /></View>
              <Small color={colors.mutedFg} style={{ fontSize: 11 }}>Document</Small>
            </Pressable>
            <Pressable testID="attach-photo" onPress={() => { setAttachMenuOpen(false); pickAndSendImage(false); }} style={s.attachOption}>
              <View style={[s.attachCircle, { backgroundColor: colors.violet + "1F" }]}><ImageIcon size={20} color={colors.violet} /></View>
              <Small color={colors.mutedFg} style={{ fontSize: 11 }}>Gallery</Small>
            </Pressable>
            <Pressable testID="attach-camera" onPress={() => { setAttachMenuOpen(false); pickAndSendImage(true); }} style={s.attachOption}>
              <View style={[s.attachCircle, { backgroundColor: colors.info + "1F" }]}><CameraIcon size={20} color={colors.info} /></View>
              <Small color={colors.mutedFg} style={{ fontSize: 11 }}>Camera</Small>
            </Pressable>
          </View>
        )}
        <Modal visible={threadMenuOpen} transparent animationType="fade" onRequestClose={() => setThreadMenuOpen(false)}>
          <Pressable style={s.menuOverlay} onPress={() => setThreadMenuOpen(false)}>
            <View style={s.menuCard}>
              <Pressable
                testID="chat-thread-menu-info"
                onPress={() => { setThreadMenuOpen(false); router.push({ pathname: "/(app)/conversation/[id]", params: { id: active.id } }); }}
                style={s.menuRow}
              >
                <Body weight="600">View channel info</Body>
              </Pressable>
              <Pressable
                testID="chat-thread-menu-search"
                onPress={() => { setThreadMenuOpen(false); setThreadSearch(""); }}
                style={[s.menuRow, { borderTopWidth: 1, borderTopColor: colors.border }]}
              >
                <Body weight="600">Search in conversation</Body>
              </Pressable>
            </View>
          </Pressable>
        </Modal>

        {file && !active.closed && (
          <View testID="chat-file-row" style={s.fileRow}>
            <FileText size={18} color={colors.primary} />
            <View style={{ flex: 1, minWidth: 0 }}>
              <Small color={colors.foreground} numberOfLines={1} style={{ fontFamily: fonts.semibold }}>{file.name}{file.chatId === active.id ? "" : ` · to ${file.to}`}</Small>
              <View style={s.fileTrack}><View style={[s.fileFill, { width: `${file.total ? Math.min(100, Math.round(file.sent / file.total * 100)) : 0}%` }]} /></View>
            </View>
            <Small testID="chat-file-far">{file.total && file.sent >= file.total ? "Almost done" : howFar(file.sent, file.total) || "Sending…"}</Small>
            <Pressable testID="chat-file-cancel" accessibilityRole="button" onPress={() => fileRef.current?.abort()} hitSlop={10}>
              <Small color={colors.primary} weight="700">Cancel</Small>
            </Pressable>
          </View>
        )}
        {fileError && fileError.chatId === active.id && !active.closed && (
          <View testID="chat-file-error" accessibilityLiveRegion="polite" style={[s.redBox, s.fileErrorBox]}>
            <Small color={colors.destructive} style={{ flex: 1 }}>{fileError.text}</Small>
            {fileError.again && <Pressable testID="chat-file-again" accessibilityRole="button" onPress={fileError.again} hitSlop={10}><Small color={colors.primary} weight="700">Try again</Small></Pressable>}
            <Pressable testID="chat-file-error-close" accessibilityRole="button" accessibilityLabel="Close" onPress={() => setFileError(null)} hitSlop={10}><X size={16} color={colors.destructive} /></Pressable>
          </View>
        )}
        {active.closed ? <ClosedChat closed={active.closed} busy={sending} error={error} typed={unsentText()} onWrite={writeTo} /> : <View style={s.inputBar}>
          {error ? <Small color={colors.destructive} style={s.inputError}>{error}</Small> : null}
          <View style={s.inputPill}>
            <Pressable testID="chat-emoji-toggle" onPress={() => { setAttachMenuOpen(false); setEmojiRowOpen((v) => !v); }} hitSlop={8}>
              <Smile size={20} color={colors.mutedFg} />
            </Pressable>
            <TextInput testID="chat-input" placeholder="Message" placeholderTextColor={colors.mutedFg + "99"} value={text} onChangeText={onType} style={s.textInput} maxLength={5000} accessibilityLabel="Message" multiline />
            <Pressable testID="chat-attach-toggle" accessibilityLabel="Attach a file" disabled={!!file || recording} style={(!!file || recording) && { opacity: 0.4 }} onPress={() => { setEmojiRowOpen(false); setAttachMenuOpen((v) => !v); }} hitSlop={8}>
              <Paperclip size={20} color={colors.mutedFg} />
            </Pressable>
            {!text.trim() && (
              <Pressable testID="chat-camera" accessibilityLabel="Take a photo" disabled={!!file || recording} style={(!!file || recording) && { opacity: 0.4 }} onPress={() => pickAndSendImage(true)} hitSlop={8}>
                <CameraIcon size={20} color={colors.mutedFg} />
              </Pressable>
            )}
          </View>
          {text.trim() ? (
            <Pressable testID="chat-send" onPress={send} disabled={sending} style={[s.sendBtn, sending && { opacity: 0.5 }]}>
              {sending ? <ActivityIndicator size="small" color={colors.primaryFg} /> : <Send size={20} color={colors.primaryFg} />}
            </Pressable>
          ) : (
            <Pressable
              testID="chat-mic"
              accessibilityRole="button"
              accessibilityLabel={recording ? "Stop and send voice message" : "Record a voice message"}
              onPress={recording ? stopAndSendRecording : startRecording}
              disabled={!!file}
              style={[s.sendBtn, recording && { backgroundColor: colors.destructive }, !!file && { opacity: 0.5 }]}
            >
              {recording ? <Square size={16} color={colors.primaryFg} fill={colors.primaryFg} /> : <Mic size={20} color={colors.primaryFg} />}
            </Pressable>
          )}
        </View>}
      </KeyboardAvoidingView>
    </SafeAreaView>
  );
}

const s = StyleSheet.create({
  header: { minHeight: 74, flexDirection: "row", alignItems: "center", paddingHorizontal: 14, paddingVertical: 9, backgroundColor: colors.primaryDeep },
  headerIconBtn: { width: 32, height: 32, alignItems: "center", justifyContent: "center", marginLeft: 2 },
  avatar: { width: 44, height: 44, borderRadius: 22, backgroundColor: colors.secondary, alignItems: "center", justifyContent: "center" },
  listAvatar: { width: 46, height: 46, borderRadius: 23, borderWidth: 1, alignItems: "center", justifyContent: "center" },
  threadAvatar: { width: 40, height: 40, borderRadius: 20, marginLeft: 12, backgroundColor: colors.overlay20, borderWidth: 1, borderColor: colors.overlay25, alignItems: "center", justifyContent: "center" },
  badge: { minWidth: 18, height: 18, paddingHorizontal: 5, borderRadius: 9, backgroundColor: colors.primary, alignItems: "center", justifyContent: "center", ...shadows.sm },
  bubble: { maxWidth: "78%", paddingHorizontal: 12, paddingVertical: 8, borderRadius: 16 },
  bubbleMine: { alignSelf: "flex-end", backgroundColor: colors.primary, borderTopRightRadius: 4 },
  bubbleOther: { alignSelf: "flex-start", backgroundColor: colors.card, borderWidth: 1, borderColor: colors.border, borderTopLeftRadius: 4 },
  bubbleFailed: { opacity: 0.85, borderWidth: 1, borderColor: colors.destructive },
  offlineBanner: { flexDirection: "row", alignItems: "center", gap: 8, paddingHorizontal: spacing.md, paddingVertical: 8, backgroundColor: "rgba(178,106,0,0.12)", borderBottomWidth: 1, borderBottomColor: "rgba(178,106,0,0.25)" },
  filterRow: { flexDirection: "row", alignItems: "center", gap: 9, paddingHorizontal: 14, paddingVertical: 9, backgroundColor: colors.card, borderBottomWidth: 1, borderBottomColor: colors.border },
  filterChip: { paddingHorizontal: 14, paddingVertical: 5, borderRadius: radii.pill, backgroundColor: colors.surface },
  filterChipOn: { backgroundColor: colors.primary },
  archivedRow: { flexDirection: "row", alignItems: "center", paddingHorizontal: 16, paddingVertical: 10, backgroundColor: colors.background, borderBottomWidth: 1, borderBottomColor: colors.border },
  convRow: { flexDirection: "row", alignItems: "center", gap: 11, paddingLeft: 13, paddingRight: 11 },
  convRowContent: { flex: 1, minWidth: 0, borderBottomWidth: 1, borderBottomColor: colors.border + "B3", paddingVertical: 13 },
  inboxSearch: { flexDirection: "row", alignItems: "center", gap: 10, paddingHorizontal: 14, marginHorizontal: 14, marginTop: 12, backgroundColor: colors.surface, borderRadius: 16 },
  inboxSearchInput: { flex: 1, height: 43, color: colors.foreground, fontSize: 15 },
  emptyInbox: { alignItems: "center", paddingVertical: 56 },
  historyButton: { alignSelf: "center", paddingVertical: 10, paddingHorizontal: 15, backgroundColor: colors.card, borderRadius: 18 },
  modalOverlay: { flex: 1, backgroundColor: "rgba(15,27,45,0.45)", justifyContent: "flex-end" },
  modalSheet: { backgroundColor: colors.card, borderTopLeftRadius: 24, borderTopRightRadius: 24, padding: spacing.md, paddingBottom: spacing.xl },
  flagBtn: { flex: 1, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 6, paddingVertical: 11, borderRadius: 999, borderWidth: 1, borderColor: colors.primary + "44", backgroundColor: colors.primary + "0D" },
  flagBtnOn: { backgroundColor: colors.primary, borderColor: colors.primary },
  retryBtn: { flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 6, marginTop: 12, paddingVertical: 10, borderRadius: 999, borderWidth: 1, borderColor: colors.primary + "44", backgroundColor: colors.primary + "0D" },
  inputBar: { flexDirection: "row", flexWrap: "wrap", alignItems: "flex-end", gap: 8, paddingHorizontal: 10, paddingVertical: 8, backgroundColor: colors.surface, borderTopWidth: 1, borderTopColor: colors.border },
  inputError: { width: "100%" },
  redBox: { borderRadius: radii.md, borderWidth: 1, borderColor: colors.destructive + "55", backgroundColor: colors.destructive + "0D", paddingHorizontal: 12, paddingVertical: 10 },
  fileErrorBox: { flexDirection: "row", alignItems: "center", gap: 12, marginHorizontal: 10, marginVertical: 8 },
  fileRow: { flexDirection: "row", alignItems: "center", gap: 10, paddingHorizontal: 14, paddingVertical: 10, backgroundColor: colors.card, borderTopWidth: 1, borderTopColor: colors.border },
  fileTrack: { height: 4, borderRadius: 2, marginTop: 6, backgroundColor: colors.border, overflow: "hidden" },
  fileFill: { height: 4, borderRadius: 2, backgroundColor: colors.primary },
  threadError: { flexDirection: "row", alignItems: "center", gap: 8, padding: spacing.sm, backgroundColor: colors.surface },
  inputPill: { flex: 1, flexDirection: "row", alignItems: "center", gap: 8, borderRadius: radii.pill, backgroundColor: colors.card, borderWidth: 1, borderColor: colors.border, paddingHorizontal: 12, minHeight: 44 },
  textInput: { flex: 1, maxHeight: 100, paddingVertical: 10, color: colors.foreground, fontSize: 15 },
  sendBtn: { width: 44, height: 44, borderRadius: 22, backgroundColor: colors.primary, alignItems: "center", justifyContent: "center" },
  imageBox: { width: 208, height: 160, borderRadius: radii.sm, margin: 2, alignItems: "center", justifyContent: "center", gap: 4, overflow: "hidden" },
  docBox: { flexDirection: "row", alignItems: "center", gap: 12, margin: 2, borderRadius: radii.sm, paddingHorizontal: 10, paddingVertical: 8, minWidth: 160 },
  recordingSend: { flexDirection: "row", alignItems: "center", gap: 6, backgroundColor: colors.primary, paddingHorizontal: 14, paddingVertical: 7, borderRadius: 999 },
  recordingBar: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", paddingHorizontal: spacing.md, paddingVertical: 12, backgroundColor: colors.card, borderTopWidth: 1, borderTopColor: colors.border },
  emojiRow: { flexDirection: "row", flexWrap: "wrap", gap: 4, paddingHorizontal: spacing.md, paddingVertical: 8, borderTopWidth: 1, borderColor: colors.border, backgroundColor: colors.card },
  attachRow: { flexDirection: "row", gap: 24, paddingHorizontal: 20, paddingVertical: 14, borderTopWidth: 1, borderColor: colors.border, backgroundColor: colors.card },
  attachOption: { alignItems: "center", gap: 6 },
  attachCircle: { width: 48, height: 48, borderRadius: 24, alignItems: "center", justifyContent: "center" },
  menuOverlay: { flex: 1, backgroundColor: "rgba(15,27,45,0.25)" },
  menuCard: { position: "absolute", top: 68, right: spacing.md, minWidth: 210, backgroundColor: colors.card, borderRadius: radii.lg, borderWidth: 1, borderColor: colors.border, overflow: "hidden", ...shadows.md },
  menuRow: { paddingHorizontal: spacing.md, paddingVertical: 13 },
});
