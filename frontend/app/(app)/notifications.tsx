// The bell's list: cards by day; a tap opens the whole message over the blurred list and marks it read.
import { errorText } from "@/src/api/errorText";
import React, { useCallback, useState } from "react";
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, Text, View } from "react-native";
import { useFocusEffect, useRouter } from "expo-router";
import { useReconnect } from "@/src/hooks/use-reconnect";
import { colors, fonts, spacing } from "@/src/theme/tokens";
import { Body, Small } from "@/src/components/ui";
import { RefreshControl } from "@/src/components/RefreshControl";
import { ScreenContainer, ScreenHeader } from "@/src/components/ScreenHeader";
import { NoticeIcon, NoticePopup } from "@/src/components/NoticePopup";
import { grouped, shortWhen, targetOf, type Notice } from "@/src/notifications/notice";
import { useAuth } from "@/src/auth/AuthContext";
import { api } from "@/src/api/client";
import { showNoticeTrial } from "@/src/features/patient/myTrials";
import { refused } from "@/src/lib/messages";

export default function Notifications() {
  const router = useRouter();
  const { user, refresh } = useAuth();
  const [items, setItems] = useState<Notice[] | null>(null);
  const [failed, setFailed] = useState(""), [refreshing, setRefreshing] = useState(false), [clearing, setClearing] = useState(false);
  const [open, setOpen] = useState<Notice | null>(null);

  const load = useCallback(async () => {
    try { const r = await api.get("/notifications"); setItems(r.data); setFailed(""); }
    catch (e) { setFailed(errorText(e, "Couldn’t load your notifications. Try again in a moment.")); }
  }, []);
  useFocusEffect(useCallback(() => { void load(); }, [load]));
  useReconnect(load);

  const read = (which: (n: Notice) => boolean) => setItems((now) => (now ?? []).map((n) => which(n) ? { ...n, read: true } : n));
  const show = (n: Notice) => {
    setOpen(n);
    if (n.kind === "ownership_transfer") void refresh();      // who is administrator may have changed
    if (n.read) return;
    read((x) => x.id === n.id);
    api.post(`/notifications/${n.id}/read`).then(load).catch(() => undefined);      // not saved: it is unread again at the next load
  };
  const readAll = async () => {
    setClearing(true);
    try { await api.post("/notifications/read-all"); read(() => true); void load(); } catch { refused("Couldn’t mark them as read. Check your internet and try again."); } finally { setClearing(false); }
  };
  const close = useCallback(() => setOpen(null), []);
  const target = open ? targetOf(open, user?.role) : null;

  return (
    <ScreenContainer>
      <ScreenHeader eyebrow="Stay updated" title="Notifications" right={items?.some((n) => !n.read) ? (
        <Pressable testID="notif-read-all" accessibilityRole="button" accessibilityLabel="Mark all as read" hitSlop={10} disabled={clearing} onPress={() => void readAll()} style={s.all}>
          {clearing ? <ActivityIndicator size="small" color={colors.white} /> : <Small weight="700" color={colors.white}>Read all</Small>}</Pressable>) : undefined} />
      <ScrollView testID="notif-list" style={s.page} contentContainerStyle={s.body}
        refreshControl={<RefreshControl refreshing={refreshing} tintColor={colors.primary} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} />}>
        {!items ? failed
          ? <View testID="notif-error" style={s.middle}><Small style={{ textAlign: "center" }}>{failed}</Small>
            <Pressable testID="notif-retry" accessibilityRole="button" onPress={() => { setFailed(""); void load(); }} style={s.retry}><Body weight="700" color={colors.white}>Try again</Body></Pressable></View>
          : <ActivityIndicator color={colors.primary} style={{ marginTop: 40 }} />
          : !items.length ? <View style={s.middle}><Small>No notifications yet</Small></View>
            : grouped(items).map(({ group, items: rows }) => (
              <View key={group}><Small weight="700" style={s.day}>{group}</Small>
                {rows.map((n) => (
                  <Pressable key={n.id} testID={`notif-${n.id}`} accessibilityRole="button" accessibilityLabel={`${n.read ? "" : "Unread. "}${n.title}. ${n.body || ""}`} onPress={() => show(n)} style={({ pressed }) => [s.card, pressed && { opacity: 0.7 }]}>
                    <NoticeIcon notice={n} />
                    <View style={{ flex: 1, minWidth: 0 }}>
                      <View style={s.top}><Body weight="700" numberOfLines={1} style={{ flex: 1, fontSize: 15 }}>{n.title}</Body><Small style={{ fontSize: 12 }}>{shortWhen(n.created_at)}</Small>{n.read ? null : <View style={s.dot} />}</View>
                      {n.body ? <Text numberOfLines={2} style={s.text}>{n.body}</Text> : null}
                    </View>
                  </Pressable>))}
              </View>))}
      </ScrollView>
      {open ? <NoticePopup notice={open} target={target} onClose={close} onOpen={() => { close(); if (target) void showNoticeTrial(target.pathname, target.params).then(() => router.push({ pathname: target.pathname as any, params: target.params })); }} /> : null}
    </ScreenContainer>
  );
}
const s = StyleSheet.create({
  page: { flex: 1, backgroundColor: "#E9EEF5" }, body: { width: "100%", maxWidth: 720, alignSelf: "center", paddingHorizontal: 12, paddingBottom: spacing.xxl },
  all: { minHeight: 36, minWidth: 60, alignItems: "flex-end", justifyContent: "center" }, day: { paddingHorizontal: 6, paddingTop: 16, paddingBottom: 8 },
  card: { flexDirection: "row", alignItems: "center", gap: 12, padding: 13, marginBottom: 8, borderRadius: 22, backgroundColor: colors.card },
  top: { flexDirection: "row", alignItems: "center", gap: 8 }, dot: { width: 10, height: 10, borderRadius: 5, backgroundColor: colors.primary },
  text: { marginTop: 2, fontFamily: fonts.regular, fontSize: 14, lineHeight: 20, color: colors.mutedFg },
  middle: { alignItems: "center", gap: 14, marginTop: 48, paddingHorizontal: 24 }, retry: { minHeight: 46, paddingHorizontal: 24, borderRadius: 999, alignItems: "center", justifyContent: "center", backgroundColor: colors.primaryDeep },
});
