// Simple visit names for patients (no. 247): who may change the schedule types them here; only the patient reads them, staff
// see them beside the protocol's name. They change no date and make no new version.
import React, { useState } from "react";
import { Pressable, StyleSheet, Text, TextInput, View } from "react-native";
import { fonts } from "@/src/theme/tokens";
import { FlowButton, FlowSheet, flowStyles as f } from "@/src/features/common/FlowScreen";
import { FOCUS as G } from "@/src/features/common/focus";
import { s } from "@/src/features/common/forms";
import { saveVisitWords, type BriefView, type VisitWords } from "./api";
import { errorText } from "./recordApi";

export function PatientNames({ trialId, view, words, onSaved }: {
  trialId: string; view: BriefView; words: VisitWords; onSaved: (words: VisitWords) => void;
}) {
  const [open, setOpen] = useState(false);
  const [editing, setEditing] = useState("");
  const [name, setName] = useState("");
  const [what, setWhat] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const named = view.visits.filter((v) => words[v.id]?.name || words[v.id]?.what).length;

  const start = (id: string) => { setEditing(id); setName(words[id]?.name ?? ""); setWhat(words[id]?.what ?? ""); setError(""); };
  const save = async () => {
    setBusy(true); setError("");
    try { onSaved(await saveVisitWords(trialId, { visit: editing, name, what })); setEditing(""); }
    catch (e: any) { setError(errorText(e, "This name could not be saved. Try again.")); }
    finally { setBusy(false); }
  };

  return <>
    <Pressable accessibilityRole="button" testID="patient-names" onPress={() => setOpen(true)} style={st.row}>
      <Text style={st.rowText}>{`Simple names for patients · ${named} of ${view.visits.length}`}</Text>
      <Text style={st.link}>{named ? "Change" : "Write"}</Text>
    </Pressable>
    <FlowSheet visible={open} title="Simple names for patients" onClose={() => { setOpen(false); setEditing(""); }}>
      <Text style={f.hint}>Patients read these instead of the protocol&apos;s name. Without one they see the protocol&apos;s name. No date changes.</Text>
      {view.visits.map((v) => <View key={v.id} style={s.card} testID={`patient-name-${v.id}`}>
        <Text style={s.meta}>{v.name}</Text>
        {editing === v.id ? <>
          <Text style={s.label}>Name for patients</Text>
          <TextInput testID="patient-name-input" value={name} onChangeText={setName} maxLength={80} placeholder="Last treatment visit" placeholderTextColor={G.muted} style={s.input} />
          <Text style={s.label}>What happens, and how long it takes</Text>
          <TextInput testID="patient-what-input" value={what} onChangeText={setWhat} maxLength={300} multiline placeholder="Blood test, questions and your diary. About 1 hour."
            placeholderTextColor={G.muted} style={[s.input, { minHeight: 70, textAlignVertical: "top" }]} />
          {!!error && <Text style={f.error}>{error}</Text>}
          <View style={{ flexDirection: "row", gap: 10, marginTop: 6 }}>
            <View style={{ flex: 1 }}><FlowButton label="Cancel" variant="secondary" disabled={busy} onPress={() => setEditing("")} /></View>
            <View style={{ flex: 1 }}><FlowButton testID="patient-name-save" label="Save" loading={busy} onPress={save} /></View>
          </View>
        </> : <View style={{ flexDirection: "row", gap: 12, alignItems: "center" }}>
          <View style={{ flex: 1 }}>
            <Text style={[s.title, !words[v.id]?.name && { color: G.muted }]}>{words[v.id]?.name || "No simple name yet"}</Text>
            {!!words[v.id]?.what && <Text style={s.meta}>{words[v.id].what}</Text>}
          </View>
          <Pressable accessibilityRole="button" testID={`patient-name-edit-${v.id}`} hitSlop={10} disabled={busy} onPress={() => start(v.id)}>
            <Text style={st.link}>{words[v.id]?.name || words[v.id]?.what ? "Change" : "Write"}</Text>
          </Pressable>
        </View>}
      </View>)}
    </FlowSheet>
  </>;
}

const st = StyleSheet.create({
  row: { flexDirection: "row", alignItems: "center", gap: 8, paddingVertical: 10, paddingHorizontal: 12, borderRadius: 12, minHeight: 44, marginTop: 12, borderWidth: 1, borderColor: G.line },
  rowText: { flex: 1, color: G.ink, fontFamily: fonts.medium, fontSize: 13 },
  link: { color: G.accent, fontFamily: fonts.semibold, fontSize: 13 },
});
