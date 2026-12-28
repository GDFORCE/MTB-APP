// The top of a page that has the bottom bar and no back arrow: who you are, the title, the bell and your initials.
import React from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";
import { useRouter } from "expo-router";
import { Bell } from "lucide-react-native";
import { useAuth } from "@/src/auth/AuthContext";
import { MessageAnchor } from "@/src/components/MessageLayer";
import { OfflineSign } from "@/src/components/OfflineSign";
import { useUnreadCount } from "@/src/hooks/use-unread-count";
import { colors, fonts, spacing } from "@/src/theme/tokens";

const EYEBROW: Record<string, string> = { crc: "RESEARCH TEAM", site: "SITE", smo: "SMO" };

export function TabHeader({ title }: { title: string }) {
  const router = useRouter();
  const { user } = useAuth();
  const unread = useUnreadCount();
  const initials = user?.avatar_initials || (user?.full_name || "").split(" ").map((word) => word[0]).join("").slice(0, 2).toUpperCase() || "?";
  return (<>
    <View style={s.header}>
      <View style={{ flex: 1 }}>
        <Text style={s.eyebrow}>{EYEBROW[user?.role || ""] || "PRINCIPAL INVESTIGATOR"}</Text>
        <Text accessibilityRole="header" style={s.title}>{title}</Text>
      </View>
      <OfflineSign />
      <Pressable testID="header-bell" accessibilityRole="button" accessibilityLabel="Notifications" hitSlop={6} onPress={() => router.push("/(app)/notifications")} style={s.round}>
        <Bell size={18} color={colors.primaryFg} />
        {(unread ?? 0) > 0 && <View style={s.unread}><Text style={s.unreadText}>{unread}</Text></View>}
      </Pressable>
      <View style={s.round}><Text style={s.initials}>{initials}</Text></View>
    </View>
    <MessageAnchor />
  </>);
}

const s = StyleSheet.create({
  header: { minHeight: 68, paddingHorizontal: spacing.md, paddingVertical: 11, flexDirection: "row", alignItems: "center", gap: 10, backgroundColor: colors.primaryDeep },
  eyebrow: { color: "rgba(255,255,255,0.7)", fontFamily: fonts.bold, fontSize: 10, letterSpacing: 1 },
  title: { marginTop: 2, color: colors.primaryFg, fontFamily: fonts.bold, fontSize: 18 },
  round: { width: 36, height: 36, borderRadius: 18, alignItems: "center", justifyContent: "center", backgroundColor: colors.overlay20 },
  unread: { position: "absolute", top: -3, right: -3, minWidth: 17, height: 17, paddingHorizontal: 4, borderRadius: 9, alignItems: "center", justifyContent: "center", backgroundColor: colors.destructive },
  unreadText: { color: colors.white, fontFamily: fonts.bold, fontSize: 9.5 },
  initials: { color: colors.primaryFg, fontFamily: fonts.bold, fontSize: 12 },
});
