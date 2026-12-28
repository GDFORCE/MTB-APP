// Patients who were invited and have not joined yet: they are in no other list, so nobody could send the code again.
// The Patients page shows one button (InvitedButton); clinical/invited-patients shows the list.
import React, { useCallback, useState } from "react";
import { Platform, Pressable, StyleSheet, View } from "react-native";
import { useFocusEffect } from "expo-router";
import { ChevronRight, MailCheck, TicketX } from "lucide-react-native";
import { api } from "@/src/api/client";
import { errorText } from "@/src/api/errorText";
import { BlurCard } from "@/src/components/BlurCard";
import { Body, Small } from "@/src/components/ui";
import { ActionRow, ListGroup, TextAction } from "@/src/components/list-parts";
import { colors, radii } from "@/src/theme/tokens";
import { useReconnect } from "@/src/hooks/use-reconnect";
import { invitedCounts, invitedStatus, sentAgain } from "../invited";

export type PatientInvitation = {
  id: string; role?: string; status: string; full_name?: string; email?: string; phone?: string; trial_id?: string; protocol_id?: string; token?: string;
  created_at?: string; expires_at?: string;
  patient_data?: { full_name?: string; subject_id?: string };
};

export function useWaitingPatients(on: boolean) {
  const [waiting, setWaiting] = useState<PatientInvitation[]>([]);
  const [loading, setLoading] = useState(on);
  const [error, setError] = useState("");
  const reload = useCallback(async () => {
    if (!on) return;
    try {
      const rows = (await api.get<PatientInvitation[]>("/invitations")).data;
      setWaiting(rows.filter((r) => r.role === "patient" && ["pending", "expired"].includes(r.status)));
      setError("");
    } catch (e) { setError(errorText(e, "Couldn't load the invitations. Pull down to try again.")); }
    finally { setLoading(false); }
  }, [on]);
  useFocusEffect(useCallback(() => { void reload(); }, [reload]));
  useReconnect(reload);
  return { waiting, reload, loading, error };
}

const nameOf = (p: PatientInvitation) => p.patient_data?.full_name || p.full_name || p.phone || p.email || "Patient";

/** On the Patients page: how many were invited and have not joined. Nothing while there is nobody. */
export function InvitedButton({ rows, onPress }: { rows: PatientInvitation[]; onPress: () => void }) {
  if (!rows.length) return null;
  const words = invitedCounts(rows);
  return (
    <Pressable testID="open-invited" accessibilityRole="button" accessibilityLabel={`Invited patients, ${words}`} onPress={onPress}
      style={({ pressed }) => [s.button, pressed && { opacity: 0.7 }]}>
      <View style={s.icon}><MailCheck size={18} color={colors.primary} /></View>
      <View style={{ flex: 1, minWidth: 0 }}><Body weight="600">Invited patients</Body><Small>{words}</Small></View>
      <ChevronRight size={18} color={colors.mutedFg} />
    </Pressable>
  );
}

export function WaitingPatients({ rows, onCancel, onDetails, reload }: { rows: PatientInvitation[]; onCancel: (p: PatientInvitation) => void; onDetails?: (p: PatientInvitation) => void; reload: () => Promise<void> }) {
  const [sending, setSending] = useState("");
  const [said, setSaid] = useState<{ id: string; words: string; color: string } | null>(null);
  const again = async (p: PatientInvitation) => {
    setSending(p.id); setSaid(null);
    try {
      const { sent, words } = sentAgain((await api.post(`/invitations/${p.id}/resend`)).data, p.phone);
      setSaid({ id: p.id, words, color: sent ? colors.success : colors.warning });
      await reload();
    } catch (e) { setSaid({ id: p.id, words: errorText(e, "Couldn't send the invitation again."), color: colors.destructive }); }
    finally { setSending(""); }
  };
  return (
    <ListGroup testID="patients-invited" title="Invited, not joined yet" side={String(rows.length)}>
      {rows.map((p) => { const status = invitedStatus(p); return (
        <View key={p.id} testID={`invited-${p.id}`} style={s.row}>
          <Body weight="600">{nameOf(p)}</Body>
          <Small>{[p.protocol_id, p.patient_data?.subject_id, p.phone].filter(Boolean).join(" · ")}</Small>
          {p.token && p.status === "pending" ? <Small>Code <Small weight="700" color={colors.foreground} style={s.code}>{p.token}</Small></Small> : null}
          {said?.id === p.id ? <Small testID={`invited-said-${p.id}`} color={said.color}>{said.words}</Small> : null}
          <Small weight="600" color={status.over ? colors.destructive : colors.warning} style={{ marginTop: 6 }}>{status.words}</Small>
          <ActionRow>
            <TextAction testID={`invited-again-${p.id}`} label={sending === p.id ? "Sending…" : "Send again"} disabled={!!sending} onPress={() => void again(p)} />
            {onDetails ? <TextAction testID={`invited-details-${p.id}`} label="Correct details" disabled={!!sending} onPress={() => onDetails(p)} /> : null}
            <TextAction testID={`invited-cancel-${p.id}`} label="Cancel invitation" destructive disabled={!!sending} onPress={() => onCancel(p)} />
          </ActionRow>
        </View>
      ); })}
    </ListGroup>
  );
}

/** Put this last in the screen's outer view. */
export function CancelInvitation({ of, onClose, reload }: { of: PatientInvitation; onClose: () => void; reload: () => Promise<void> }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const yes = async () => {
    setBusy(true); setError("");
    try { await api.post(`/invitations/${of.id}/cancel`); await reload(); onClose(); }
    catch (e) { setError(errorText(e, "Couldn't cancel the invitation.")); setBusy(false); }
  };
  return <BlurCard testID="cancel-invitation" icon={TicketX} tone={colors.destructive} title="Cancel this invitation?" busy={busy} error={error} onBack={onClose}
    message={`The code of ${nameOf(of)} stops working and they are not added to the study. You can add them again later.`}
    actions={[{ label: "Yes, cancel it", tone: colors.destructive, go: () => void yes() }, { label: "Keep the invitation", go: onClose }]} />;
}

const s = StyleSheet.create({
  row: { paddingVertical: 12, gap: 2 },
  button: { flexDirection: "row", alignItems: "center", gap: 12, marginHorizontal: 16, marginBottom: 12, minHeight: 60, paddingHorizontal: 14, paddingVertical: 10, borderRadius: radii.lg, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card },
  icon: { width: 36, height: 36, borderRadius: 18, alignItems: "center", justifyContent: "center", backgroundColor: colors.surface },
  code: { fontFamily: Platform.OS === "ios" ? "Menlo" : "monospace", letterSpacing: 1 },
});
