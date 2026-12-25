// A small card over the blurred screen: what stopped the person, and one or two things to do. Drawn in the page, not in
// a Modal: Android can only blur what is in the same window. Put it last inside the screen's outer view.
import React, { useEffect, useRef } from "react";
import { BackHandler, Keyboard, KeyboardAvoidingView, Platform, Pressable, StyleSheet, Text, View } from "react-native";
import { BlurView } from "expo-blur";
import type { LucideIcon } from "lucide-react-native";
import { Small } from "@/src/components/ui";
import { colors, fonts, radii } from "@/src/theme/tokens";

export type CardAction = { label: string; go: () => void; /** Colour of a filled (first) button. */ tone?: string };

export function BlurCard({ icon: Icon, tone = colors.primary, title, message, error, actions, busy = false, onBack, testID, children }: {
  icon: LucideIcon; tone?: string; title: string; message: string; error?: string; actions: CardAction[]; busy?: boolean;
  /** The phone's back button. */
  onBack: () => void; testID?: string;
  /** Fields to fill in, under the message. */
  children?: React.ReactNode;
}) {
  const back = useRef(onBack);
  back.current = onBack;
  useEffect(() => {
    Keyboard.dismiss();
    const listener = BackHandler.addEventListener("hardwareBackPress", () => { back.current(); return true; });
    return () => listener.remove();
  }, []);
  return (
    <KeyboardAvoidingView testID={testID} behavior={Platform.OS === "ios" ? "padding" : undefined} style={[StyleSheet.absoluteFill, s.layer]} accessibilityViewIsModal>
      <BlurView intensity={35} tint="dark" experimentalBlurMethod="dimezisBlurView" style={StyleSheet.absoluteFill} />
      <View style={s.card}>
        <View style={[s.icon, { backgroundColor: tone + "1A" }]}><Icon size={22} color={tone} /></View>
        <Text style={s.title}>{title}</Text>
        <Small style={s.text}>{message}</Small>
        {children}
        {!!error && <Small color={colors.destructive} style={[s.text, { marginTop: 10 }]}>{error}</Small>}
        {actions.map((action, i) => (
          <Pressable key={i} testID={`card-action-${i + 1}`} accessibilityRole="button" disabled={busy} onPress={action.go}
            style={({ pressed }) => [s.button, i ? s.outline : s.primary, !i && !!action.tone && { backgroundColor: action.tone }, (pressed || busy) && { opacity: 0.75 }]}>
            <Small color={i ? colors.primary : colors.primaryFg} weight="700">{action.label}</Small>
          </Pressable>
        ))}
      </View>
    </KeyboardAvoidingView>
  );
}

const s = StyleSheet.create({
  layer: { zIndex: 20, elevation: 20, alignItems: "center", justifyContent: "center", padding: 28 },
  card: { width: "100%", maxWidth: 340, borderRadius: radii.xl, backgroundColor: colors.card, padding: 22, alignItems: "center", shadowColor: colors.foreground, shadowOpacity: 0.25, shadowRadius: 30, shadowOffset: { width: 0, height: 14 }, elevation: 14 },
  icon: { width: 48, height: 48, borderRadius: 24, alignItems: "center", justifyContent: "center", marginBottom: 12 },
  title: { fontFamily: fonts.heading, fontSize: 18, color: colors.foreground, textAlign: "center", marginBottom: 6 },
  text: { textAlign: "center", lineHeight: 20 },
  button: { alignSelf: "stretch", minHeight: 46, paddingHorizontal: 16, borderRadius: radii.pill, alignItems: "center", justifyContent: "center" },
  primary: { marginTop: 18, backgroundColor: colors.primary },
  outline: { marginTop: 10, borderWidth: 1, borderColor: colors.primary + "55" },
});
