// "Who may still get in?" on an administrator's Home, while the list of these 3 months is open (owner, 2026-12-28, no. 300).
import React, { useCallback, useState } from "react";
import { Pressable, StyleSheet, View } from "react-native";
import { useRouter } from "expo-router";
import { ChevronRight, UserCheck } from "lucide-react-native";
import { api } from "@/src/api/client";
import { useAuth } from "@/src/auth/AuthContext";
import { Body, Small } from "@/src/components/ui";
import { useLive } from "@/src/hooks/use-live";
import { colors } from "@/src/theme/tokens";
import { longDay } from "./whyChanged";

type Short = { open: boolean; due?: string; done?: number; all?: number };

export function ReviewCard() {
  const router = useRouter();
  const { user } = useAuth();
  const [list, setList] = useState<Short | null>(null);
  const admin = !!user?.org_admin;
  const load = useCallback(async () => {
    if (!admin) { setList(null); return; }
    try { setList((await api.get<Short>("/access-review")).data); } catch { /* the page around it says when nothing loads */ }
  }, [admin]);
  useLive(load, 0);
  if (!admin || !list?.open) return null;
  return (
    <Pressable testID="access-review-card" accessibilityRole="button" onPress={() => router.push("/(app)/org-admin/who-may-get-in" as never)} style={({ pressed }) => [s.card, pressed && { opacity: 0.8 }]}>
      <View style={s.icon}><UserCheck size={20} color={colors.warning} /></View>
      <View style={{ flex: 1, minWidth: 0 }}>
        <Body weight="600">Who may still get in?</Body>
        <Small style={{ marginTop: 2 }}>{`${list.done} of ${list.all} done · please finish by ${longDay(list.due || "")}`}</Small>
      </View>
      <ChevronRight size={18} color={colors.mutedFg} />
    </Pressable>
  );
}

const s = StyleSheet.create({
  card: { flexDirection: "row", alignItems: "center", gap: 12, padding: 14, marginTop: 14, borderRadius: 16, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card },
  icon: { width: 38, height: 38, borderRadius: 12, alignItems: "center", justifyContent: "center", backgroundColor: "rgba(178,106,0,0.12)" },
});
