// Draws the app's short message (src/lib/messages.ts) at the top: light, blurred, just under the page's header and tabs.
// One layer is around all screens; a pop-up window (Modal) has its own, because it lies over everything else.
import React, { useCallback, useEffect, useRef, useState, useSyncExternalStore } from "react";
import { AccessibilityInfo, Animated, Platform, Pressable, StyleSheet, Text, View } from "react-native";
import { useFocusEffect, usePathname } from "expo-router";
import { BlurView } from "expo-blur";
import { CheckCircle2, RefreshCcw, X, XCircle } from "lucide-react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { closeMessage, currentMessage, onMessage, pageChanged, tryAgain, type Message, type Tone } from "@/src/lib/messages";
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
const lowest = (done: (y: number) => void) => anchors.forEach((ref) => ref.current?.measureInWindow((_x, y) => { if (Number.isFinite(y)) done(y); }));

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
  const least = insets.top + (inWindow ? 10 : 64);
  const [top, setTop] = useState(least);
  const slide = useRef(new Animated.Value(0)).current;
  const { icon: Icon, color } = LOOK[message.tone];
  useEffect(() => {
    if (!inWindow) lowest((y) => setTop((now) => Math.max(now, y + 10)));
    if (reduced) slide.setValue(1);
    else Animated.spring(slide, { toValue: 1, damping: 18, stiffness: 180, mass: 0.8, useNativeDriver: Platform.OS !== "web" }).start();
    if (Platform.OS === "ios") AccessibilityInfo.announceForAccessibility([message.text, message.detail].filter(Boolean).join(" "));
  }, [message, inWindow, reduced, slide]);
  return (
    <View pointerEvents="box-none" style={[s.layer, { top }]}>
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
    </View>
  );
}

const s = StyleSheet.create({
  anchor: { height: 0, alignSelf: "stretch" },
  layer: { position: "absolute", left: 14, right: 14, zIndex: 30, elevation: 30, alignItems: "center" },
  card: { width: "100%", maxWidth: 560, borderRadius: radii.lg, shadowColor: colors.foreground, shadowOpacity: 0.16, shadowRadius: 18, shadowOffset: { width: 0, height: 8 } },
  inside: { flexDirection: "row", alignItems: "flex-start", gap: 10, paddingVertical: 12, paddingHorizontal: 14, borderRadius: radii.lg, overflow: "hidden", borderWidth: 1, borderColor: "rgba(20,32,51,0.10)" },
  text: { color: colors.foreground, fontFamily: fonts.medium, fontSize: 14, lineHeight: 20 },
  detail: { marginTop: 1, color: colors.mutedFg, fontFamily: fonts.regular, fontSize: 13, lineHeight: 18 },
  again: { alignSelf: "flex-start", marginTop: 4, paddingVertical: 2 },
  againText: { color: colors.primary, fontFamily: fonts.semibold, fontSize: 14 },
});
