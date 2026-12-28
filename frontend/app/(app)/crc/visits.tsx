// "See all" behind the visits on a coordinator's Home: what is still to do, and what was recorded.
import React, { useCallback, useMemo, useState } from "react";
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, Text, View } from "react-native";
import { useFocusEffect, useRouter } from "expo-router";
import { CheckCircle2 } from "lucide-react-native";
import { api } from "@/src/api/client";
import { bypassApiCache } from "@/src/api/cache";
import { RefreshControl } from "@/src/components/RefreshControl";
import { ScreenContainer, ScreenHeader } from "@/src/components/ScreenHeader";
import { deviceToday, errorText } from "@/src/features/brief/recordApi";
import { VisitSheet, type SheetTarget } from "@/src/features/brief/VisitSheet";
import { OlderVisitSheet } from "@/src/features/brief/OlderVisitSheet";
import { olderVisit, type OlderVisit } from "@/src/features/brief/olderVisit";
import { briefVisitOf } from "@/src/features/brief/visitUpdate";
import { isLate, visitLists } from "@/src/features/clinical/crcHome";
import type { ClinicalDashboardVisit } from "@/src/features/clinical/dashboard";
import { hasTime, todayWords } from "@/src/features/clinical/visitTime";
import { shortDay } from "@/src/features/clinical/weekStrip";
import { useReconnect } from "@/src/hooks/use-reconnect";
import { colors, fonts, spacing } from "@/src/theme/tokens";
import { say } from "@/src/lib/messages";

const RESULT: Record<string, [string, string]> = {
  completed: ["✓ Done", colors.success], missed: ["Missed", colors.destructive], screen_fail: ["Screen failure", colors.destructive],
  withdrawn: ["Withdrawn", colors.destructive], dropout: ["Dropout", colors.destructive],
};
const AHEAD = 30, BACK = 99;   // the server answers for 100 days at a time
const shift = (iso: string, days: number) => {
  const day = new Date(`${iso}T00:00:00Z`);
  day.setUTCDate(day.getUTCDate() + days);
  return day.toISOString().slice(0, 10);
};

export default function CrcVisits() {
  const router = useRouter();
  const [visits, setVisits] = useState<ClinicalDashboardVisit[] | null>(null);
  const [error, setError] = useState("");
  const [refreshing, setRefreshing] = useState(false);
  const [tab, setTab] = useState<"open" | "done">("open");
  const [sheet, setSheet] = useState<SheetTarget | null>(null);
  const [older, setOlder] = useState<OlderVisit | null>(null);
  const today = deviceToday();

  const load = useCallback(async () => {
    try {
      const read = (from: string, to: string) => api.get<ClinicalDashboardVisit[]>("/calendar/team", { params: { from, to } });
      const [past, ahead] = await Promise.all([read(shift(today, -BACK), today), read(shift(today, 1), shift(today, AHEAD))]);
      setVisits([...past.data, ...ahead.data]);
      setError("");
    } catch (e) {
      setError(errorText(e, "The visits could not be loaded."));
    }
  }, [today]);
  useFocusEffect(useCallback(() => { void load(); }, [load]));
  useReconnect(load);

  const lists = useMemo(() => visitLists(visits || [], today), [visits, today]);
  const rows = lists[tab];
  const openPatient = (visit: ClinicalDashboardVisit) =>
    router.push({ pathname: visit.source === "brief" ? "/(app)/clinical/brief-patient" : "/(app)/clinical/visit-detail", params: { id: visit.patient_id } });
  const open = (visit: ClinicalDashboardVisit) => {
    if (tab === "done") { openPatient(visit); return; }
    const at = briefVisitOf(visit.id);
    if (!at) { setOlder(olderVisit(visit, visit.subject_label || "Subject")); return; }
    setSheet({ patientId: at.patientId, title: visit.subject_label || "Subject", subtitle: "", visit: at.visit, n: at.n });
  };

  return (
    <ScreenContainer>
      <ScreenHeader eyebrow="My patients" title="Visits" />
      <View style={s.tabs}>
        {([["open", "Still to do"], ["done", "Completed & missed"]] as const).map(([key, label]) => (
          <Pressable key={key} testID={`visits-${key}`} accessibilityRole="tab" accessibilityState={{ selected: tab === key }}
            onPress={() => setTab(key)} style={[s.tab, tab === key && s.tabOn]}>
            <Text style={[s.tabText, tab === key && { color: colors.primary }]}>{label}{visits ? `  ${lists[key].length}` : ""}</Text>
          </Pressable>
        ))}
      </View>
      <ScrollView contentContainerStyle={{ padding: spacing.md, paddingBottom: 48, gap: 10 }}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={async () => { setRefreshing(true); bypassApiCache(); await load(); setRefreshing(false); }} />}>
        {!!error && <View style={s.card}><Text style={s.error}>{error}</Text>
          <Pressable accessibilityRole="button" onPress={() => void load()} style={s.again}><Text style={s.link}>Try again</Text></Pressable></View>}
        {!visits && !error && <ActivityIndicator color={colors.primary} style={{ marginTop: 40 }} />}
        {!!visits && !rows.length && <View style={{ alignItems: "center", paddingVertical: 44, gap: 10 }}>
          <CheckCircle2 size={30} color={colors.primary} />
          <Text style={s.who}>{tab === "open" ? "Nothing left to do" : "Nothing recorded yet"}</Text>
          <Text style={s.small}>{tab === "open" ? "No visit is late or planned in the next 30 days." : "Visits you record are listed here."}</Text>
        </View>}
        {rows.map((visit) => {
          const day = (visit.scheduled_date || "").slice(0, 10);
          const late = tab === "open" && isLate(visit, today);
          const now = tab === "open" && !late && day <= today;
          const result = RESULT[visit.status || ""];
          const when = late ? `Late · was planned for ${shortDay(day, today)}`
            : tab === "done" || day > today ? shortDay(day, today)
              : day === today && !hasTime(visit) ? "Today" : todayWords(visit, today);
          return (
            <Pressable key={visit.id} testID={`visit-${visit.id}`} accessibilityRole="button" onPress={() => open(visit)}
              style={({ pressed }) => [s.card, s.row, pressed && { backgroundColor: colors.background }]}>
              <View style={{ flex: 1, minWidth: 0 }}>
                <Text style={s.who}>{visit.subject_label || "Subject"}</Text>
                <Text style={s.what}>{visit.name || "Visit"}</Text>
                {!!visit.pi_name && <Text style={s.small}>{`PI: ${visit.pi_name}`}</Text>}
                <Text style={[s.when, { color: late ? colors.destructive : now ? colors.primary : colors.mutedFg }]}>{when}{visit.protocol_id ? <Text style={s.small}> · {visit.protocol_id}</Text> : null}</Text>
              </View>
              {tab === "done"
                ? <Text style={[s.result, { color: result?.[1] || colors.mutedFg }]}>{result?.[0] || ""}</Text>
                : <View style={[s.button, late && { backgroundColor: colors.destructive }]}><Text style={s.buttonText}>Update</Text></View>}
            </Pressable>
          );
        })}
        {!!visits && <Text style={[s.small, { textAlign: "center", marginTop: 6 }]}>{tab === "open" ? "Late visits and the next 30 days" : "The last 100 days"}</Text>}
      </ScrollView>
      {!!sheet && <VisitSheet target={sheet} onClose={() => setSheet(null)}
        onSaved={(result, close) => { say(result.title, { detail: result.detail }); if (close) setSheet(null); void load(); }}
        onFullSchedule={() => { const id = sheet.patientId; setSheet(null); router.push({ pathname: "/(app)/clinical/brief-patient", params: { id } }); }} />}
      {!!older && <OlderVisitSheet key={older.id} target={older} onClose={() => setOlder(null)}
        onSaved={(result) => { say(result.title, { detail: result.detail }); setOlder(null); void load(); }}
        onFullSchedule={() => { const id = older.patientId; setOlder(null); router.push({ pathname: "/(app)/clinical/visit-detail", params: { id } }); }} />}
    </ScreenContainer>
  );
}

const s = StyleSheet.create({
  tabs: { flexDirection: "row", backgroundColor: colors.card, borderBottomWidth: 1, borderBottomColor: colors.border },
  tab: { flex: 1, minHeight: 48, alignItems: "center", justifyContent: "center", borderBottomWidth: 2, borderBottomColor: "transparent" },
  tabOn: { borderBottomColor: colors.primary },
  tabText: { color: colors.mutedFg, fontFamily: fonts.bold, fontSize: 14 },
  card: { backgroundColor: colors.card, borderRadius: 16, borderWidth: 1, borderColor: colors.border, padding: 14 },
  row: { flexDirection: "row", alignItems: "center", gap: 12 },
  who: { color: colors.foreground, fontFamily: fonts.bold, fontSize: 15 },
  what: { marginTop: 2, color: colors.foreground, fontFamily: fonts.regular, fontSize: 13.5 },
  when: { marginTop: 3, fontFamily: fonts.bold, fontSize: 12.5 },
  small: { color: colors.mutedFg, fontFamily: fonts.regular, fontSize: 12.5 },
  result: { fontFamily: fonts.bold, fontSize: 13 },
  button: { minHeight: 40, paddingHorizontal: 16, borderRadius: 20, backgroundColor: colors.primary, alignItems: "center", justifyContent: "center" },
  buttonText: { color: "#FFFFFF", fontFamily: fonts.bold, fontSize: 13 },
  error: { color: colors.destructive, fontFamily: fonts.regular, fontSize: 13.5 },
  again: { minHeight: 44, justifyContent: "center" },
  link: { color: colors.primary, fontFamily: fonts.bold, fontSize: 14 },
});
