// Draws the app's short message (src/lib/messages.ts) at the top: light, blurred, just under the page's header and tabs.
// One layer is around all screens; a pop-up window (Modal) has its own, because it lies over everything else.
import React, { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { AccessibilityInfo, Animated, Platform, Pressable, StyleSheet, Text, View } from "react-native";
import { useFocusEffect, usePathname } from "expo-router";
import { BlurView } from "expo-blur";
import { CheckCircle2, RefreshCcw, X, XCircle } from "lucide-react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { closeMessage, currentMessage, onMessage, pageChanged, placeOf, tryAgain, type Message, type Tone } from "@/src/lib/messages";
import { useReducedMotionPref } from "@/src/lib/motion";
import { useOffline } from "@/src/components/OfflineSign";
import { colors, fonts, radii } from "@/src/theme/tokens";

const LOOK: Record<Tone, { icon: typeof X; color: string }> = {
  done: { icon: CheckCircle2, color: colors.success },
  later: { icon: RefreshCcw, color: colors.warning },
  refused: { icon: XCircle, color: colors.destructive },
};

/** Where headers end. The lowest one on screen counts: the tabs under a header, not the header above them. */
const anchors = new Set<React.RefObject<View | null>>();
/** Put it right under a page's header, or under its tabs. */
export function MessageAnchor() {
  const ref = useRef<View>(null);
  useFocusEffect(useCallback(() => { anchors.add(ref); return () => { anchors.delete(ref); }; }, []));
  return <View ref={ref} collapsable={false} pointerEvents="none" style={s.anchor} />;
}
const yOf = (ref: React.RefObject<View | null>) => new Promise<number | null>((done) => {
  setTimeout(() => done(null), 120);   // a view that is gone never answers
  ref.current?.measureInWindow((_x, y) => done(Number.isFinite(y) ? y : null));
});
/** Where the header of the page ends now, counted from the top of the message's own layer; null without one. */
async function headerEnd(layer: React.RefObject<View | null>): Promise<number | null> {
  const [from, ...ends] = await Promise.all([layer, ...anchors].map(yOf));
  const found = ends.filter((y): y is number => y !== null);
  return found.length ? Math.max(...found) - (from ?? 0) : null;
}
/** How often the header is looked at while a message is shown: on some pages it scrolls away. */
const FOLLOW_MS = 200;

/** Only the window opened last shows the message. */
let layers: number[] = [], layerCount = 0;
const layerListeners = new Set<() => void>();
const layersChanged = (next: number[]) => { layers = next; layerListeners.forEach((fn) => fn()); };
const onLayers = (fn: () => void) => { layerListeners.add(fn); return () => { layerListeners.delete(fn); }; };

export function MessageLayer({ inWindow = false }: { /** Inside a Modal. */ inWindow?: boolean }) {
  const [id] = useState(() => layerCount += 1);
  useEffect(() => { layersChanged([...layers, id]); return () => layersChanged(layers.filter((x) => x !== id)); }, [id]);
  const top = useSyncExternalStore(onLayers, () => layers[layers.length - 1] === id, () => false);
  const message = useSyncExternalStore(onMessage, currentMessage, () => null);
  const offline = useOffline();
  const path = usePathname();
  useEffect(() => { if (!inWindow) pageChanged(); }, [path, inWindow]);
  // Without internet the sign in the header already says why nothing new was loaded.
  if (!message || !top || (offline && message.tone === "later")) return null;
  return <Card key={message.id} message={message} inWindow={inWindow} />;
}

function Card({ message, inWindow }: { message: Message; inWindow: boolean }) {
  const insets = useSafeAreaInsets();
  const reduced = useReducedMotionPref();
  const layer = useRef<View>(null);
  const top = useRef(new Animated.Value(insets.top + 10)).current;
  const slide = useRef(new Animated.Value(0)).current;
  const { icon: Icon, color } = LOOK[message.tone];
  useEffect(() => {
    let alive = true, at: number | null = null, timer: ReturnType<typeof setTimeout> | undefined;
    const native = Platform.OS !== "web";
    const place = async () => {
      const next = inWindow ? insets.top + 10 : placeOf(await headerEnd(layer), insets.top);
      if (!alive) return;
      if (at === null) {                 // shown only once its place is known, so it never jumps
        top.setValue(next);
        if (reduced) slide.setValue(1);
        else Animated.spring(slide, { toValue: 1, damping: 18, stiffness: 180, mass: 0.8, useNativeDriver: native }).start();
      } else if (Math.abs(next - at) > 1) {
        if (reduced) top.setValue(next);
        else Animated.timing(top, { toValue: next, duration: 160, useNativeDriver: native }).start();
      }
      at = next;
      if (!inWindow) timer = setTimeout(() => void place(), FOLLOW_MS);
    };
    void place();
    return () => { alive = false; if (timer) clearTimeout(timer); };
  }, [message, inWindow, reduced, slide, top, insets.top]);
  useEffect(() => {
    if (Platform.OS === "ios") AccessibilityInfo.announceForAccessibility([message.text, message.detail].filter(Boolean).join(" "));
  }, [message]);
  return (
    <View ref={layer} collapsable={false} pointerEvents="box-none" style={s.layer}>
      <Animated.View pointerEvents="box-none" style={{ width: "100%", alignItems: "center", transform: [{ translateY: top }] }}>
      <Animated.View testID="message" accessibilityRole="alert" accessibilityLiveRegion="polite"
        style={[s.card, { opacity: slide, transform: [{ translateY: slide.interpolate({ inputRange: [0, 1], outputRange: [-24, 0] }) }] }]}>
        <View style={s.inside}>
          <BlurView intensity={40} tint="light" experimentalBlurMethod={inWindow ? undefined : "dimezisBlurView"} style={StyleSheet.absoluteFill} />
          <View style={[StyleSheet.absoluteFill, { backgroundColor: inWindow && Platform.OS === "android" ? "rgba(255,255,255,0.98)" : "rgba(255,255,255,0.90)" }]} />
          {/* In a View: a bare icon lies under the blurred background in a browser. */}
          <View style={{ marginTop: 1 }}><Icon size={18} color={color} /></View>
          <View style={{ flex: 1, minWidth: 0 }}>
            <Text style={s.text}>{message.text}</Text>
            {!!message.detail && <Text style={s.detail}>{message.detail}</Text>}
            {!!message.again && (
              <Pressable testID="message-again" accessibilityRole="button" hitSlop={8} onPress={tryAgain} style={({ pressed }) => [s.again, pressed && { opacity: 0.6 }]}>
                <Text style={s.againText}>Try again</Text>
              </Pressable>
            )}
          </View>
          {message.tone !== "done" && (
            <Pressable testID="message-close" accessibilityRole="button" accessibilityLabel="Close this message" hitSlop={12} onPress={closeMessage} style={({ pressed }) => pressed && { opacity: 0.6 }}>
              <X size={17} color={colors.mutedFg} />
            </Pressable>
          )}
        </View>
      </Animated.View>
      </Animated.View>
    </View>
  );
}

const s = StyleSheet.create({
  anchor: { height: 0, alignSelf: "stretch" },
  layer: { position: "absolute", top: 0, bottom: 0, left: 14, right: 14, zIndex: 30, elevation: 30, alignItems: "center" },
  card: { width: "100%", maxWidth: 560, borderRadius: radii.lg, shadowColor: colors.foreground, shadowOpacity: 0.16, shadowRadius: 18, shadowOffset: { width: 0, height: 8 } },
  inside: { flexDirection: "row", alignItems: "flex-start", gap: 10, paddingVertical: 12, paddingHorizontal: 14, borderRadius: radii.lg, overflow: "hidden", borderWidth: 1, borderColor: "rgba(20,32,51,0.10)" },
  text: { color: colors.foreground, fontFamily: fonts.medium, fontSize: 14, lineHeight: 20 },
  detail: { marginTop: 1, color: colors.mutedFg, fontFamily: fonts.regular, fontSize: 13, lineHeight: 18 },
  again: { alignSelf: "flex-start", marginTop: 4, paddingVertical: 2 },
  againText: { color: colors.primary, fontFamily: fonts.semibold, fontSize: 14 },
});
