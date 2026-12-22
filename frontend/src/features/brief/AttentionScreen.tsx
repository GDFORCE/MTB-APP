import React, { useCallback, useMemo, useState } from "react";
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, Text, View } from "react-native";
import { useFocusEffect, useRouter } from "expo-router";
import { AlertTriangle, CheckCircle2 } from "lucide-react-native";
import { useReconnect } from "@/src/hooks/use-reconnect";
import { ScreenContainer, ScreenHeader } from "@/src/components/ScreenHeader";
import { RefreshControl } from "@/src/components/RefreshControl";
import { Body, Card, Small } from "@/src/components/ui";
import { colors, fonts, spacing } from "@/src/theme/tokens";
import { api } from "@/src/api/client";
import { useAuth } from "@/src/auth/AuthContext";
import type { ClinicalDashboardTask } from "@/src/features/clinical/dashboard";
import { deviceToday } from "./recordApi";
import { visitTiming } from "./visitUpdate";
import { SavedToast, VisitSheet, type Saved, type SheetTarget } from "./VisitSheet";

// "Needs attention" for a PI or CRC: their own patients' visits today, overdue
// visits and questions the schedule is waiting on (GET /api/brief/attention),
// plus the visits of patients on older trials (GET /api/tasks), so nothing the
// dashboard counts is missing here. A row opens that visit in VisitSheet, where
// it can be updated; an older trial's patient opens their own page.

type VisitRow = { visit: string; n: number; name: string; date?: string | null; earliest?: string | null; latest?: string | null };
type Decision = { input: string; name: string; askedAt?: string | null };
type PatientRow = {
  patientId: string; patient: string; subjectId?: string | null; trial: string;
  overdue: VisitRow[]; today: VisitRow[]; decisions: Decision[];
};
type Attention = { asOf: string; patients: PatientRow[]; checked: number };
type Item = {
  key: string; patientId: string; patient: string; under: string; what: string; when: string; color: string;
  /** Sorts within a section: smaller first. */
  order: number; target?: SheetTarget; open?: () => void; action?: string;
};

const RED = colors.destructive, BLUE = colors.primary, AMBER = "#8F5500", GREY = colors.mutedFg;
const SHOWN = 3;

export default function AttentionScreen() {
  const router = useRouter();
  const { user } = useAuth();
  const staff = user?.role === "pi" || user?.role === "crc";
  const [older, setOlder] = useState<ClinicalDashboardTask[]>([]);
  const [access, setAccess] = useState<ClinicalDashboardTask[]>([]);
  const [data, setData] = useState<Attention | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");
  const [all, setAll] = useState<Record<string, boolean>>({});
  const [target, setTarget] = useState<SheetTarget | null>(null);
  const [saved, setSaved] = useState<Saved | null>(null);

  const load = useCallback(async () => {
    setError("");
    try {
      const [r, t, a] = await Promise.all([
        api.get<Attention>("/brief/attention", { params: { asOf: deviceToday() } }),
        staff ? api.get<ClinicalDashboardTask[]>("/tasks") : null,
        api.get<ClinicalDashboardTask[]>("/trial-access/attention"),
      ]);
      setData(r.data);
      setAccess(a.data || []);
      setOlder((t?.data || []).filter((x) => x.source !== "brief" && x.patient_id));
    } catch (e: any) {
      setError(e?.response?.data?.detail || "Couldn't load what needs attention. Pull down to try again.");
    } finally {
      setLoading(false);
    }
  }, [staff]);
  useFocusEffect(useCallback(() => { void load(); }, [load]));
  useReconnect(load);

  const { groups, total, patients } = useMemo(() => {
    const overdue: Item[] = [], today: Item[] = [], questions: Item[] = [];
    for (const p of data?.patients || []) {
      const under = [p.subjectId, p.trial].filter(Boolean).join(" · ");
      const who = { patientId: p.patientId, patient: p.patient, under };
      const sheet = { patientId: p.patientId, title: p.patient, subtitle: under };
      [...p.overdue, ...p.today].forEach((v) => {
        const t = visitTiming(v, data!.asOf);
        const late = t.kind === "overdue";
        (late ? overdue : today).push({ ...who, key: `${p.patientId}:${v.visit}#${v.n}`, what: v.name, when: t.label,
          color: late || t.kind === "last" ? RED : t.kind === "today" ? BLUE : GREY,
          order: late ? -t.late : ["last", "today", "open"].indexOf(t.kind), target: { ...sheet, visit: v.visit, n: v.n } });
      });
      p.decisions.forEach((d) => questions.push({ ...who, key: `${p.patientId}:${d.input}`, what: d.name,
        when: d.askedAt ? `Asked at ${d.askedAt}` : "", color: AMBER, order: 0, target: { ...sheet, input: d.input, inputName: d.name } }));
    }
    for (const t of older) {
      const item = { key: t.id, patientId: t.patient_id!, patient: t.subtitle, under: "", what: t.visit_name || t.title };
      if (t.type === "overdue_visit") overdue.push({ ...item, when: `${t.days_overdue || 1} day${t.days_overdue === 1 || !t.days_overdue ? "" : "s"} late`, color: RED, order: -(t.days_overdue || 1) });
      else if (t.type === "window_closes_today") today.push({ ...item, when: "Last day today", color: RED, order: 0 });
      else if (t.type === "visit_today") today.push({ ...item, when: "Today", color: BLUE, order: 1 });
    }
    const sorted = (list: Item[]) => list.sort((a, b) => a.order - b.order);
    const g = [
      { id: "today", label: "Visits today", tint: BLUE, action: "Open", items: sorted(today) },
      { id: "overdue", label: "Overdue visits", tint: RED, action: "Update", items: sorted(overdue) },
      { id: "questions", label: "Questions to answer", tint: AMBER, action: "Answer", items: questions },
      { id: "access", label: "Trial access", tint: BLUE, action: "Open", items: access.map((x): Item => {
        const asked = x.type === "trial_access_request";
        return { key: x.id, patientId: "", patient: x.subtitle, under: "", what: x.title, order: 0,
          when: asked ? "Waiting for your answer" : "New", color: asked ? AMBER : colors.success, action: asked ? "Answer" : "Open",
          open: () => router.push(asked ? { pathname: "/(app)/org-admin/trial-access-requests", params: { tab: "others" } }
            : { pathname: "/(app)/clinical/trial-summary", params: { id: x.trial_id } }) };
      }) },
    ];
    const items = g.flatMap((x) => x.items);
    return { groups: g, total: items.length, patients: new Set(items.map((i) => i.patientId).filter(Boolean)).size };
  }, [access, data, older, router]);

  const count = (n: number, one: string) => `${n} ${one}${n === 1 ? "" : "s"}`;
  const openPatient = (id: string, brief: boolean) =>
    router.push({ pathname: brief ? "/(app)/clinical/brief-patient" : "/(app)/clinical/visit-detail", params: { id } });

  return (
    <ScreenContainer>
      <ScreenHeader eyebrow={total ? [count(total, "item"), patients ? count(patients, "patient") : ""].filter(Boolean).join(" · ") : "Clinical"} title="Needs Attention" />
      {loading ? (
        <View style={styles.center}>
          <ActivityIndicator color={colors.primary} />
          <Small style={{ marginTop: 10 }}>Checking your patients' schedules…</Small>
        </View>
      ) : (
        <ScrollView
          contentContainerStyle={styles.content}
          showsVerticalScrollIndicator={false}
          refreshControl={<RefreshControl refreshing={refreshing} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} />}
        >
          {!!error && (
            <Card style={styles.empty}>
              <AlertTriangle size={30} color={colors.warning} />
              <Body weight="700" style={{ marginTop: 10 }}>{data ? "Couldn't refresh" : "Couldn't load"}</Body>
              <Small style={styles.message}>{error}</Small>
            </Card>
          )}
          {!error && !total && (
            <Card style={styles.empty}>
              <CheckCircle2 size={30} color={colors.primary} />
              <Body weight="700" style={{ marginTop: 10 }}>Nothing needs you today</Body>
              <Small style={styles.message}>No visits today, no overdue visits and no questions waiting.</Small>
            </Card>
          )}
          {groups.filter((g) => g.items.length).map((g) => (
            <View key={g.id} style={styles.card}>
              <View style={styles.head}>
                <Text style={[styles.label, { color: g.tint }]}>{g.label}</Text>
                <View style={[styles.badge, { backgroundColor: g.tint }]}><Text style={styles.badgeText}>{g.items.length}</Text></View>
              </View>
              {(all[g.id] ? g.items : g.items.slice(0, SHOWN)).map((item) => (
                <Pressable
                  key={item.key}
                  testID={`attention-${g.id}-${item.key}`}
                  accessibilityRole="button"
                  accessibilityLabel={`${item.action || g.action}: ${item.patient}, ${item.what}, ${item.when}`}
                  onPress={() => item.open ? item.open() : (item.target ? setTarget(item.target) : openPatient(item.patientId, false))}
                  style={({ pressed }) => [styles.row, pressed && { backgroundColor: colors.background }]}
                >
                  <View style={{ flex: 1, minWidth: 0 }}>
                    <Text style={styles.patient}>{item.patient}</Text>
                    <Text style={styles.what}>{item.what}</Text>
                    {!!item.when && <Text style={[styles.when, { color: item.color }]}>{item.when}</Text>}
                    {!!item.under && <Text style={styles.under} numberOfLines={1}>{item.under}</Text>}
                  </View>
                  <View style={[styles.button, { backgroundColor: `${g.tint}14` }]}><Text style={[styles.buttonText, { color: g.tint }]}>{item.action || g.action}</Text></View>
                </Pressable>
              ))}
              {g.items.length > SHOWN && (
                <Pressable testID={`attention-all-${g.id}`} accessibilityRole="button" onPress={() => setAll((a) => ({ ...a, [g.id]: !a[g.id] }))} style={styles.more}>
                  <Text style={styles.moreText}>{all[g.id] ? "Show less" : `Show all ${g.items.length}`}</Text>
                </Pressable>
              )}
            </View>
          ))}
        </ScrollView>
      )}
      {!!saved && !target && <SavedToast saved={saved} onDone={() => setSaved(null)} />}
      {!!target && (
        <VisitSheet
          target={target}
          onClose={() => setTarget(null)}
          onSaved={(s, close) => { setSaved(s); if (close) setTarget(null); void load(); }}
          onFullSchedule={() => { const id = target.patientId; setTarget(null); openPatient(id, true); }}
        />
      )}
    </ScreenContainer>
  );
}

const styles = StyleSheet.create({
  content: { padding: spacing.md, paddingBottom: 110, gap: 12 },
  center: { flex: 1, alignItems: "center", justifyContent: "center" },
  empty: { alignItems: "center", paddingVertical: 32 },
  message: { textAlign: "center", marginTop: 6 },
  card: { backgroundColor: colors.card, borderRadius: 18, borderWidth: 1, borderColor: colors.border, overflow: "hidden" },
  head: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", paddingHorizontal: 14, paddingVertical: 11 },
  label: { fontFamily: fonts.bold, fontSize: 16 },
  badge: { minWidth: 24, height: 24, borderRadius: 12, paddingHorizontal: 6, alignItems: "center", justifyContent: "center" },
  badgeText: { color: "#FFFFFF", fontFamily: fonts.bold, fontSize: 12 },
  row: { flexDirection: "row", alignItems: "center", gap: 12, paddingHorizontal: 14, paddingVertical: 11, borderTopWidth: 1, borderTopColor: colors.border },
  patient: { color: colors.foreground, fontFamily: fonts.bold, fontSize: 15 },
  what: { marginTop: 2, color: colors.foreground, fontFamily: fonts.regular, fontSize: 13.5 },
  when: { marginTop: 2, fontFamily: fonts.bold, fontSize: 13 },
  under: { marginTop: 2, color: colors.mutedFg, fontFamily: fonts.regular, fontSize: 12.5 },
  button: { minHeight: 44, minWidth: 76, paddingHorizontal: 14, borderRadius: 22, alignItems: "center", justifyContent: "center" },
  buttonText: { fontFamily: fonts.bold, fontSize: 13.5 },
  more: { minHeight: 46, alignItems: "center", justifyContent: "center", borderTopWidth: 1, borderTopColor: colors.border },
  moreText: { color: colors.primary, fontFamily: fonts.bold, fontSize: 13.5 },
});
