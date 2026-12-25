// Trial Access — who can open your trials. "My organization": MyOrganizationShares.
// "Other organizations" (organization admins only): an admin answers other organizations that ask to open a trial theirs owns.
//   list ....... GET  /org/{org}/trial-access-requests
//   answer ..... POST /trials/{trial}/access-requests/{id}/grant | reject {reason}
//   take back .. POST /trials/{trial}/access-requests/{id}/revoke
import React, { useCallback, useEffect, useMemo, useState } from "react";
import { ActivityIndicator, KeyboardAvoidingView, Modal, Platform, Pressable, ScrollView, StyleSheet, TextInput, View } from "react-native";
import { AlertTriangle, Building2, Check, ChevronRight, KeyRound, Search, X } from "lucide-react-native";
import { RefreshControl } from "@/src/components/RefreshControl";
import { ScreenContainer, ScreenHeader } from "@/src/components/ScreenHeader";
import { Body, Small } from "@/src/components/ui";
import { api } from "@/src/api/client";
import { useLocalSearchParams } from "expo-router";
import { useAuth } from "@/src/auth/AuthContext";
import { MyOrganizationShares } from "@/src/features/clinical/components/MyOrganizationShares";
import { useOrgContext } from "@/src/components/org-admin-kit";
import { colors, fonts, radii, spacing } from "@/src/theme/tokens";

type Status = "pending" | "granted" | "rejected" | "revoked";
type AccessRequest = {
  id: string; trial_id: string; trial_title?: string; protocol_id?: string; org_name?: string; owner_org_name?: string; requester_name?: string;
  reason?: string; shared_directly?: boolean; status?: Status; created_at?: string; decision_reason?: string;
  granted_by_name?: string; rejected_by_name?: string; revoked_by_name?: string;
  granted_at?: string; rejected_at?: string; revoked_at?: string;
};
type Action = "grant" | "reject" | "revoke";

const FILTERS: { key: Status | "all"; label: string }[] = [
  { key: "pending", label: "Waiting" }, { key: "granted", label: "Allowed" }, { key: "rejected", label: "Declined" }, { key: "all", label: "All" },
];
const STATUS: Record<Status, { label: string; color: string }> = {
  pending: { label: "Waiting", color: colors.warning }, granted: { label: "Allowed", color: colors.success },
  rejected: { label: "Declined", color: colors.destructive }, revoked: { label: "Access removed", color: colors.mutedFg },
};
const statusOf = (request: AccessRequest): Status => request.status || "pending";
const trialOf = (request: AccessRequest) => request.protocol_id || request.trial_title || "this trial";
const orgOf = (request: AccessRequest) => request.org_name || "This organization";
const day = (value?: string) => {
  const date = value ? new Date(value) : null;
  return date && !Number.isNaN(date.getTime()) ? date.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : "";
};
const errorText = (error: any, fallback: string) => {
  const detail = error?.response?.data?.detail;
  return typeof detail === "string" ? detail : fallback;
};

type Tab = "mine" | "others";

export default function TrialAccessScreen() {
  const { user } = useAuth();
  const { tab: wanted } = useLocalSearchParams<{ tab?: string }>();
  // Worked out on every draw: when a notice opens the app, this page is drawn before we know who is signed in.
  const [picked, setTab] = useState<Tab | null>(null);
  const tab: Tab = user?.org_admin ? picked ?? (wanted === "others" ? "others" : "mine") : "mine";
  return (
    <ScreenContainer>
      <ScreenHeader eyebrow="Trial management" title="Trial Access" />
      {user?.org_admin ? (
        <View style={s.tabs}>
          {([["mine", "My organization"], ["others", "Other organizations"]] as const).map(([key, label]) => (
            <Pressable key={key} testID={`trial-access-tab-${key}`} accessibilityRole="tab" accessibilityState={{ selected: tab === key }} onPress={() => setTab(key)} style={[s.tab, tab === key && s.tabOn]}>
              <Small weight="700" color={tab === key ? colors.foreground : colors.mutedFg}>{label}</Small>
            </Pressable>
          ))}
        </View>
      ) : null}
      {tab === "others" ? <OtherOrganizations /> : (
        <ScrollView contentContainerStyle={s.content}>
          <Small style={s.intro}>Share a trial with only the PIs and CRCs you pick.</Small>
          <MyOrganizationShares />
        </ScrollView>
      )}
    </ScreenContainer>
  );
}

type Organization = { id: string; name: string; type?: string; city?: string };
type ShareableTrial = { id: string; protocol_id?: string; title?: string };
const ORG_TYPE: Record<string, string> = { site: "Hospital / site", smo: "SMO", sponsor: "Sponsor", cro: "CRO" };

// Share without waiting for a request: pick the trial, pick the organization, confirm.
//   choices . GET  /org/{org}/share-options   {trials, organizations}
//   share ... POST /org/{org}/trials/{trial}/organizations   {org_id}
function ShareSheet({ orgId, onClose, onDone }: { orgId: string; onClose: () => void; onDone: () => Promise<void> }) {
  const [options, setOptions] = useState<{ trials: ShareableTrial[]; organizations: Organization[] } | null>(null);
  const [trial, setTrial] = useState<ShareableTrial | null>(null);
  const [organization, setOrganization] = useState<Organization | null>(null);
  const [search, setSearch] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const loadOptions = useCallback(async () => {
    setError("");
    try { setOptions((await api.get(`/org/${orgId}/share-options`)).data); }
    catch (loadError) { setError(errorText(loadError, "Couldn’t load the list. Check your internet and try again.")); }
  }, [orgId]);
  useEffect(() => { void loadOptions(); }, [loadOptions]);

  const trialName = trial?.protocol_id || trial?.title || "this trial";
  const wanted = search.trim().toLowerCase();
  const rows = !options ? [] : !trial
    ? options.trials.map((item) => ({ id: item.id, name: item.protocol_id || item.title || "Untitled trial", detail: item.protocol_id ? item.title : "", pick: () => setTrial(item) }))
    : options.organizations.map((item) => ({ id: item.id, name: item.name, detail: [ORG_TYPE[item.type || ""], item.city].filter(Boolean).join(" · "), pick: () => setOrganization(item) }));
  const shown = rows.filter((row) => `${row.name} ${row.detail || ""}`.toLowerCase().includes(wanted));
  const back = () => { setError(""); setSearch(""); if (organization) setOrganization(null); else setTrial(null); };
  const share = async () => {
    if (!trial || !organization || busy) return;
    setBusy(true); setError("");
    try {
      await api.post(`/org/${orgId}/trials/${trial.id}/organizations`, { org_id: organization.id });
      await onDone();
    } catch (shareError) {
      setError(errorText(shareError, "Couldn’t share. Check your internet and try again."));
      setBusy(false);
    }
  };

  return (
    <Modal visible transparent animationType="slide" onRequestClose={busy ? undefined : onClose}>
      <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : "height"} style={s.overlay}>
        <Pressable accessibilityLabel="Close" style={StyleSheet.absoluteFill} onPress={busy ? undefined : onClose} />
        <View style={s.sheet}>
          <View style={s.sheetHead}>
            <Body weight="700" style={s.sheetTitle}>{organization ? `Share ${trialName} with ${organization.name}?` : trial ? `Share ${trialName} with` : "Which trial?"}</Body>
            <Pressable accessibilityRole="button" accessibilityLabel="Close" onPress={onClose} disabled={busy} hitSlop={8} style={s.close}><X size={19} color={colors.mutedFg} /></Pressable>
          </View>
          {organization ? (
            <Small style={s.explain}>They will be able to open {trialName}: its details and documents, and each patient’s study number, initials and visit dates. They won’t see names or phone numbers, and can’t change anything. You can remove this access later.</Small>
          ) : (
            <>
              <View style={s.search}>
                <Search size={17} color={colors.mutedFg} />
                <TextInput testID="share-org-search" value={search} onChangeText={setSearch} placeholder={trial ? "Search organizations" : "Search trials"} placeholderTextColor={colors.mutedFg} style={s.searchInput} />
              </View>
              <ScrollView keyboardShouldPersistTaps="handled" style={[s.card, { flexGrow: 0, paddingVertical: 0, marginTop: 12 }]}>
                {!options ? (error ? null : <ActivityIndicator color={colors.primary} style={{ marginVertical: 24 }} />) : shown.length ? shown.map((row, index) => (
                  <Pressable key={row.id} testID={`share-pick-${row.id}`} accessibilityRole="button" onPress={() => { row.pick(); setSearch(""); }} style={[s.row, { minHeight: 64 }, index > 0 && s.line]}>
                    <View style={{ flex: 1, minWidth: 0 }}>
                      <Body weight="600" numberOfLines={1}>{row.name}</Body>
                      {row.detail ? <Small numberOfLines={1} style={{ marginTop: 1 }}>{row.detail}</Small> : null}
                    </View>
                    <ChevronRight size={18} color={colors.mutedFg} />
                  </Pressable>
                )) : <Small style={{ paddingVertical: 24, textAlign: "center" }}>Nothing found.</Small>}
              </ScrollView>
            </>
          )}
          {error ? <View testID="share-org-error" style={s.error}><AlertTriangle size={16} color={colors.destructive} /><Small color={colors.destructive} style={{ flex: 1 }}>{error}</Small></View> : null}
          {trial || (error && !options) ? (
            <View style={s.actions}>
              {trial ? <Pressable testID="share-org-back" accessibilityRole="button" disabled={busy} onPress={back} style={s.button}><Body weight="600">Go back</Body></Pressable> : null}
              {!options ? <Pressable accessibilityRole="button" onPress={() => void loadOptions()} style={[s.button, s.main]}><Body weight="600" color={colors.white}>Try again</Body></Pressable> : null}
              {organization ? (
                <Pressable testID="share-org-confirm" accessibilityRole="button" disabled={busy} onPress={() => void share()} style={[s.button, s.main]}>
                  {busy ? <ActivityIndicator color={colors.white} /> : <Body weight="600" color={colors.white}>Yes, share</Body>}
                </Pressable>
              ) : null}
            </View>
          ) : null}
        </View>
      </KeyboardAvoidingView>
    </Modal>
  );
}

// Ask another organization for one trial. The app never lists other organizations' trials: the protocol number must be known.
//   ask .... POST /org/{org}/trial-access-requests   {organization_id, protocol_id, reason}
//   mine ... GET  /org/{org}/trial-access-requests/sent
function AskSheet({ orgId, onClose, onDone }: { orgId: string; onClose: () => void; onDone: () => Promise<void> }) {
  const [organizations, setOrganizations] = useState<Organization[]>([]);
  const [organization, setOrganization] = useState<Organization | null>(null);
  const [search, setSearch] = useState("");
  const [protocol, setProtocol] = useState("");
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const wanted = search.trim();
  useEffect(() => {
    if (organization || wanted.length < 2) { setOrganizations([]); return; }
    let current = true;
    const timer = setTimeout(async () => {
      try {
        const response = await api.get("/organizations", { params: { search: wanted } });
        if (current) { setOrganizations((response.data as Organization[]).filter((item) => item.id !== orgId).slice(0, 5)); setError(""); }
      } catch { if (current) setError("Couldn’t search. Check your internet and try again."); }
    }, 250);
    return () => { current = false; clearTimeout(timer); };
  }, [organization, orgId, wanted]);

  const ready = !!organization && !!protocol.trim() && reason.trim().length >= 5;
  const send = async () => {
    if (!organization || !ready || busy) return;
    setBusy(true); setError("");
    try {
      await api.post(`/org/${orgId}/trial-access-requests`, { organization_id: organization.id, protocol_id: protocol.trim(), reason: reason.trim() });
      await onDone();
    } catch (sendError) {
      setError(errorText(sendError, "Couldn’t send. Check your internet and try again."));
      setBusy(false);
    }
  };
  return (
    <Modal visible transparent animationType="slide" onRequestClose={busy ? undefined : onClose}>
      <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : "height"} style={s.overlay}>
        <Pressable accessibilityLabel="Close" style={StyleSheet.absoluteFill} onPress={busy ? undefined : onClose} />
        <View style={s.sheet}>
          <View style={s.sheetHead}>
            <Body weight="700" style={s.sheetTitle}>Ask for a trial</Body>
            <Pressable accessibilityRole="button" accessibilityLabel="Close" onPress={onClose} disabled={busy} hitSlop={8} style={s.close}><X size={19} color={colors.mutedFg} /></Pressable>
          </View>
          <ScrollView keyboardShouldPersistTaps="handled" style={{ flexGrow: 0 }}>
            <Body weight="600" style={s.label}>Whose trial is it?</Body>
            {organization ? (
              <View style={[s.card, s.row, { minHeight: 60, paddingVertical: 8 }]}>
                <View style={{ flex: 1, minWidth: 0 }}><Body weight="600" numberOfLines={1}>{organization.name}</Body><Small style={{ marginTop: 1 }}>{[ORG_TYPE[organization.type || ""], organization.city].filter(Boolean).join(" · ")}</Small></View>
                <Pressable testID="ask-change" accessibilityRole="button" disabled={busy} onPress={() => { setOrganization(null); setError(""); }} hitSlop={8}><Small weight="700" color={colors.primary}>Change</Small></Pressable>
              </View>
            ) : (
              <>
                <View style={s.search}><Search size={17} color={colors.mutedFg} /><TextInput testID="ask-search" value={search} onChangeText={setSearch} placeholder="Search organizations" placeholderTextColor={colors.mutedFg} style={s.searchInput} /></View>
                {organizations.length ? <View style={[s.card, { paddingVertical: 0, marginTop: 8 }]}>{organizations.map((item, index) => (
                  <Pressable key={item.id} testID={`ask-org-${item.id}`} accessibilityRole="button" onPress={() => setOrganization(item)} style={[s.row, { minHeight: 56 }, index > 0 && s.line]}><Body weight="600" style={{ flex: 1 }}>{item.name}</Body><ChevronRight size={18} color={colors.mutedFg} /></Pressable>
                ))}</View> : null}
              </>
            )}
            <Body weight="600" style={s.label}>Protocol number</Body>
            <TextInput testID="ask-protocol" value={protocol} onChangeText={(value) => { setProtocol(value); setError(""); }} autoCapitalize="characters" autoCorrect={false} maxLength={120} placeholder="For example CG03" placeholderTextColor={colors.mutedFg} style={[s.input, { minHeight: 50 }]} />
            <Body weight="600" style={s.label}>Why do you need it?</Body>
            <TextInput testID="ask-reason" value={reason} onChangeText={(value) => { setReason(value); setError(""); }} maxLength={1000} multiline placeholder="They will read this before they decide" placeholderTextColor={colors.mutedFg} style={s.input} />
            {error ? <View testID="ask-error" style={s.error}><AlertTriangle size={16} color={colors.destructive} /><Small color={colors.destructive} style={{ flex: 1 }}>{error}</Small></View> : null}
          </ScrollView>
          <View style={s.actions}>
            <Pressable testID="ask-send" accessibilityRole="button" disabled={!ready || busy} onPress={() => void send()} style={[s.button, s.main, !ready && s.off]}>
              {busy ? <ActivityIndicator color={colors.white} /> : <Body weight="600" color={ready ? colors.white : colors.mutedFg}>Send request</Body>}
            </Pressable>
          </View>
        </View>
      </KeyboardAvoidingView>
    </Modal>
  );
}

function OtherOrganizations() {
  const [asking, setAsking] = useState(false);
  const [sent, setSent] = useState<AccessRequest[]>([]);
  const [sharing, setSharing] = useState(false);
  const { orgId, loading: orgLoading, error: orgError, retry: retryOrg } = useOrgContext();
  const [rows, setRows] = useState<AccessRequest[] | null>(null);
  const [filter, setFilter] = useState<Status | "all">("pending");
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState<string | null>(null);
  const [selected, setSelected] = useState<AccessRequest | null>(null);

  const load = useCallback(async () => {
    if (!orgId) return;
    setError(null);
    try {
      const response = await api.get(`/org/${orgId}/trial-access-requests`);
      const mine = await api.get(`/org/${orgId}/trial-access-requests/sent`);
      setRows(Array.isArray(response.data) ? response.data : []);
      setSent(Array.isArray(mine.data) ? mine.data : []);
    } catch (loadError) {
      setError(errorText(loadError, "Couldn’t load the requests. Check your internet and try again."));
    }
  }, [orgId]);
  useEffect(() => { void load(); }, [load]);

  const refresh = async () => { setRefreshing(true); await load(); setRefreshing(false); };
  // A removed access was allowed once: it is listed with the declined ones, under its own label.
  const matches = useCallback((request: AccessRequest, key: Status | "all") =>
    key === "all" || statusOf(request) === key || (key === "rejected" && statusOf(request) === "revoked"), []);
  const shown = useMemo(() => (rows || []).filter((request) => matches(request, filter)), [filter, matches, rows]);
  const problem = orgError || (!orgLoading && !orgId ? "Your organization could not be found." : error);

  return (
    <>
      <ScrollView
        contentContainerStyle={s.content}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={refresh} tintColor={colors.primary} />}
      >
        <Small style={s.intro}>Share your trial with another organization, or ask for one of theirs.</Small>
        {orgId ? (
          <View style={[s.actions, { marginTop: 0, marginBottom: 18 }]}>
            <Pressable testID="share-org" accessibilityRole="button" onPress={() => setSharing(true)} style={[s.button, s.main, { flex: 1 }]}><Body weight="600" color={colors.white}>Share a trial</Body></Pressable>
            <Pressable testID="ask-org" accessibilityRole="button" onPress={() => setAsking(true)} style={s.button}><Body weight="600" color={colors.primary}>Ask for a trial</Body></Pressable>
          </View>
        ) : null}
        {problem ? (
          <View style={[s.card, s.state]}>
            <AlertTriangle size={24} color={colors.warning} />
            <Body style={s.stateText}>{problem}</Body>
            <Pressable testID="trial-access-retry" accessibilityRole="button" onPress={() => { if (orgId) void load(); else void retryOrg(); }} style={[s.button, s.main, { alignSelf: "stretch" }]}>
              <Body weight="600" color={colors.primaryFg}>Try again</Body>
            </Pressable>
          </View>
        ) : !rows ? (
          <View style={s.state}><ActivityIndicator color={colors.primary} /><Small>Loading requests…</Small></View>
        ) : (
          <>
            {sent.length ? (
              <>
                <Body weight="700" style={s.section}>You asked for</Body>
                <View style={[s.card, { paddingVertical: 0, marginBottom: 18 }]}>
                  {sent.map((request, index) => (
                    <View key={request.id} testID={`sent-${request.id}`} style={[s.row, { minHeight: 72 }, index > 0 && s.line]}>
                      <View style={{ flex: 1, minWidth: 0 }}>
                        <Body weight="600" numberOfLines={1}>{trialOf(request)}</Body>
                        <Small numberOfLines={1} style={{ marginTop: 1 }}>From {request.owner_org_name || "its organization"}</Small>
                        {request.decision_reason ? <Small style={{ marginTop: 2 }}>Reason: {request.decision_reason}</Small> : null}
                      </View>
                      <Small weight="700" color={STATUS[statusOf(request)].color}>{STATUS[statusOf(request)].label}</Small>
                    </View>
                  ))}
                </View>
              </>
            ) : null}
            <Body weight="700" style={s.section}>Access to your trials</Body>
            <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={s.filters}>
              {FILTERS.map(({ key, label }) => (
                <Pressable key={key} testID={`trial-access-filter-${key}`} accessibilityRole="button" accessibilityState={{ selected: filter === key }} onPress={() => setFilter(key)} style={[s.filter, filter === key && s.filterOn]}>
                  <Small weight="700" color={filter === key ? colors.primaryFg : colors.mutedFg}>{label} {rows.filter((request) => matches(request, key)).length}</Small>
                </Pressable>
              ))}
            </ScrollView>
            {shown.length === 0 ? (
              <View style={[s.card, s.state]}>
                <Check size={24} color={colors.success} />
                <Body weight="600">{filter === "pending" ? "Nothing waiting for you" : "Nothing here"}</Body>
              </View>
            ) : (
              <View style={[s.card, { paddingVertical: 0 }]}>
                {shown.map((request, index) => (
                  <Pressable key={request.id} testID={`trial-access-request-${request.id}`} accessibilityRole="button" onPress={() => setSelected(request)} style={({ pressed }) => [s.row, index > 0 && s.line, pressed && { opacity: 0.7 }]}>
                    <View style={s.icon}><Building2 size={20} color={colors.primary} /></View>
                    <View style={{ flex: 1, minWidth: 0 }}>
                      <Body weight="600" numberOfLines={1}>{orgOf(request)}</Body>
                      <Small numberOfLines={1} style={{ marginTop: 2 }}>{statusOf(request) === "pending" ? "Wants to open" : "Trial"} {trialOf(request)}</Small>
                      <Small weight="700" color={STATUS[statusOf(request)].color} style={{ marginTop: 2 }}>{STATUS[statusOf(request)].label} · {day(request.created_at)}</Small>
                    </View>
                    <ChevronRight size={18} color={colors.mutedFg} />
                  </Pressable>
                ))}
              </View>
            )}
          </>
        )}
      </ScrollView>
      {asking && orgId ? <AskSheet orgId={orgId} onClose={() => setAsking(false)} onDone={async () => { setAsking(false); await load(); }} /> : null}
      {sharing && orgId ? <ShareSheet orgId={orgId} onClose={() => setSharing(false)} onDone={async () => { setSharing(false); setFilter("granted"); await load(); }} /> : null}
      {selected ? <RequestSheet key={selected.id} request={selected} onClose={() => setSelected(null)} onChanged={async () => { setSelected(null); await load(); }} /> : null}
    </>
  );
}

const ASK: Record<Action, { title: (org: string) => string; button: string }> = {
  grant: { title: (org) => `Allow ${org}?`, button: "Yes, allow" },
  reject: { title: (org) => `Decline ${org}?`, button: "Decline" },
  revoke: { title: (org) => `Remove access for ${org}?`, button: "Yes, remove" },
};

function RequestSheet({ request, onClose, onChanged }: { request: AccessRequest; onClose: () => void; onChanged: () => Promise<void> }) {
  const [asking, setAsking] = useState<Action | null>(null);
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const status = statusOf(request);
  const org = orgOf(request);
  const reasonMissing = asking === "reject" && reason.trim().length < 5;

  const ask = (action: Action | null) => { setAsking(action); setError(""); };
  const confirm = async () => {
    if (!asking || busy || reasonMissing) return;
    setBusy(true); setError("");
    try {
      await api.post(`/trials/${request.trial_id}/access-requests/${request.id}/${asking}`, asking === "reject" ? { reason: reason.trim() } : {});
      await onChanged();
    } catch (actionError) {
      setError(errorText(actionError, "That didn’t work. Check your internet and try again."));
      setBusy(false);
    }
  };

  const decidedBy = status === "granted" ? request.granted_by_name : status === "rejected" ? request.rejected_by_name : request.revoked_by_name;
  const decidedAt = status === "granted" ? request.granted_at : status === "rejected" ? request.rejected_at : request.revoked_at;
  const facts = [
    { label: "Trial", value: [request.protocol_id, request.trial_title].filter(Boolean).join(" · ") || trialOf(request) },
    // Shared by us without a request: nobody asked, so there is no reason to show.
    ...(request.shared_directly ? [] : [
      { label: "Asked by", value: [request.requester_name, day(request.created_at)].filter(Boolean).join(", ") },
      { label: "Why", value: request.reason || "No reason given" },
    ]),
    ...(status !== "pending" ? [{ label: STATUS[status].label, value: [decidedBy, day(decidedAt)].filter(Boolean).join(", ") || "—" }] : []),
    ...(request.decision_reason ? [{ label: "Reason", value: request.decision_reason }] : []),
  ];

  return (
    <Modal visible transparent animationType="slide" onRequestClose={busy ? undefined : onClose}>
      <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : "height"} style={s.overlay}>
        <Pressable accessibilityLabel="Close" style={StyleSheet.absoluteFill} onPress={busy ? undefined : onClose} />
        <View style={s.sheet}>
          <View style={s.sheetHead}>
            <Body weight="700" style={s.sheetTitle}>{asking ? ASK[asking].title(org) : org}</Body>
            <Pressable testID="trial-access-close" accessibilityRole="button" accessibilityLabel="Close" onPress={onClose} disabled={busy} hitSlop={8} style={s.close}><X size={19} color={colors.mutedFg} /></Pressable>
          </View>
          <ScrollView keyboardShouldPersistTaps="handled" style={{ flexGrow: 0 }}>
            {asking === "grant" ? (
              <Small style={s.explain}>They will be able to open {trialOf(request)}: its details and documents, and each patient’s study number, initials and visit dates. They won’t see names or phone numbers, and can’t change anything. You can remove this access later.</Small>
            ) : asking === "revoke" ? (
              <Small style={s.explain}>They will no longer be able to open {trialOf(request)} through this access. They can ask again.</Small>
            ) : asking === "reject" ? (
              <>
                <Small style={s.explain}>Tell them why. They will see this message.</Small>
                <TextInput testID="trial-access-decision-reason" value={reason} onChangeText={setReason} maxLength={1000} multiline placeholder="Type the reason" placeholderTextColor={colors.mutedFg} style={s.input} />
              </>
            ) : (
              <View style={[s.card, { paddingVertical: 0 }]}>
                {facts.map((fact, index) => (
                  <View key={fact.label} style={[s.fact, index > 0 && s.line]}><Small>{fact.label}</Small><Body style={{ marginTop: 2 }}>{fact.value}</Body></View>
                ))}
              </View>
            )}
            {error ? <View testID="trial-access-error" style={s.error}><AlertTriangle size={16} color={colors.destructive} /><Small color={colors.destructive} style={{ flex: 1 }}>{error}</Small></View> : null}
          </ScrollView>

          {asking ? (
            <View style={s.actions}>
              <Pressable testID="trial-access-cancel" accessibilityRole="button" disabled={busy} onPress={() => ask(null)} style={s.button}><Body weight="600">Go back</Body></Pressable>
              <Pressable testID="trial-access-confirm" accessibilityRole="button" disabled={busy || reasonMissing} onPress={() => void confirm()} style={[s.button, asking === "grant" ? s.main : s.danger, reasonMissing && s.off]}>
                {busy ? <ActivityIndicator color={colors.white} /> : <Body weight="600" color={reasonMissing ? colors.mutedFg : colors.white}>{ASK[asking].button}</Body>}
              </Pressable>
            </View>
          ) : status === "pending" ? (
            <View style={s.actions}>
              <Pressable testID="trial-access-reject" accessibilityRole="button" onPress={() => ask("reject")} style={s.button}><Body weight="600" color={colors.destructive}>Decline</Body></Pressable>
              <Pressable testID="trial-access-grant" accessibilityRole="button" onPress={() => ask("grant")} style={[s.button, s.main]}><KeyRound size={17} color={colors.white} /><Body weight="600" color={colors.white}>Allow access</Body></Pressable>
            </View>
          ) : status === "granted" ? (
            <View style={s.actions}>
              <Pressable testID="trial-access-revoke" accessibilityRole="button" onPress={() => ask("revoke")} style={s.button}><Body weight="600" color={colors.destructive}>Remove access</Body></Pressable>
            </View>
          ) : null}
        </View>
      </KeyboardAvoidingView>
    </Modal>
  );
}

const s = StyleSheet.create({
  content: { padding: spacing.md, paddingBottom: spacing.xxl },
  section: { marginBottom: 10 },
  label: { marginTop: 12, marginBottom: 8 },
  tabs: { flexDirection: "row", gap: 4, margin: spacing.md, marginBottom: 0, padding: 4, borderRadius: 14, backgroundColor: colors.border },
  tab: { flex: 1, minHeight: 42, alignItems: "center", justifyContent: "center", borderRadius: 11 },
  tabOn: { backgroundColor: colors.card },
  intro: { lineHeight: 20, marginBottom: 12 },
  card: { backgroundColor: colors.card, borderRadius: 18, borderWidth: 1, borderColor: colors.border, paddingHorizontal: 14, paddingVertical: 14 },
  state: { alignItems: "center", gap: 12, paddingVertical: 32 },
  stateText: { textAlign: "center" },
  filters: { gap: 8, paddingBottom: 14 },
  filter: { paddingHorizontal: 14, paddingVertical: 9, borderWidth: 1, borderColor: colors.border, borderRadius: radii.pill, backgroundColor: colors.card },
  filterOn: { backgroundColor: colors.primary, borderColor: colors.primary },
  row: { flexDirection: "row", alignItems: "center", gap: 12, minHeight: 84, paddingVertical: 12 },
  line: { borderTopWidth: 1, borderTopColor: colors.border },
  icon: { width: 44, height: 44, borderRadius: 14, alignItems: "center", justifyContent: "center", backgroundColor: colors.secondary },
  overlay: { flex: 1, justifyContent: "flex-end", backgroundColor: "rgba(15,27,45,0.5)" },
  sheet: { maxHeight: "88%", padding: spacing.md, paddingBottom: spacing.xl, borderTopLeftRadius: 26, borderTopRightRadius: 26, backgroundColor: colors.background },
  sheetHead: { flexDirection: "row", alignItems: "center", gap: 10, marginBottom: 14 },
  sheetTitle: { flex: 1, fontSize: 19, fontFamily: fonts.bold },
  close: { width: 38, height: 38, borderRadius: 19, alignItems: "center", justifyContent: "center", backgroundColor: colors.surface },
  fact: { paddingVertical: 12 },
  explain: { fontSize: 14, lineHeight: 21, marginBottom: 12 },
  input: { minHeight: 96, padding: 14, borderRadius: 14, borderWidth: 1, borderColor: colors.input, backgroundColor: colors.card, color: colors.foreground, fontFamily: fonts.regular, fontSize: 15, textAlignVertical: "top" },
  search: { flexDirection: "row", alignItems: "center", gap: 8, minHeight: 48, paddingHorizontal: 14, borderRadius: 14, borderWidth: 1, borderColor: colors.input, backgroundColor: colors.card },
  searchInput: { flex: 1, paddingVertical: 10, color: colors.foreground, fontFamily: fonts.regular, fontSize: 15 },
  actions: { flexDirection: "row", gap: 10, marginTop: spacing.md },
  button: { flex: 1, minHeight: 50, flexDirection: "row", gap: 8, alignItems: "center", justifyContent: "center", borderRadius: radii.pill, borderWidth: 1, borderColor: colors.input, backgroundColor: colors.card },
  main: { flex: 1.3, backgroundColor: colors.primaryDeep, borderColor: colors.primaryDeep },
  danger: { flex: 1.3, backgroundColor: colors.destructive, borderColor: colors.destructive },
  off: { backgroundColor: colors.border, borderColor: colors.border },
  error: { flexDirection: "row", alignItems: "center", gap: 8, marginTop: 12, padding: 12, borderRadius: 14, backgroundColor: colors.destructive + "12" },
});
