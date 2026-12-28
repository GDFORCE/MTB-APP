// "Total PIs" on the sponsor's Home: every PI of its hospitals, how to reach them and where they work. It looks like the
// coordinator's page PIs (owner, 2026-12-28).
import React, { useCallback, useMemo, useState } from "react";
import { Linking, Pressable, ScrollView, StyleSheet, Text, View } from "react-native";
import { useRouter } from "expo-router";
import { Mail } from "lucide-react-native";
import { bypassApiCache } from "@/src/api/cache";
import { errorText } from "@/src/api/errorText";
import { SearchBox } from "@/src/components/list-parts";
import { RefreshControl } from "@/src/components/RefreshControl";
import { ScreenContainer } from "@/src/components/ScreenHeader";
import { TabHeader } from "@/src/features/clinical/components/TabHeader";
import { initialsOf } from "@/src/features/clinical/crcPis";
import { getSponsorDashboard } from "@/src/features/sponsor/api";
import { c, Empty, Panel, State, Waiting } from "@/src/features/sponsor/compact";
import { NothingYet } from "@/src/features/sponsor/components/NothingYet";
import { SponsorBottomNav } from "@/src/features/sponsor/components/SponsorBottomNav";
import { findInvestigators, investigatorsFromSites, investigatorsLine, type Investigator } from "@/src/features/sponsor/investigators";
import { stateTone } from "@/src/features/sponsor/stateTone";
import { useLive } from "@/src/hooks/use-live";
import { useReconnect } from "@/src/hooks/use-reconnect";
import { refused } from "@/src/lib/messages";
import { colors, fonts } from "@/src/theme/tokens";

export default function PrincipalInvestigators() {
  const router = useRouter();
  const [pis, setPis] = useState<Investigator[] | null>(null);
  const [hasTrials, setHasTrials] = useState(true);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [refreshing, setRefreshing] = useState(false);

  const load = useCallback(async () => {
    try { const now = await getSponsorDashboard(); setPis(investigatorsFromSites(now.sites)); setHasTrials(now.trials.length > 0); setError(""); }
    catch (e) { setError(errorText(e, "Couldn't load the PIs.")); }
  }, []);
  useLive(load, 0);
  useReconnect(load);
  const refresh = async () => { setRefreshing(true); bypassApiCache(); await load(); setRefreshing(false); };
  const shown = useMemo(() => findInvestigators(pis ?? [], query), [pis, query]);
  const write = (email: string) => { Linking.openURL(`mailto:${email}`).catch(() => refused("This phone could not open an email app.")); };

  return (
    <ScreenContainer>
      <TabHeader title="PIs" />
      <ScrollView style={{ flex: 1 }} contentContainerStyle={[c.page, { gap: 10 }]} keyboardShouldPersistTaps="handled" showsVerticalScrollIndicator={false}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={() => void refresh()} tintColor={colors.primary} />}>
        {!pis ? <Waiting error={error} onRetry={() => { setError(""); void load(); }} />
          : !pis.length ? <NothingYet title="No PIs yet"
            text={!hasTrials ? "Add a trial first, then the hospitals that run it." : "A PI is added together with their hospital."}
            button={hasTrials ? "Add Site" : "Add Trial"}
            onPress={() => (hasTrials ? router.push({ pathname: "/(app)/sponsor/sites", params: { add: "1" } }) : router.push("/(app)/sponsor/add-trial"))} /> : <>
            <SearchBox testID="pis-search" value={query} onChange={setQuery} placeholder="Search PI, hospital or department" />
            <Text testID="pis-line" style={[c.small, { paddingHorizontal: 2 }]}>{investigatorsLine(shown)}</Text>
            {shown.length ? <Panel>{shown.map((pi, i) => (
              <View key={pi.id} testID={`pi-${pi.id}`} style={[c.row, i > 0 && c.line]}>
                <View style={s.avatar}><Text style={s.avatarText}>{initialsOf(pi.name)}</Text></View>
                <View style={{ flex: 1, minWidth: 0 }}>
                  <View style={s.top}><Text numberOfLines={1} style={c.title}>{pi.name}</Text><State text={pi.status.charAt(0).toUpperCase() + pi.status.slice(1)} color={stateTone(pi.status).fg} /></View>
                  {pi.hospitals.map((at) => (
                    <Pressable key={at.id} testID={`pi-hospital-${at.id}`} accessibilityRole="button" accessibilityLabel={`Open ${at.name}`} hitSlop={5} style={({ pressed }) => pressed && c.pressed}
                      onPress={() => router.push({ pathname: "/(app)/sponsor/sites", params: { siteId: at.id } })}><Text numberOfLines={1} style={s.hospital}>{at.name}</Text></Pressable>
                  ))}
                  <Text numberOfLines={1} style={c.small}>{[pi.departments.join(", "), pi.email || "Email not given"].filter(Boolean).join(" · ")}</Text>
                </View>
                {pi.email ? <Pressable testID={`pi-email-${pi.id}`} accessibilityRole="button" accessibilityLabel={`Email ${pi.name}`} hitSlop={8} onPress={() => write(pi.email)} style={({ pressed }) => [s.mail, pressed && c.pressed]}>
                  <Mail size={15} color={colors.primary} /></Pressable> : null}
              </View>
            ))}</Panel> : <Empty text={`Nothing found for “${query.trim()}”.`} />}
          </>}
      </ScrollView>
      <SponsorBottomNav active="sites" />
    </ScreenContainer>
  );
}

const s = StyleSheet.create({
  avatar: { width: 32, height: 32, borderRadius: 16, alignItems: "center", justifyContent: "center", backgroundColor: colors.secondary },
  avatarText: { color: colors.secondaryFg, fontFamily: fonts.semibold, fontSize: 11.5 },
  top: { flexDirection: "row", alignItems: "center", gap: 8 },
  hospital: { paddingVertical: 1, color: colors.primary, fontFamily: fonts.medium, fontSize: 12, lineHeight: 17 },
  mail: { width: 32, height: 32, borderRadius: 8, alignItems: "center", justifyContent: "center", borderWidth: 1, borderColor: colors.border },
});
