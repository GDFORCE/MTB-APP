// The Organization admin page of a hospital, an SMO, a sponsor or a CRO: Trials, Members, Hospitals (SMO) and Audit.
// It looks like the team page; one page for all four, so a change reaches every kind of organization.
import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Pressable, ScrollView, StatusBar, StyleSheet, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { useFocusEffect, useLocalSearchParams, useRouter } from "expo-router";
import { UserPlus, type LucideIcon } from "lucide-react-native";
import { api } from "@/src/api/client";
import { errorText } from "@/src/api/errorText";
import { useAuth } from "@/src/auth/AuthContext";
import { BlurCard } from "@/src/components/BlurCard";
import { ErrorCard, Loading, useOrgContext, type OrgMember, type OrgSite, type OrgTrial } from "@/src/components/org-admin-kit";
import { RefreshControl } from "@/src/components/RefreshControl";
import { ScreenHeader } from "@/src/components/ScreenHeader";
import { Small } from "@/src/components/ui";
import { AuditTrail } from "@/src/features/audit/AuditTrail";
import { useReconnect } from "@/src/hooks/use-reconnect";
import { colors, fonts, spacing } from "@/src/theme/tokens";
import { MembersTab } from "./MembersTab";
import { SitesTab } from "./SitesTab";
import { TimeZoneSheet } from "./TimeZoneSheet";
import { TrialsTab } from "./TrialsTab";
import { MessageAnchor } from "@/src/components/MessageLayer";
import { notLoaded, solved } from "@/src/lib/messages";

/** A question before something is changed: shown as a card over the blurred page. */
export type Ask = { icon: LucideIcon; tone?: string; title: string; message: string; yes: string; no: string; failed: string; run: () => Promise<void>; testID: string };
type Tab = "trials" | "sites" | "team" | "audit";

export function OrgConsole({ kind }: { kind: "site" | "smo" | "sponsor" }) {
  const router = useRouter();
  const { user } = useAuth();
  const { orgId, orgName, loading: finding, error: noOrg, retry } = useOrgContext();
  // Hospitals and SMOs treat patients, and may add trials of their own.
  const runsTrials = kind !== "sponsor";

  const { tab: asked, handover, at } = useLocalSearchParams<{ tab?: string; handover?: string; at?: string }>();
  const [tab, setTab] = useState<Tab>("trials");
  useEffect(() => { if (asked === "team") setTab("team"); }, [asked, at]);
  const open = useMemo(() => (handover ? { id: handover, at: at || "" } : undefined), [handover, at]);
  const [trials, setTrials] = useState<OrgTrial[]>([]);
  const [members, setMembers] = useState<OrgMember[]>([]);
  const [sites, setSites] = useState<OrgSite[]>([]);
  const [state, setState] = useState<"loading" | "ready" | "failed">("loading");
  const [error, setError] = useState("");
  const [refreshing, setRefreshing] = useState(false);
  const [question, setQuestion] = useState<Ask | null>(null);
  const [busy, setBusy] = useState(false);
  const [refused, setRefused] = useState("");
  const [zones, setZones] = useState(false);

  const loaded = useRef(false);
  const load = useCallback(async () => {
    if (!orgId) return;
    const list = <T,>(path: string) => api.get<T[]>(`/org/${orgId}/${path}`).then((r) => (Array.isArray(r.data) ? r.data : []));
    try {
      const [t, m, h] = await Promise.all([
        list<OrgTrial>("trials"), list<OrgMember>("members"), kind === "smo" ? list<OrgSite>("sites") : [],
      ]);
      setTrials(t); setMembers(m); setSites(h);
      loaded.current = true; setState("ready"); solved("org-lists");
    } catch (e) {
      // The lists of before stay on screen: say that they may be old.
      if (loaded.current) { notLoaded("Couldn't load the newest list. You see the one from before.", { key: "org-lists", again: () => void load() }); return; }
      setError(errorText(e, "Couldn't load this page. Please try again."));
      setState("failed");
    }
  }, [orgId, kind]);
  useFocusEffect(useCallback(() => { void load(); }, [load]));
  useReconnect(load);

  const ask = (q: Ask) => { setRefused(""); setQuestion(q); };
  const yes = async () => {
    if (!question || busy) return;
    setBusy(true); setRefused("");
    try { await question.run(); setQuestion(null); await load(); }
    catch (e) { setRefused(errorText(e, question.failed)); }
    finally { setBusy(false); }
  };

  const back = () => { if (router.canGoBack()) router.back(); else router.replace("/(app)/clinical/profile" as never); };
  const tabs = (
    <View accessibilityRole="tablist" style={s.tabs}>
      {([["trials", "Trials"], ["team", "Members"], ...(kind === "smo" ? [["sites", "Hospitals"]] : []), ["audit", "Audit"]] as [Tab, string][]).map(([key, label]) => (
        <Pressable key={key} testID={`org-tab-${key}`} accessibilityRole="tab" accessibilityState={{ selected: tab === key }} onPress={() => setTab(key)} style={[s.tab, tab === key && s.tabOn]}>
          <Small color={tab === key ? colors.primary : colors.mutedFg} style={{ fontSize: 14, fontFamily: tab === key ? fonts.semibold : fonts.medium }}>{label}</Small>
        </Pressable>
      ))}
    </View>
  );

  // The Audit tab is the app's Audit Trail, with this page's header.
  if (tab === "audit" && orgId) return <AuditTrail onBack={back} frame={{ eyebrow: "Organization admin", title: orgName, below: tabs }} />;

  const invite = () => router.push("/(app)/clinical/invite-member");
  return (
    <SafeAreaView edges={["top"]} style={{ flex: 1, backgroundColor: colors.primaryDeep }}>
      <StatusBar barStyle="light-content" backgroundColor={colors.primaryDeep} />
      <ScreenHeader eyebrow="Organization admin" title={orgName} onBack={back} onTitle={runsTrials && orgId ? () => setZones(true) : undefined} right={tab === "team" ? (
        <Pressable testID="invite-fab" accessibilityRole="button" accessibilityLabel="Invite a member" onPress={invite} style={s.fab}><UserPlus size={18} color={colors.primaryFg} /></Pressable>
      ) : undefined} />
      {tabs}
      <MessageAnchor />
      <ScrollView style={{ flex: 1, backgroundColor: colors.background }} contentContainerStyle={s.page} keyboardShouldPersistTaps="handled" showsVerticalScrollIndicator={false}
        refreshControl={<RefreshControl refreshing={refreshing} tintColor={colors.primary} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} />}>
        {!finding && (noOrg || !orgId) ? <ErrorCard message={noOrg || "Your organization was not found."} onRetry={retry} />
          : state === "failed" ? <ErrorCard message={error} onRetry={() => { setState("loading"); void load(); }} />
            : state === "loading" || !orgId ? <Loading />
              : tab === "trials" ? (
                <TrialsTab orgId={orgId} orgName={orgName || ""} kind={kind} userId={user?.id} trials={trials} patientList={runsTrials} creatorName={(id) => members.find((m) => m.id === id)?.name || ""}
                  onNewTrial={runsTrials ? () => router.push("/(app)/sponsor/add-trial") : undefined} onAddPatient={runsTrials ? () => router.push("/(app)/clinical/add-patient") : undefined}
                  ask={ask} reload={load} />
              ) : tab === "sites" ? <SitesTab orgId={orgId} orgName={orgName} sites={sites} members={members} trials={trials} ask={ask} reload={load} onMembers={() => setTab("team")} />
                : <MembersTab kind={kind === "sponsor" ? user?.role || "sponsor" : kind} open={open} orgId={orgId} orgName={orgName} members={members} sites={kind === "smo" ? sites.map((x) => x.name) : undefined} ask={ask} reload={load} onInvite={invite} />}
      </ScrollView>
      {zones && orgId ? <TimeZoneSheet orgId={orgId} onClose={() => setZones(false)} /> : null}
      {question ? (
        <BlurCard testID={question.testID} icon={question.icon} tone={question.tone} title={question.title} message={question.message} error={refused} busy={busy}
          actions={[{ label: busy ? "Please wait…" : question.yes, go: () => void yes() }, { label: question.no, go: () => setQuestion(null) }]}
          onBack={() => { if (!busy) setQuestion(null); }} />
      ) : null}
    </SafeAreaView>
  );
}

const s = StyleSheet.create({
  tabs: { flexDirection: "row", paddingHorizontal: spacing.sm, backgroundColor: colors.card, borderBottomWidth: 1, borderBottomColor: colors.border },
  tab: { flex: 1, minHeight: 46, alignItems: "center", justifyContent: "center", borderBottomWidth: 2, borderBottomColor: "transparent" },
  tabOn: { borderBottomColor: colors.primary },
  page: { width: "100%", maxWidth: 820, alignSelf: "center", padding: spacing.md, paddingBottom: spacing.xxl },
  fab: { width: 36, height: 36, borderRadius: 18, backgroundColor: colors.overlay20, alignItems: "center", justifyContent: "center" },
});
