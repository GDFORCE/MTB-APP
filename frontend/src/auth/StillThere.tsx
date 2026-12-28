// The question after 15 quiet minutes, and the sign-out when nobody answers. Mounted once, around the whole app, for staff.
import React, { useCallback, useEffect, useRef, useState } from "react";
import { AppState, Platform, View, StyleSheet } from "react-native";
import { Modal } from "@/src/components/Modal";
import { useGlobalSearchParams, usePathname, useSegments } from "expo-router";
import { Clock } from "lucide-react-native";
import { BlurCard } from "@/src/components/BlurCard";
import { isOffline } from "@/src/api/cache";
import { useAuth } from "./AuthContext";
import { QUIET_MS, afterAway, hold, isBusy, leftQuietly, quiet } from "./quiet";
import { touched, lastTouch, onOtherTab, sayLeft } from "./lastTouch";

/** While `active`, the person is not signed out for being quiet. */
export function useStayWhile(active: boolean) {
  useEffect(() => (active ? hold() : undefined), [active]);
}

const WEB = Platform.OS === "web";

export function StillThere({ children }: { children: React.ReactNode }) {
  const { user, signOutQuietly } = useAuth();
  const staff = !!user && user.role !== "patient";
  const [seconds, setSeconds] = useState(0);
  const pathname = usePathname(), segments = useSegments() as string[], params = useGlobalSearchParams();
  const page = useRef("");
  page.current = WEB ? window.location.pathname + window.location.search : addressOf(pathname, segments, params);
  const asking = useRef(false);
  asking.current = seconds > 0;

  const leave = useCallback(async (tellOthers: boolean) => {
    if (!user) return;
    leftQuietly(user.id, page.current);
    setSeconds(0);
    if (tellOthers) sayLeft();
    await signOutQuietly();
  }, [user?.id, signOutQuietly]); // eslint-disable-line react-hooks/exhaustive-deps

  useEffect(() => {
    if (!staff) { setSeconds(0); return; }
    let ending = false, away = 0;
    const look = () => {
      if (ending || away) return;
      if (isBusy()) { touched(); setSeconds(0); return; }
      const now = quiet(lastTouch(), Date.now());
      // Without internet nobody could sign in again: it waits, and asks when the internet is back.
      if (isOffline()) { setSeconds(0); if (now.state === "over") touched(Date.now() - QUIET_MS); return; }
      if (now.state === "over") { ending = true; void leave(true); return; }
      setSeconds(now.state === "asking" ? now.seconds : 0);
    };
    const timer = setInterval(look, 1000);
    const app = WEB ? null : AppState.addEventListener("change", (state) => {
      if (state !== "active") { away = away || Date.now(); return; }
      if (away) { touched(afterAway(lastTouch(), away, Date.now())); away = 0; }
    });
    // Another tab of the same browser signed out: this one goes too.
    const others = onOtherTab(() => { if (!ending) { ending = true; void leave(false); } });
    look();
    return () => { clearInterval(timer); app?.remove(); others(); };
  }, [staff, leave]);

  // In a browser: keys, clicks and scrolling anywhere, also in a pop-up. While it asks, only the button counts.
  useEffect(() => {
    if (!WEB || !staff) return;
    const seen = () => { if (!asking.current) touched(); };
    const kinds = ["pointerdown", "keydown", "wheel", "touchmove"] as const;
    kinds.forEach((kind) => window.addEventListener(kind, seen, { capture: true, passive: true }));
    return () => kinds.forEach((kind) => window.removeEventListener(kind, seen, { capture: true }));
  }, [staff]);

  const stay = () => { touched(); setSeconds(0); };
  // On a phone every touch and typed letter passes here first, also from a sheet; it is only looked at, never taken.
  const seen = !WEB && staff ? { onTouchStartCapture: stay, onChangeCapture: stay, onKeyPressCapture: stay } as object : {};
  const card = seconds > 0 && <BlurCard testID="still-there" icon={Clock} title="Are you still there?"
    message={`You will be signed out in ${seconds} second${seconds === 1 ? "" : "s"}.`} actions={[{ label: "Stay signed in", go: stay }]} onBack={stay} />;
  return <View style={s.app} {...seen}>
    {children}
    {/* Over an open sheet too. An iPhone cannot open two such windows at once, so there it is drawn in the page. */}
    {card && (Platform.OS === "ios" ? card : <Modal transparent visible animationType="none" statusBarTranslucent onRequestClose={stay}>{card}</Modal>)}
  </View>;
}

/** The address of a phone's open page, with what it was opened with. */
function addressOf(pathname: string, segments: string[], params: Record<string, string | string[]>): string {
  const inPath = segments.filter((x) => x.startsWith("[")).map((x) => x.replace(/[[\].]/g, ""));
  const rest = Object.entries(params).filter(([key, value]) => !inPath.includes(key) && typeof value === "string" && value !== "" && key !== "screen" && key !== "params")
    .map(([key, value]) => `${key}=${encodeURIComponent(value as string)}`);
  return pathname + (rest.length ? `?${rest.join("&")}` : "");
}

const s = StyleSheet.create({ app: { flex: 1 } });
