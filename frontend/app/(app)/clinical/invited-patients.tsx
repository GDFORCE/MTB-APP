// Invited patients: who has not joined yet, whether their code still works, send it again or cancel it.
// Opened from the button on the Patients page.
import React, { useState } from "react";
import { ActivityIndicator, ScrollView, View } from "react-native";
import { RefreshControl } from "@/src/components/RefreshControl";
import { ScreenContainer, ScreenHeader } from "@/src/components/ScreenHeader";
import { Body, Small } from "@/src/components/ui";
import { CancelInvitation, useWaitingPatients, WaitingPatients, type PatientInvitation } from "@/src/features/clinical/components/WaitingPatients";
import { PatientDetails } from "@/src/features/clinical/components/PatientDetails";
import { useReconnect } from "@/src/hooks/use-reconnect";
import { colors, spacing } from "@/src/theme/tokens";

export default function InvitedPatientsScreen() {
  const { waiting, reload, loading, error } = useWaitingPatients(true);
  const [cancelling, setCancelling] = useState<PatientInvitation | null>(null);
  const [correcting, setCorrecting] = useState<PatientInvitation | null>(null);
  useReconnect(reload);
  return (
    <View style={{ flex: 1 }}>
      <ScreenContainer>
        <ScreenHeader eyebrow="Patients" title="Invited patients" />
        <ScrollView contentContainerStyle={{ padding: spacing.md, paddingBottom: 110 }} refreshControl={<RefreshControl refreshing={false} onRefresh={() => void reload()} />}>
          {loading ? <ActivityIndicator color={colors.primary} style={{ marginTop: 40 }} />
            : error && !waiting.length ? <Small color={colors.destructive} style={{ textAlign: "center", marginTop: 40 }}>{error}</Small>
              : waiting.length ? <WaitingPatients rows={waiting} onCancel={setCancelling} onDetails={setCorrecting} reload={reload} />
                : <View testID="invited-empty" style={{ alignItems: "center", marginTop: 48, gap: 4 }}>
                  <Body weight="600">Nobody is waiting</Body>
                  <Small style={{ textAlign: "center" }}>A patient you invite is listed here until they join.</Small>
                </View>}
        </ScrollView>
      </ScreenContainer>
      {cancelling ? <CancelInvitation of={cancelling} onClose={() => setCancelling(null)} reload={reload} /> : null}
      {correcting ? <PatientDetails of={{ kind: "invitations", id: correcting.id }} onClose={() => setCorrecting(null)} onSaved={() => void reload()} /> : null}
    </View>
  );
}
