// One notification opened: the whole message as a floating card over the blurred list, and one line to the screen it is
// about. Drawn inside the page, not in a Modal: Android can only blur what is in the same window.
import React, { useEffect } from "react";
import { BackHandler, Pressable, ScrollView, StyleSheet, Text, View } from "react-native";
import { BlurView } from "expo-blur";
import { ArrowRightLeft, Bell, CalendarClock, ChevronRight, FlaskConical, LifeBuoy, Megaphone, MessageCircle, ShieldCheck, TriangleAlert, User, X, type LucideIcon } from "lucide-react-native";
import { Body, Small } from "@/src/components/ui";
import { fullWhen, lookOf, type Look, type Notice, type Target } from "@/src/notifications/notice";
import { colors, fonts } from "@/src/theme/tokens";

const LOOKS: Record<Look, [LucideIcon, string]> = {
  urgent: [TriangleAlert, colors.destructive], visit: [CalendarClock, colors.violet], patient: [User, colors.primary], trial: [FlaskConical, colors.accent],
  message: [MessageCircle, colors.success], support: [LifeBuoy, "#8F5500"], audit: [ShieldCheck, colors.accent], transfer: [ArrowRightLeft, colors.primary],
  news: [Megaphone, colors.primaryDeep], other: [Bell, colors.primaryDeep],
};
export function NoticeIcon({ notice }: { notice: Notice }) {
  const [Icon, color] = LOOKS[lookOf(notice)];
  return <View style={[s.icon, { backgroundColor: color }]}><Icon size={20} color={colors.white} /></View>;
}

export function NoticePopup({ notice, target, onClose, onOpen }: { notice: Notice; target: Target | null; onClose: () => void; onOpen: () => void }) {
  useEffect(() => {
    const back = BackHandler.addEventListener("hardwareBackPress", () => { onClose(); return true; });
    return () => back.remove();
  }, [onClose]);
  return (
    <View style={[StyleSheet.absoluteFill, s.layer]} accessibilityViewIsModal>
      <BlurView intensity={35} tint="dark" experimentalBlurMethod="dimezisBlurView" style={StyleSheet.absoluteFill} />
      <Pressable testID="notice-backdrop" accessibilityLabel="Close" style={StyleSheet.absoluteFill} onPress={onClose} />
      <View testID="notice-popup" style={s.card}>
        <View style={s.head}>
          <NoticeIcon notice={notice} />
          <View style={{ flex: 1, minWidth: 0 }}><Body weight="700" style={{ fontSize: 18, lineHeight: 23 }}>{notice.title}</Body><Small>{fullWhen(notice.created_at)}</Small></View>
          <Pressable testID="notice-close" accessibilityRole="button" accessibilityLabel="Close" hitSlop={8} onPress={onClose} style={s.close}><X size={18} color={colors.mutedFg} /></Pressable>
        </View>
        {notice.body ? <ScrollView style={{ flexGrow: 0, flexShrink: 1, marginTop: 16 }}><Text selectable style={s.message}>{notice.body}</Text></ScrollView> : null}
        {target ? <Pressable testID="notice-open" accessibilityRole="button" onPress={onOpen} style={s.open}>
          <Body weight="700" color={colors.primary} style={{ flex: 1 }}>{target.label}</Body><ChevronRight size={18} color={colors.primary} /></Pressable> : null}
      </View>
    </View>
  );
}

const s = StyleSheet.create({
  icon: { width: 40, height: 40, borderRadius: 11, alignItems: "center", justifyContent: "center" },
  layer: { zIndex: 20, elevation: 20, alignItems: "center", justifyContent: "center", padding: 20 },
  card: { width: "100%", maxWidth: 420, maxHeight: "80%", padding: 20, borderRadius: 26, backgroundColor: colors.card, shadowColor: "#0F1B2D", shadowOpacity: 0.25, shadowRadius: 30, shadowOffset: { width: 0, height: 14 }, elevation: 14 },
  head: { flexDirection: "row", alignItems: "center", gap: 12 },
  close: { width: 36, height: 36, borderRadius: 18, backgroundColor: colors.background, alignItems: "center", justifyContent: "center" },
  message: { fontFamily: fonts.regular, fontSize: 17, lineHeight: 26, color: colors.foreground },
  open: { minHeight: 48, flexDirection: "row", alignItems: "center", gap: 8, marginTop: 18, marginBottom: -8, borderTopWidth: 1, borderTopColor: colors.border },
});
