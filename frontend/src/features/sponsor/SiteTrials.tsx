// A sponsor's hospital, trial by trial: who its PI is there, and for the sponsor's administrator "Change PI" and
// "Remove from trial" (owner, 2026-12-25). Both concern this one trial; the hospital's other trials stay as they are.
import React, { useEffect, useRef, useState } from "react";
import { Pressable, StyleSheet, Text, TextInput, View } from "react-native";
import { router } from "expo-router";
import { CircleMinus, UserRoundCheck, Users } from "lucide-react-native";
import { api } from "@/src/api/client";
import { BlurCard } from "@/src/components/BlurCard";
import { cleanEmail, emailProblem } from "@/src/lib/email";
import { sanitizeName } from "@/src/lib/validators";
import { colors, fonts } from "@/src/theme/tokens";
import type { SponsorSite, SponsorSiteTrial } from "./types";

const patientsText = (n: number) => `${n} patient${n === 1 ? "" : "s"}`;
export type SiteChange = { trial: SponsorSiteTrial; what: "pi" | "remove" };

export function SiteTrialCard({ trial, badge, onChange }: { trial: SponsorSiteTrial; badge: React.ReactNode; onChange: (change: SiteChange) => void }) {
  return (
    <View style={s.panel}>
      <Pressable accessibilityRole="button" onPress={() => router.push({ pathname: "/(app)/clinical/trial-summary", params: { id: trial.id } })}
        style={({ pressed }) => pressed && s.pressed}>
        <View style={s.between}><Text style={s.protocol}>{trial.protocolId}</Text>{badge}</View>
        <Text style={s.title}>{trial.title}</Text>
        <Text style={s.meta}>{[trial.phase, trial.condition, trial.drug].filter(Boolean).join(" · ")}</Text>
      </Pressable>
      {trial.canChangeSite && <>
        <View style={s.piRow}>
          <Text style={s.piLabel}>PI for this trial</Text>
          <Text numberOfLines={2} style={s.piName}>{trial.piName || "Not assigned"}{trial.piInvited ? " (invited)" : ""}</Text>
        </View>
        <View style={s.buttons}>
          <Pressable testID={`change-pi-${trial.id}`} accessibilityRole="button" onPress={() => onChange({ trial, what: "pi" })}
            style={({ pressed }) => [s.button, { backgroundColor: colors.secondary }, pressed && s.pressed]}>
            <UserRoundCheck size={16} color={colors.primary} /><Text style={[s.buttonText, { color: colors.primary }]}>Change PI</Text>
          </Pressable>
          <Pressable testID={`remove-site-${trial.id}`} accessibilityRole="button" onPress={() => onChange({ trial, what: "remove" })}
            style={({ pressed }) => [s.button, { flex: 1.35, backgroundColor: "rgba(194,48,48,0.09)" }, pressed && s.pressed]}>
            <CircleMinus size={16} color={colors.destructive} /><Text style={[s.buttonText, { color: colors.destructive }]}>Remove from trial</Text>
          </Pressable>
        </View>
      </>}
    </View>
  );
}

/** The pop-up of either button. `onDone` gets what to say once it has happened. */
export function SiteChangeCard({ site, change, onClose, onDone, onChangePi }: {
  site: SponsorSite; change: SiteChange; onClose: () => void; onDone: (message: string) => void; onChangePi: () => void;
}) {
  const { trial } = change;
  const oldPi = trial.piName || "The PI";
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const [found, setFound] = useState<{ email: string; name: string; department: string } | null>(null);
  const [unknown, setUnknown] = useState("");        // an email without a PI account: they are invited
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const typed = cleanEmail(email);
  const latest = useRef("");
  latest.current = typed;

  useEffect(() => {
    if (change.what !== "pi" || !typed || emailProblem(typed)) return;
    const timer = setTimeout(async () => {
      try {
        const { data } = await api.get("/sponsor/pi-lookup", { params: { email: typed } });
        if (latest.current !== typed) return;
        if (data?.found) { setFound({ email: typed, name: data.pi?.full_name || typed, department: data.pi?.department || "" }); setUnknown(""); }
        else { setUnknown(typed); setFound(null); }
      } catch { /* the server checks the email again on saving */ }
    }, 500);
    return () => clearTimeout(timer);
  }, [typed, change.what]);

  const run = async (work: () => Promise<string>, failed: string) => {
    setBusy(true); setError("");
    try { onDone(await work()); }
    catch (e: any) { const said = e?.response?.data?.detail; setError(typeof said === "string" ? said : failed); setBusy(false); }
  };
  const path = `/sponsor/trials/${trial.id}/sites/${site.id}`;

  if (change.what === "remove") {
    if (trial.sitePatients) {
      return <BlurCard testID="site-has-patients" icon={Users} tone={colors.warning} title={`${site.name} has ${patientsText(trial.sitePatients)} here`}
        message={"A hospital with patients cannot be removed from the trial.\n\nIf only the PI is wrong, use Change PI."}
        actions={[{ label: "Change PI", go: onChangePi }, { label: "Close", go: onClose }]} onBack={onClose} />;
    }
    const others = site.trials.filter((t) => t.id !== trial.id).map((t) => t.protocolId);
    const stays = others.length === 1 ? `It stays in your other trial, ${others[0]}.` : others.length ? `It stays in your ${others.length} other trials.`
      : "It is in no other trial, so it also leaves your Sites list.";
    return <BlurCard testID="remove-site-card" icon={CircleMinus} tone={colors.destructive} title={`Remove ${site.name} from ${trial.protocolId}?`}
      message={`${trial.piInvited ? `${oldPi}'s invitation will stop working.` : `${oldPi} will no longer see this trial.`}\n\n${stays}`}
      error={error} busy={busy} onBack={busy ? () => undefined : onClose}
      actions={[
        { label: busy ? "Removing…" : "Yes, remove it", tone: colors.destructive, go: () => void run(async () => {
          await api.delete(path);
          return `${site.name} was removed from ${trial.protocolId}`;
        }, "Couldn't remove the hospital. Try again.") },
        { label: "Keep it", go: onClose },
      ]} />;
  }

  const known = found?.email === typed ? found : null, invites = unknown === typed && !!typed;
  const newPi = known?.name || name.trim() || "The new PI";
  const save = () => {
    const problem = typed ? emailProblem(typed) : "Enter the new PI's email.";
    if (problem) { setError(problem); return; }
    if (invites && !name.trim()) { setError("Enter the new PI's name."); return; }
    void run(async () => {
      const { data } = await api.put(`${path}/pi`, { pi_email: typed, pi_name: name.trim() });
      if (data.old_pi_kept) return `${data.pi_name} is now the PI. ${oldPi} still opens the trial for their patients.`;
      return data.invited ? `Invitation sent to ${data.pi_name}` : `${data.pi_name} is now the PI for ${trial.protocolId}`;
    }, "Couldn't change the PI. Try again.");
  };
  const leaves = trial.piPatients
    ? `${oldPi} has ${patientsText(trial.piPatients)} here and keeps the trial until they have another PI.`
    : trial.piInvited ? `${oldPi}'s invitation will stop working.` : trial.piName ? `${oldPi} will no longer see this trial.` : "";
  return (
    <BlurCard testID="change-pi-card" icon={UserRoundCheck} title="Change the PI" message={`${site.name} · ${trial.protocolId}`} error={error} busy={busy}
      onBack={busy ? () => undefined : onClose}
      actions={[{ label: busy ? "Changing…" : "Change PI", go: save }, { label: trial.piName ? `Keep ${trial.piName}` : "Close", go: onClose }]}>
      <View style={s.form}>
        <Text style={s.label}>PI now</Text>
        <View style={[s.box, { backgroundColor: colors.surface, borderColor: colors.surface }]}><Text style={s.now}>{trial.piName || "Not assigned"}</Text></View>
        <Text style={s.label}>New PI&apos;s email</Text>
        <TextInput testID="new-pi-email" value={email} onChangeText={(v) => { setEmail(v); setError(""); }} editable={!busy} placeholder="pi@hospital.com"
          placeholderTextColor={colors.mutedFg} keyboardType="email-address" autoCapitalize="none" autoCorrect={false} style={[s.box, s.input]} />
        {known && <Text testID="new-pi-found" style={s.found}>✓ Found: {[known.name, known.department].filter(Boolean).join(", ")}</Text>}
        {invites && <>
          <Text style={s.label}>New PI&apos;s name</Text>
          <TextInput testID="new-pi-name" value={name} onChangeText={(v) => { setName(sanitizeName(v)); setError(""); }} editable={!busy}
            placeholder="Dr. First Last" placeholderTextColor={colors.mutedFg} style={[s.box, s.input]} />
        </>}
        <Text style={s.note}>{[leaves, invites ? `${newPi} is not in the app yet and gets an email invitation.` : known ? `${newPi} can open it at once.` : ""].filter(Boolean).join(" ")}</Text>
      </View>
    </BlurCard>
  );
}

const s = StyleSheet.create({
  panel: { marginBottom: 9, padding: 13, borderRadius: 17, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card },
  pressed: { opacity: 0.75 },
  between: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 10 },
  protocol: { fontFamily: fonts.mono, fontSize: 10.5, color: colors.info },
  title: { marginTop: 8, fontFamily: fonts.semibold, fontSize: 12.5, color: colors.foreground },
  meta: { marginTop: 4, fontFamily: fonts.regular, fontSize: 10.5, color: colors.mutedFg },
  piRow: { marginTop: 12, paddingTop: 12, borderTopWidth: 1, borderTopColor: colors.border, flexDirection: "row", justifyContent: "space-between", gap: 12 },
  piLabel: { fontFamily: fonts.regular, fontSize: 12.5, color: colors.mutedFg },
  piName: { flexShrink: 1, textAlign: "right", fontFamily: fonts.semibold, fontSize: 13, color: colors.foreground },
  buttons: { marginTop: 11, flexDirection: "row", gap: 8 },
  button: { flex: 1, minHeight: 44, borderRadius: 12, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 6 },
  buttonText: { fontFamily: fonts.semibold, fontSize: 13 },
  form: { alignSelf: "stretch" },
  label: { marginTop: 14, marginBottom: 5, fontFamily: fonts.regular, fontSize: 12, color: colors.mutedFg },
  box: { minHeight: 46, paddingHorizontal: 12, paddingVertical: 12, borderRadius: 12, borderWidth: 1.5, justifyContent: "center" },
  now: { fontFamily: fonts.regular, fontSize: 14, color: colors.mutedFg },
  input: { borderColor: colors.primary, backgroundColor: colors.card, fontFamily: fonts.regular, fontSize: 14, color: colors.foreground, outlineStyle: "none" } as any,
  found: { marginTop: 8, padding: 11, borderRadius: 12, overflow: "hidden", backgroundColor: "rgba(30,122,70,0.10)", fontFamily: fonts.regular, fontSize: 13, color: colors.success },
  note: { marginTop: 14, textAlign: "center", fontFamily: fonts.regular, fontSize: 13.5, lineHeight: 20, color: colors.mutedFg },
});
