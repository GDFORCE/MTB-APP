// Who took a file with patients in it, when, what for and which patient numbers it held (2026-12-28, owner, no. 312). For
// an organization's administrator (its own people) and for MTB. Never a patient's name.
import React, { useCallback, useEffect, useState } from "react";
import { ActivityIndicator, FlatList, Pressable, StyleSheet, Text, View } from "react-native";
import { router } from "expo-router";
import { ScreenHeader } from "@/src/components/ScreenHeader";
import { RefreshControl } from "@/src/components/RefreshControl";
import { bypassApiCache } from "@/src/api/cache";
import { api } from "@/src/api/client";
import { errorText } from "@/src/api/errorText";
import { useReconnect } from "@/src/hooks/use-reconnect";
import { roleText } from "@/src/features/audit/api";
import { colors, fonts } from "@/src/theme/tokens";
import { numbersText } from "./why";

type Row = { id: string; at: string; who: string; role: string; org: string; file: string; form: string; why: string; patients: string[]; trials: string[] };
const when = (iso: string) => new Date(iso).toLocaleString("en-GB", { day: "numeric", month: "short", year: "numeric", hour: "2-digit", minute: "2-digit" });

export function DownloadsScreen() {
  const [rows, setRows] = useState<Row[] | null>(null);
  const [next, setNext] = useState<string | null>(null);
  const [error, setError] = useState("");
  const [open, setOpen] = useState<string | null>(null);          // the row whose numbers are all shown
  const [busy, setBusy] = useState(false);
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    try {
      const { data } = await api.get("/downloads");
      setRows(data.items); setNext(data.next); setError("");
    } catch (e) { setError(errorText(e, "Couldn't load the list. Check your internet and try again.")); }
  }, []);
  useEffect(() => { void load(); }, [load]);
  useReconnect(load);
  const more = async () => {
    if (!next || busy) return;
    setBusy(true);
    try {
      const { data } = await api.get("/downloads", { params: { before: next } });
      setRows((now) => [...(now ?? []), ...data.items.filter((r: Row) => !(now ?? []).some((x) => x.id === r.id))]); setNext(data.next);
    } catch { /* the button stays, to press again */ }
    finally { setBusy(false); }
  };

  return <View style={{ flex: 1, backgroundColor: colors.background }}>
    <ScreenHeader eyebrow="Reports" title="Downloads" onBack={() => router.canGoBack() ? router.back() : router.replace("/")} />
    {!rows ? <View style={s.middle}>
      {error ? <><Text style={s.meta}>{error}</Text><Pressable testID="downloads-retry" onPress={() => void load()} style={s.retry}><Text style={s.retryText}>Try again</Text></Pressable></>
        : <ActivityIndicator color={colors.primary} />}
    </View> : <FlatList testID="downloads-list" data={rows} keyExtractor={(r) => r.id} contentContainerStyle={s.list}
      refreshControl={<RefreshControl refreshing={refreshing} tintColor={colors.primary} onRefresh={async () => { setRefreshing(true); bypassApiCache(); await load(); setRefreshing(false); }} />}
      ListHeaderComponent={<Text style={[s.meta, { marginBottom: 12 }]}>Every file with patients in it that somebody downloaded: who, when, what for, and which patients.</Text>}
      ListEmptyComponent={<Text style={s.meta}>No file with patients was downloaded yet.</Text>}
      renderItem={({ item: r }) => <View testID="download-row" style={s.row}>
        <View style={s.between}><Text style={s.file}>{r.file}</Text><Text style={s.meta}>{r.form}</Text></View>
        <Text style={s.who}>{[r.who, roleText(r.role), r.org].filter(Boolean).join(" · ")}</Text>
        <Text style={s.meta}>{when(r.at)}</Text>
        <Text style={s.why}>{r.why}</Text>
        {!!r.trials.length && <Text style={s.meta}>{r.trials.length > 4 ? `${r.trials.length} trials` : r.trials.join(", ")}</Text>}
        <Pressable accessibilityRole="button" disabled={r.patients.length <= 6} onPress={() => setOpen(open === r.id ? null : r.id)}>
          <Text style={s.meta}>{r.patients.length ? `Patients: ${numbersText(r.patients, open === r.id ? 1e9 : 6)}` : "No patients in it"}</Text>
        </Pressable>
      </View>}
      ListFooterComponent={next ? <Pressable testID="downloads-more" onPress={() => void more()} style={s.more}><Text style={s.moreText}>{busy ? "Loading…" : "Show older"}</Text></Pressable> : null} />}
  </View>;
}

const s = StyleSheet.create({
  middle: { flex: 1, alignItems: "center", justifyContent: "center", padding: 28, gap: 14 },
  list: { width: "100%", maxWidth: 720, alignSelf: "center", padding: 16, paddingBottom: 40 },
  row: { marginBottom: 10, padding: 14, gap: 3, borderRadius: 16, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card },
  between: { flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: 10 },
  file: { flex: 1, color: colors.foreground, fontFamily: fonts.semibold, fontSize: 15 },
  who: { color: colors.foreground, fontFamily: fonts.medium, fontSize: 13.5 },
  why: { marginTop: 4, color: colors.primary, fontFamily: fonts.semibold, fontSize: 13.5 },
  meta: { color: colors.mutedFg, fontFamily: fonts.regular, fontSize: 13, lineHeight: 19 },
  retry: { paddingHorizontal: 20, paddingVertical: 12, borderRadius: 999, backgroundColor: colors.primary },
  retryText: { color: colors.white, fontFamily: fonts.semibold, fontSize: 14 },
  more: { minHeight: 46, alignItems: "center", justifyContent: "center" },
  moreText: { color: colors.primary, fontFamily: fonts.semibold, fontSize: 14 },
});
