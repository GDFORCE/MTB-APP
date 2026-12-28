import React, { useCallback, useMemo, useState } from "react";
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from "react-native";
import { useRouter } from "expo-router";
import { ArrowUpDown, ArrowUpRight, Bell, FlaskConical, Plus, Search, SlidersHorizontal } from "lucide-react-native";
import { useLive } from "@/src/hooks/use-live";
import { useReconnect } from "@/src/hooks/use-reconnect";
import { colors, fonts, spacing, radii } from "@/src/theme/tokens";
import { Eyebrow, Body, Small, Card, Button } from "@/src/components/ui";
import { ScreenContainer } from "@/src/components/ScreenHeader";
import { Rise } from "@/src/components/Rise";
import { useAuth } from "@/src/auth/AuthContext";
import { api } from "@/src/api/client";
import { errorText } from "@/src/api/errorText";
import { useUnreadCount } from "@/src/hooks/use-unread-count";
import { OfflineSign } from "@/src/components/OfflineSign";
import { TrialFilterSheet } from "@/src/features/clinical/components/TrialFilterSheet";
import { activeCount, filterTrials, NO_FILTERS, onlyLooking, optionsFor, trialStatus, type TrialFilters, type TrialSort } from "@/src/features/clinical/trialFilters";
import { trialTone } from "@/src/features/clinical/trialTone";
import { PiBottomNav } from "@/src/features/clinical/components/PiBottomNav";

type Trial = {
  id: string; protocol_id?: string; title?: string; phase?: string; condition?: string; drug?: string;
  status?: string; recruitment_status?: string; archived?: boolean; site_names?: string[]; sponsor_name?: string; /** Set for a trial a CRO added. */ cro_name?: string;
  pi_name?: string; site_name?: string; department?: string; created_by_name?: string; created_by_role?: string; created_at?: string | null;
  access?: string; shared_by?: string | null;
};

export default function MyTrials() {
  const router = useRouter();
  const { user } = useAuth();
  const navRole = user?.role === "site" ? "site" : user?.role === "smo" ? "smo" : user?.role === "crc" ? "crc" : "pi";
  const unread = useUnreadCount();
  const [all, setTrials] = useState<Trial[]>([]);
  const trials = useMemo(() => all.filter(trial => !onlyLooking(trial)), [all]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState("");
  const [query, setQuery] = useState("");
  const [filters, setFilters] = useState<TrialFilters>(NO_FILTERS);
  const [sort, setSort] = useState<TrialSort>("newest");
  const [sheetOpen, setSheetOpen] = useState(false);
  const load = useCallback(async () => {
    // What it said stays until there is an answer: asking again in the background never shows "No trials assigned".
    try { const response = await api.get("/trials"); setTrials(Array.isArray(response.data) ? response.data : []); setError(""); }
    catch (e) { setError(errorText(e, "Couldn't load your trials.")); }
    finally { setLoading(false); }
  }, []);
  useLive(load, 0);
  useReconnect(load);
  const filtered = useMemo(() => filterTrials(trials, filters, query, sort), [trials, filters, query, sort]);
  const looking = useMemo(() => filterTrials(all.filter(onlyLooking), filters, query, sort), [all, filters, query, sort]);
  const statusOptions = useMemo(() => optionsFor(trials, "status", filters, query), [trials, filters, query]);
  const anyStatus = statusOptions.reduce((sum, option) => sum + option.count, 0);
  const active = activeCount(filters);
  const canAdd = user?.role === "sponsor" || user?.role === "cro" || user?.role === "pi" || Boolean(user?.org_admin);
  return <ScreenContainer>
    <View style={s.piHeader}><View><Text style={s.piEyebrow}>{user?.role === "smo" ? "SMO" : user?.role === "site" ? "SITE" : user?.role === "crc" ? "RESEARCH TEAM" : "PRINCIPAL INVESTIGATOR"}</Text><Text style={s.piTitle}>My Trials</Text></View><View style={s.headerActions}><OfflineSign /><Pressable testID="pi-trials-bell" onPress={() => router.push("/(app)/notifications")} style={s.bell}><Bell size={18} color={colors.primaryFg} />{(unread ?? 0) > 0 && <View style={s.unread}><Text style={s.unreadText}>{unread}</Text></View>}</Pressable><View style={s.headerAvatar}><Text style={s.headerAvatarText}>{user?.avatar_initials || (user?.full_name || "PI").split(" ").map(x => x[0]).join("").slice(0, 2)}</Text></View></View></View>
    <ScrollView contentContainerStyle={s.content} keyboardShouldPersistTaps="handled">
      <Rise><View style={s.controlRow}><View style={s.search}><Search size={18} color={colors.mutedFg} /><TextInput testID="trial-search" value={query} onChangeText={setQuery} placeholder="Search trials" placeholderTextColor={colors.mutedFg} style={s.searchInput} /></View><Pressable testID="trial-filter" accessibilityRole="button" accessibilityLabel={active ? `Filters, ${active} on` : "Filters"} onPress={() => setSheetOpen(true)} style={[s.filterIcon, active > 0 && s.filterIconActive]}><SlidersHorizontal size={18} color={active ? colors.primaryFg : colors.foreground} />{active > 0 && <View style={s.filterBadge}><Text style={s.filterBadgeText}>{active}</Text></View>}</Pressable>{canAdd && <Pressable testID="add-trial" accessibilityRole="button" accessibilityLabel="Add trial" onPress={() => router.push("/(app)/sponsor/add-trial")} style={s.addTrial}><Plus size={15} color={colors.primaryFg} /><Text style={s.addTrialText}>Add</Text></Pressable>}</View></Rise>
      {trials.length > 0 && <Rise delay={60}>
        <View style={s.statusRow}>
          <StatusChip label="All" count={anyStatus} on={!filters.status.length} testID="trial-status-all" onPress={() => setFilters({ ...filters, status: [] })} />
          {statusOptions.map(option => <StatusChip key={option.value} label={option.label} count={option.count} on={filters.status.includes(option.value)} testID={`trial-status-${option.value}`} onPress={() => setFilters({ ...filters, status: [option.value] })} />)}
        </View>
        <View style={s.resultRow}>
          <Text style={s.resultText}>{filtered.length} trial{filtered.length === 1 ? "" : "s"}</Text>
          <Pressable testID="trial-sort" accessibilityRole="button" accessibilityLabel={`Sorted: ${sort === "newest" ? "newest first" : "name A to Z"}. Tap to change`} hitSlop={12} onPress={() => setSort(sort === "newest" ? "name" : "newest")} style={s.sort}><Text style={s.sortText}>{sort === "newest" ? "Newest first" : "Name A–Z"}</Text><ArrowUpDown size={14} color={colors.primary} /></Pressable>
        </View>
      </Rise>}
      {loading ? <View style={s.state}><ActivityIndicator color={colors.primary} /><Small>Loading your trials...</Small></View> : error ? <Card style={s.stateCard}><Small color={colors.destructive} weight="700">{error}</Small><Button variant="secondary" style={{ marginTop: spacing.md }} onPress={() => { setLoading(true); void load(); }}><Small color={colors.primary} weight="700">Retry</Small></Button></Card> : !filtered.length && !looking.length ? <Card style={s.stateCard}><FlaskConical size={28} color={colors.mutedFg + "88"} /><Body weight="700" style={{ marginTop: spacing.sm }}>{trials.length ? "No matching trials" : "No trials assigned"}</Body><Small style={{ marginTop: 4, textAlign: "center" }}>{trials.length ? "Try changing your search or filters." : "Assigned studies will appear here."}</Small>{trials.length > 0 && <Pressable testID="trial-clear" accessibilityRole="button" hitSlop={10} onPress={() => { setFilters(NO_FILTERS); setQuery(""); }} style={{ marginTop: 12 }}><Text style={s.sortText}>Clear search and filters</Text></Pressable>}</Card> : filtered.map((trial, index) => <Rise key={trial.id} delay={140 + Math.min(index, 8) * 55}><TrialCard trial={trial} onPress={() => router.push({ pathname: "/(app)/clinical/trial-summary", params: { id: trial.id } })} /></Rise>)}
      {!loading && !error && looking.map((trial) => <Rise key={trial.id} delay={300}><TrialCard trial={trial} looking onPress={() => router.push({ pathname: "/(app)/clinical/trial-summary", params: { id: trial.id } })} /></Rise>)}
    </ScrollView>
    {sheetOpen && <TrialFilterSheet trials={trials} filters={filters} query={query} shown={filtered.length} onChange={setFilters} onClose={() => setSheetOpen(false)} />}
    <PiBottomNav active="trials" calendarRole={navRole} role={navRole} />
  </ScreenContainer>;
}

function StatusChip({ label, count, on, onPress, testID }: { label: string; count: number; on: boolean; onPress: () => void; testID: string }) {
  return <Pressable testID={testID} accessibilityRole="button" accessibilityState={{ selected: on }} onPress={onPress} hitSlop={{ top: 4, bottom: 4 }} style={[s.filterChip, on && s.filterChipActive]}><Text style={[s.chipText, on && { color: colors.primaryFg }]}>{label}</Text><Text style={[s.chipCount, on && { color: colors.primaryFg }]}>{count}</Text></Pressable>;
}

function TrialCard({ trial, looking, onPress }: { trial: Trial; looking?: boolean; onPress: () => void }) {
  const state = looking ? "Only looking" : trialStatus(trial);
  const statusColor = looking ? colors.warning : trialTone(trial);
  const details = [...(trial.cro_name && !trial.sponsor_name ? [] : [{ label: "SPONSOR", value: trial.sponsor_name || (trial.created_by_role === "sponsor" && trial.created_by_name) || "Not given" }]), ...(trial.cro_name ? [{ label: "CRO", value: trial.cro_name }] : []), { label: "PI", value: trial.pi_name || "Not assigned" }, { label: "SITE", value: trial.site_name || trial.site_names?.[0] || "Not assigned" }, { label: "DEPARTMENT", value: trial.department || "Not assigned" }];
  const tags = [trial.phase, trial.condition, trial.drug].filter(Boolean) as string[];
  return <Pressable testID={`trial-card-${trial.id}`} onPress={onPress} style={({ pressed }) => [s.trialCard, pressed && s.trialCardPressed]}><View style={s.trialStripe} /><View style={s.trialContent}><View style={s.trialTop}><Small color={colors.primary} weight="700" style={s.protocol}>{trial.protocol_id || "NO PROTOCOL"}</Small><View style={s.stateAction}><View style={[s.statusPill, { backgroundColor: statusColor + "20" }]}><Small color={statusColor} weight="700">{state}</Small></View><View style={s.arrow}><ArrowUpRight size={15} color={colors.mutedFg} /></View></View></View><Body weight="700" numberOfLines={2} style={s.trialTitle}>{trial.title || "Untitled trial"}</Body>{tags.length > 0 && <View style={s.tags}>{tags.map(tag => <View key={tag} style={s.tag}><Small numberOfLines={1}>{tag}</Small></View>)}</View>}<View style={s.detailGrid}>{details.map(detail => <View key={detail.label} style={s.detailItem}><Eyebrow style={s.detailLabel}>{detail.label}</Eyebrow><Small numberOfLines={1} weight="700" style={s.detailValue}>{detail.value}</Small></View>)}</View></View></Pressable>;
}

const s = StyleSheet.create({
  piHeader: { backgroundColor: colors.primaryDeep, minHeight: 68, paddingHorizontal: spacing.md, paddingVertical: 11, flexDirection: "row", alignItems: "center", justifyContent: "space-between" }, piEyebrow: { color: colors.overlay25, fontSize: 9, fontWeight: "700", letterSpacing: 1 }, piTitle: { color: colors.primaryFg, fontSize: 17, fontWeight: "700", marginTop: 2 }, headerActions: { flexDirection: "row", alignItems: "center", gap: 10 }, bell: { width: 36, height: 36, borderRadius: 18, backgroundColor: colors.overlay20, alignItems: "center", justifyContent: "center" }, unread: { position: "absolute", top: -2, right: -2, minWidth: 15, height: 15, borderRadius: 8, backgroundColor: colors.destructive, alignItems: "center", justifyContent: "center" }, unreadText: { color: colors.white, fontSize: 9, fontWeight: "700" }, headerAvatar: { width: 34, height: 34, borderRadius: 17, backgroundColor: colors.overlay20, alignItems: "center", justifyContent: "center" }, headerAvatarText: { color: colors.primaryFg, fontSize: 11, fontWeight: "700" },
  content: { padding: spacing.md, paddingBottom: 104 }, controlRow: { flexDirection: "row", alignItems: "center", gap: 8, marginBottom: 12 }, search: { flex: 1, height: 46, paddingHorizontal: 13, borderRadius: 14, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card, flexDirection: "row", alignItems: "center", gap: 8 }, searchInput: { flex: 1, color: colors.foreground, paddingVertical: 0, fontSize: 15 }, filterIcon: { height: 46, width: 46, borderRadius: 14, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card, alignItems: "center", justifyContent: "center" }, filterIconActive: { backgroundColor: colors.primary, borderColor: colors.primary },
  filterBadge: { position: "absolute", top: -6, right: -6, minWidth: 20, height: 20, paddingHorizontal: 5, borderRadius: 10, backgroundColor: colors.destructive, alignItems: "center", justifyContent: "center" }, filterBadgeText: { color: colors.white, fontFamily: fonts.bold, fontSize: 12 },
  addTrial: { height: 46, borderRadius: 14, paddingHorizontal: 14, flexDirection: "row", alignItems: "center", gap: 4, backgroundColor: colors.primary }, addTrialText: { color: colors.primaryFg, fontFamily: fonts.bold, fontSize: 14 },
  /** Every status is always seen whole: a row that is full goes on in the next line (it was cut off at the edge). */
  statusRow: { flexDirection: "row", flexWrap: "wrap", gap: 6, paddingVertical: 4 }, filterChip: { minHeight: 36, flexDirection: "row", alignItems: "center", gap: 5, paddingHorizontal: 10, borderRadius: radii.pill, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card }, filterChipActive: { backgroundColor: colors.primary, borderColor: colors.primary }, chipText: { color: colors.foreground, fontFamily: fonts.semibold, fontSize: 13 }, chipCount: { color: colors.mutedFg, fontFamily: fonts.bold, fontSize: 12 },
  resultRow: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", marginTop: 8, marginBottom: 12, paddingHorizontal: 2 }, resultText: { color: colors.mutedFg, fontFamily: fonts.medium, fontSize: 13 }, sort: { flexDirection: "row", alignItems: "center", gap: 5 }, sortText: { color: colors.primary, fontFamily: fonts.bold, fontSize: 13 },
  buttonInner: { flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 7 }, state: { minHeight: 180, alignItems: "center", justifyContent: "center", gap: spacing.sm }, stateCard: { minHeight: 150, alignItems: "center", justifyContent: "center", marginTop: spacing.md },
  trialCard: { flexDirection: "row", overflow: "hidden", marginBottom: spacing.md, borderRadius: radii.xl, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card, shadowColor: "#0F1B2D", shadowOpacity: 0.08, shadowRadius: 8, elevation: 2 }, trialCardPressed: { opacity: 0.86, transform: [{ scale: 0.99 }] }, trialStripe: { width: 5, backgroundColor: colors.accent }, trialContent: { flex: 1, padding: spacing.md }, trialTop: { flexDirection: "row", justifyContent: "space-between", alignItems: "center", gap: spacing.sm }, protocol: { fontFamily: "monospace" as any, backgroundColor: colors.secondary, overflow: "hidden", paddingHorizontal: 9, paddingVertical: 4, borderRadius: radii.pill }, stateAction: { flexDirection: "row", alignItems: "center", gap: 6 }, statusPill: { maxWidth: 92, paddingHorizontal: 8, paddingVertical: 4, borderRadius: radii.pill }, arrow: { width: 28, height: 28, borderRadius: 14, backgroundColor: colors.surface, alignItems: "center", justifyContent: "center" }, trialTitle: { fontSize: 16, lineHeight: 21, marginTop: 10 }, tags: { flexDirection: "row", flexWrap: "wrap", gap: 6, marginTop: 10 }, tag: { maxWidth: "100%", paddingHorizontal: 9, paddingVertical: 4, borderRadius: radii.pill, backgroundColor: colors.surface }, detailGrid: { flexDirection: "row", flexWrap: "wrap", rowGap: 11, paddingTop: 11, marginTop: 12, borderTopWidth: 1, borderColor: colors.border }, detailItem: { width: "50%", paddingRight: 8 }, detailLabel: { color: colors.mutedFg, opacity: 0.72, fontSize: 9 }, detailValue: { fontSize: 11, marginTop: 3 },
});
