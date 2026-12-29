// "PIs" on the coordinator's Home: the PIs this coordinator works with, how to reach them, and the patients and trials
// they share (owner, 2026-12-28; before, the number opened Organization Members). A hospital's office opens the same page
// from its Home (site/pis): all its PIs, their trials, and their patients by number, which it cannot open.
import React, { useCallback, useMemo, useState } from "react";
import { ActivityIndicator, Linking, Pressable, ScrollView, StyleSheet, Text, View } from "react-native";
import { useRouter } from "expo-router";
import { ChevronDown, ChevronRight, ChevronUp, Mail, MessageCircle, Phone } from "lucide-react-native";
import { bypassApiCache } from "@/src/api/cache";
import { api } from "@/src/api/client";
import { errorText } from "@/src/api/errorText";
import { useAuth } from "@/src/auth/AuthContext";
import { SearchBox } from "@/src/components/list-parts";
import { RefreshControl } from "@/src/components/RefreshControl";
import { ScreenContainer } from "@/src/components/ScreenHeader";
import { PiBottomNav } from "@/src/features/clinical/components/PiBottomNav";
import { TabHeader } from "@/src/features/clinical/components/TabHeader";
import { about, findPis, initialsOf, lateWords, totals, visitWords, type MyPi, type PiPatient } from "@/src/features/clinical/crcPis";
import { trialStatus } from "@/src/features/clinical/trialFilters";
import { trialTone } from "@/src/features/clinical/trialTone";
import { useLive } from "@/src/hooks/use-live";
import { useReconnect } from "@/src/hooks/use-reconnect";
import { refused } from "@/src/lib/messages";
import { deviceToday } from "@/src/features/brief/recordApi";
import { colors, fonts, radii, shadows, spacing } from "@/src/theme/tokens";

type Part = "patients" | "trials";

export default function CrcPis() {
  const router = useRouter();
  const office = useAuth().user?.role === "site";
  const [pis, setPis] = useState<MyPi[] | null>(null);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [open, setOpen] = useState("");            // "<PI id>:patients" or "<PI id>:trials"
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    try { const { data } = await api.get<MyPi[]>(office ? "/site/pis" : "/crc/pis"); setPis(Array.isArray(data) ? data : []); setError(""); }
    catch (e) { setError(errorText(e, "Couldn't load your PIs.")); }
  }, [office]);
  useLive(load, 0);
  useReconnect(load);
  const refresh = async () => { setRefreshing(true); bypassApiCache(); await load(); setRefreshing(false); };
  const shown = useMemo(() => findPis(pis || [], query), [pis, query]);

  const reach = (address: string, how: string) => { Linking.openURL(address).catch(() => refused(`This phone could not open ${how}.`)); };
  const openPatient = (patient: PiPatient) =>
    router.push({ pathname: patient.brief ? "/(app)/clinical/brief-patient" : "/(app)/clinical/visit-detail", params: { id: patient.id } });

  return (
    <ScreenContainer>
      <TabHeader title="PIs" />
      <ScrollView contentContainerStyle={s.content} keyboardShouldPersistTaps="handled" showsVerticalScrollIndicator={false}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={() => void refresh()} tintColor={colors.primary} />}>
        {!pis ? error
          ? <View style={s.state}><Text style={[s.stateText, { color: colors.destructive }]}>{error}</Text>
            <Pressable accessibilityRole="button" onPress={() => { setError(""); void load(); }} style={s.retry}><Text style={s.retryText}>Try again</Text></Pressable></View>
          : <View style={s.state}><ActivityIndicator color={colors.primary} /></View>
          : !pis.length ? <View testID="pis-empty" style={s.state}><Text style={s.stateTitle}>No PI yet</Text>
            <Text style={s.stateText}>{office ? "The PIs of your hospital are listed here once they join." : "A PI is listed here once you share a trial or a patient."}</Text></View> : <>
            <SearchBox testID="pis-search" value={query} onChange={setQuery} placeholder="Search PI, trial or patient" />
            <Text style={s.result}>{totals(shown)}</Text>
            {shown.map((pi) => {
              const late = lateWords(pi);
              const part = (key: Part) => ({ on: open === `${pi.id}:${key}`, go: () => setOpen((now) => now === `${pi.id}:${key}` ? "" : `${pi.id}:${key}`) });
              const patients = part("patients"), trials = part("trials");
              return (
                <View key={pi.id} testID={`pi-${pi.id}`} style={s.card}>
                  <View style={s.head}>
                    <View style={s.avatar}><Text style={s.avatarText}>{initialsOf(pi.name)}</Text></View>
                    <View style={{ flex: 1, minWidth: 0 }}>
                      <Text numberOfLines={2} style={s.name}>{pi.name}</Text>
                      <Text numberOfLines={2} style={s.small}>{about(pi)}</Text>
                      {!pi.works_here && <Text style={[s.small, { color: colors.warning }]}>No longer works here</Text>}
                    </View>
                    {late ? <View style={s.late}><Text style={s.lateText}>{late}</Text></View> : null}
                  </View>

                  {pi.works_here && <View style={s.actions}>
                    <Pressable testID={`pi-message-${pi.id}`} accessibilityRole="button" accessibilityLabel={`Message ${pi.name}`}
                      onPress={() => router.push({ pathname: "/(app)/chat", params: { participantId: pi.id } })} style={({ pressed }) => [s.action, s.main, pressed && s.pressed]}>
                      <MessageCircle size={17} color={colors.primaryFg} /><Text style={[s.actionText, { color: colors.primaryFg }]}>Message</Text></Pressable>
                    {pi.phone ? <Pressable testID={`pi-call-${pi.id}`} accessibilityRole="button" accessibilityLabel={`Call ${pi.name}`}
                      onPress={() => reach(`tel:${pi.phone.replace(/[^\d+]/g, "")}`, "the phone")} style={({ pressed }) => [s.action, pressed && s.pressed]}>
                      <Phone size={17} color={colors.primary} /><Text style={s.actionText}>Call</Text></Pressable> : null}
                    {pi.email ? <Pressable testID={`pi-email-${pi.id}`} accessibilityRole="button" accessibilityLabel={`Email ${pi.name}`}
                      onPress={() => reach(`mailto:${pi.email}`, "an email app")} style={({ pressed }) => [s.action, pressed && s.pressed]}>
                      <Mail size={17} color={colors.primary} /><Text style={s.actionText}>Email</Text></Pressable> : null}
                  </View>}

                  <Fold id={`pi-patients-${pi.id}`} label={office ? "Patients" : "Patients you share"} count={pi.patients.length} {...patients}>
                    {pi.patients.map((patient) => {
                      const words = visitWords(patient, deviceToday());
                      return <Line key={patient.id} id={`pi-patient-${patient.id}`} onPress={office ? undefined : () => openPatient(patient)}
                        title={[patient.subject_id || "No number yet", patient.full_name].filter(Boolean).join(" · ")}
                        side={patient.protocol_id} text={words.text} tone={words.late ? colors.destructive : colors.mutedFg} />;
                    })}
                  </Fold>
                  <Fold id={`pi-trials-${pi.id}`} label={office ? "Trials" : "Trials you share"} count={pi.trials.length} {...trials}>
                    {pi.trials.map((trial) => <Line key={trial.id} id={`pi-trial-${trial.id}`}
                      onPress={() => router.push({ pathname: "/(app)/clinical/trial-summary", params: { id: trial.id } })}
                      title={trial.protocol_id || "No protocol ID"} side={trialStatus(trial)} sideTone={trialTone(trial)} text={trial.title || "Untitled trial"} tone={colors.mutedFg} />)}
                  </Fold>
                </View>
              );
            })}
            {!shown.length && <View style={s.state}><Text style={s.stateText}>Nothing found for “{query.trim()}”.</Text></View>}
          </>}
      </ScrollView>
      <PiBottomNav active="trials" calendarRole={office ? "site" : "crc"} role={office ? "site" : "crc"} />
    </ScreenContainer>
  );
}

/** One line with a number; a tap opens the list under it. */
function Fold({ id, label, count, on, go, children }: { id: string; label: string; count: number; on: boolean; go: () => void; children: React.ReactNode }) {
  const Arrow = on ? ChevronUp : ChevronDown;
  return <>
    <Pressable testID={id} accessibilityRole="button" accessibilityState={{ expanded: on, disabled: !count }} disabled={!count} onPress={go} style={({ pressed }) => [s.fold, pressed && { backgroundColor: colors.background }]}>
      <Text style={s.foldText}>{label}</Text><Text style={s.foldCount}>{count}</Text>
      {count ? <Arrow size={18} color={colors.mutedFg} /> : <View style={{ width: 18 }} />}
    </Pressable>
    {on ? <View style={s.lines}>{children}</View> : null}
  </>;
}

function Line({ id, title, side, sideTone = colors.mutedFg, text, tone, onPress }: { id: string; title: string; side: string; sideTone?: string; text: string; tone: string; onPress?: () => void }) {
  return <Pressable testID={id} accessibilityRole={onPress ? "button" : undefined} disabled={!onPress} onPress={onPress} style={({ pressed }) => [s.line, pressed && { opacity: 0.6 }]}>
    <View style={{ flex: 1, minWidth: 0 }}>
      <View style={s.lineTop}><Text numberOfLines={1} style={s.lineTitle}>{title}</Text><Text numberOfLines={1} style={[s.lineSide, { color: sideTone }]}>{side}</Text></View>
      <Text numberOfLines={2} style={[s.small, { color: tone }]}>{text}</Text>
    </View>
    {onPress ? <ChevronRight size={17} color={colors.mutedFg} /> : null}
  </Pressable>;
}

const s = StyleSheet.create({
  content: { padding: spacing.md, paddingBottom: 32 },
  result: { marginTop: 14, marginBottom: 10, paddingHorizontal: 2, color: colors.mutedFg, fontFamily: fonts.medium, fontSize: 13 },
  card: { marginBottom: 14, overflow: "hidden", borderRadius: 18, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card, ...shadows.sm },
  head: { padding: 14, paddingBottom: 12, flexDirection: "row", alignItems: "center", gap: 12 },
  avatar: { width: 48, height: 48, borderRadius: 16, alignItems: "center", justifyContent: "center", backgroundColor: colors.secondary },
  avatarText: { color: colors.primary, fontFamily: fonts.bold, fontSize: 16 },
  name: { color: colors.foreground, fontFamily: fonts.bold, fontSize: 17, lineHeight: 22 },
  small: { marginTop: 1, color: colors.mutedFg, fontFamily: fonts.regular, fontSize: 13, lineHeight: 18 },
  late: { alignSelf: "flex-start", paddingHorizontal: 9, paddingVertical: 4, borderRadius: radii.pill, backgroundColor: `${colors.destructive}17` },
  lateText: { color: colors.destructive, fontFamily: fonts.bold, fontSize: 12 },
  actions: { flexDirection: "row", gap: 8, paddingHorizontal: 14, paddingBottom: 14 },
  action: { flex: 1, minHeight: 44, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 7, borderRadius: 13, backgroundColor: colors.secondary },
  main: { backgroundColor: colors.primary },
  actionText: { color: colors.primary, fontFamily: fonts.bold, fontSize: 14 },
  pressed: { opacity: 0.8 },
  fold: { minHeight: 50, paddingHorizontal: 14, flexDirection: "row", alignItems: "center", gap: 8, borderTopWidth: 1, borderTopColor: colors.border },
  foldText: { flex: 1, color: colors.foreground, fontFamily: fonts.semibold, fontSize: 14.5 },
  foldCount: { color: colors.mutedFg, fontFamily: fonts.bold, fontSize: 14 },
  lines: { paddingHorizontal: 14, paddingBottom: 6, backgroundColor: colors.background },
  line: { minHeight: 56, paddingVertical: 10, flexDirection: "row", alignItems: "center", gap: 8 },
  lineTop: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 10 },
  lineTitle: { flexShrink: 1, color: colors.foreground, fontFamily: fonts.semibold, fontSize: 14.5 },
  lineSide: { flexShrink: 0, maxWidth: "45%", fontFamily: fonts.bold, fontSize: 12 },
  state: { minHeight: 200, alignItems: "center", justifyContent: "center", gap: 10, paddingHorizontal: 24 },
  stateTitle: { color: colors.foreground, fontFamily: fonts.bold, fontSize: 16 },
  stateText: { textAlign: "center", color: colors.mutedFg, fontFamily: fonts.medium, fontSize: 14, lineHeight: 20 },
  retry: { minHeight: 44, marginTop: 4, paddingHorizontal: 22, borderRadius: 22, alignItems: "center", justifyContent: "center", backgroundColor: colors.primary },
  retryText: { color: colors.primaryFg, fontFamily: fonts.bold, fontSize: 14 },
});
