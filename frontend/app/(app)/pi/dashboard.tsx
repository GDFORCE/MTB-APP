import React, { useCallback, useMemo, useState } from "react";
import { useReconnect } from "@/src/hooks/use-reconnect";
import { UnsavedTrialPrompt } from "@/src/features/brief/UnsavedTrialPrompt";
import { View, ScrollView, Pressable, StyleSheet, StatusBar, Text, ActivityIndicator, Modal, TextInput } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { useFocusEffect, useRouter } from "expo-router";
import { LinearGradient } from "expo-linear-gradient";
import Svg, { Path, Circle } from "react-native-svg";
import {
  Bell, Sun, Users, FileText, Stethoscope, ArrowUpRight, ChevronRight, FilePlus2, UserPlus,
  ListTodo, AlertTriangle, ClipboardCheck, Home, Calendar as CalIcon, X, CheckCircle2,
} from "lucide-react-native";
import { useAuth } from "@/src/auth/AuthContext";
import { api } from "@/src/api/client";
import { deviceToday } from "@/src/features/brief/recordApi";
import { useUnreadCount } from "@/src/hooks/use-unread-count";
import {
  AnimatedCount,
  ClinicalDashboard,
  ClinicalDashboardTask,
  ClinicalDashboardVisit,
  DashboardReveal,
  useAnimatedProgress,
} from "@/src/features/clinical/dashboard";
import { attentionRows, AttentionRow } from "@/src/features/clinical/attention";
import { SavedToast, VisitSheet, type Saved, type SheetTarget } from "@/src/features/brief/VisitSheet";
import { briefVisitOf } from "@/src/features/brief/visitUpdate";
import { AttentionBlock } from "@/src/features/clinical/components/AttentionBlock";
import { PiBottomNav } from "@/src/features/clinical/components/PiBottomNav";

const C = {
  bg: "#F4F6F9", surface: "#EDF1F6", card: "#FFFFFF", fg: "#0F1B2D", muted: "#556275", border: "#DDE3EA",
  primary: "#1B5FC1", primaryDeep: "#0D2A4F", primaryFg: "#FFFFFF", secondary: "#E6EEFA",
  accent: "#0B8074", accentFg: "#0B4F48", info: "#2D6CB5", violet: "#5E4DB2",
  warning: "#B26A00", success: "#1E7A46", destructive: "#C23030",
  dawnFrom: "#2A6FD0", dawnMid: "#1B5FC1", dawnTo: "#0D2A4F",
};
const DAWN = [C.dawnFrom, C.dawnMid, C.dawnTo] as const;

// GET /api/tasks item — action queue computed server-side for site staff.
type Task = ClinicalDashboardTask;
type TeamVisit = ClinicalDashboardVisit;

const VISIT_STATUS_OPTIONS = [
  { value: "scheduled", label: "Scheduled" },
  { value: "upcoming", label: "Upcoming" },
  { value: "completed", label: "Completed" },
  { value: "screen_fail", label: "Screen Failure" },
  { value: "dropout", label: "Dropout" },
  { value: "withdrawn", label: "Withdrawn" },
] as const;

// My Trials cards on the dashboard; the rest are on the My Trials page.
const TRIALS_SHOWN = 3;

// Last dashboard answer per signed-in user, kept while the app is open.
let dashboardCache: { key: string; data: any } | null = null;

export default function PiDashboard() {
  const router = useRouter();
  const { user } = useAuth();
  // SMO and Site accounts share the de-identified operational dashboard.
  const isSmo = user?.role === "smo" || user?.role === "site";
  const navRole = user?.role === "site" ? "site" : user?.role === "smo" ? "smo" : "pi";
  const unread = useUnreadCount();
  const [trials, setTrials] = useState<any[]>([]);
  const [patients, setPatients] = useState<any[]>([]);
  const [tasks, setTasks] = useState<Task[]>([]);
  // Trials other people asked for or shared: listed under Needs attention, never counted as visits or reviews.
  const [accessTasks, setAccessTasks] = useState<Task[]>([]);
  const [upcomingVisits, setUpcomingVisits] = useState<TeamVisit[]>([]);
  const [siteCount, setSiteCount] = useState(0);
  const [smoSponsorCount, setSmoSponsorCount] = useState(0);
  const [dashboard, setDashboard] = useState<ClinicalDashboard | null>(null);
  const [loading, setLoading] = useState(true);
  const [loadError, setLoadError] = useState("");
  const [editingVisit, setEditingVisit] = useState<TeamVisit | null>(null);
  const [visitForm, setVisitForm] = useState({ dateISO: "", status: "", note: "" });
  const [savingVisit, setSavingVisit] = useState(false);
  const [visitSaveError, setVisitSaveError] = useState("");

  const cacheKey = `${user?.id ?? ""}:${user?.role ?? ""}`;

  const applyDashboard = useCallback((data: any) => {
    if (isSmo) {
      setTrials(Array.isArray(data.trials) ? data.trials : []);
      setPatients(Array.isArray(data.subjects) ? data.subjects : []);
      setTasks(Array.isArray(data.tasks) ? data.tasks : []);
    } else {
      setDashboard(data);
      setTrials(Array.isArray(data.trials) ? data.trials : []);
      setPatients(Array.isArray(data.patients) ? data.patients : []);
      setTasks(Array.isArray(data.tasks) ? data.tasks : []);
      setUpcomingVisits(Array.isArray(data.upcoming_visits) ? data.upcoming_visits : []);
    }
    setAccessTasks(Array.isArray(data.access_tasks) ? data.access_tasks : []);
    setSiteCount(Number(data.totals?.sites || 0));
    setSmoSponsorCount(Number(data.totals?.sponsors || 0));
  }, [isSmo]);

  const loadDashboard = useCallback(async () => {
    if (!user?.role) return;   // which dashboard to ask for depends on who is signed in
    // Coming back to the dashboard shows the last answer at once and refreshes
    // quietly; the "–" placeholders appear only on the very first load.
    const cached = dashboardCache?.key === cacheKey ? dashboardCache.data : null;
    if (cached) { applyDashboard(cached); setLoading(false); } else setLoading(true);
    setLoadError("");
    try {
      const response = await api.get(isSmo ? (user?.role === "site" ? "/site/dashboard" : "/smo/dashboard") : "/pi/dashboard");
      const data = response.data || {};
      dashboardCache = { key: cacheKey, data };
      applyDashboard(data);
    } catch (error: any) {
      setLoadError(error?.response?.data?.detail || "Couldn't load your dashboard.");
    } finally {
      setLoading(false);
    }
  }, [isSmo, user?.role, cacheKey, applyDashboard]);

  // On every return too, so a visit updated on another screen is not still listed here.
  useFocusEffect(useCallback(() => { void loadDashboard(); }, [loadDashboard]));
  useReconnect(loadDashboard);

  const trialById = useMemo(() => Object.fromEntries(trials.map((t: any) => [t.id, t])), [trials]);
  // Newest first; a trial with no creation date keeps the server's order, after the dated ones.
  const latestTrials = useMemo(() => {
    const added = (t: any) => Date.parse(t.created_at || "") || 0;
    return [...trials].sort((a, b) => added(b) - added(a)).slice(0, TRIALS_SHOWN);
  }, [trials]);
  // PI review queue = trials awaiting schedule sign-off (server type schedule_review).
  const reviews = useMemo(() => tasks.filter(t => t.type === "schedule_review"), [tasks]);
  const overdueVisits = useMemo(() => tasks.filter(t => t.type === "overdue_visit"), [tasks]);
  const attention = useMemo(() => attentionRows([...tasks, ...accessTasks]), [accessTasks, tasks]);
  const sponsorCount = useMemo(
    () => isSmo ? smoSponsorCount : (dashboard?.totals.sponsors
      ?? new Set(trials.map((t: any) => t.sponsor_name).filter(Boolean)).size),
    [dashboard?.totals.sponsors, isSmo, smoSponsorCount, trials],
  );
  const siteTotal = useMemo(
    () => isSmo ? siteCount : (dashboard?.totals.sites
      ?? new Set(upcomingVisits.map(visit => visit.site).filter(Boolean)).size),
    [dashboard?.totals.sites, isSmo, siteCount, upcomingVisits],
  );

  const firstName = (user?.full_name || "").split(" ").pop() || "";
  const initials = user?.avatar_initials || (user?.full_name || "").split(" ").map(w => w[0]).slice(0, 2).join("").toUpperCase() || "?";
  const todayLabel = new Date().toLocaleDateString("en-GB", { weekday: "long", day: "numeric", month: "long" });
  const todayIso = deviceToday();
  const visitsToday = useMemo(
    () => upcomingVisits.filter(visit => visit.scheduled_date?.slice(0, 10) === todayIso),
    [todayIso, upcomingVisits],
  );
  const completedToday = dashboard?.today.completed
    ?? visitsToday.filter(visit => visit.status === "completed").length;
  const totalToday = dashboard?.today.total ?? visitsToday.length;
  const dayProgress = loading || totalToday === 0 ? 0 : completedToday / totalToday;
  const weekLoad = useMemo(() => {
    const today = new Date();
    const monday = new Date(today);
    if (isSmo) monday.setDate(today.getDate() - ((today.getDay() + 6) % 7));
    monday.setHours(0, 0, 0, 0);
    return Array.from({ length: 7 }, (_, index) => {
      const date = new Date(monday);
      date.setDate(monday.getDate() + index);
      const next = new Date(date);
      next.setDate(date.getDate() + 1);
      const dayKey = date.toLocaleDateString("sv-SE");
      const count = isSmo ? tasks.filter((task) => {
        if (!task.due) return false;
        const due = new Date(task.due);
        return due >= date && due < next;
      }).length : upcomingVisits.filter((visit) => visit.scheduled_date?.slice(0, 10) === dayKey).length;
      return {
        label: date.toLocaleDateString("en-GB", { weekday: "long" }),
        count,
        today: date.toDateString() === today.toDateString(),
      };
    });
  }, [isSmo, tasks, upcomingVisits]);

  const openVisit = (visit: TeamVisit) => {
    router.push({
      pathname: visit.source === "brief" ? "/(app)/clinical/brief-patient" : "/(app)/clinical/visit-detail",
      params: { id: visit.patient_id },
    });
  };

  // A brief patient's visit or question opens in place, to be updated there; an older trial's patient opens their page.
  const [sheet, setSheet] = useState<SheetTarget | null>(null);
  const [saved, setSaved] = useState<Saved | null>(null);
  const openAttention = (row: AttentionRow) => {
    if (row.kind === "trial_access_request") { router.push({ pathname: "/(app)/org-admin/trial-access-requests", params: { tab: "others" } }); return; }
    if (row.kind === "trial_access_allowed") { router.push({ pathname: "/(app)/clinical/trial-summary", params: { id: row.trialId } }); return; }
    if (row.brief && (row.visitKey || row.input)) {
      const [visit, n] = (row.visitKey || "").split("#");
      setSaved(null);
      setSheet({ patientId: row.patientId, title: row.subject, subtitle: "", visit: visit || undefined, n: Number(n) || 1,
        input: row.input, inputName: row.input ? row.what : undefined });
      return;
    }
    router.push({
      pathname: row.brief ? "/(app)/clinical/brief-patient" : "/(app)/clinical/visit-detail",
      params: { id: row.patientId },
    });
  };

  const openVisitUpdate = (visit: TeamVisit) => {
    if (visit.source === "brief") {
      // The same sheet Needs attention opens; tapping the card itself still opens the full schedule.
      const at = briefVisitOf(visit.id);
      if (!at) { openVisit(visit); return; }
      setSaved(null);
      setSheet({ patientId: at.patientId, title: visit.subject_label || "Participant", subtitle: "", visit: at.visit, n: at.n });
      return;
    }
    setVisitSaveError("");
    setVisitForm({
      dateISO: (visit.scheduled_date || "").slice(0, 10),
      status: visit.status || "upcoming",
      note: (visit as any).note || "",
    });
    setEditingVisit(visit);
  };

  const saveVisitUpdate = async () => {
    if (!editingVisit || savingVisit) return;
    const patch: Record<string, string> = {};
    if (visitForm.dateISO && visitForm.dateISO !== (editingVisit.scheduled_date || "").slice(0, 10)) patch.scheduled_date = visitForm.dateISO;
    if (visitForm.status && visitForm.status !== editingVisit.status) patch.status = visitForm.status;
    if (visitForm.note !== ((editingVisit as any).note || "")) patch.note = visitForm.note;
    if (Object.keys(patch).length === 0) { setEditingVisit(null); return; }

    setSavingVisit(true);
    setVisitSaveError("");
    try {
      const response = await api.patch(`/visit-instances/${editingVisit.id}`, patch);
      const updated = response.data as TeamVisit;
      setUpcomingVisits(current => current.map(visit => visit.id === updated.id ? { ...visit, ...updated } : visit));
      setEditingVisit(null);
    } catch (error: any) {
      setVisitSaveError(error?.response?.data?.detail || "Couldn't save this visit update. Please try again.");
    } finally {
      setSavingVisit(false);
    }
  };

  return (
    <View style={{ flex: 1, backgroundColor: C.bg }}>
      <StatusBar barStyle="light-content" backgroundColor={C.primaryDeep} />
      <UnsavedTrialPrompt />
      <ScrollView style={{ flex: 1 }} contentContainerStyle={{ paddingBottom: 110 }} showsVerticalScrollIndicator={false}>
        {/* Dawn hero */}
        <LinearGradient colors={DAWN as any} start={{ x: 0, y: 0 }} end={{ x: 1, y: 1 }} style={pi.hero}>
          <LinearGradient colors={[C.primaryDeep, "rgba(13,42,79,0.55)", "rgba(13,42,79,0)"] as any} style={StyleSheet.absoluteFill} />
          <View style={{ position: "absolute", right: -48, top: -48, width: 240, height: 240, opacity: 0.85 }} pointerEvents="none">
            <Svg viewBox="0 0 200 200" width={240} height={240}>
              <Path d="M30 110 a70 70 0 0 1 140 0" stroke="rgba(255,255,255,0.25)" strokeWidth="1.5" fill="none" />
              <Path d="M52 110 a48 48 0 0 1 96 0" stroke="rgba(255,255,255,0.25)" strokeWidth="1" fill="none" />
              <Circle cx="100" cy="110" r="22" stroke="rgba(255,255,255,0.15)" strokeWidth="1" fill="none" />
            </Svg>
          </View>
          <SafeAreaView edges={["top"]}>
            <View style={pi.heroTop}>
              <View style={{ flex: 1, minWidth: 0 }}>
                <Text maxFontSizeMultiplier={1.15} style={pi.eyebrowLight}>{user?.role === "site" ? "SITE · OPERATIONS" : isSmo ? "SMO · SITE MANAGEMENT" : "PRINCIPAL INVESTIGATOR"}</Text>
                <View style={{ flexDirection: "row", alignItems: "center", gap: 8, marginTop: 4 }}>
                  <Text maxFontSizeMultiplier={1.15} style={pi.heroTitle}>{firstName ? `Hi, ${isSmo ? firstName : `Dr. ${firstName}`}` : "Hello"}</Text>
                  <Sun size={20} color="rgba(255,255,255,0.80)" />
                </View>
              </View>
              <Pressable testID="pi-bell" onPress={() => router.push("/(app)/notifications")} style={pi.iconBtn}>
                <Bell size={20} color={C.primaryFg} />
                {unread != null && unread > 0 && (
                  <View style={pi.bellBadge}><Text style={pi.bellBadgeText}>{unread > 9 ? "9+" : unread}</Text></View>
                )}
              </Pressable>
              <Pressable testID="pi-avatar" onPress={() => router.push("/(app)/clinical/profile")} style={pi.iconBtn}>
                <Text style={{ color: C.primaryFg, fontWeight: "700", fontSize: 13 }}>{initials}</Text>
              </Pressable>
            </View>
            <View style={pi.dayDeck}>
              <Ring value={dayProgress} size={84} stroke={7}>
                <Text style={{ color: C.primaryFg, fontWeight: "700", fontSize: 22, lineHeight: 24, fontVariant: ["tabular-nums"] }}>
                  {loading ? "–" : isSmo ? reviews.length : `${completedToday}/${visitsToday.length}`}
                </Text>
                <Text style={{ color: "rgba(255,255,255,0.70)", fontSize: 8, fontWeight: "700", letterSpacing: 1.4, marginTop: 2 }}>
                  {isSmo ? "REVIEWS" : "VISITS"}
                </Text>
              </Ring>
              <View style={{ flex: 1, minWidth: 0, marginLeft: 16 }}>
                <Text maxFontSizeMultiplier={1.15} style={pi.eyebrowLight}>{todayLabel.toUpperCase()}</Text>
                <Text maxFontSizeMultiplier={1.15} style={pi.heroSubtitle}>{isSmo ? "Your network today" : "Your review queue"}</Text>
                <View style={{ flexDirection: "row", gap: 8, marginTop: 10, flexWrap: "wrap" }}>
                  <View style={pi.heroChip}><ListTodo size={13} color={C.primaryFg} /><Text maxFontSizeMultiplier={1.15} style={pi.heroChipText}>{loading ? "–" : (dashboard?.today.pending ?? tasks.length)} pending</Text></View>
                  <View style={[pi.heroChip, !loading && overdueVisits.length > 0 && { backgroundColor: "rgba(194,48,48,0.30)" }]}>
                    <AlertTriangle size={13} color={C.primaryFg} /><Text maxFontSizeMultiplier={1.15} style={pi.heroChipText}>{loading ? "–" : (dashboard?.today.overdue ?? overdueVisits.length)} overdue</Text>
                  </View>
                </View>
              </View>
            </View>
          </SafeAreaView>
        </LinearGradient>

        <View style={{ marginTop: -40, paddingHorizontal: 16, paddingBottom: 24 }}>
          {!!loadError && <DashboardError message={loadError} onRetry={loadDashboard} />}
          {/* Stat tiles */}
          <DashboardReveal delay={40} style={{ flexDirection: "row", gap: 7 }}>
            <Stat compact icon={FileText} iconColor={C.info} iconBg="rgba(45,108,181,0.12)" glow="rgba(45,108,181,0.20)" value={loading ? null : trials.length} label="Total Trials" onPress={() => router.push("/(app)/clinical/my-trials")} />
            <Stat compact icon={Stethoscope} iconColor={C.accent} iconBg="rgba(11,128,116,0.15)" glow="rgba(11,128,116,0.20)" value={loading ? null : sponsorCount} label="Sponsors" onPress={() => router.push("/(app)/clinical/sponsors")} />
            <Stat compact icon={Users} iconColor={C.violet} iconBg="rgba(94,77,178,0.12)" glow="rgba(94,77,178,0.20)" value={loading ? null : patients.length} label="Patients" onPress={() => router.push("/(app)/clinical/patients")} />
            <Stat compact icon={Home} iconColor={C.success} iconBg="rgba(30,122,70,0.14)" glow="rgba(30,122,70,0.18)" value={loading ? null : siteTotal} label="Sites" onPress={() => router.push("/(app)/clinical/sites")} />
          </DashboardReveal>

          {/* Needs attention: the 3 most urgent patients; "See all" has the rest */}
          {!isSmo && (loading || dashboard) && (
            <>
              <Section label="NEEDS ATTENTION" action={!loading && attention.total > 0 ? (
                <Pressable testID="attention-see-all" accessibilityRole="button" hitSlop={12} onPress={() => router.push("/(app)/clinical/action-board")}>
                  <Text style={{ color: C.info, fontSize: 13, fontWeight: "700" }}>See all {attention.total}</Text>
                </Pressable>
              ) : null} />
              {loading ? <LoadingCard /> : <AttentionBlock rows={attention.rows} summary={attention.summary} onOpen={openAttention} />}
            </>
          )}

          {/* Quick actions */}
          <Section label="QUICK ACTIONS" />
          <View style={{ flexDirection: "row", gap: 10 }}>
            {(isSmo || loading || dashboard?.capabilities.can_create_trial) && <QA
              icon={FilePlus2}
              bg={C.info}
              iconColor="#FFFFFF"
              label="New Trial"
              onPress={() => router.push(isSmo ? (user?.role === "site" ? "/(app)/org-admin/site" : "/(app)/org-admin/smo") : "/(app)/sponsor/add-trial")}
              testID="qa-new-trial"
            />}
            {(isSmo || loading || dashboard?.capabilities.can_add_patient) && <QA icon={UserPlus} gradient label="Add Patient" onPress={() => router.push("/(app)/clinical/add-patient")} testID="qa-add-patient" />}
            {/* A PI has the Needs attention block above instead. */}
            {isSmo && <QA icon={ListTodo} bg={C.accent} iconColor="#FFFFFF" label="Needs Attention" onPress={() => router.push("/(app)/clinical/action-board")} testID="qa-action-board" />}
          </View>

          <Section label="THIS WEEK" action={
            <Pressable onPress={() => router.push({ pathname: "/(app)/clinical/team-calendar", params: { role: "pi" } } as any)}>
              <Text style={{ color: C.info, fontSize: 13, fontWeight: "700" }}>View week</Text>
            </Pressable>
          } />
          <WeekLoadChart days={weekLoad} />

          {/* Upcoming visits */}
          <Section label="UPCOMING VISITS" action={
            <Text style={{ fontSize: 11, fontWeight: "700", color: C.muted, fontVariant: ["tabular-nums"] }}>
              {isSmo ? `${tasks.filter(task => task.type === "visit_today").length} TODAY` : `${upcomingVisits.filter(visit => visit.status === "completed").length}/${upcomingVisits.length} DONE`}
            </Text>
          } />
          <View style={{ gap: 10 }}>
            {loading && <LoadingCard />}
            {!loading && (isSmo ? patients : upcomingVisits).length === 0 && <EmptyCard text="No upcoming visits this week" />}
            {!loading && isSmo && patients.slice(0, 3).map((p: any) => (
              <Pressable
                key={p.id}
                testID={`upcoming-visit-${p.id}`}
                onPress={() => isSmo
                  ? p.trial_id && router.push({ pathname: "/(app)/clinical/trial-summary", params: { id: p.trial_id } })
                  : router.push({ pathname: "/(app)/clinical/visit-detail", params: { id: p.patient_id } })}
              >
                <View style={pi.patientCard}>
                  <View style={{ flexDirection: "row", alignItems: "center", gap: 12 }}>
                    <View style={{ width: 44, height: 44, borderRadius: 22, backgroundColor: C.secondary, alignItems: "center", justifyContent: "center" }}>
                      <Text style={{ color: C.primary, fontWeight: "700", fontSize: 13 }}>{isSmo ? p.avatar_initials : p.patient_initials}</Text>
                    </View>
                    <View style={{ flex: 1, minWidth: 0 }}>
                      <Text style={{ color: C.fg, fontSize: 15, fontWeight: "700" }}>
                        {isSmo ? p.subject_id : `${p.subject_label || "Subject"} · ${p.patient_initials || "P"}`}
                      </Text>
                      <Text style={{ color: C.muted, fontSize: 12, marginTop: 2 }}>
                        {isSmo
                          ? [p.site, p.pi_name].filter(Boolean).join(" · ")
                          : [
                              p.protocol_id,
                              p.name,
                              p.scheduled_date
                                ? new Date(p.scheduled_date).toLocaleString("en-GB", { weekday: "short", hour: "numeric", minute: "2-digit" })
                                : "",
                            ].filter(Boolean).join(" · ")}
                      </Text>
                      {!isSmo && p.crc_name ? (
                        <Text style={{ color: C.info, fontSize: 11, marginTop: 4, fontWeight: "600" }}>
                          Responsible CRC: {p.crc_name}
                        </Text>
                      ) : null}
                    </View>
                    <View style={{ paddingHorizontal: 10, paddingVertical: 3, borderRadius: 999, backgroundColor: p.status === "completed" ? "rgba(30,122,70,0.18)" : p.scheduled_date?.slice(0, 10) === todayIso ? "rgba(11,128,116,0.20)" : "rgba(45,108,181,0.12)" }}>
                      <Text style={{ color: p.status === "completed" ? C.success : p.scheduled_date?.slice(0, 10) === todayIso ? C.accentFg : C.info, fontSize: 11, fontWeight: "700" }}>
                        {p.status === "completed" ? "Done" : p.scheduled_date?.slice(0, 10) === todayIso ? "Today" : "Upcoming"}
                      </Text>
                    </View>
                  </View>
                </View>
              </Pressable>
            ))}
            {!loading && !isSmo && <UpcomingVisitTimeline visits={upcomingVisits.slice(0, 4)} todayIso={todayIso} onUpdate={openVisitUpdate} onOpen={openVisit} />}
          </View>

          {/* Trials awaiting the PI's schedule sign-off (not shown) */}
          {false && <>
          {loading && <LoadingCard />}
          {!loading && reviews.length === 0 && <EmptyCard text="No reviews awaiting sign-off — you're all caught up" />}
          {!loading && (
            <View>
              {reviews.map((r, i) => {
                const isNext = i === 0;
                const last = i === reviews.length - 1;
                const trial = r.trial_id ? trialById[r.trial_id] : null;
                const protocol = trial?.protocol_id || r.title.replace(/^Review visit schedule · /, "");
                return (
                  <View key={r.id} style={{ flexDirection: "row", gap: 12 }}>
                    <View style={{ alignItems: "center", paddingTop: 4 }}>
                      <View style={[
                        { width: 28, height: 28, borderRadius: 14, alignItems: "center", justifyContent: "center", borderWidth: 2, zIndex: 1 },
                        { backgroundColor: C.card, borderColor: isNext ? C.info : C.border },
                      ]}>
                        <View style={{ width: 8, height: 8, borderRadius: 4, backgroundColor: isNext ? C.info : "rgba(85,98,117,0.30)" }} />
                      </View>
                      {!last && <View style={{ width: 2, flex: 1, marginVertical: 4, borderRadius: 1, backgroundColor: C.border }} />}
                    </View>
                    <View style={[pi.reviewCard, isNext && { borderColor: "rgba(45,108,181,0.40)" }]}>
                      <View style={{ flexDirection: "row", justifyContent: "space-between", gap: 12 }}>
                        <View style={{ flex: 1, minWidth: 0 }}>
                          <View style={{ flexDirection: "row", alignItems: "center", flexWrap: "wrap", gap: 6 }}>
                            <Text style={{ fontFamily: "monospace" as any, fontSize: 14, fontWeight: "700", color: C.fg }}>{protocol}</Text>
                            {isNext && (
                              <View style={{ flexDirection: "row", alignItems: "center", gap: 4, paddingHorizontal: 8, paddingVertical: 2, borderRadius: 999, backgroundColor: "rgba(45,108,181,0.10)" }}>
                                <View style={{ width: 6, height: 6, borderRadius: 3, backgroundColor: C.info }} />
                                <Text style={{ fontSize: 10, fontWeight: "700", color: C.info }}>Up next</Text>
                              </View>
                            )}
                          </View>
                          {r.subtitle ? <Text style={{ fontSize: 12, color: C.fg, fontWeight: "600", marginTop: 3 }} numberOfLines={2}>{r.subtitle}</Text> : null}
                          <View style={{ flexDirection: "row", alignItems: "center", marginTop: 6, gap: 6, flexWrap: "wrap" }}>
                            <View style={{ flexDirection: "row", alignItems: "center", gap: 4, backgroundColor: C.surface, paddingHorizontal: 8, paddingVertical: 2, borderRadius: 999 }}>
                              <ClipboardCheck size={11} color={C.muted} /><Text style={{ fontSize: 11, fontWeight: "600", color: C.fg }}>Visit schedule</Text>
                            </View>
                          </View>
                        </View>
                        <Pressable
                          testID={`review-${r.id}`}
                          onPress={() => router.push({
                            pathname: "/(app)/clinical/schedule-review",
                            params: {
                              id: r.schedule_review_id || "",
                              trialId: r.trial_id || "",
                            },
                          })}
                        >
                          <LinearGradient colors={DAWN as any} start={{ x: 0, y: 0 }} end={{ x: 1, y: 1 }} style={pi.actionBtn}>
                            <Text style={{ color: C.primaryFg, fontSize: 12, fontWeight: "700" }}>Review</Text>
                          </LinearGradient>
                        </Pressable>
                      </View>
                    </View>
                  </View>
                );
              })}
            </View>
          )}

          </>}

          {/* My Trials */}
          <Section label="MY TRIALS" action={
            <Pressable testID="see-all-trials" onPress={() => router.push("/(app)/clinical/my-trials")} style={{ flexDirection: "row", alignItems: "center" }}>
              <Text style={{ color: C.info, fontSize: 14, fontWeight: "700" }}>See all </Text>
              <ChevronRight size={16} color={C.info} />
            </Pressable>
          } />
          <View style={{ gap: 12 }}>
            {loading && <LoadingCard />}
            {!loading && trials.length === 0 && <EmptyCard text="No trials assigned yet" />}
            {!loading && latestTrials.map(tr => {
              const status = tr.status ? tr.status.charAt(0).toUpperCase() + tr.status.slice(1) : "Active";
              return (
                <Pressable key={tr.id} testID={`trial-${tr.id}`} onPress={() => router.push({ pathname: "/(app)/clinical/trial-summary", params: { id: tr.id } })}>
                  <View style={pi.trialPanel}>
                    <LinearGradient colors={DAWN as any} start={{ x: 0, y: 0 }} end={{ x: 0, y: 1 }} style={{ position: "absolute", left: 0, top: 0, bottom: 0, width: 6 }} />
                    <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center", marginBottom: 10 }}>
                      <View style={{ paddingHorizontal: 10, paddingVertical: 4, borderRadius: 999, backgroundColor: "rgba(240,215,220,0.55)" }}>
                        <Text style={{ fontFamily: "monospace" as any, fontSize: 11, fontWeight: "700", color: C.primary }}>{tr.protocol_id}</Text>
                      </View>
                      <View style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>
                        <View style={{ paddingHorizontal: 8, paddingVertical: 2, borderRadius: 999, backgroundColor: "rgba(30,122,70,0.15)" }}>
                          <Text style={{ fontSize: 11, fontWeight: "700", color: C.success }}>{status}</Text>
                        </View>
                        <View style={{ width: 26, height: 26, borderRadius: 13, backgroundColor: C.surface, alignItems: "center", justifyContent: "center" }}>
                          <ArrowUpRight size={14} color="rgba(85,98,117,0.7)" />
                        </View>
                      </View>
                    </View>
                    <Text style={{ fontSize: 16, fontWeight: "700", color: C.fg, marginBottom: 10 }} numberOfLines={2}>{tr.title}</Text>
                    <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 6 }}>
                      {tr.phase ? <Tag bg="rgba(45,108,181,0.10)" fg={C.info} label={tr.phase} /> : null}
                      {tr.condition ? <Tag bg="rgba(11,128,116,0.12)" fg={C.accent} label={tr.condition} /> : null}
                    </View>
                  </View>
                </Pressable>
              );
            })}
            {!loading && trials.length > TRIALS_SHOWN && (
              <Pressable testID="see-all-trials-bottom" accessibilityRole="button" onPress={() => router.push("/(app)/clinical/my-trials")} style={({ pressed }) => [pi.seeAllTrials, pressed && { opacity: 0.7 }]}>
                <Text style={{ color: C.primary, fontSize: 14, fontWeight: "700" }}>See all {trials.length} trials</Text>
                <ChevronRight size={16} color={C.primary} />
              </Pressable>
            )}
          </View>
        </View>
      </ScrollView>

      <PiBottomNav active="dashboard" calendarRole={navRole} role={navRole} />
      {!!saved && !sheet && <SavedToast saved={saved} onDone={() => setSaved(null)} bottom={100} />}
      {!!sheet && (
        <VisitSheet
          target={sheet}
          onClose={() => setSheet(null)}
          onSaved={(result, close) => { setSaved(result); if (close) setSheet(null); void loadDashboard(); }}
          onFullSchedule={() => { const id = sheet.patientId; setSheet(null); router.push({ pathname: "/(app)/clinical/brief-patient", params: { id } }); }}
        />
      )}
      <VisitUpdateSheet
        visit={editingVisit}
        trial={editingVisit?.trial_id ? trialById[editingVisit.trial_id] : null}
        form={visitForm}
        saving={savingVisit}
        error={visitSaveError}
        onChange={setVisitForm}
        onClose={() => !savingVisit && setEditingVisit(null)}
        onSave={saveVisitUpdate}
      />
    </View>
  );
}

function UpcomingVisitTimeline({
  visits,
  todayIso,
  onUpdate,
  onOpen,
}: {
  visits: TeamVisit[];
  todayIso: string;
  onUpdate: (visit: TeamVisit) => void;
  onOpen: (visit: TeamVisit) => void;
}) {
  return (
    <View style={pi.visitTimeline}>
      {visits.map((visit, index) => {
        const isToday = visit.scheduled_date?.slice(0, 10) === todayIso;
        const completed = visit.status === "completed";
        const actionable = !completed && !["withdrawn", "dropout", "screen_fail", "missed"].includes(visit.status || "");
        const last = index === visits.length - 1;
        return (
          <View key={visit.id} style={pi.timelineRow}>
            <View style={pi.timelineRail}>
              <View style={[pi.timelineDot, completed ? pi.timelineDotDone : isToday ? pi.timelineDotToday : pi.timelineDotUpcoming]}>
                {completed ? <CheckCircle2 size={15} color={C.primaryFg} /> : <View style={[pi.timelineDotCore, isToday && { backgroundColor: C.accent }]} />}
              </View>
              {!last && <View style={pi.timelineLine} />}
            </View>
            <Pressable testID={`upcoming-visit-${visit.id}`} onPress={() => onOpen(visit)} style={({ pressed }) => [pi.visitTimelineCard, isToday && pi.visitTimelineCardToday, pressed && { opacity: 0.86 }]}>
              <View style={pi.visitCardTop}>
                <View style={{ flex: 1, minWidth: 0 }}>
                  <View style={{ flexDirection: "row", alignItems: "center", gap: 6, flexWrap: "wrap" }}>
                    <Text style={pi.visitSubject}>{visit.subject_label || "SUBJECT"}</Text>
                    <Text style={pi.visitInitials}>· {visit.patient_initials || "P"}</Text>
                    {isToday ? <View style={pi.todayBadge}><Text style={pi.todayBadgeText}>VISIT IS TODAY</Text></View> : null}
                  </View>
                  <Text style={pi.visitMeta}>{[visit.protocol_id, visit.name].filter(Boolean).join(" · ") || "Scheduled visit"}</Text>
                  <Text style={pi.visitMeta}>{visit.scheduled_date ? new Date(visit.scheduled_date).toLocaleString("en-GB", visit.source === "brief"
                    ? { weekday: "short", day: "numeric", month: "short", timeZone: "UTC" }
                    : { weekday: "short", day: "numeric", month: "short", hour: "numeric", minute: "2-digit" }) : "Date to be confirmed"}</Text>
                  {(visit as any).crc_name ? <Text style={pi.visitCrc}>CRC: {(visit as any).crc_name}</Text> : null}
                </View>
                {completed ? (
                  <View style={pi.doneVisitBadge}><CheckCircle2 size={13} color={C.success} /><Text style={pi.doneVisitText}>Done</Text></View>
                ) : actionable ? (
                  <Pressable testID={`update-${visit.id}`} onPress={(event) => { event.stopPropagation(); onUpdate(visit); }} style={pi.updateVisitButton}>
                    <Text style={pi.updateVisitText}>Update</Text>
                  </Pressable>
                ) : null}
              </View>
            </Pressable>
          </View>
        );
      })}
    </View>
  );
}

function VisitUpdateSheet({
  visit,
  trial,
  form,
  saving,
  error,
  onChange,
  onClose,
  onSave,
}: {
  visit: TeamVisit | null;
  trial: any;
  form: { dateISO: string; status: string; note: string };
  saving: boolean;
  error: string;
  onChange: React.Dispatch<React.SetStateAction<{ dateISO: string; status: string; note: string }>>;
  onClose: () => void;
  onSave: () => void;
}) {
  return (
    <Modal visible={!!visit} transparent animationType="slide" onRequestClose={onClose}>
      <Pressable style={pi.sheetBackdrop} onPress={onClose} />
      <View style={pi.visitSheet}>
        <View style={pi.sheetGrabber} />
        <View style={pi.sheetHeader}>
          <View>
            <Text style={pi.sheetTitle}>Update Visit</Text>
            <Text style={pi.sheetSubtitle}>{visit ? `${visit.subject_label || "Subject"} · ${visit.name || "Visit"}` : ""}</Text>
          </View>
          <Pressable testID="visit-sheet-close" onPress={onClose} hitSlop={10}><X size={20} color={C.muted} /></Pressable>
        </View>
        <ScrollView showsVerticalScrollIndicator={false} keyboardShouldPersistTaps="handled" contentContainerStyle={{ paddingBottom: 8 }}>
          {error ? <View style={pi.sheetError}><Text style={pi.sheetErrorText}>{error}</Text></View> : null}
          <View style={pi.visitContext}>
            <SheetContext label="PROTOCOL ID" value={visit?.protocol_id || "—"} />
            <SheetContext label="PHASE" value={trial?.phase || "—"} />
            <SheetContext label="INDICATION" value={trial?.condition || visit?.condition || "—"} />
          </View>
          <View style={pi.formRow}>
            <View style={{ flex: 1 }}>
              <Text style={pi.fieldLabel}>Visit</Text>
              <View style={pi.readonlyField}><Text style={pi.readonlyFieldText}>{visit?.name || "Visit"}</Text></View>
            </View>
            <View style={{ flex: 1 }}>
              <Text style={pi.fieldLabel}>Visit Date</Text>
              <TextInput testID="visit-update-date" value={form.dateISO} onChangeText={(dateISO) => onChange(current => ({ ...current, dateISO }))} placeholder="YYYY-MM-DD" placeholderTextColor={C.muted} style={pi.sheetInput} />
            </View>
          </View>
          <Text style={pi.fieldLabel}>Status</Text>
          <View style={pi.statusOptions}>
            {VISIT_STATUS_OPTIONS.map((option) => {
              const selected = form.status === option.value;
              return <Pressable key={option.value} testID={`visit-status-${option.value}`} onPress={() => onChange(current => ({ ...current, status: option.value }))} style={[pi.statusOption, selected && pi.statusOptionSelected]}><Text style={[pi.statusOptionText, selected && pi.statusOptionTextSelected]}>{option.label}</Text></Pressable>;
            })}
          </View>
          <Text style={[pi.fieldLabel, { marginTop: 14 }]}>Remarks</Text>
          <TextInput testID="visit-update-note" value={form.note} onChangeText={(note) => onChange(current => ({ ...current, note }))} placeholder="Add any notes about this visit…" placeholderTextColor={C.muted} multiline textAlignVertical="top" style={[pi.sheetInput, pi.noteInput]} />
          <View style={pi.sheetActions}>
            <Pressable testID="visit-update-cancel" disabled={saving} onPress={onClose} style={pi.cancelSheetButton}><Text style={pi.cancelSheetText}>Cancel</Text></Pressable>
            <Pressable testID="visit-update-save" disabled={saving} onPress={onSave} style={[pi.saveSheetButton, saving && { opacity: 0.65 }]}>{saving ? <ActivityIndicator color={C.primaryFg} /> : <Text style={pi.saveSheetText}>Save Update</Text>}</Pressable>
          </View>
        </ScrollView>
      </View>
    </Modal>
  );
}

function SheetContext({ label, value }: { label: string; value: string }) {
  return <View style={{ flex: 1, minWidth: 0 }}><Text style={pi.contextLabel}>{label}</Text><Text numberOfLines={1} style={pi.contextValue}>{value}</Text></View>;
}

function WeekLoadChart({ days }: { days: { label: string; count: number; today: boolean }[] }) {
  const total = days.reduce((sum, day) => sum + day.count, 0);
  const todayIndex = Math.max(0, days.findIndex((day) => day.today));
  const now = new Date();
  const timeline = Array.from({ length: 21 }, (_, index) => {
    // Start with the two preceding days, today, and the next four days.
    // The remaining dates stay available by horizontal swipe.
    const offset = index - 2;
    const source = days[todayIndex + offset];
    const date = new Date(now);
    date.setDate(now.getDate() + offset);
    return {
      key: deviceToday(date),
      date,
      count: source?.count || 0,
      today: offset === 0,
      label: date.toLocaleDateString("en-US", { weekday: "short" }),
    };
  });
  return (
    <View style={pi.weekCard}>
      <View style={pi.weekHeader}>
        <View>
          <Text style={pi.weekTitle}>Site-wise schedule</Text>
          <Text style={pi.weekSubtitle}>{total ? `Busiest: ${days.reduce((best, day) => day.count > best.count ? day : best, days[0]).label}` : "No visits this week"}</Text>
        </View>
        <View style={pi.visitPill}><Text style={pi.visitPillText}>{total} visit{total === 1 ? "" : "s"}</Text></View>
      </View>
      <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={pi.weekStrip}>
        {timeline.map((day) => {
          return <View key={day.key} style={pi.scheduleDay}>
            <View style={pi.scheduleIcon}>
              <CalIcon size={13} color={C.accent} />
              {day.today ? <View style={pi.scheduleTodayDot} /> : null}
            </View>
            <Text style={[pi.scheduleCount, day.today && pi.scheduleCountToday]}>{day.count}</Text>
            <Text style={[pi.scheduleDate, day.today && pi.scheduleDateToday]}>{day.date.getDate()}</Text>
            <Text style={[pi.scheduleLabel, day.today && pi.scheduleLabelToday]}>{day.label}</Text>
          </View>;
        })}
      </ScrollView>
    </View>
  );
}

function LoadingCard() {
  return (
    <View style={[pi.reviewCard, { alignItems: "center", justifyContent: "center", paddingVertical: 28, marginBottom: 0 }]}>
      <ActivityIndicator color={C.primary} />
    </View>
  );
}

function DashboardError({ message, onRetry }: { message: string; onRetry: () => void }) {
  return (
    <View style={pi.errorCard}>
      <AlertTriangle size={18} color={C.destructive} />
      <View style={{ flex: 1 }}>
        <Text style={pi.errorTitle}>Dashboard couldn’t load</Text>
        <Text style={pi.errorCopy}>{message}</Text>
      </View>
      <Pressable testID="pi-dashboard-retry" onPress={onRetry} style={pi.retryButton}>
        <Text style={pi.retryText}>Retry</Text>
      </Pressable>
    </View>
  );
}

function EmptyCard({ text }: { text: string }) {
  return (
    <View style={[pi.reviewCard, { marginBottom: 0 }]}>
      <Text style={{ color: C.muted, fontSize: 13 }}>{text}</Text>
    </View>
  );
}

function Section({ label, action }: any) {
  return (
    <View style={{ flexDirection: "row", alignItems: "center", justifyContent: "space-between", marginTop: 24, marginBottom: 12 }}>
      <View style={{ flexDirection: "row", alignItems: "center", gap: 8 }}>
        <LinearGradient colors={DAWN as any} start={{ x: 0, y: 0 }} end={{ x: 0, y: 1 }} style={{ width: 4, height: 14, borderRadius: 2 }} />
        <Text style={{ color: C.muted, fontSize: 11, fontWeight: "700", letterSpacing: 1.5 }}>{label}</Text>
      </View>
      {action}
    </View>
  );
}

function Stat({ icon: Icon, iconColor, iconBg, glow, value, label, compact, onPress }: any) {
  return (
    <Pressable disabled={!onPress} onPress={onPress} style={[pi.statTile, compact && pi.statTileCompact]}>
      <View style={{ alignItems: "center" }}>
        <View style={{ width: 36, height: 36, borderRadius: 12, backgroundColor: iconBg, alignItems: "center", justifyContent: "center" }}>
          <Icon size={15} color={iconColor} />
        </View>
      </View>
      {value == null
        ? <Text style={{ fontSize: 30, fontWeight: "700", color: C.fg, marginTop: 8, lineHeight: 32 }}>–</Text>
        : <AnimatedCount value={value} memoryKey={`pi:${label}`} style={{ fontSize: 21, fontWeight: "700", color: C.fg, marginTop: 5, lineHeight: 24, fontVariant: ["tabular-nums"] }} />}
      {/* Full tile width and two lines: a box sized to the text gets cut on phones with a wider font or larger text. */}
      <Text numberOfLines={2} maxFontSizeMultiplier={1.3} style={{ alignSelf: "stretch", fontSize: 11, lineHeight: 14, fontWeight: "600", color: C.fg, marginTop: 3, textAlign: "center" }}>{label}</Text>
    </Pressable>
  );
}

function QA({ icon: Icon, gradient, bg, iconColor, label, onPress, testID }: any) {
  return (
    <Pressable testID={testID} onPress={onPress} style={pi.quickAction}>
      {gradient ? (
        <LinearGradient colors={DAWN as any} start={{ x: 0, y: 0 }} end={{ x: 1, y: 1 }} style={{ width: 48, height: 48, borderRadius: 16, alignItems: "center", justifyContent: "center" }}>
          <Icon size={22} color={C.primaryFg} />
        </LinearGradient>
      ) : (
        <View style={{ width: 48, height: 48, borderRadius: 16, backgroundColor: bg, alignItems: "center", justifyContent: "center" }}>
          <Icon size={22} color={iconColor} />
        </View>
      )}
      <Text style={{ fontSize: 12, fontWeight: "500", color: C.fg, marginTop: 8, textAlign: "center" }}>{label}</Text>
    </Pressable>
  );
}

function Tag({ bg, fg, label }: any) {
  return <View style={{ paddingHorizontal: 10, paddingVertical: 3, borderRadius: 999, backgroundColor: bg }}><Text style={{ fontSize: 11, fontWeight: "700", color: fg }}>{label}</Text></View>;
}

function Ring({ value, size, stroke, children }: any) {
  const animatedValue = useAnimatedProgress(value);
  const r = (size - stroke) / 2;
  const cir = 2 * Math.PI * r;
  return (
    <View style={{ width: size, height: size, alignItems: "center", justifyContent: "center" }}>
      <Svg width={size} height={size} style={{ position: "absolute", transform: [{ rotate: "-90deg" }] }}>
        <Circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke="rgba(255,255,255,0.20)" strokeWidth={stroke} />
        <Circle cx={size / 2} cy={size / 2} r={r} fill="none" stroke={C.primaryFg} strokeWidth={stroke} strokeLinecap="round" strokeDasharray={`${cir} ${cir}`} strokeDashoffset={cir * (1 - animatedValue)} />
      </Svg>
      <View style={{ alignItems: "center" }}>{children}</View>
    </View>
  );
}

const pi = StyleSheet.create({
  hero: { paddingHorizontal: 16, paddingTop: 8, paddingBottom: 56, overflow: "hidden" },
  heroTop: { flexDirection: "row", alignItems: "center", gap: 10, marginTop: 8 },
  eyebrowLight: { color: "rgba(255,255,255,0.65)", fontSize: 11, fontWeight: "700", letterSpacing: 1.5 },
  heroTitle: { color: C.primaryFg, fontSize: 24, fontWeight: "700", letterSpacing: -0.4 },
  heroSubtitle: { color: C.primaryFg, fontSize: 22, fontWeight: "700", letterSpacing: -0.2, marginTop: 2 },
  iconBtn: { width: 44, height: 44, borderRadius: 22, backgroundColor: "rgba(255,255,255,0.15)", alignItems: "center", justifyContent: "center", borderWidth: 1, borderColor: "rgba(255,255,255,0.20)" },
  bellBadge: { position: "absolute", top: -2, right: -2, minWidth: 18, height: 18, paddingHorizontal: 4, borderRadius: 9, backgroundColor: C.destructive, alignItems: "center", justifyContent: "center", borderWidth: 2, borderColor: C.primaryDeep },
  bellBadgeText: { color: C.primaryFg, fontSize: 10, fontWeight: "700" },
  dayDeck: { flexDirection: "row", alignItems: "center", marginTop: 20 },
  heroChip: { flexDirection: "row", alignItems: "center", gap: 6, paddingHorizontal: 12, paddingVertical: 5, borderRadius: 999, backgroundColor: "rgba(255,255,255,0.15)", borderWidth: 1, borderColor: "rgba(255,255,255,0.15)" },
  heroChipText: { color: C.primaryFg, fontSize: 12, fontWeight: "700" },
  statTile: { flex: 1, minWidth: 0, backgroundColor: C.card, borderRadius: 16, borderWidth: 1, borderColor: C.border, padding: 9, overflow: "hidden", shadowColor: "#0F1B2D", shadowOpacity: 0.08, shadowRadius: 8, shadowOffset: { width: 0, height: 3 }, elevation: 3 },
  statTileCompact: { minHeight: 82, alignItems: "center", paddingHorizontal: 2, paddingVertical: 9 },
  quickAction: { flex: 1, alignItems: "center", paddingVertical: 14, paddingHorizontal: 8, backgroundColor: C.card, borderRadius: 22, borderWidth: 1, borderColor: C.border, shadowColor: "#0F1B2D", shadowOpacity: 0.05, shadowRadius: 6, shadowOffset: { width: 0, height: 2 }, elevation: 1 },
  weekCard: { padding: 15, borderRadius: 21, borderWidth: 1, borderColor: C.border, backgroundColor: C.card, shadowColor: "#0F1B2D", shadowOpacity: 0.05, shadowRadius: 7, shadowOffset: { width: 0, height: 2 }, elevation: 2 },
  weekHeader: { flexDirection: "row", alignItems: "center", justifyContent: "space-between" },
  weekTitle: { fontSize: 13, fontWeight: "700", color: C.fg },
  weekSubtitle: { marginTop: 2, fontSize: 10, color: C.muted },
  visitPill: { paddingHorizontal: 9, paddingVertical: 4, borderRadius: 999, backgroundColor: C.secondary },
  visitPillText: { fontSize: 9, fontWeight: "700", color: C.primary },
  weekStrip: { gap: 5, paddingTop: 13, paddingBottom: 2, paddingRight: 4 },
  scheduleDay: { width: 40, alignItems: "center", paddingVertical: 7, borderRadius: 13 },
  scheduleIcon: { width: 27, height: 27, borderRadius: 9, alignItems: "center", justifyContent: "center", backgroundColor: C.surface },
  scheduleTodayDot: { position: "absolute", top: -3, right: -3, width: 7, height: 7, borderRadius: 4, backgroundColor: C.destructive, borderWidth: 1, borderColor: C.card },
  scheduleCount: { marginTop: 5, fontSize: 9, fontWeight: "700", color: C.muted },
  scheduleCountToday: { color: C.primary },
  scheduleDate: { marginTop: 1, fontSize: 11, fontWeight: "700", color: C.fg },
  scheduleDateToday: { color: C.primary },
  scheduleLabel: { marginTop: 2, fontSize: 8.5, fontWeight: "600", color: C.muted },
  scheduleLabelToday: { color: C.primary, fontWeight: "800" },
  patientCard: { backgroundColor: C.card, borderRadius: 18, borderWidth: 1, borderColor: C.border, padding: 14, shadowColor: "#0F1B2D", shadowOpacity: 0.04, shadowRadius: 4, shadowOffset: { width: 0, height: 1 }, elevation: 1 },
  reviewCard: { flex: 1, backgroundColor: C.card, borderRadius: 18, borderWidth: 1, borderColor: C.border, padding: 14, marginBottom: 12, shadowColor: "#0F1B2D", shadowOpacity: 0.04, shadowRadius: 4, shadowOffset: { width: 0, height: 1 }, elevation: 1 },
  errorCard: { marginBottom: 12, padding: 13, flexDirection: "row", alignItems: "center", gap: 10, borderRadius: 16, borderWidth: 1, borderColor: "rgba(194,48,48,0.28)", backgroundColor: "rgba(194,48,48,0.08)" },
  errorTitle: { color: C.destructive, fontSize: 13, fontWeight: "700" },
  errorCopy: { marginTop: 2, color: C.muted, fontSize: 11 },
  retryButton: { paddingHorizontal: 12, paddingVertical: 7, borderRadius: 999, backgroundColor: C.destructive },
  retryText: { color: C.primaryFg, fontSize: 11, fontWeight: "700" },
  actionBtn: { paddingHorizontal: 16, paddingVertical: 8, borderRadius: 999 },
  trialPanel: { backgroundColor: C.card, borderRadius: 22, borderWidth: 1, borderColor: C.border, padding: 16, paddingLeft: 18, overflow: "hidden", shadowColor: "#0F1B2D", shadowOpacity: 0.05, shadowRadius: 6, shadowOffset: { width: 0, height: 2 }, elevation: 1 },
  visitTimeline: { gap: 8 },
  timelineRow: { flexDirection: "row", alignItems: "stretch", gap: 10 },
  timelineRail: { width: 24, alignItems: "center" },
  timelineDot: { width: 22, height: 22, borderRadius: 11, alignItems: "center", justifyContent: "center", zIndex: 1, borderWidth: 2, backgroundColor: C.card },
  timelineDotUpcoming: { borderColor: C.info },
  timelineDotToday: { borderColor: C.accent, backgroundColor: "#FDF3E1" },
  timelineDotDone: { borderColor: C.success, backgroundColor: C.success },
  timelineDotCore: { width: 7, height: 7, borderRadius: 4, backgroundColor: C.info },
  timelineLine: { position: "absolute", top: 22, bottom: -10, width: 2, backgroundColor: C.border },
  visitTimelineCard: { flex: 1, backgroundColor: C.card, borderRadius: 16, borderWidth: 1, borderColor: C.border, padding: 12, shadowColor: "#0F1B2D", shadowOpacity: 0.04, shadowRadius: 4, shadowOffset: { width: 0, height: 1 }, elevation: 1 },
  visitTimelineCardToday: { borderColor: "rgba(11,128,116,0.72)", backgroundColor: "#F6F8FB" },
  visitCardTop: { flexDirection: "row", gap: 8, alignItems: "flex-start" },
  visitSubject: { fontFamily: "monospace" as any, fontSize: 13, fontWeight: "700", color: C.fg },
  visitInitials: { fontSize: 11, color: C.muted },
  visitMeta: { marginTop: 3, fontSize: 10, color: C.muted },
  visitCrc: { marginTop: 6, fontSize: 10, color: C.info, fontWeight: "700" },
  todayBadge: { paddingHorizontal: 6, paddingVertical: 2, borderRadius: 999, backgroundColor: "rgba(11,128,116,0.20)" },
  todayBadgeText: { fontSize: 8, fontWeight: "800", color: C.accentFg, letterSpacing: 0.35 },
  updateVisitButton: { alignSelf: "flex-start", paddingHorizontal: 16, minHeight: 44, borderRadius: 22, backgroundColor: C.accent, alignItems: "center", justifyContent: "center" },
  seeAllTrials: { minHeight: 48, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 2, borderRadius: 16, borderWidth: 1, borderColor: C.border, backgroundColor: C.card },
  updateVisitText: { color: C.primaryFg, fontSize: 13, fontWeight: "700" },
  doneVisitBadge: { flexDirection: "row", alignItems: "center", gap: 4, paddingHorizontal: 7, height: 26, borderRadius: 13, backgroundColor: "rgba(30,122,70,0.12)" },
  doneVisitText: { color: C.success, fontSize: 10, fontWeight: "800" },
  sheetBackdrop: { ...StyleSheet.absoluteFillObject, backgroundColor: "rgba(15,27,45,0.44)" },
  visitSheet: { maxHeight: "88%", backgroundColor: C.card, borderTopLeftRadius: 26, borderTopRightRadius: 26, paddingHorizontal: 18, paddingBottom: 20, paddingTop: 10 },
  sheetGrabber: { alignSelf: "center", width: 38, height: 4, borderRadius: 2, backgroundColor: C.border, marginBottom: 15 },
  sheetHeader: { flexDirection: "row", alignItems: "flex-start", justifyContent: "space-between", marginBottom: 16 },
  sheetTitle: { color: C.fg, fontSize: 20, fontWeight: "700" },
  sheetSubtitle: { marginTop: 3, color: C.muted, fontSize: 12 },
  sheetError: { marginBottom: 12, padding: 10, borderRadius: 12, backgroundColor: "rgba(194,48,48,0.09)", borderWidth: 1, borderColor: "rgba(194,48,48,0.25)" },
  sheetErrorText: { color: C.destructive, fontSize: 12, fontWeight: "600" },
  visitContext: { flexDirection: "row", gap: 8, padding: 10, borderRadius: 13, backgroundColor: C.surface, marginBottom: 14 },
  contextLabel: { color: C.muted, fontSize: 8, fontWeight: "800", letterSpacing: 0.7 },
  contextValue: { color: C.fg, fontSize: 10, fontWeight: "700", marginTop: 4 },
  formRow: { flexDirection: "row", gap: 10, marginBottom: 13 },
  fieldLabel: { color: C.fg, fontSize: 11, fontWeight: "700", marginBottom: 6 },
  readonlyField: { height: 42, borderRadius: 12, borderWidth: 1, borderColor: C.border, paddingHorizontal: 12, justifyContent: "center", backgroundColor: "#FAFBFD" },
  readonlyFieldText: { color: C.muted, fontSize: 12 },
  sheetInput: { minHeight: 42, borderRadius: 12, borderWidth: 1, borderColor: C.border, paddingHorizontal: 12, paddingVertical: 9, color: C.fg, fontSize: 12, backgroundColor: "#FAFBFD" },
  statusOptions: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
  statusOption: { minWidth: "30%", flexGrow: 1, paddingHorizontal: 10, height: 34, borderRadius: 17, borderWidth: 1, borderColor: C.border, alignItems: "center", justifyContent: "center" },
  statusOptionSelected: { backgroundColor: C.primary, borderColor: C.primary },
  statusOptionText: { color: C.muted, fontSize: 10, fontWeight: "700" },
  statusOptionTextSelected: { color: C.primaryFg },
  noteInput: { height: 82, paddingTop: 10 },
  sheetActions: { flexDirection: "row", gap: 10, marginTop: 18 },
  cancelSheetButton: { flex: 1, height: 44, borderRadius: 22, borderWidth: 1, borderColor: C.border, alignItems: "center", justifyContent: "center" },
  cancelSheetText: { color: C.primary, fontSize: 12, fontWeight: "800" },
  saveSheetButton: { flex: 1, height: 44, borderRadius: 22, backgroundColor: C.primary, alignItems: "center", justifyContent: "center" },
  saveSheetText: { color: C.primaryFg, fontSize: 12, fontWeight: "800" },
});
