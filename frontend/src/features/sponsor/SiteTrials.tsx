// A sponsor's hospital, trial by trial: who its PI is there, and for the sponsor's administrator "Change PI" and
// "Remove from trial" (owner, 2026-12-25). Both concern this one trial; the hospital's other trials stay as they are.
import React, { useCallback, useEffect, useState } from "react";
import { Pressable, StyleSheet, Text, TextInput, View } from "react-native";
import { router } from "expo-router";
import { CircleMinus, Hash, UserRoundCheck } from "lucide-react-native";
import { api } from "@/src/api/client";
import { errorText } from "@/src/api/errorText";
import { BlurCard } from "@/src/components/BlurCard";
import { emailProblem } from "@/src/lib/email";
import { sanitizeName } from "@/src/lib/validators";
import { colors, fonts } from "@/src/theme/tokens";
import type { SponsorSite, SponsorSiteTrial } from "./types";
import { PiMatch, usePiLookup } from "./usePiLookup";
import { removalText, staysIn, type RemovalNumbers } from "./removeSite";

const patientsText = (n: number) => `${n} patient${n === 1 ? "" : "s"}`;
export type SiteChange = { trial: SponsorSiteTrial; what: "pi" | "remove" | "number"; number?: string };

/** The hospital's number in one trial, which stands before a patient's number in files ("01-1001"). Until the first file
 * with its patients is made the administrator may type the sponsor's own site number instead (2026-12-28, no. 313). */
function useSiteNumber(trialId: string, siteId: string, ask: boolean) {
  const [found, setFound] = useState<{ number: string; fixed: boolean } | null>(null);
  useEffect(() => {
    let here = true;
    if (ask) api.get(`/sponsor/trials/${trialId}/site-numbers`).then(({ data }) => { if (here) setFound(data?.[siteId] ?? null); }).catch(() => undefined);
    return () => { here = false; };
  }, [trialId, siteId, ask]);
  return found;
}

export function SiteTrialCard({ siteId, trial, badge, onChange }: { siteId: string; trial: SponsorSiteTrial; badge: React.ReactNode; onChange: (change: SiteChange) => void }) {
  const own = useSiteNumber(trial.id, siteId, !!trial.canChangeSite);
  return (
    <View style={s.panel}>
      <Pressable accessibilityRole="button" onPress={() => router.push({ pathname: "/(app)/clinical/trial-summary", params: { id: trial.id } })}
        style={({ pressed }) => pressed && s.pressed}>
        <View style={s.between}><Text style={s.protocol}>{trial.protocolId}</Text>{badge}</View>
        <Text style={s.title}>{trial.title}</Text>
        <Text style={s.meta}>{[trial.phase, trial.condition, trial.drug].filter(Boolean).join(" · ")}</Text>
        {!!trial.archivedBySiteAt && <Text testID={`archived-${trial.id}`} style={s.archived}>
          {`Archived by this hospital on ${new Date(trial.archivedBySiteAt).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" })}. No visits are recorded here until they bring it back.`}
        </Text>}
      </Pressable>
      <View style={s.piRow}>
        <Text style={s.piLabel}>PI for this trial</Text>
        <Text numberOfLines={2} style={s.piName}>{trial.piName || "Not assigned"}{trial.piInvited ? " (invited)" : ""}</Text>
      </View>
      {own && <View style={[s.piRow, { alignItems: "center" }]}>
        <Text style={s.piLabel}>Hospital number in files</Text>
        <View style={{ flexDirection: "row", alignItems: "center", gap: 12 }}>
          <Text testID={`site-number-${trial.id}`} style={s.piName}>{own.number}</Text>
          {!own.fixed && <Pressable testID={`change-number-${trial.id}`} accessibilityRole="button" hitSlop={10} onPress={() => onChange({ trial, what: "number", number: own.number })}>
            <Text style={[s.buttonText, { color: colors.primary }]}>Change</Text></Pressable>}
        </View>
      </View>}
      {trial.canChangeSite && <>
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

type ChangeProps = { site: SponsorSite; change: SiteChange; onClose: () => void; onDone: (message: string) => void };

/** The pop-up of either button. `onDone` gets what to say once it has happened. */
export function SiteChangeCard(props: ChangeProps) {
  if (props.change.what === "number") return <NumberCard {...props} />;
  return props.change.what === "remove" ? <RemoveCard {...props} /> : <ChangePiCard {...props} />;
}

function NumberCard({ site, change: { trial, number: now = "" }, onClose, onDone }: ChangeProps) {
  const [number, setNumber] = useState(now);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const save = async () => {
    setBusy(true); setError("");
    try {
      const { data } = await api.put(`/sponsor/trials/${trial.id}/sites/${site.id}/number`, { number });
      onDone(`${site.name} has the number ${data.number} in ${trial.protocolId}`);
    } catch (e) { setError(errorText(e, "Couldn't save the number. Try again.")); setBusy(false); }
  };
  return <BlurCard testID="site-number-card" icon={Hash} title="Hospital number" message={`${site.name} · ${trial.protocolId}`} error={error} busy={busy}
    onBack={busy ? () => undefined : onClose} actions={[{ label: busy ? "Saving…" : "Save", disabled: !number.trim() || number.trim() === now, go: () => void save() }, { label: "Cancel", go: onClose }]}>
    <View style={s.form}>
      <TextInput testID="site-number" value={number} onChangeText={(v) => { setNumber(v); setError(""); }} editable={!busy} maxLength={12} autoCapitalize="characters" autoCorrect={false}
        accessibilityLabel="Hospital number" style={[s.box, s.input, { marginTop: 14 }]} />
      <Text style={s.note}>It stands before the patient&apos;s number in files, like {(number.trim() || now)}-1001. Once a file with patients of this hospital is made, it can no longer change.</Text>
    </View>
  </BlurCard>;
}

/** One question with the numbers of this moment, then it is done, also with patients there (owner, 2026-12-28). */
function RemoveCard({ site, change: { trial }, onClose, onDone }: ChangeProps) {
  const [numbers, setNumbers] = useState<RemovalNumbers | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const path = `/sponsor/trials/${trial.id}/sites/${site.id}`;
  const count = useCallback(async () => {
    setError("");
    try { setNumbers((await api.get(`${path}/removal`)).data); }
    catch (e) { setError(errorText(e, "Couldn't count the patients there. Try again.")); }
  }, [path]);
  useEffect(() => { void count(); }, [count]);
  const remove = async () => {
    if (!numbers) return;
    setBusy(true); setError("");
    try {
      await api.delete(path, { params: { patients: numbers.patients, invited: numbers.invited } });
      onDone(`${site.name} was removed from ${trial.protocolId}`);
    } catch (e: any) {
      const now = e?.response?.data?.detail?.numbers;
      if (now) { setNumbers(now); setError("The number of patients there has changed. Look again."); }
      else setError(errorText(e, "Couldn't remove the hospital. Try again."));
      setBusy(false);
    }
  };
  const message = numbers ? [removalText(numbers), staysIn(site.trials.filter((t) => t.id !== trial.id).map((t) => t.protocolId))].filter(Boolean).join("\n\n")
    : error ? "" : "Counting the patients there…";
  return <BlurCard testID="remove-site-card" icon={CircleMinus} tone={colors.destructive} title={`Remove ${site.name} from ${trial.protocolId}?`}
    message={message} error={error} busy={busy} onBack={busy ? () => undefined : onClose}
    actions={[
      numbers || !error ? { label: busy ? "Removing…" : "Yes, remove it", tone: colors.destructive, disabled: !numbers, go: () => void remove() }
        : { label: "Try again", go: () => void count() },
      { label: "Keep it", go: onClose },
    ]} />;
}

function ChangePiCard({ site, change, onClose, onDone }: ChangeProps) {
  const { trial } = change;
  const oldPi = trial.piName || "The PI";
  const [email, setEmail] = useState("");
  const [name, setName] = useState("");
  const lookup = usePiLookup(email, site.name, true);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const { typed } = lookup;
  const run = async (work: () => Promise<string>, failed: string) => {
    setBusy(true); setError("");
    try { onDone(await work()); }
    catch (e: any) {
      const said = e?.response?.data?.detail; setError(typeof said === "string" ? said : failed); setBusy(false);
      if (e?.response?.status === 409) lookup.again();
    }
  };
  const path = `/sponsor/trials/${trial.id}/sites/${site.id}`;

  const known = lookup.pi, invites = lookup.status === "unknown";
  const newPi = known?.full_name || name.trim() || "The new PI";
  const save = () => {
    const problem = typed ? emailProblem(typed) : "Enter the new PI's email.";
    if (problem) { setError(problem); return; }
    if (lookup.taken) { setError(lookup.taken); return; }
    if (lookup.open) { setError("Tick the box if this is the right PI, or correct the email."); return; }
    if (invites && !name.trim()) { setError("Enter the new PI's name."); return; }
    void run(async () => {
      const { data } = await api.put(`${path}/pi`, { pi_email: typed, pi_name: name.trim(), pi_confirmed: lookup.ticked });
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
        <PiMatch lookup={lookup} site={site.name} />
        {!!lookup.taken && <Text testID="new-pi-taken" style={s.taken}>{lookup.taken}</Text>}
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
  archived: { marginTop: 10, padding: 11, borderRadius: 12, overflow: "hidden", backgroundColor: "rgba(178,106,0,0.10)", fontFamily: fonts.regular, fontSize: 12.5, lineHeight: 18, color: colors.warning },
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
  taken: { marginTop: 8, fontFamily: fonts.regular, fontSize: 13, lineHeight: 18, color: colors.destructive },
  note: { marginTop: 14, textAlign: "center", fontFamily: fonts.regular, fontSize: 13.5, lineHeight: 20, color: colors.mutedFg },
});
