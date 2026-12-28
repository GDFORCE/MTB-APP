import React from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";
import { useRouter } from "expo-router";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { FlaskConical, LayoutGrid, MessageCircle, UserRound } from "lucide-react-native";
import { useTypingSideways } from "@/src/hooks/use-typing-sideways";
import { useMessageUnread } from "@/src/hooks/use-message-unread";
import { colors, fonts, shadows } from "@/src/theme/tokens";

// Sites, patients, and notifications are reached from other sponsor screens.
export type SponsorTab =
  | "dashboard" | "trials" | "chat" | "me" | "sites" | "patients" | "notifs";

const tabs = [
  { key: "dashboard", label: "Dashboard", icon: LayoutGrid, route: "/(app)/sponsor/dashboard" },
  { key: "trials", label: "Trials", icon: FlaskConical, route: "/(app)/sponsor/trials" },
  { key: "chat", label: "Messages", icon: MessageCircle, route: "/(app)/chat" },
  { key: "me", label: "Me", icon: UserRound, route: "/(app)/sponsor/profile" },
] as const;

export function SponsorBottomNav({
  active,
  unread = 0,
  unreadMessages,
}: {
  active: SponsorTab;
  unread?: number;
  /** Messages knows its own number; every other page asks for it. */
  unreadMessages?: number;
}) {
  const router = useRouter();
  const asked = useMessageUnread();
  const insets = useSafeAreaInsets();
  const typing = useTypingSideways();
  const bottomInset = Math.max(insets.bottom, 10);
  if (typing) return null;
  return (
    <View style={[styles.shell, { height: 58 + bottomInset, paddingBottom: bottomInset }]}>
      {tabs.map((tab) => {
        const selected = active === tab.key;
        const Icon = tab.icon;
        // `unread` is still accepted and still drives the header bell on every
        // screen — it just no longer has a tab to badge, since Notifications
        // is not a tab any more.
        const badgeCount = tab.key === "chat" ? unreadMessages ?? asked ?? 0 : 0;
        return (
          <Pressable
            key={tab.key}
            accessibilityRole="button"
            accessibilityState={{ selected }}
            onPress={() => router.replace(tab.route as never)}
            style={({ pressed }) => [styles.item, pressed && { opacity: 0.65 }]}
          >
            <View style={[styles.iconWrap, selected && styles.iconWrapSelected]}>
              <Icon
                size={19}
                strokeWidth={selected ? 2.4 : 1.8}
                color={selected ? colors.primary : colors.mutedFg}
              />
              {badgeCount > 0 ? (
                <View style={styles.badge}>
                  <Text style={styles.badgeText}>{badgeCount}</Text>
                </View>
              ) : null}
            </View>
            <Text style={[styles.label, selected && styles.labelSelected]}>{tab.label}</Text>
          </Pressable>
        );
      })}
    </View>
  );
}

const styles = StyleSheet.create({
  shell: {
    paddingHorizontal: 6,
    paddingTop: 7,
    flexDirection: "row",
    backgroundColor: colors.card,
    borderTopWidth: 1,
    borderTopColor: colors.border,
    ...shadows.sm,
  },
  item: { flex: 1, alignItems: "center", justifyContent: "center", gap: 2 },
  iconWrap: {
    width: 34,
    height: 27,
    borderRadius: 12,
    alignItems: "center",
    justifyContent: "center",
  },
  iconWrapSelected: { backgroundColor: colors.secondary },
  label: { fontFamily: fonts.medium, fontSize: 10, color: colors.mutedFg },
  labelSelected: { color: colors.primary, fontFamily: fonts.semibold },
  badge: {
    position: "absolute",
    right: -3,
    top: -4,
    minWidth: 16,
    height: 16,
    paddingHorizontal: 4,
    borderRadius: 8,
    backgroundColor: colors.destructive,
    borderWidth: 2,
    borderColor: colors.card,
    alignItems: "center",
    justifyContent: "center",
  },
  badgeText: { color: colors.white, fontFamily: fonts.bold, fontSize: 8 },
});
