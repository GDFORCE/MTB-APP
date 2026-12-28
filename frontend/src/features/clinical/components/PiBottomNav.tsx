import React from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";
import { useRouter } from "expo-router";
import { useTypingSideways } from "@/src/hooks/use-typing-sideways";
import { useMessageUnread } from "@/src/hooks/use-message-unread";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import { CalendarDays, FileText, Home, ListTodo, MessageCircle, User, Users } from "lucide-react-native";

type PiTab = "dashboard" | "trials" | "patients" | "actions" | "messages" | "calendar" | "profile";
export type ClinicalNavRole = "pi" | "crc" | "smo" | "site";

const palette = {
  card: "#FFFFFF",
  border: "#DDE3EA",
  primary: "#1B5FC1",
  secondary: "#E6EEFA",
  muted: "#556275",
};

export function PiBottomNav({
  active,
  calendarRole,
  role = "pi",
}: {
  active: PiTab;
  calendarRole: ClinicalNavRole;
  role?: ClinicalNavRole;
}) {
  const router = useRouter();
  const messageUnread = useMessageUnread();
  const insets = useSafeAreaInsets();
  const typing = useTypingSideways();
  const bottomInset = Math.max(insets.bottom, 10);
  const dashboardRoute = role === "crc"
    ? "/(app)/crc/dashboard"
    : role === "site"
      ? "/(app)/site/dashboard"
      : "/(app)/pi/dashboard";
  const tabs = [
    { key: "dashboard" as const, label: "Dashboard", icon: Home, onPress: () => router.replace(dashboardRoute) },
    role === "crc"
      ? { key: "patients" as const, label: "Patients", icon: Users, onPress: () => router.replace("/(app)/clinical/patients") }
      : { key: "trials" as const, label: "My Trials", icon: FileText, onPress: () => router.replace("/(app)/clinical/my-trials") },
    ...(role === "crc" ? [{ key: "actions" as const, label: "Actions", icon: ListTodo, onPress: () => router.replace("/(app)/clinical/action-board") }] : []),
    { key: "messages" as const, label: "Messages", icon: MessageCircle, onPress: () => router.replace("/(app)/chat") },
    { key: "calendar" as const, label: "Calendar", icon: CalendarDays, onPress: () => router.replace({ pathname: "/(app)/clinical/team-calendar", params: { role: calendarRole } } as never) },
    { key: "profile" as const, label: "Me", icon: User, onPress: () => router.replace("/(app)/clinical/profile") },
  ];

  if (typing) return null;
  return (
    <View style={[styles.shell, { height: 58 + bottomInset, paddingBottom: bottomInset }]}>
      {tabs.map((tab) => {
        const selected = tab.key === active;
        const Icon = tab.icon;
        const badge = tab.key === "messages" && messageUnread ? messageUnread : 0;
        return (
          <Pressable
            key={tab.key}
            testID={`clinical-tab-${tab.key}`}
            accessibilityRole="button"
            accessibilityState={{ selected }}
            onPress={tab.onPress}
            style={({ pressed }) => [styles.item, pressed && { opacity: 0.65 }]}
          >
            <View style={[styles.iconWrap, selected && styles.iconWrapSelected]}>
              <Icon size={19} strokeWidth={selected ? 2.4 : 1.8} color={selected ? palette.primary : palette.muted} />
              {badge > 0 && (
                <View style={styles.badge} pointerEvents="none">
                  <Text style={styles.badgeText}>{badge}</Text>
                </View>
              )}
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
    backgroundColor: palette.card,
    borderTopWidth: 1,
    borderTopColor: palette.border,
    elevation: 8,
    shadowColor: "#0F1B2D",
    shadowOpacity: 0.1,
    shadowRadius: 8,
    shadowOffset: { width: 0, height: -3 },
  },
  item: { flex: 1, alignItems: "center", justifyContent: "center", gap: 2 },
  iconWrap: { width: 34, height: 27, borderRadius: 12, alignItems: "center", justifyContent: "center" },
  iconWrapSelected: { backgroundColor: palette.secondary },
  badge: { position: "absolute", top: -4, right: -3, minWidth: 17, height: 17, paddingHorizontal: 4, borderRadius: 9, backgroundColor: "#C23030", alignItems: "center", justifyContent: "center", borderWidth: 1.5, borderColor: palette.card },
  badgeText: { color: "#FFFFFF", fontSize: 9, fontWeight: "800" },
  label: { fontSize: 10, fontWeight: "500", color: palette.muted },
  labelSelected: { color: palette.primary, fontWeight: "700" },
});
