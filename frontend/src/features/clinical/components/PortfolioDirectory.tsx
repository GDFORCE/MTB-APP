// "Sponsors" and "Sites", opened from the numbers on Home: one card for each sponsor (or hospital) with its trials.
// The same top and bottom as My Trials (owner, 2026-12-28).
import React, { useCallback, useMemo, useState } from "react";
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from "react-native";
import { useRouter } from "expo-router";
import { Building2, ChevronRight, CircleHelp, Hospital, Search } from "lucide-react-native";
import { bypassApiCache } from "@/src/api/cache";
import { api } from "@/src/api/client";
import { errorText } from "@/src/api/errorText";
import { useAuth } from "@/src/auth/AuthContext";
import { RefreshControl } from "@/src/components/RefreshControl";
import { Rise } from "@/src/components/Rise";
import { ScreenContainer } from "@/src/components/ScreenHeader";
import { PiBottomNav } from "@/src/features/clinical/components/PiBottomNav";
import { TabHeader } from "@/src/features/clinical/components/TabHeader";
import { aboutTrial, groupsBy, onlyLooking, trialCount, trialStatus, type FilterTrial, type TrialGroup } from "@/src/features/clinical/trialFilters";
import { trialTone } from "@/src/features/clinical/trialTone";
import { useLive } from "@/src/hooks/use-live";
import { useReconnect } from "@/src/hooks/use-reconnect";
import { colors, fonts, radii, shadows, spacing } from "@/src/theme/tokens";

type Trial = FilterTrial & { id: string; cro_name?: string; access?: string; shared_by?: string | null };
type Kind = "sites" | "sponsors";
const WORDS = {
  sponsors: { title: "Sponsors", one: "sponsor", many: "sponsors", none: "Sponsor not given" },
  sites: { title: "Sites", one: "site", many: "sites", none: "Site not given" },
};

export function PortfolioDirectory({ kind }: { kind: Kind }) {
  const router = useRouter();
  const { user } = useAuth();
  const words = WORDS[kind];
  const role = user?.role === "crc" || user?.role === "site" || user?.role === "smo" ? user.role : "pi";
  const [trials, setTrials] = useState<Trial[] | null>(null);
  const [mine, setMine] = useState<string[]>([]);   // the hospitals Home counted, also those without a trial yet
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    try {
      const [{ data }, names] = await Promise.all([api.get("/trials"),
        kind === "sites" ? api.get("/my-sites").then((r) => r.data, (e) => { if (e?.response?.status === 404) return []; throw e; }) : []]);
      setMine(Array.isArray(names) ? names : []);
      setTrials((Array.isArray(data) ? data : []).filter((trial: Trial) => !onlyLooking(trial)));
      setError("");
    } catch (e) { setError(errorText(e, `Couldn't load the ${words.many}.`)); }
  }, [kind, words.many]);
  useLive(load, 0);
  useReconnect(load);
  const refresh = async () => { setRefreshing(true); bypassApiCache(); await load(); setRefreshing(false); };

  const groups = useMemo(() => groupsBy(trials || [], kind, query, mine), [trials, kind, query, mine]);
  const named = groups.filter((group) => group.name).length;
  const shown = new Set(groups.flatMap((group) => group.trials.map((trial) => trial.id))).size;

  return (
    <ScreenContainer>
      <TabHeader title={words.title} />
      <ScrollView contentContainerStyle={s.content} keyboardShouldPersistTaps="handled" showsVerticalScrollIndicator={false}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={() => void refresh()} tintColor={colors.primary} />}>
        {!trials ? error
          ? <View style={s.state}><Text style={[s.stateText, { color: colors.destructive }]}>{error}</Text>
            <Pressable accessibilityRole="button" onPress={() => { setError(""); void load(); }} style={s.retry}><Text style={s.retryText}>Try again</Text></Pressable></View>
          : <View style={s.state}><ActivityIndicator color={colors.primary} /></View>
          : !trials.length && !mine.length ? <View style={s.state}><Text style={s.stateText}>You have no trials yet. Their {words.many} are listed here.</Text></View> : <>
            <Rise>
              <View style={s.search}>
                <Search size={18} color={colors.mutedFg} />
                <TextInput testID={`${kind}-search`} value={query} onChangeText={setQuery} placeholder={`Search ${words.one} or trial`} placeholderTextColor={colors.mutedFg} style={s.searchInput} />
              </View>
              <Text style={s.result}>{named} {named === 1 ? words.one : words.many} · {shown} trial{shown === 1 ? "" : "s"}</Text>
            </Rise>
            {groups.map((group, index) => (
              <Rise key={group.name || "none"} delay={Math.min(60 * (index + 1), 300)}>
                <GroupCard group={group} kind={kind} none={words.none} onOpen={(id) => router.push({ pathname: "/(app)/clinical/trial-summary", params: { id } })} />
              </Rise>
            ))}
            {!groups.length && <View style={s.state}><Text style={s.stateText}>Nothing found for “{query.trim()}”.</Text></View>}
          </>}
      </ScrollView>
      <PiBottomNav active="trials" calendarRole={role} role={role} />
    </ScreenContainer>
  );
}

function GroupCard({ group, kind, none, onOpen }: { group: TrialGroup<Trial>; kind: Kind; none: string; onOpen: (id: string) => void }) {
  const Icon = !group.name ? CircleHelp : kind === "sites" ? Hospital : Building2;
  return (
    <View style={s.card}>
      <View style={s.head}>
        <View style={[s.icon, !group.name && { backgroundColor: colors.surface }]}><Icon size={21} color={group.name ? colors.primary : colors.mutedFg} /></View>
        <View style={{ flex: 1, minWidth: 0 }}>
          <Text numberOfLines={2} style={s.name}>{group.name || none}</Text>
          <Text style={s.count}>{group.trials.length ? trialCount(group.trials) : "No trial yet"}</Text>
        </View>
      </View>
      {group.trials.map((trial) => {
        const tone = trialTone(trial), about = aboutTrial(trial);
        return (
          <Pressable key={trial.id} testID={`${kind}-trial-${trial.id}`} accessibilityRole="button" onPress={() => onOpen(trial.id)} style={({ pressed }) => [s.trial, pressed && { backgroundColor: colors.background }]}>
            <View style={{ flex: 1, minWidth: 0 }}>
              <View style={s.trialTop}>
                <Text numberOfLines={1} style={s.protocol}>{trial.protocol_id || "No protocol ID"}</Text>
                <View style={[s.status, { backgroundColor: `${tone}1F` }]}><Text style={[s.statusText, { color: tone }]}>{trialStatus(trial)}</Text></View>
              </View>
              <Text numberOfLines={2} style={s.trialTitle}>{trial.title || "Untitled trial"}</Text>
              {about ? <Text numberOfLines={2} style={s.about}>{about}</Text> : null}
              {!group.name && trial.cro_name ? <Text numberOfLines={1} style={s.about}>CRO: {trial.cro_name}</Text> : null}
            </View>
            <ChevronRight size={18} color={colors.mutedFg} />
          </Pressable>
        );
      })}
    </View>
  );
}

const s = StyleSheet.create({
  content: { padding: spacing.md, paddingBottom: 32 },
  search: { height: 46, paddingHorizontal: 13, flexDirection: "row", alignItems: "center", gap: 9, borderRadius: 14, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card },
  searchInput: { flex: 1, height: 44, color: colors.foreground, fontFamily: fonts.regular, fontSize: 15 },
  result: { marginTop: 14, marginBottom: 10, paddingHorizontal: 2, color: colors.mutedFg, fontFamily: fonts.medium, fontSize: 13 },
  card: { marginBottom: 14, overflow: "hidden", borderRadius: 18, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card, ...shadows.sm },
  head: { padding: 14, flexDirection: "row", alignItems: "center", gap: 12 },
  icon: { width: 44, height: 44, borderRadius: 14, alignItems: "center", justifyContent: "center", backgroundColor: colors.secondary },
  name: { color: colors.foreground, fontFamily: fonts.bold, fontSize: 17, lineHeight: 22 },
  count: { marginTop: 1, color: colors.mutedFg, fontFamily: fonts.regular, fontSize: 13 },
  trial: { minHeight: 64, paddingHorizontal: 14, paddingVertical: 13, flexDirection: "row", alignItems: "center", gap: 10, borderTopWidth: 1, borderTopColor: colors.border },
  trialTop: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 8 },
  protocol: { flexShrink: 1, color: colors.primary, fontFamily: fonts.bold, fontSize: 13 },
  status: { paddingHorizontal: 9, paddingVertical: 3, borderRadius: radii.pill },
  statusText: { fontFamily: fonts.bold, fontSize: 11.5 },
  trialTitle: { marginTop: 4, color: colors.foreground, fontFamily: fonts.semibold, fontSize: 15, lineHeight: 20 },
  about: { marginTop: 2, color: colors.mutedFg, fontFamily: fonts.regular, fontSize: 13, lineHeight: 18 },
  state: { minHeight: 200, alignItems: "center", justifyContent: "center", gap: 14, paddingHorizontal: 24 },
  stateText: { textAlign: "center", color: colors.mutedFg, fontFamily: fonts.medium, fontSize: 14, lineHeight: 20 },
  retry: { minHeight: 44, paddingHorizontal: 22, borderRadius: 22, alignItems: "center", justifyContent: "center", backgroundColor: colors.primary },
  retryText: { color: colors.primaryFg, fontFamily: fonts.bold, fontSize: 14 },
});
