// "No internet": a small sign in the header while the screens show what was loaded last. A tap says what it means.
import React, { useCallback, useEffect, useState, useSyncExternalStore } from "react";
import { Pressable, StyleSheet } from "react-native";
import { useFocusEffect } from "expo-router";
import NetInfo from "@react-native-community/netinfo";
import { WifiOff } from "lucide-react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { askServer, hasInternet, isOffline, onOfflineChange, setInternet } from "@/src/api/cache";
import { BlurCard } from "@/src/components/BlurCard";
import { colors } from "@/src/theme/tokens";

export const useOffline = () => useSyncExternalStore(onOfflineChange, isOffline, isOffline);

/** Whether the page on screen has the sign in its own header, and whether the explanation is open. */
let inHeader = 0, open = false;
const listeners = new Set<() => void>();
const subscribe = (fn: () => void) => { listeners.add(fn); return () => { listeners.delete(fn); }; };
const changed = () => listeners.forEach((fn) => fn());
const setOpen = (next: boolean) => { open = next; changed(); };
/** A short break does not disturb anybody. */
const WAIT_MS = 5000;

function Sign({ size, style }: { size: number; style?: any }) {
  return (
    <Pressable testID="offline-sign" accessibilityRole="button" accessibilityLabel="Not connected" hitSlop={8} onPress={() => setOpen(true)}
      style={[s.sign, { width: size, height: size, borderRadius: size / 2 }, style]}>
      <WifiOff size={size * 0.48} color={colors.primaryFg} />
    </Pressable>
  );
}

/** For a header, beside the bell or the title. Nothing is drawn while there is internet. */
export function OfflineSign({ size = 36, style }: { size?: number; style?: any }) {
  const offline = useOffline();
  useFocusEffect(useCallback(() => {
    inHeader += 1; changed();
    return () => { inHeader -= 1; changed(); };
  }, []));
  return offline ? <Sign size={size} style={style} /> : null;
}

/** Drawn once around all screens: the explanation, and the sign itself for a page without it in the header. */
export function OfflineLayer() {
  const offline = useOffline();
  const insets = useSafeAreaInsets();
  const header = useSyncExternalStore(subscribe, () => inHeader > 0, () => false);
  const asked = useSyncExternalStore(subscribe, () => open, () => false);
  const internet = useSyncExternalStore(onOfflineChange, hasInternet, hasInternet);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  // The phone knows first: ask the server as soon as its connection comes or goes.
  useEffect(() => NetInfo.addEventListener((state) => {
    setInternet(state.isConnected !== false && state.isInternetReachable !== false);
    if ((state.isConnected === false) !== isOffline()) void askServer();
  }), []);
  // It opens by itself once, each time the connection goes; after that a tap on the sign opens it.
  useEffect(() => {
    if (!offline) { setOpen(false); setError(""); return; }
    const timer = setTimeout(() => setOpen(true), WAIT_MS);
    return () => clearTimeout(timer);
  }, [offline]);
  if (!offline) return null;
  return <>
    {!header && <Sign size={40} style={[s.floating, { bottom: insets.bottom + 84 }]} />}
    {asked && <BlurCard testID="offline-card" icon={WifiOff} tone={colors.warning} title={internet ? "MyTrialBoard cannot be reached right now" : "Internet is not connected"}
      message="You are seeing what was loaded last. It updates when you are connected again."
      error={error} busy={busy} onBack={() => setOpen(false)}
      actions={[
        { label: "OK", go: () => { setError(""); setOpen(false); } },
        { label: busy ? "Trying…" : "Try again", go: async () => { setBusy(true); setError(""); const ok = await askServer(); setBusy(false); if (!ok) setError(hasInternet() ? "Still no answer." : "Still no internet."); } },
      ]} />}
  </>;
}

const s = StyleSheet.create({
  sign: { alignItems: "center", justifyContent: "center", backgroundColor: colors.warning },
  floating: { position: "absolute", left: 14, zIndex: 15, elevation: 15 },
});
