// The request to take over as organization admin while nobody has answered it: who was asked, what holds until then, and
// taking it back. Shown to the organization's admins (Team page) and to MTB (Organizations).
import React, { useState } from "react";
import { StyleSheet, View } from "react-native";
import { Hourglass } from "lucide-react-native";
import { api } from "@/src/api/client";
import { errorText } from "@/src/api/errorText";
import { Body, Button, Small } from "@/src/components/ui";
import { TextAction } from "@/src/components/list-parts";
import { colors, radii } from "@/src/theme/tokens";

export type Transfer = {
  id: string; org_id: string; org_name?: string; from_user?: string | null; from_name?: string; to_name?: string; reason?: string;
  handover?: "deactivate" | "remove" | "keep"; created_at?: string;
  /** Started by My Trial Board, for the organization's admin. */
  by_mtb?: boolean; can_cancel?: boolean;
};

export const fetchWaitingTransfer = (orgId: string) =>
  api.get<Transfer | null>(`/org/${orgId}/ownership-transfer/waiting`).then((r) => r.data || null);

export function WaitingTransfer({ transfer, you = false, onCancelled }: {
  transfer: Transfer; /** The reader is the admin who hands over. */ you?: boolean; onCancelled: () => void | Promise<void>;
}) {
  const [sure, setSure] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const to = transfer.to_name || "The chosen person";
  const from = you ? "You stay" : transfer.from_name ? `${transfer.from_name} stays` : "";
  const cancel = async () => {
    setBusy(true); setError("");
    try { await api.post(`/org/${transfer.org_id}/ownership-transfer/${transfer.id}/cancel`); await onCancelled(); }
    catch (e) { setError(errorText(e, "Couldn't cancel the request.")); setBusy(false); setSure(false); }
  };
  return (
    <View testID="waiting-transfer" style={s.card}>
      <View style={s.head}>
        <Hourglass size={18} color={colors.warning} />
        <Body weight="600" style={{ flex: 1 }}>Waiting for {to} to accept</Body>
      </View>
      <Small>{[transfer.by_mtb && you ? `My Trial Board asked ${to} to take over from you.` : "", from ? `${from} the admin until then.` : ""].filter(Boolean).join(" ")
        || "Nothing changes until they accept."}</Small>
      {error ? <Small color={colors.destructive}>{error}</Small> : null}
      {transfer.can_cancel ? (sure ? (
        <View style={{ gap: 8 }}>
          <Small color={colors.foreground}>Cancel this request? {to} can no longer accept it.</Small>
          <View style={{ flexDirection: "row", gap: 10 }}>
            <Button testID="transfer-keep" variant="ghost" style={{ flex: 1 }} disabled={busy} onPress={() => setSure(false)}>Keep it</Button>
            <Button testID="transfer-cancel-yes" style={{ flex: 1, backgroundColor: colors.destructive }} loading={busy} onPress={() => void cancel()}>Yes, cancel</Button>
          </View>
        </View>
      ) : <View style={{ alignSelf: "flex-start" }}><TextAction testID="transfer-cancel" label="Cancel the request" destructive onPress={() => setSure(true)} /></View>) : null}
    </View>
  );
}

const s = StyleSheet.create({
  card: { gap: 8, padding: 14, borderRadius: radii.lg, borderWidth: 1, borderColor: colors.warning + "55", backgroundColor: colors.warning + "12" },
  head: { flexDirection: "row", alignItems: "center", gap: 8 },
});
