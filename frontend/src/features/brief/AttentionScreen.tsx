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
import { trialLine } from "@/src/features/clinical/attention";
import { PiBottomNav } from "@/src/features/clinical/components/PiBottomNav";
import { TabHeader } from "@/src/features/clinical/components/TabHeader";
import { deviceToday } from "./recordApi";
import { visitTiming } from "./visitUpdate";
import { VisitSheet, type SheetTarget } from "./VisitSheet";
import { OlderVisitSheet } from "./OlderVisitSheet";
import { olderVisit, type OlderVisit } from "./olderVisit";
import { say } from "@/src/lib/messages";
import { TeamRequestCard } from "@/src/features/trial-team/TeamRequestCard";

// "Needs attention" for a PI or CRC: their own patients' visits today, overdue
// visits and questions the schedule is waiting on (GET /api/brief/attention),
// plus the visits of patients on older trials (GET /api/tasks), so nothing the
// dashboard counts is missing here. A row opens that visit in VisitSheet, where
// it can be updated; a visit of an older trial opens in the same pop-up (OlderVisitSheet).
// A hospital's or SMO's staff see the same cards for the patients they may see (GET /api/site/attention), by patient
// number and with the PI to ask; only that PI and CRC open a patient, so these rows have no button.

type VisitRow = { visit: string; n: number; name: string; date?: string | null; earliest?: string | null; latest?: string | null };
type Decision = { input: string; name: string; askedAt?: string | null };
type PatientRow = {
  patientId: string; patient: string; subjectId?: string | null; trial: string;
  /** The PI who sees the patient; sent to a coordinator only. */
  pi?: string;
  overdue: VisitRow[]; today: VisitRow[]; decisions: Decision[];
};
type Attention = { asOf: string; patients: PatientRow[]; checked: number };
type Item = {
  key: string; patientId: string; patient: string; under: string; what: string; when: string; color: string; pi?: string;
  /** Sorts within a section: smaller first. */
  order: number; target?: SheetTarget; older?: OlderVisit; readOnly?: boolean;
};

const RED = colors.destructive, BLUE = colors.primary, AMBER = "#8F5500", GREY = colors.mutedFg;
const SHOWN = 3;

export default function AttentionScreen() {
  const router = useRouter();
  const { user } = useAuth();
  const staff = user?.role === "pi" || user?.role === "crc";
  const crc = user?.role === "crc";   // for a CRC this page is the "Actions" tab
  const [older, setOlder] = useState<ClinicalDashboardTask[]>([]);
  const [asked, setAsked] = useState<ClinicalDashboardTask[]>([]);
  const [replaced, setReplaced] = useState<ClinicalDashboardTask[]>([]);
  const [others, setOthers] = useState<ClinicalDashboardTask[]>([]);   // what waits for an answer and is not about a patient
  const [data, setData] = useState<Attention | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");
  const [all, setAll] = useState<Record<string, boolean>>({});
  const [target, setTarget] = useState<SheetTarget | null>(null);
  const [olderTarget, setOlderTarget] = useState<OlderVisit | null>(null);

  const load = useCallback(async () => {
    if (!user?.role) return;   // which list to ask for depends on who is signed in
    try {
      const [r, t, a] = await Promise.all([
        staff ? api.get<Attention>("/brief/attention", { params: { asOf: deviceToday() } }) : null,
        api.get<ClinicalDashboardTask[]>(staff ? "/tasks" : "/site/attention"),
        api.get<ClinicalDashboardTask[]>("/trial-access/attention"),
      ]);
      setError("");      // only now: while it is asked again, the page never says that nothing needs attention
      setData(r?.data ?? { asOf: deviceToday(), patients: [], checked: 0 });
      setAsked((a.data || []).filter((x) => staff && x.type === "team_request"));      // an office has them under "Needs your action"
      setReplaced((a.data || []).filter((x) => x.type === "schedule_confirm"));
      setOthers((a.data || []).filter((x) => x.type === "ownership_transfer"));
      setOlder((t.data || []).filter((x) => (!staff || x.source !== "brief") && x.patient_id));
    } catch (e: any) {
      setError(e?.response?.data?.detail || "Couldn't load what needs attention. Pull down to try again.");
    } finally {
      setLoading(false);
    }
  }, [staff, user?.role]);
  useFocusEffect(useCallback(() => { void load(); }, [load]));
  useReconnect(load);

  const { groups, total, patients } = useMemo(() => {
    const overdue: Item[] = [], today: Item[] = [], questions: Item[] = [];
    for (const p of data?.patients || []) {
      const under = [p.subjectId, p.trial].filter(Boolean).join(" · ");
      const who = { patientId: p.patientId, patient: p.patient, under, pi: p.pi };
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
      const item = { key: t.id, patientId: t.patient_id!, patient: staff ? t.subtitle : `Patient ${t.subtitle}`, what: t.visit_name || t.title, readOnly: !staff, pi: staff ? t.pi_name : "",
        older: t.visit_instance_id ? olderVisit(t, t.subtitle) : undefined,
        under: staff ? "" : [trialLine(t), t.pi_name || "No PI yet"].filter(Boolean).join(" · ") };
      if (t.type === "overdue_visit") overdue.push({ ...item, when: `${t.days_overdue || 1} day${t.days_overdue === 1 || !t.days_overdue ? "" : "s"} late`, color: RED, order: -(t.days_overdue || 1) });
      else if (t.type === "window_closes_today") today.push({ ...item, when: "Last day today", color: RED, order: 0 });
      else if (t.type === "visit_today") today.push({ ...item, when: t.due_label === "Window open" ? "Window open" : "Today", color: t.due_label === "Window open" ? GREY : BLUE, order: t.due_label === "Window open" ? 2 : 1 });
    }
    const sorted = (list: Item[]) => list.sort((a, b) => a.order - b.order);
    const g = [
      { id: "today", label: "Visits today", tint: BLUE, action: "Update", items: sorted(today) },
      { id: "overdue", label: "Overdue visits", tint: RED, action: "Update", items: sorted(overdue) },
      { id: "questions", label: "Questions to answer", tint: AMBER, action: "Answer", items: questions },
    ];
    const items = g.flatMap((x) => x.items);
    return { groups: g, total: items.length + asked.length + replaced.length + others.length, patients: new Set(items.map((i) => i.patientId).filter(Boolean)).size };
  }, [asked.length, data, older, others.length, replaced.length, staff]);

  const count = (n: number, one: string) => `${n} ${one}${n === 1 ? "" : "s"}`;
  const openPatient = (id: string, brief: boolean) =>
    router.push({ pathname: brief ? "/(app)/clinical/brief-patient" : "/(app)/clinical/visit-detail", params: { id } });

  return (
    <ScreenContainer>
      {crc || !staff ? <TabHeader title="Needs Attention" />
        : <ScreenHeader eyebrow={total ? [count(total, "item"), patients ? count(patients, "patient") : ""].filter(Boolean).join(" · ") : "Clinical"} title="Needs Attention" />}
      {loading ? (
        <View style={styles.center}>
          <ActivityIndicator color={colors.primary} />
          <Small style={{ marginTop: 10 }}>{staff ? "Checking your patients' schedules…" : "Checking the patients' schedules…"}</Small>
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
              <Small style={styles.message}>{staff ? "No visits today, no overdue visits and no questions waiting." : "No visits today and no overdue visits."}</Small>
            </Card>
          )}
          {groups.filter((g) => g.items.length).map((g) => (
            <View key={g.id} style={styles.card}>
              <View style={styles.head}>
                <Text style={[styles.label, staff ? { color: g.tint } : small.label]}>{g.label}</Text>
                {staff ? <View style={[styles.badge, { backgroundColor: g.tint }]}><Text style={styles.badgeText}>{g.items.length}</Text></View> : <Text style={small.count}>{g.items.length}</Text>}
              </View>
              {(all[g.id] ? g.items : g.items.slice(0, SHOWN)).map((item) => (
                <Pressable
                  key={item.key}
                  testID={`attention-${g.id}-${item.key}`}
                  disabled={item.readOnly}
                  accessibilityRole={item.readOnly ? "text" : "button"}
                  accessibilityLabel={`${item.readOnly ? "" : `${g.action}: `}${item.patient}, ${item.what}, ${item.when}`}
                  onPress={() => item.target ? setTarget(item.target) : item.older ? setOlderTarget(item.older) : openPatient(item.patientId, false)}
                  style={({ pressed }) => [styles.row, item.readOnly && small.row, pressed && { backgroundColor: colors.background }]}
                >
                  {item.readOnly ? <View style={{ flex: 1, minWidth: 0 }}>
                    <View style={small.top}>
                      <Text style={small.patient} numberOfLines={1}>{item.patient}</Text>
                      <Text style={[small.when, item.color === RED && { color: RED }]}>{item.when}</Text>
                    </View>
                    <Text style={small.what}>{item.what}</Text>
                    <Text style={small.what}>{item.under}</Text>
                  </View> : <View style={{ flex: 1, minWidth: 0 }}>
                    <Text style={styles.patient}>{item.patient}</Text>
                    <Text style={styles.what}>{item.what}</Text>
                    {!!item.when && <Text style={[styles.when, { color: item.color }]}>{item.when}</Text>}
                    {!!item.under && <Text style={styles.under} numberOfLines={1}>{item.under}</Text>}
                    {!!item.pi && <Text style={styles.under}>{`PI: ${item.pi}`}</Text>}
                  </View>}
                  {!item.readOnly && <View style={[styles.button, { backgroundColor: `${g.tint}14` }]}><Text style={[styles.buttonText, { color: g.tint }]}>{g.action}</Text></View>}
                </Pressable>
              ))}
              {g.items.length > SHOWN && (
                <Pressable testID={`attention-all-${g.id}`} accessibilityRole="button" onPress={() => setAll((a) => ({ ...a, [g.id]: !a[g.id] }))} style={styles.more}>
                  <Text style={styles.moreText}>{all[g.id] ? "Show less" : `Show all ${g.items.length}`}</Text>
                </Pressable>
              )}
            </View>
          ))}
          {!!replaced.length && (
            <View style={styles.card}>
              <View style={styles.head}>
                <Text style={[styles.label, { color: BLUE }]}>New schedules</Text>
                <View style={[styles.badge, { backgroundColor: BLUE }]}><Text style={styles.badgeText}>{replaced.length}</Text></View>
              </View>
              {replaced.map((x) => <Pressable key={x.id} testID={`attention-${x.id}`} accessibilityRole="button"
                onPress={() => router.push({ pathname: "/(app)/sponsor/schedule-changes", params: { id: x.trial_id || "" } } as never)}
                style={({ pressed }) => [styles.row, pressed && { backgroundColor: colors.background }]}>
                <View style={{ flex: 1, minWidth: 0 }}><Text style={styles.patient}>{x.title}</Text><Text style={styles.what}>{x.subtitle}</Text></View>
                <View style={[styles.button, { backgroundColor: `${BLUE}14` }]}><Text style={[styles.buttonText, { color: BLUE }]}>Open</Text></View>
              </Pressable>)}
            </View>
          )}
          {!!asked.length && (
            <View style={styles.card}>
              <View style={styles.head}>
                <Text style={[styles.label, { color: BLUE }]}>New people</Text>
                <View style={[styles.badge, { backgroundColor: BLUE }]}><Text style={styles.badgeText}>{asked.length}</Text></View>
              </View>
              {asked.map((x) => <TeamRequestCard key={x.id} id={x.request_id || x.id} title={x.title} under={x.subtitle} email={x.email || ""}
                problem={x.problem} name={x.name || "this person"} asker={x.asker || "They"} onAnswered={load} />)}
            </View>
          )}
          {!!others.length && (
            <View style={styles.card} testID="attention-other">
              <View style={styles.head}>
                <Text style={[styles.label, { color: BLUE }]}>Other</Text>
                <View style={[styles.badge, { backgroundColor: BLUE }]}><Text style={styles.badgeText}>{others.length}</Text></View>
              </View>
              {others.map((x) => <Pressable key={x.id} testID={`attention-${x.id}`} accessibilityRole="button" accessibilityLabel={`Open: ${x.title}`}
                onPress={() => router.push("/(app)/ownership-transfer")}
                style={({ pressed }) => [styles.row, pressed && { backgroundColor: colors.background }]}>
                <View style={{ flex: 1, minWidth: 0 }}><Text style={styles.patient}>{x.title}</Text><Text style={styles.what}>{x.subtitle}</Text></View>
                <View style={[styles.button, { backgroundColor: `${BLUE}14` }]}><Text style={[styles.buttonText, { color: BLUE }]}>Open</Text></View>
              </Pressable>)}
            </View>
          )}
        </ScrollView>
      )}
      {crc && <PiBottomNav active="actions" calendarRole="crc" role="crc" />}
      {!staff && <PiBottomNav active="dashboard" calendarRole={user?.role === "site" ? "site" : "smo"} role={user?.role === "site" ? "site" : "smo"} />}
      {!!target && (
        <VisitSheet
          target={target}
          onClose={() => setTarget(null)}
          onSaved={(s, close) => { say(s.title, { detail: s.detail }); if (close) setTarget(null); void load(); }}
          onFullSchedule={() => { const id = target.patientId; setTarget(null); openPatient(id, true); }}
        />
      )}
      {!!olderTarget && <OlderVisitSheet key={olderTarget.id} target={olderTarget} onClose={() => setOlderTarget(null)}
        onSaved={(r) => { say(r.title, { detail: r.detail }); setOlderTarget(null); void load(); }}
        onFullSchedule={() => { const id = olderTarget.patientId; setOlderTarget(null); openPatient(id, false); }} />}
    </ScreenContainer>
  );
}

// A hospital's or SMO's office only reads this list, of everybody's patients: small, and red only for what is late.
const small = StyleSheet.create({
  label: { color: colors.foreground, fontSize: 14 },
  count: { color: colors.mutedFg, fontFamily: fonts.semibold, fontSize: 13 },
  row: { paddingVertical: 8 },
  top: { flexDirection: "row", alignItems: "baseline", gap: 10 },
  patient: { flex: 1, minWidth: 0, color: colors.foreground, fontFamily: fonts.semibold, fontSize: 13 },
  when: { flexShrink: 0, color: colors.mutedFg, fontFamily: fonts.semibold, fontSize: 11.5 },
  what: { marginTop: 1, color: colors.mutedFg, fontFamily: fonts.regular, fontSize: 12, lineHeight: 17 },
});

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
