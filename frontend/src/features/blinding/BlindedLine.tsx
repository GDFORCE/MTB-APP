// "Treatment group: Blinded · Open in an emergency" on the page of a patient in a blinded trial (no. 253). The group is
// never on the page: it is shown once, in a pop-up, after the PI or coordinator typed why.
import React, { useState } from "react";
import { StyleSheet, Text, TextInput, View, Pressable } from "react-native";
import { Modal } from "@/src/components/Modal";
import { EyeOff, ShieldAlert } from "lucide-react-native";
import { BlurCard } from "@/src/components/BlurCard";
import { colors, fonts } from "@/src/theme/tokens";
import { errorText } from "@/src/api/errorText";
import { FOCUS as G } from "@/src/features/common/focus";
import { enoughWords, reasonLine } from "@/src/features/brief/reasons";
import { openGroup } from "./api";

export type BlindedPatient = { entered: boolean; opened: { name: string; at: string }[] };

export function BlindedLine({ patientId, blinded, onOpened }: { patientId: string; blinded: BlindedPatient; onOpened: () => void }) {
  const [asking, setAsking] = useState(false);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [answers, setAnswers] = useState<{ name: string; value: string }[] | null>(null);
  const last = blinded.opened[blinded.opened.length - 1];

  const close = () => {
    if (busy) return;
    const seen = !!answers;
    setAsking(false); setAnswers(null); setText(""); setError("");
    if (seen) onOpened();
  };
  const open = async () => {
    if (busy || !enoughWords(text)) return;
    setBusy(true); setError("");
    try { setAnswers(await openGroup(patientId, text.trim())); }
    catch (e: any) { setError(e?.response ? errorText(e, "Couldn't open it. Try again.") : "No internet. The treatment group could not be opened."); }
    finally { setBusy(false); }
  };

  return <View style={s.box} testID="blinded-line">
    <View style={s.line}>
      <Text style={s.label}>Treatment group:</Text>
      <View style={s.chip}><EyeOff size={13} color="#5B6472" /><Text style={s.chipText}>Blinded</Text></View>
      <Pressable accessibilityRole="button" testID="open-group" hitSlop={10} onPress={() => setAsking(true)}><Text style={s.link}>Open in an emergency</Text></Pressable>
    </View>
    {!blinded.entered && <Text style={s.hint}>Not entered yet. An unblinded person enters it.</Text>}
    {!!last && <Text style={s.hint} testID="group-opened">{`Opened by ${reasonLine({ kind: "changed", text: "", by: last.name, at: last.at, about: [] }).by}`}</Text>}
    {asking && <Modal visible transparent animationType="fade" onRequestClose={close}>
      {answers ? <BlurCard testID="group-shown" icon={EyeOff} title="Treatment group" message="It is shown only this once. Tell only the people who need it now." onBack={close}
        actions={[{ label: "Close", go: close }]}>
        <View style={s.answers}>{answers.map((a) => <Text key={a.name} style={s.answer}>{answers.length > 1 ? `${a.name}: ${a.value}` : a.value}</Text>)}</View>
      </BlurCard> : <BlurCard testID="group-why" icon={ShieldAlert} tone={colors.destructive} title="Open the treatment group?" busy={busy} error={error} onBack={close}
        message="Only for an emergency. The PI and the sponsor are told that it was opened, not which group it is."
        actions={[{ label: busy ? "Opening…" : "Open", go: () => void open(), tone: colors.destructive, disabled: !enoughWords(text) }, { label: "Cancel", go: close }]}>
        <View style={{ alignSelf: "stretch", gap: 6, marginTop: 12 }}>
          <Text style={s.question}>Why is it needed now?</Text>
          <TextInput testID="group-reason" value={text} onChangeText={setText} multiline maxLength={1000} editable={!busy}
            accessibilityLabel="Why is it needed now?" placeholder="A few words" placeholderTextColor={colors.mutedFg} style={s.input} />
        </View>
      </BlurCard>}
    </Modal>}
  </View>;
}

const s = StyleSheet.create({
  box: { marginTop: 10, gap: 4 },
  line: { flexDirection: "row", flexWrap: "wrap", alignItems: "center", columnGap: 8, rowGap: 6 },
  label: { color: G.muted, fontFamily: fonts.regular, fontSize: 14 },
  chip: { flexDirection: "row", alignItems: "center", gap: 5, borderRadius: 999, paddingHorizontal: 10, paddingVertical: 4, backgroundColor: "#EEF0F3" },
  chipText: { color: "#5B6472", fontFamily: fonts.semibold, fontSize: 12.5 },
  link: { color: "#B42318", fontFamily: fonts.semibold, fontSize: 13 },
  hint: { color: G.muted, fontFamily: fonts.regular, fontSize: 13, lineHeight: 18 },
  question: { color: colors.foreground, fontFamily: fonts.semibold, fontSize: 14 },
  input: { minHeight: 76, padding: 12, borderRadius: 12, borderWidth: 1, borderColor: colors.border, color: colors.foreground, fontFamily: fonts.regular, fontSize: 15, textAlignVertical: "top" },
  answers: { alignSelf: "stretch", marginTop: 14, padding: 14, borderRadius: 12, backgroundColor: "#EEF0F3", gap: 6 },
  answer: { color: colors.foreground, fontFamily: fonts.semibold, fontSize: 18, textAlign: "center" },
});
