// How many messages and notifications are unread: one number for the whole app, so every bell and every Messages tab
// shows the same, and it changes on whatever screen the person is.
import { useEffect, useSyncExternalStore } from "react";
import { AppState, Platform } from "react-native";
import * as Notifications from "expo-notifications";
import { api, tokenStore, wsUrl } from "@/src/api/client";
import { onReconnect, onWrite } from "@/src/api/cache";

type Kind = "messages" | "notices";
const ADDRESS: Record<Kind, string> = { messages: "/messaging/unread-count", notices: "/notifications/unread-count" };
const EVERY_MS = 30_000;

let counts: Record<Kind, number | null> = { messages: null, notices: null };
const listeners = new Set<() => void>();
const subscribe = (fn: () => void) => { listeners.add(fn); return () => { listeners.delete(fn); }; };
const set = (kind: Kind, count: number | null) => {
  if (counts[kind] === count) return;
  counts = { ...counts, [kind]: count };
  listeners.forEach((fn) => fn());
};

let person = "";                                          // whose numbers these are; "" = nobody is signed in
let asking = false, again = false;

/** Reads both numbers again. Asked several times at once, it reads once more at the end, not each time. */
export async function refreshUnread(): Promise<void> {
  if (!person) return;
  if (asking) { again = true; return; }
  asking = true;
  const who = person;
  await Promise.all((Object.keys(ADDRESS) as Kind[]).map((kind) => api.get(ADDRESS[kind])
    .then(({ data }) => { if (who === person && typeof data?.count === "number") set(kind, data.count); })
    .catch(() => undefined)));                            // no answer: the last number stays
  asking = false;
  if (again) { again = false; void refreshUnread(); }
}

/** The number of unread messages or notifications; null until it is known. */
export const useUnread = (kind: Kind) => useSyncExternalStore(subscribe, () => counts[kind], () => counts[kind]);

/** Keeps the numbers right while someone is signed in. Drawn once, around all screens. */
export function UnreadBridge({ userId }: { userId: string }) {
  useEffect(() => {
    person = userId;
    const now = () => { void refreshUnread(); };
    now();
    const timer = setInterval(() => { if (AppState.currentState === "active") now(); }, EVERY_MS);
    const stops = [
      onReconnect(now),
      onWrite((url) => { if (/notifications|conversations|messaging|\/brief$|\/brief\?|visit-instances/.test(url)) now(); }),
    ];
    const push = Platform.OS === "web" ? null : Notifications.addNotificationReceivedListener(now);

    // The server says at once when a message or a notification comes.
    let socket: WebSocket | null = null, stopped = false, tries = 0;
    let retry: ReturnType<typeof setTimeout> | undefined, beat: ReturnType<typeof setInterval> | undefined;
    const connect = async () => {
      clearTimeout(retry);
      if (stopped || socket || AppState.currentState === "background") return;
      const token = await tokenStore.get("access_token").catch(() => null);
      if (!token || stopped || socket) return;
      const ws = socket = new WebSocket(wsUrl(token));
      ws.onopen = () => {
        tries = 0;
        now();
        beat = setInterval(() => { if (ws.readyState === WebSocket.OPEN) ws.send('{"type":"ping"}'); }, 25_000);
      };
      ws.onmessage = (event) => { if (!/^\{"type": ?"(pong|typing)"/.test(String(event.data))) now(); };
      ws.onclose = () => {
        clearInterval(beat);
        if (socket === ws) socket = null;
        if (stopped) return;
        now();                                            // also renews the sign-in when it had ended
        retry = setTimeout(connect, Math.min(60_000, 2000 * 2 ** tries++));
      };
    };
    void connect();
    const app = AppState.addEventListener("change", (state) => {
      if (state === "active") { now(); void connect(); }
      else if (state === "background") socket?.close();
    });
    return () => {
      stopped = true;
      person = "";
      clearInterval(timer); clearTimeout(retry); clearInterval(beat);
      stops.forEach((stop) => stop());
      push?.remove(); app.remove();
      socket?.close();
      set("messages", null); set("notices", null);
    };
  }, [userId]);
  return null;
}
