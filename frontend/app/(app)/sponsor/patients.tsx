// "Total Patients" on the sponsor's Home: how many there are and where they stand in every trial. Numbers only, no
// patient is named here (owner, 2026-12-28).
import React, { useCallback, useState } from "react";
import { Pressable, ScrollView, StyleSheet, Text, View } from "react-native";
import { useRouter } from "expo-router";
import { ChevronRight } from "lucide-react-native";
import { bypassApiCache } from "@/src/api/cache";
import { errorText } from "@/src/api/errorText";
import { RefreshControl } from "@/src/components/RefreshControl";
import { ScreenContainer } from "@/src/components/ScreenHeader";
import { TabHeader } from "@/src/features/clinical/components/TabHeader";
import { FUNNEL } from "@/src/features/patient/studyState";
import { getSponsorDashboard } from "@/src/features/sponsor/api";
import { c, Panel, State, Waiting } from "@/src/features/sponsor/compact";
import { NothingYet } from "@/src/features/sponsor/components/NothingYet";
import { SponsorBottomNav } from "@/src/features/sponsor/components/SponsorBottomNav";
import { archivedLast, isArchived, patientsIn, trialsLine } from "@/src/features/sponsor/siteWords";
import { stateTone } from "@/src/features/sponsor/stateTone";
import type { SponsorDashboard, SponsorTrial } from "@/src/features/sponsor/types";
import { useLive } from "@/src/hooks/use-live";
import { useReconnect } from "@/src/hooks/use-reconnect";
import { colors, fonts } from "@/src/theme/tokens";

export default function SponsorPatients() {
  const router = useRouter();
  const [dashboard, setDashboard] = useState<SponsorDashboard | null>(null);
  const [error, setError] = useState("");
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    try { setDashboard(await getSponsorDashboard()); setError(""); }
    catch (e) { setError(errorText(e, "Couldn't load the patients.")); }
  }, []);
  useLive(load, 0);
  useReconnect(load);
  const refresh = async () => { setRefreshing(true); bypassApiCache(); await load(); setRefreshing(false); };

  const trials = archivedLast(dashboard?.trials ?? []);
  const running = trials.filter((trial) => !isArchived(trial)), archived = trials.filter(isArchived);
  const row = (trial: SponsorTrial, i: number) => <TrialPatients key={trial.id} trial={trial} first={!i}
    onPress={() => router.push({ pathname: "/(app)/clinical/trial-summary", params: { id: trial.id } })} />;

  return (
    <ScreenContainer>
      <TabHeader title="Patients" />
      <ScrollView style={{ flex: 1 }} contentContainerStyle={c.page} showsVerticalScrollIndicator={false}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={() => void refresh()} tintColor={colors.primary} />}>
        {!dashboard ? <Waiting error={error} onRetry={() => { setError(""); void load(); }} />
          : !trials.length ? <NothingYet title="No trials yet" text="The patients of a trial are counted here once the trial is added." button="Add Trial" onPress={() => router.push("/(app)/sponsor/add-trial")} /> : <>
            <View style={s.total}>
              <Text testID="patients-total" style={s.totalValue}>{dashboard.totals.subjects}</Text>
              <Text testID="patients-line" style={s.totalLine}>{`${dashboard.totals.subjects === 1 ? "patient" : "patients"} ${trialsLine(trials)}`}</Text>
            </View>
            {running.length ? <Panel>{running.map(row)}</Panel> : null}
            {archived.length ? <Panel title="Archived · not in the total" style={{ opacity: 0.75 }}>{archived.map(row)}</Panel> : null}
          </>}
      </ScrollView>
      <SponsorBottomNav active="patients" />
    </ScreenContainer>
  );
}

/** One trial in three short lines. Every state a patient is in stands here; the ones nobody is in are on the trial's page. */
function TrialPatients({ trial, first, onPress }: { trial: SponsorTrial; first: boolean; onPress: () => void }) {
  const patients = patientsIn(trial), tone = stateTone(trial.status), status = trial.status || "Active";
  const about = [trial.phase, trial.condition, trial.drug].map((part) => part?.trim()).filter((part) => part && !/^not stated$/i.test(part)).join(" · ");
  const states = FUNNEL.map((one) => ({ ...one, value: trial.recruitment?.[one.key] ?? (one.key === "randomized" ? trial.randomized : 0) })).filter((one) => one.key !== "screened" && one.value);
  return (
    <Pressable testID={`patients-${trial.id}`} accessibilityRole="button" accessibilityLabel={`Open ${trial.protocolId}, ${patients} ${patients === 1 ? "patient" : "patients"}`} onPress={onPress}
      style={({ pressed }) => [c.row, !first && c.line, pressed && c.pressed]}>
      <View style={{ flex: 1, minWidth: 0 }}>
        <View style={s.top}><Text numberOfLines={1} style={c.title}>{trial.protocolId}</Text><State text={status.charAt(0).toUpperCase() + status.slice(1)} color={tone.fg} /></View>
        {about ? <Text numberOfLines={1} style={c.small}>{about}</Text> : null}
        <View style={s.states}>
          {states.map((one) => <Text key={one.key} style={s.one}><Text style={[s.oneValue, { color: one.color }]}>{one.value}</Text>{` ${one.label}`}</Text>)}
          {!patients ? <Text style={s.one}>No patients yet</Text> : null}
        </View>
      </View>
      <Text style={s.count}>{patients}</Text>
      <ChevronRight size={15} color={colors.mutedFg} />
    </Pressable>
  );
}

const s = StyleSheet.create({
  total: { marginBottom: -6, paddingHorizontal: 2, flexDirection: "row", alignItems: "baseline", gap: 6 },
  totalValue: { color: colors.foreground, fontFamily: fonts.bold, fontSize: 20 },
  totalLine: { flexShrink: 1, color: colors.mutedFg, fontFamily: fonts.regular, fontSize: 12.5 },
  top: { flexDirection: "row", alignItems: "center", gap: 8 },
  states: { marginTop: 3, flexDirection: "row", flexWrap: "wrap", columnGap: 12, rowGap: 1 },
  one: { color: colors.mutedFg, fontFamily: fonts.regular, fontSize: 11.5, lineHeight: 16 },
  oneValue: { fontFamily: fonts.bold },
  count: { minWidth: 22, textAlign: "right", color: colors.foreground, fontFamily: fonts.bold, fontSize: 15 },
});
