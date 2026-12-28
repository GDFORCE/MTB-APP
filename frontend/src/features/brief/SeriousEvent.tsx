// A serious adverse event (no. 263): always under "+ Event", with the two deadlines for its reports. It changes no visit.
import React, { useCallback, useEffect, useState } from "react";
import { Pressable, StyleSheet, Text, TextInput, View } from "react-native";
import { Modal } from "@/src/components/Modal";
import { AlertTriangle, Trash2 } from "lucide-react-native";
import { api } from "@/src/api/client";
import { BlurCard } from "@/src/components/BlurCard";
import { MessageLayer } from "@/src/components/MessageLayer";
import { fonts } from "@/src/theme/tokens";
import { FlowButton, FlowSheet, flowStyles as f } from "@/src/features/common/FlowScreen";
import { FOCUS as G } from "@/src/features/common/focus";
import { say } from "@/src/lib/messages";
import { DateField } from "./RecordViews";
import { dmyToIso, short } from "./record";
import { deviceToday, errorText } from "./recordApi";
import { enoughWords } from "./reasons";
import { deadlinesOf, dueWords, nowHere, seriousProblem, timeAsTyped, timeOf, type Heard, type SeriousEvent } from "./seriousDeadlines";
import { isoToDmy } from "./timeline";

const RED = "#B42318";
const FAILED = "Couldn't save. Check your connection and try again.";
const key = () => `sae-${Date.now().toString(36)}-${Math.random().toString(36).slice(2, 12)}`;
/** Now, on this phone. */
export const heardNow = (): Heard => { const at = nowHere(new Date()); return { day: isoToDmy(at.slice(0, 10)), time: at.slice(11) }; };

/** Enters it once, also when the same sheet has to send it again. */
export async function saveSerious(patientId: string, id: string, happened: string, heard: Heard, event?: string): Promise<void> {
  await api.post(`/patients/${patientId}/serious-events`, { id, happened, heard_day: dmyToIso(heard.day), heard_time: timeOf(heard.time), event });
}
export const seriousKey = key;
/** The day and time are filled in and make sense with the day it happened (ISO). */
export const heardReady = (happened: string | null, heard: Heard) =>
  !!happened && !!dmyToIso(heard.day) && !!timeOf(heard.time) && !seriousProblem(happened, dmyToIso(heard.day), timeOf(heard.time), nowHere(new Date()));

/** "When did you hear of it?" and the red box with both deadlines. */
export function HeardOfIt({ happened, heard, onChange }: { happened: string | null; heard: Heard; onChange: (h: Heard) => void }) {
  const day = dmyToIso(heard.day), time = timeOf(heard.time), due = deadlinesOf(day, time);
  const wrong = seriousProblem(happened, day, time, nowHere(new Date()));
  return <View style={{ gap: 12 }}>
    <View style={{ flexDirection: "row", gap: 10 }}>
      <View style={{ flex: 1.7 }}><DateField label="When did you hear of it?" value={heard.day} onChange={(v) => onChange({ ...heard, day: v })} testID="sae-heard-day" /></View>
      <View style={{ flex: 1, gap: 6 }}>
        <Text style={s.label}>Time</Text>
        <TextInput testID="sae-heard-time" value={heard.time} onChangeText={(v) => onChange({ ...heard, time: timeAsTyped(v) })} placeholder="09:15" placeholderTextColor={G.muted}
          keyboardType="number-pad" maxLength={5} accessibilityLabel="Time you heard of it, in 24 hours" style={s.input} />
      </View>
    </View>
    {!!wrong && <Text style={f.error} testID="sae-wrong">{wrong}</Text>}
    {!!due && !wrong && <View style={s.red} testID="sae-deadlines"><Text style={s.redText}>
      Report to the sponsor and the ethics committee before <Text style={s.strong}>{dueWords(due.first)}</Text> (24 hours). The full report is due in 14 days, on {dueWords(due.full)}.</Text></View>}
    <Text style={f.hint}>The app sends no report. The PI is told at once, and you are reminded of both deadlines.</Text>
  </View>;
}

/** The sheet for one the protocol has no event for. */
export function SeriousSheet({ patientId, onClose, onSaved }: { patientId: string; onClose: () => void; onSaved: () => void }) {
  const [id] = useState(key);
  const [day, setDay] = useState(isoToDmy(deviceToday()));
  const [heard, setHeard] = useState(heardNow);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const happened = dmyToIso(day);
  const save = async () => {
    if (busy || !happened) return;
    setBusy(true); setError("");
    try { await saveSerious(patientId, id, happened, heard); say("Saved."); onSaved(); }
    catch (e) { setError(errorText(e, FAILED)); }
    finally { setBusy(false); }
  };
  return <FlowSheet visible title="Serious adverse event" onClose={() => { if (!busy) onClose(); }}>
    <View style={{ gap: 12, paddingBottom: 8 }} testID="serious-sheet">
      <DateField label="When did it happen?" value={day} onChange={setDay} testID="sae-day" />
      <HeardOfIt happened={happened} heard={heard} onChange={setHeard} />
      {!!error && <Text style={f.error}>{error}</Text>}
      <View style={{ flexDirection: "row", gap: 10 }}>
        <View style={{ flex: 1 }}><FlowButton label="Cancel" variant="secondary" disabled={busy} onPress={onClose} /></View>
        <Pressable testID="sae-save" accessibilityRole="button" disabled={busy || !heardReady(happened, heard)} onPress={() => void save()}
          style={[s.save, (busy || !heardReady(happened, heard)) && { opacity: 0.45 }]}><Text style={s.saveText}>{busy ? "Saving…" : "Save"}</Text></Pressable>
      </View>
    </View>
  </FlowSheet>;
}

/** The ones entered for this patient, with what is still to report. `version` changes when one was added. */
export function SeriousList({ patientId, version }: { patientId: string; version: number }) {
  const [rows, setRows] = useState<SeriousEvent[]>([]);
  const [failed, setFailed] = useState(false);
  const [sending, setSending] = useState<{ row: SeriousEvent; which: "first" | "full" } | null>(null);
  const [day, setDay] = useState("");
  const [removing, setRemoving] = useState<{ row: SeriousEvent; why: string } | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const load = useCallback(() => { api.get(`/patients/${patientId}/serious-events`).then((r) => { setRows(r.data); setFailed(false); }).catch(() => setFailed(true)); }, [patientId]);
  useEffect(load, [load, version]);

  const run = async (send: () => Promise<unknown>) => {
    if (busy) return;
    setBusy(true); setError("");
    try { await send(); setSending(null); setRemoving(null); load(); say("Saved."); }
    catch (e) { setError(errorText(e, FAILED)); }
    finally { setBusy(false); }
  };
  if (failed) return <Text style={[f.error, { marginTop: 12 }]} testID="serious-failed">Serious adverse events could not be loaded.</Text>;
  const now = nowHere(new Date());
  const iso = dmyToIso(day);
  return <>{rows.map((row) => <View key={row.id} style={s.card} testID="serious-card">
    <Text style={s.title}>{`Serious adverse event on ${short(row.happened)}`}</Text>
    {(["first", "full"] as const).map((which) => {
      const { due, reported } = row[which], late = !reported && now.slice(0, due.length) > due;
      return <View key={which} style={s.line}>
        <Text style={[s.text, late && { color: RED, fontFamily: fonts.semibold }]}>{`${which === "first" ? "First report" : "Full report"}: ${reported ? `sent on ${short(reported)}` : `${late ? "was due" : "due"} ${which === "first" && !late ? "before" : "on"} ${dueWords(due)}`}`}</Text>
        <Pressable accessibilityRole="button" hitSlop={8} testID={`sae-${which}-sent`} onPress={() => { setError(""); setDay(isoToDmy(reported ?? deviceToday())); setSending({ row, which }); }}>
          <Text style={s.link}>{reported ? "Change" : "Reported on…"}</Text></Pressable>
      </View>;
    })}
    <Pressable accessibilityRole="button" hitSlop={8} testID="sae-remove" onPress={() => { setError(""); setRemoving({ row, why: "" }); }}><Text style={s.link}>Entered by mistake?</Text></Pressable>
  </View>)}
    {!!sending && <Modal visible transparent animationType="fade" onRequestClose={() => setSending(null)}>
      <BlurCard testID="sae-sent" icon={AlertTriangle} title={sending.which === "first" ? "First report" : "Full report"} message="On which day was it sent to the sponsor and the ethics committee?" busy={busy} error={error} onBack={() => setSending(null)}
        actions={[{ label: busy ? "Saving…" : "Save", disabled: !iso || iso > deviceToday(), go: () => void run(() => api.put(`/serious-events/${sending.row.id}/reported`, { which: sending.which, day: iso })) },
          ...(sending.row[sending.which].reported ? [{ label: "It was not sent", go: () => void run(() => api.put(`/serious-events/${sending.row.id}/reported`, { which: sending.which, day: null })) }] : []),
          { label: "Cancel", go: () => setSending(null) }]}>
        <View style={{ alignSelf: "stretch" }}><DateField label="Reported on" value={day} onChange={setDay} testID="sae-sent-day" /></View>
      </BlurCard><MessageLayer inWindow />
    </Modal>}
    {!!removing && <Modal visible transparent animationType="fade" onRequestClose={() => setRemoving(null)}>
      <BlurCard testID="sae-remove-card" icon={Trash2} tone={RED} title="Take this entry off?" message={`Serious adverse event on ${short(removing.row.happened)}. The reminders stop. It stays in the History.${removing.row.event ? " The event of the protocol stays on the schedule until you take it off there." : ""}`}
        busy={busy} error={error} onBack={() => setRemoving(null)}
        actions={[{ label: busy ? "Saving…" : "Take it off", tone: RED, disabled: !enoughWords(removing.why), go: () => void run(() => api.post(`/serious-events/${removing.row.id}/remove`, { reason: removing.why.trim() })) }, { label: "Cancel", go: () => setRemoving(null) }]}>
        <TextInput testID="sae-remove-why" value={removing.why} onChangeText={(why) => setRemoving((r) => r && { ...r, why })} multiline maxLength={1000} accessibilityLabel="Why?" placeholder="Why?" placeholderTextColor={G.muted}
          style={[s.input, { alignSelf: "stretch", minHeight: 76, marginTop: 12, paddingTop: 12, textAlignVertical: "top" }]} />
      </BlurCard><MessageLayer inWindow />
    </Modal>}
  </>;
}

const s = StyleSheet.create({
  label: { color: G.ink, fontFamily: fonts.medium, fontSize: 14 },
  input: { minHeight: 48, borderWidth: 1, borderColor: G.line, borderRadius: 12, paddingHorizontal: 14, color: G.ink, fontFamily: fonts.regular, fontSize: 16, backgroundColor: "#FFFFFF" },
  red: { padding: 14, borderRadius: 12, backgroundColor: "#FBE9E7" },
  redText: { color: RED, fontFamily: fonts.regular, fontSize: 14, lineHeight: 21 },
  strong: { fontFamily: fonts.bold },
  save: { flex: 1, minHeight: 50, borderRadius: 12, alignItems: "center", justifyContent: "center", backgroundColor: RED },
  saveText: { color: "#FFFFFF", fontFamily: fonts.semibold, fontSize: 16 },
  card: { marginTop: 14, gap: 8, padding: 14, borderRadius: 12, borderWidth: 1, borderColor: "#F1C7C1", backgroundColor: "#FFFFFF" },
  title: { color: G.ink, fontFamily: fonts.semibold, fontSize: 15 },
  line: { flexDirection: "row", flexWrap: "wrap", alignItems: "center", justifyContent: "space-between", columnGap: 12, rowGap: 4 },
  text: { flexShrink: 1, color: G.ink, fontFamily: fonts.regular, fontSize: 14, lineHeight: 20 },
  link: { color: G.accent, fontFamily: fonts.semibold, fontSize: 13 },
});
