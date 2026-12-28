// How many system alerts are open: one number for the bell, Home, the menu and the alerts page. It changes at once when an
// alert is resolved, also by another MTB admin (asked again every 30 seconds).
import { useEffect, useSyncExternalStore } from "react";
import { AppState } from "react-native";
import { api } from "@/src/api/client";
import { bypassApiCache, onReconnect, onWrite } from "@/src/api/cache";

const EVERY_MS = 30_000;
let count: number | null = null;
const listeners = new Set<() => void>();
const subscribe = (fn: () => void) => { listeners.add(fn); return () => { listeners.delete(fn); }; };

/** The page that has just read the whole list says how many are open. */
export function setAlertCount(next: number | null) {
  if (count === next) return;
  count = next;
  listeners.forEach((fn) => fn());
}

export async function refreshAlertCount(): Promise<void> {
  bypassApiCache(1000);
  const answer = await api.get("/admin/alerts/count").catch(() => null);      // no answer: the last number stays
  if (typeof answer?.data?.open === "number") setAlertCount(answer.data.open);
}

/** null until it is known. */
export const useAlertCount = () => useSyncExternalStore(subscribe, () => count, () => count);

/** Keeps the number right; used once, by the frame around the admin pages. */
export function useAlertCounting() {
  useEffect(() => {
    const now = () => { void refreshAlertCount(); };
    now();
    const timer = setInterval(() => { if (AppState.currentState === "active") now(); }, EVERY_MS);
    const stops = [onReconnect(now), onWrite((url) => { if (/\/admin\/alerts/.test(url)) now(); })];
    return () => { clearInterval(timer); stops.forEach((stop) => stop()); setAlertCount(null); };
  }, []);
}
