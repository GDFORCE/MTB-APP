// The page behind "Needs your action": what waits for the administrator of a hospital or SMO, each with what to do about it.
import React, { useCallback, useState } from "react";
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, Text, View } from "react-native";
import { useRouter } from "expo-router";
import { CheckCircle2, TicketX } from "lucide-react-native";
import { api } from "@/src/api/client";
import { errorText } from "@/src/api/errorText";
import { useAuth } from "@/src/auth/AuthContext";
import { BlurCard } from "@/src/components/BlurCard";
import { ErrorCard, useOrgContext } from "@/src/components/org-admin-kit";
import { RefreshControl } from "@/src/components/RefreshControl";
import { ScreenContainer } from "@/src/components/ScreenHeader";
import { PiBottomNav } from "@/src/features/clinical/components/PiBottomNav";
import { TabHeader } from "@/src/features/clinical/components/TabHeader";
import { HandoverSheet } from "@/src/features/org-admin/HandoverSheet";
import { movedWords } from "@/src/features/org-admin/handover";
import { roleOne } from "@/src/features/org-admin/model";
import { AddPeopleSheet } from "@/src/features/trial-team/AddPeopleSheet";
import { TeamRequestCard } from "@/src/features/trial-team/TeamRequestCard";
import { useLive } from "@/src/hooks/use-live";
import { useReconnect } from "@/src/hooks/use-reconnect";
import { refused, say } from "@/src/lib/messages";
import { colors, fonts } from "@/src/theme/tokens";
import { endsText, named, workGroups, type OfficeWork, type WorkOf } from "./officeWork";

export default function OfficeWorkScreen() {
  const router = useRouter();
  const { user } = useAuth();
  const { orgId } = useOrgContext();
  const [rows, setRows] = useState<OfficeWork[] | null>(null);
  const [error, setError] = useState("");
  const [refreshing, setRefreshing] = useState(false);
  const [busy, setBusy] = useState("");
  const [choosing, setChoosing] = useState(false);
  const [adding, setAdding] = useState<WorkOf<"trial_no_pi"> | null>(null);
  const [cancelling, setCancelling] = useState<WorkOf<"invitation"> | null>(null);
  const [notCancelled, setNotCancelled] = useState("");
  const load = useCallback(async () => {
    try { const r = await api.get<OfficeWork[]>("/site/to-do"); setRows(r.data); setError(""); }
    catch (e) { setError(errorText(e, "Couldn't load this list. Check your internet and try again.")); }
  }, []);
  useLive(load, 0);
  useReconnect(load);

  const invite = (role: "pi" | "crc", place?: string) =>
    router.push({ pathname: "/(app)/clinical/invite-member", params: { role, ...(place ? { place } : {}) } });
  const again = async (row: WorkOf<"invitation">) => {
    setBusy(row.id);
    try { await api.post(`/invitations/${row.invitation_id}/resend`); say(`Invitation sent again to ${row.email || row.name}.`); await load(); }
    catch (e) { refused(errorText(e, "Couldn't send the invitation again.")); }
    finally { setBusy(""); }
  };
  const cancel = async () => {
    if (!cancelling) return;
    setBusy(cancelling.id); setNotCancelled("");
    try { await api.post(`/invitations/${cancelling.invitation_id}/cancel`); say(`The invitation of ${cancelling.name} is cancelled.`); setCancelling(null); await load(); }
    catch (e) { setNotCancelled(errorText(e, "Couldn't cancel the invitation.")); }
    finally { setBusy(""); }
  };
  const act = (label: string, testID: string, go: () => void, quiet = false) => (
    <Pressable testID={testID} accessibilityRole="button" hitSlop={8} disabled={!!busy} onPress={go} style={({ pressed }) => [s.act, (pressed || !!busy) && { opacity: 0.5 }]}>
      <Text style={[s.actText, quiet && { color: colors.mutedFg }]}>{label}</Text>
    </Pressable>
  );
  const line = (row: OfficeWork, title: string, under: string, action: React.ReactNode, end?: { text: string; ended: boolean }) => (
    <View key={row.id} testID={`work-${row.id}`} style={s.row}>
      <View style={{ flex: 1, minWidth: 0 }}>
        <Text style={s.name}>{title}</Text>
        {under ? <Text style={s.under}>{under}</Text> : null}
        {end ? <Text style={[s.under, end.ended && { color: colors.destructive }]}>{end.text}</Text> : null}
      </View>
      {action}
    </View>
  );
  const draw = (row: OfficeWork) => {
    if (row.kind === "request") return <TeamRequestCard key={row.id} id={row.request_id || row.id} title={row.title} under={row.subtitle} email={row.email}
      problem={row.problem} name={row.name} asker={row.asker} onAnswered={load} />;
    if (row.kind === "trial_no_pi") return line(row, row.label, row.title === row.label ? "" : row.title, act("Add a PI", `add-pi-${row.trial_id}`, () => setAdding(row)));
    if (row.kind === "invitation") return line(row, row.name, [roleOne(row.role), row.site].filter(Boolean).join(" · "), <View style={s.acts}>
      {act("Cancel", `cancel-${row.invitation_id}`, () => { setNotCancelled(""); setCancelling(row); }, true)}
      {act(busy === row.id ? "Sending…" : "Send again", `again-${row.invitation_id}`, () => void again(row))}</View>, endsText(row.expires_at));
    const patients = `${row.numbers.length === 1 ? "Patient" : "Patients"} ${named(row.numbers, 8)}`;
    const button = row.kind === "no_pi" ? act("Invite a PI", `invite-pi-${row.hospital}`, () => invite("pi", row.hospital))
      : row.can_choose ? act("Choose", `choose-crc-${row.hospital}`, () => setChoosing(true)) : act("Invite one", `invite-crc-${row.hospital}`, () => invite("crc", row.hospital));
    return line(row, row.hospital || patients, row.hospital ? patients : "", button);
  };

  const groups = workGroups(rows || []);
  const nav = user?.role === "site" ? "site" : "smo";
  return (
    <ScreenContainer>
      <TabHeader title="Needs your action" />
      <ScrollView contentContainerStyle={s.page} showsVerticalScrollIndicator={false}
        refreshControl={<RefreshControl refreshing={refreshing} onRefresh={async () => { setRefreshing(true); await load(); setRefreshing(false); }} />}>
        {error ? <ErrorCard message={error} onRetry={() => void load()} /> : null}
        {!rows && !error ? <ActivityIndicator color={colors.primary} style={{ marginTop: 40 }} /> : null}
        {rows && !error && !rows.length ? <View testID="to-do-empty" style={[s.card, s.clear]}><CheckCircle2 size={18} color={colors.success} /><Text style={s.name}>Nothing waits for you</Text></View> : null}
        {groups.map((g) => (
          <View key={g.kind} testID={`to-do-group-${g.kind}`}>
            <Text accessibilityRole="header" style={s.head}>{g.title}<Text style={s.count}>{`  ${g.count}`}</Text></Text>
            <View style={s.card}>{g.rows.map(draw)}</View>
            {g.kind === "no_pi" ? <Text style={s.note}>The first PI who joins looks after these patients.</Text> : null}
          </View>
        ))}
      </ScrollView>
      <PiBottomNav active="dashboard" calendarRole={nav} role={nav} />
      {choosing && orgId ? <HandoverSheet name="" path={`/org/${orgId}/no-coordinator`} onClose={() => setChoosing(false)} onInvite={() => { setChoosing(false); invite("crc"); }}
        onDone={async (given) => { say(movedWords(given)); setChoosing(false); await load(); }} /> : null}
      {adding ? <AddPeopleSheet trialId={adding.trial_id} trialName={adding.label} onClose={() => setAdding(null)} onDone={load} /> : null}
      {cancelling ? <BlurCard testID="cancel-invitation" icon={TicketX} tone={colors.destructive} title="Cancel this invitation?" busy={!!busy} error={notCancelled}
        message={`The code sent to ${cancelling.email || cancelling.name} stops working. You can invite this person again later.`} onBack={() => setCancelling(null)}
        actions={[{ label: "Yes, cancel it", tone: colors.destructive, go: () => void cancel() }, { label: "Keep the invitation", go: () => setCancelling(null) }]} /> : null}
    </ScreenContainer>
  );
}

const s = StyleSheet.create({
  page: { padding: 16, paddingBottom: 110, gap: 18 },
  head: { marginBottom: 8, color: colors.foreground, fontFamily: fonts.semibold, fontSize: 14 },
  count: { color: colors.mutedFg, fontFamily: fonts.regular },
  card: { borderWidth: 1, borderColor: colors.border, borderRadius: 14, backgroundColor: colors.card, overflow: "hidden" },
  clear: { flexDirection: "row", alignItems: "center", gap: 10, padding: 16 },
  row: { minHeight: 50, flexDirection: "row", alignItems: "center", gap: 12, paddingHorizontal: 14, paddingVertical: 8, borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: colors.input, marginTop: -StyleSheet.hairlineWidth },
  name: { color: colors.foreground, fontFamily: fonts.semibold, fontSize: 13.5 },
  under: { marginTop: 1, color: colors.mutedFg, fontFamily: fonts.regular, fontSize: 12, lineHeight: 17 },
  acts: { flexDirection: "row", gap: 16 },
  act: { minHeight: 34, justifyContent: "center" },
  actText: { color: colors.primary, fontFamily: fonts.semibold, fontSize: 13 },
  note: { marginTop: 6, color: colors.mutedFg, fontFamily: fonts.regular, fontSize: 12 },
});
