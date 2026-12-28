import React, { useState } from "react";
import { ActivityIndicator, Pressable, StyleSheet, View } from "react-native";
import { Check, FlaskConical } from "lucide-react-native";
import { errorText } from "@/src/api/errorText";
import { Body, Card, Small } from "@/src/components/ui";
import { colors, radii, spacing } from "@/src/theme/tokens";
import { joinTrial, showTrial, type MyTrials } from "@/src/features/patient/myTrials";

/** An invitation to another trial, and the switch between trials. Shows nothing to a patient with one trial. */
export function MyTrialsCard({ mine, onChanged }: { mine: MyTrials | null; onChanged: () => void }) {
  const [asked, setAsked] = useState("");
  const [busy, setBusy] = useState("");
  const [error, setError] = useState("");
  const only = mine?.trials.length === 1 ? mine.trials[0].for_name : "";
  if (!mine || (mine.trials.length < 2 && mine.invitations.length === 0 && !only)) return null;

  const run = async (id: string, action: () => Promise<unknown>, fallback: string) => {
    setBusy(id);
    setError("");
    try {
      await action();
      setAsked("");
      onChanged();
    } catch (e) {
      setError(errorText(e, fallback));
    } finally {
      setBusy("");
    }
  };

  return (
    <View style={s.wrap}>
      {!!only && <Small testID="for-name" weight="600" color={colors.mutedFg}>You use the app for {only}.</Small>}
      {mine.invitations.map((invitation) => (
        <Card key={invitation.id} style={s.card}>
          <Small weight="700" color={colors.accent}>{invitation.for_name ? `${invitation.for_name} is invited to a study` : "You are invited to another study"}</Small>
          <Body weight="700" style={s.title}>{invitation.title || invitation.protocol_id || "Clinical study"}</Body>
          <Small>{[invitation.protocol_id, invitation.hospital].filter(Boolean).join(" · ")}</Small>
          {!!invitation.invited_by && <Small>Invited by {invitation.invited_by}</Small>}
          {asked === invitation.id ? (
            <View style={s.actions}>
              <Choice label={busy === invitation.id ? "Joining…" : "Yes, join"} primary disabled={!!busy} testID={`trial-join-yes-${invitation.id}`}
                onPress={() => void run(invitation.id, () => joinTrial(invitation.id), "Couldn't join this study. Please try again.")} />
              <Choice label="Not now" disabled={!!busy} onPress={() => setAsked("")} />
            </View>
          ) : (
            <View style={s.actions}>
              <Choice label="Join this study" primary disabled={!!busy} testID={`trial-join-${invitation.id}`} onPress={() => { setError(""); setAsked(invitation.id); }} />
            </View>
          )}
        </Card>
      ))}
      {mine.trials.length > 1 && (
        <Card style={s.card}>
          <Small weight="700" color={colors.mutedFg}>Your studies. Tap one to see its visits.</Small>
          {mine.trials.map((trial) => (
            <Pressable key={trial.patient_id} testID={`trial-switch-${trial.trial_id}`} accessibilityRole="radio" accessibilityState={{ checked: trial.active }}
              disabled={trial.active || !!busy} onPress={() => void run(trial.patient_id, () => showTrial(trial.patient_id), "Couldn't open this study. Please try again.")}
              style={({ pressed }) => [s.trial, trial.active && s.trialOn, pressed && { opacity: 0.7 }]}>
              <FlaskConical size={16} color={trial.active ? colors.primary : colors.mutedFg} />
              <View style={{ flex: 1, minWidth: 0 }}>
                <Body weight="600" numberOfLines={2}>{trial.title || trial.protocol_id || "Clinical study"}</Body>
                {!!(trial.for_name || (trial.title && trial.protocol_id)) && <Small>{[trial.for_name && `For ${trial.for_name}`, trial.title && trial.protocol_id].filter(Boolean).join(" · ")}</Small>}
              </View>
              {busy === trial.patient_id ? <ActivityIndicator size="small" color={colors.primary} />
                : trial.active ? <Check size={16} color={colors.primary} /> : null}
            </Pressable>
          ))}
        </Card>
      )}
      {!!error && <Small testID="my-trials-error" color={colors.destructive}>{error}</Small>}
    </View>
  );
}

function Choice({ label, onPress, primary, disabled, testID }: {
  label: string; onPress: () => void; primary?: boolean; disabled?: boolean; testID?: string;
}) {
  return (
    <Pressable testID={testID} accessibilityRole="button" disabled={disabled} onPress={onPress}
      style={({ pressed }) => [s.choice, primary && s.choicePrimary, (pressed || disabled) && { opacity: 0.6 }]}>
      <Small weight="700" color={primary ? colors.primaryFg : colors.foreground}>{label}</Small>
    </Pressable>
  );
}

const s = StyleSheet.create({
  wrap: { paddingHorizontal: 16, marginTop: 20, gap: spacing.sm },
  card: { gap: 4 },
  title: { marginTop: 2 },
  actions: { flexDirection: "row", flexWrap: "wrap", gap: 10, marginTop: 10 },
  choice: { minHeight: 44, paddingHorizontal: 18, borderRadius: radii.pill, borderWidth: 1, borderColor: colors.border, alignItems: "center", justifyContent: "center" },
  choicePrimary: { backgroundColor: colors.primary, borderColor: colors.primary },
  trial: { minHeight: 52, marginTop: 6, paddingHorizontal: 12, paddingVertical: 8, borderRadius: radii.lg, borderWidth: 1, borderColor: colors.border, flexDirection: "row", alignItems: "center", gap: 10 },
  trialOn: { borderColor: colors.primary, backgroundColor: colors.secondary },
});
