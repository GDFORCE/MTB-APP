// What is different in the newest version of a trial's schedule (no. 242), or in a new reading (`file`) before it is approved.
import React, { useCallback, useEffect, useState } from "react";
import { ActivityIndicator, StyleSheet, Text, View } from "react-native";
import { useLocalSearchParams, useRouter } from "expo-router";
import { Info } from "lucide-react-native";
import { fonts } from "@/src/theme/tokens";
import { FlowButton, FlowScreen, flowStyles as f } from "@/src/features/common/FlowScreen";
import { FOCUS as G } from "@/src/features/common/focus";
import { TONE } from "@/src/features/brief/BriefTimeline";
import { confirmSchedule, getScheduleChanges, saveTrialBrief, type ScheduleChanges } from "@/src/features/brief/api";
import { CHANGE_WORD } from "@/src/features/brief/protocolWords";
import { errorText } from "@/src/features/brief/recordApi";
import { say } from "@/src/lib/messages";

const CHIP = { changed: TONE.amber, added: TONE.green, removed: TONE.red };

export default function ScheduleChangesScreen() {
  const router = useRouter();
  const { id, file } = useLocalSearchParams<{ id: string; file?: string }>();
  const [got, setGot] = useState<ScheduleChanges | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    setError("");
    getScheduleChanges(String(id), file).then(setGot).catch((e: any) => setError(errorText(e, "Couldn't load what changed.")));
  }, [id, file]);
  useEffect(load, [load]);

  const approve = async () => {
    if (!got || !file) return;
    setBusy(true); setError("");
    try { await saveTrialBrief(String(id), file, got.before); say(`Version ${got.version} saved.`); router.back(); }
    catch (e: any) { setError(errorText(e, "Couldn't save this schedule. Please try again.")); }
    finally { setBusy(false); }
  };

  const confirm = async () => {
    if (!got) return;
    setBusy(true); setError("");
    try { await confirmSchedule(String(id), got.version); say("Confirmed."); router.back(); }
    catch (e: any) { setError(errorText(e, "This could not be saved. Please try again.")); }
    finally { setBusy(false); }
  };

  return <FlowScreen title="Visit schedule" onBack={() => router.back()} heading={got ? `What changed in version ${got.version}` : "What changed"}
    sub={got ? `${got.trial} · compared with version ${got.before}` : undefined}
    footer={got && !got.saved ? <View style={{ flexDirection: "row", gap: 10 }}>
      <View style={{ flex: 1 }}><FlowButton label="Cancel" variant="secondary" disabled={busy} onPress={() => router.back()} /></View>
      <View style={{ flex: 1.4 }}><FlowButton testID="changes-approve" label="Approve and save" loading={busy} onPress={approve} /></View>
    </View> : got?.confirm ? <View style={{ gap: 10 }}>
      <FlowButton testID="see-schedule" label="See the whole schedule" variant="secondary" disabled={busy}
        onPress={() => router.push({ pathname: "/(app)/sponsor/brief-review", params: { id: String(id), trialName: got.trial } } as never)} />
      <FlowButton testID="confirm-schedule" label="I have checked it" loading={busy} onPress={confirm} />
    </View> : undefined}>
    {!got && !error && <ActivityIndicator color={G.accent} style={{ marginTop: 32 }} />}
    {!!error && <View style={{ marginTop: 16, gap: 12 }}><Text style={f.error}>{error}</Text>
      {!got && <FlowButton label="Try again" variant="secondary" onPress={load} />}</View>}
    {!!got && <>
      <View style={{ marginTop: 14 }}>
        {got.rows.map((r, i) => <View key={i} style={s.row} testID={`change-${i}`}>
          <View style={{ flex: 1, minWidth: 0 }}>
            <Text style={s.name}>{r.name}</Text>
            <Text style={f.hint}>{r.text}</Text>
          </View>
          <Text style={[s.chip, { backgroundColor: CHIP[r.kind].bg, color: CHIP[r.kind].fg }]}>{CHANGE_WORD[r.kind]}</Text>
        </View>)}
        {!got.rows.length && <Text testID="no-changes" style={[f.hint, { marginTop: 8 }]}>No visit, day, window or test is different.</Text>}
      </View>
      <View testID="patients-stay" style={s.info}><Info size={18} color="#1F5A97" /><Text style={s.infoText}>{got.patients}</Text></View>
    </>}
  </FlowScreen>;
}

const s = StyleSheet.create({
  row: { flexDirection: "row", alignItems: "center", gap: 12, paddingVertical: 14, borderBottomWidth: 1, borderBottomColor: G.softLine },
  name: { color: G.ink, fontFamily: fonts.semibold, fontSize: 15, lineHeight: 21 },
  chip: { fontFamily: fonts.medium, fontSize: 12, borderRadius: 7, paddingHorizontal: 9, paddingVertical: 4, overflow: "hidden" },
  info: { flexDirection: "row", gap: 10, marginTop: 18, padding: 14, borderRadius: 12, backgroundColor: "#EAF2FB" },
  infoText: { flex: 1, color: "#1F4B7A", fontFamily: fonts.regular, fontSize: 14, lineHeight: 20 },
});
