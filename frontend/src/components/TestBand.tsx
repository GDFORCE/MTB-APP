// The purple band of a test system, over every page, also before the sign-in. A real system never shows it.
import React from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";
import { SafeAreaInsetsContext, useSafeAreaInsets } from "react-native-safe-area-context";
import { router, usePathname } from "expo-router";
import { useAuth } from "@/src/auth/AuthContext";
import { useSystem } from "@/src/lib/system";
import { fonts } from "@/src/theme/tokens";

const dayText = (iso: string) => new Date(`${iso}T12:00:00`).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });

export function TestBand({ children }: { children: React.ReactNode }) {
  const { test, day } = useSystem();
  const { user } = useAuth();
  const insets = useSafeAreaInsets();
  const path = usePathname();
  return <View style={{ flex: 1 }}>
    {test && <Pressable testID="test-band" accessibilityRole="button" disabled={!user || path === "/test-day"} onPress={() => router.push("/(app)/test-day" as never)}
      style={[s.band, { paddingTop: insets.top + 6 }]}>
      <Text style={s.text}>TEST SYSTEM · no real patients{day ? ` · today is set to ${dayText(day)}` : ""}</Text>
    </Pressable>}
    {/* The band already keeps clear of the phone's camera and clock. */}
    <SafeAreaInsetsContext.Provider value={test ? { ...insets, top: 0 } : insets}><View style={{ flex: 1 }}>{children}</View></SafeAreaInsetsContext.Provider>
  </View>;
}

const s = StyleSheet.create({
  band: { backgroundColor: "#7B3FA6", paddingHorizontal: 12, paddingBottom: 6 },
  text: { color: "#FFFFFF", fontFamily: fonts.bold, fontSize: 11.5, textAlign: "center" },
});
