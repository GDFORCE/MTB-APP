import React, { useCallback, useState } from "react";
import { View, ScrollView, StyleSheet, Pressable, ActivityIndicator } from "react-native";
import { useRouter } from "expo-router";
import { LinearGradient } from "expo-linear-gradient";
import { Check, Calendar as CalIcon, Building2, Phone, Home } from "lucide-react-native";
import { colors, spacing, radii, dawnGradient } from "@/src/theme/tokens";
import { Eyebrow, Body, Small, Card } from "@/src/components/ui";
import { ScreenContainer, ScreenHeader } from "@/src/components/ScreenHeader";
import { api } from "@/src/api/client";
import { errorText } from "@/src/api/errorText";
import { activeTrialId, fetchMyTrials } from "@/src/features/patient/myTrials";
import { fetchMyVisits } from "@/src/features/brief/patientVisits";
import { PatientBottomNav, PATIENT_NAV_CONTENT_BOTTOM } from "@/src/features/patient/components/PatientBottomNav";
import { journey, visitDays, visitStatus } from "@/src/features/patient/visitStatus";
import { RefreshControl } from "@/src/components/RefreshControl";
import { useLive } from "@/src/hooks/use-live";
import { useReconnect } from "@/src/hooks/use-reconnect";
import { formatIsoCalendarDate, formatVisitTiming } from "@/src/lib/visit-timing";

/** The patient's trial and all its visits. The trial shown is the one picked on Home. */
export default function MyTrial() {
  const router = useRouter();
  const [visits, setVisits] = useState<any[]>([]);
  const [trial, setTrial] = useState<any>(null);
  const [enrolled, setEnrolled] = useState(false);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");
  const [undated, setUndated] = useState(0);   // visits to come without a date yet

  const load = useCallback(async () => {
    try {
      const [v, t, mine] = await Promise.all([fetchMyVisits(), api.get("/trials"), fetchMyTrials()]);
      const rows = Array.isArray(v.data) ? v.data : [];
      const trialId = activeTrialId(mine) || rows.find((row: any) => row.trial_id)?.trial_id;
      setVisits(rows);
      setUndated(v.undated || 0);
      setEnrolled(Boolean(trialId));
      setTrial((Array.isArray(t.data) ? t.data : []).find((row: any) => row.id === trialId) || null);
      setError("");
    } catch (e) {
      setError(errorText(e, "Couldn't load your visits."));
    } finally {
      setLoading(false);
    }
  }, []);
  useLive(load);
  useReconnect(load);

  const next = [...visits].filter(v => v.status === "upcoming" || v.status === "scheduled")
    .sort((a, b) => String(a.scheduled_date || "").localeCompare(String(b.scheduled_date || "")))[0];
  const { pct, text: progress } = journey(visits, undated);
  const trialLine = trial ? [trial.protocol_id, trial.condition].filter(Boolean).join(" · ") : "";

  return (
    <ScreenContainer>
      <ScreenHeader eyebrow={trialLine} title="My Trial" />
      <ScrollView contentContainerStyle={{ padding: spacing.md, paddingBottom: PATIENT_NAV_CONTENT_BOTTOM }} showsVerticalScrollIndicator={false}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={() => { setRefreshing(true); void load().finally(() => setRefreshing(false)); }} />}>
        {/* Journey progress */}
        <LinearGradient colors={dawnGradient as any} start={{ x: 0, y: 0 }} end={{ x: 1, y: 1 }} style={s.hero}>
          <View style={{ flexDirection: "row", justifyContent: "space-between" }}>
            <Eyebrow color={colors.white}>Your journey</Eyebrow>
            {!loading && <Body weight="700" color={colors.primaryFg}>{pct}%</Body>}
          </View>
          <View style={s.barTrack}><View style={[s.barFill, { width: `${pct}%` }]} /></View>
          <View style={{ flexDirection: "row", justifyContent: "space-between", marginTop: 8 }}>
            <Small color={colors.white}>{progress || (loading ? "Loading your visits…" : "Schedule pending")}</Small>
            {next && <Small color={colors.white}>Next · {next.name}</Small>}
          </View>
        </LinearGradient>

        <Pressable
          accessibilityRole="button"
          accessibilityLabel="Open information about this study"
          testID="about-trial-cta"
          onPress={() => router.push("/(app)/patient/about-trial")}
          style={s.aboutTrial}
        >
          <View style={s.aboutTrialIcon}><Building2 size={18} color={colors.primary} /></View>
          <View style={{ flex: 1 }}>
            <Body weight="700">About this study</Body>
            <Small style={{ marginTop: 2 }}>View the study overview, care team, sites, and contacts</Small>
          </View>
          <Small weight="700" color={colors.primary}>View</Small>
        </Pressable>
        <Eyebrow style={{ marginTop: spacing.md, marginBottom: spacing.sm }}>The road ahead</Eyebrow>
        {loading ? (
          <Card style={s.loadingCard}><ActivityIndicator color={colors.primary} /></Card>
        ) : error && visits.length === 0 ? (
          <Card><Small color={colors.destructive}>{error}</Small></Card>
        ) : visits.length === 0 ? (
          <Card>
            <Small color={colors.mutedFg}>
              {enrolled ? "You are in this trial. Your study team has not set your visit dates yet." : "You are not enrolled in any study yet."}
            </Small>
          </Card>
        ) : null}
        {!loading && visits.map((v, i) => {
          const done = v.status === "completed";
          const status = visitStatus(v);
          const days = visitDays(v) || formatVisitTiming(v, "");
          const isNext = v.status === "upcoming" || v.due;
          const type = String(v.visit_type || v.type || v.location_type || v.name || "").toLowerCase();
          const isPhone = type.includes("tele") || type.includes("phone") || type.includes("remote");
          const isHome = type.includes("home");
          const Icon = isPhone ? Phone : isHome ? Home : Building2;
          const locationLabel = isPhone ? "Telephonic" : isHome ? "Home visit" : (v.site || "Study site");
          return (
            <Pressable key={v.id} testID={`visit-${v.visit_number}`} onPress={() => router.push({ pathname: "/(app)/patient/visit-detail", params: { id: v.id } })} style={{ flexDirection: "row", gap: 10, marginBottom: 10 }}>
              <View style={s.spineWrap}>
                {i < visits.length - 1 && <View style={[s.spine, done && { backgroundColor: colors.accent }]} />}
                <View style={[s.node, done && { backgroundColor: colors.accent }, isNext && { backgroundColor: colors.warning }]}>
                  {done ? <Check size={14} color={colors.primaryFg} /> : <Small weight="700" color={isNext ? colors.warningFg : colors.mutedFg}>{v.visit_number}</Small>}
                </View>
              </View>
              <Card style={[{ flex: 1, marginBottom: 0 }, isNext && { borderColor: colors.warning + "66", backgroundColor: colors.warning + "0D" }]}>
                <View style={{ flexDirection: "row", justifyContent: "space-between", alignItems: "center" }}>
                  <Body weight="700" style={{ flex: 1 }}>Visit {v.visit_number} · {v.name}</Body>
                  <View style={[s.pill, { backgroundColor: status.color + "22" }]}>
                    <Small color={status.color} weight="700">{status.label}</Small>
                  </View>
                </View>
                {!!days && <Small color={colors.mutedFg}>{days}</Small>}
                <View style={{ flexDirection: "row", gap: 12, marginTop: 4 }}>
                  <Small><CalIcon size={11} color={colors.mutedFg} /> {v.scheduled_date ? formatIsoCalendarDate(v.scheduled_date) : "Date pending"}</Small>
                  <Small><Icon size={11} color={colors.mutedFg} /> {locationLabel}</Small>
                </View>
              </Card>
            </Pressable>
          );
        })}
        {!loading && visits.length > 0 && undated > 0 ? (
          <Small testID="more-visits" style={{ textAlign: "center", marginTop: 6 }}>More visits will follow. They show here when your study team sets the dates.</Small>
        ) : null}
      </ScrollView>
      <PatientBottomNav active="visits" />
    </ScreenContainer>
  );
}

const s = StyleSheet.create({
  hero: { borderRadius: radii.xl, padding: spacing.md, marginBottom: spacing.md },
  aboutTrial: { flexDirection: "row", alignItems: "center", gap: 12, padding: spacing.md, borderRadius: radii.lg, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card },
  aboutTrialIcon: { width: 40, height: 40, borderRadius: 20, alignItems: "center", justifyContent: "center", backgroundColor: colors.secondary },
  barTrack: { height: 8, borderRadius: 4, backgroundColor: colors.overlay25, marginTop: 8, overflow: "hidden" },
  barFill: { height: "100%", backgroundColor: colors.white, borderRadius: 4 },
  spineWrap: { width: 28, alignItems: "center", paddingTop: 14 },
  spine: { position: "absolute", top: 32, bottom: -10, width: 2, backgroundColor: colors.border, borderRadius: 1 },
  node: { width: 28, height: 28, borderRadius: 14, backgroundColor: colors.card, borderWidth: 2, borderColor: colors.border, alignItems: "center", justifyContent: "center" },
  pill: { paddingHorizontal: 8, paddingVertical: 2, borderRadius: 999, backgroundColor: colors.info + "1A" },
  loadingCard: { alignItems: "center", justifyContent: "center", paddingVertical: 28 },
});
