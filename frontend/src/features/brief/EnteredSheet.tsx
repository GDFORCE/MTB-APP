// "Check the dates entered" on a patient's schedule: what has been entered, with the visits' real names. Nothing changes
// by looking, and Remove asks first (owner, 2026-12-27: the list is closed until somebody taps).
import React, { useState } from "react";
import { Pressable, ScrollView, StyleSheet, Text, View } from "react-native";
import { Modal } from "@/src/components/Modal";
import { ChevronRight, Trash2 } from "lucide-react-native";
import { BlurCard } from "@/src/components/BlurCard";
import { FOCUS as G } from "@/src/features/common/focus";
import { fonts } from "@/src/theme/tokens";
import { enteredCount, enteredList, type Entered, type ProgramRecord } from "./record";
import type { BOutline, BResult } from "./timeline";

export function EnteredDates({ outline, result, record, saving, error, onRemove, onOpen, children }: {
  outline: BOutline | null; result: BResult | null; record: ProgramRecord; saving: boolean; error: string;
  /** True once it is really removed. */
  onRemove: (change: (r: ProgramRecord) => ProgramRecord) => Promise<boolean>; onOpen: (open: boolean) => void;
  /** A card over this pop-up (why an entry is taken away). */
  children?: React.ReactNode;
}) {
  const [open, setOpen] = useState(false);
  const [asking, setAsking] = useState<Entered | null>(null);
  const show = (on: boolean) => { setOpen(on); setAsking(null); onOpen(on); };
  const list = enteredList(outline, result, record);
  const group = (title: string, kind: Entered["kind"]) => {
    const rows = list.filter((x) => x.kind === kind);
    return !rows.length ? null : <View style={{ gap: 8 }}>
      <Text style={s.group}>{title}</Text>
      {rows.map((x) => <View key={x.key} style={s.row} testID={`entered-${x.key}`}>
        <View style={{ flex: 1, minWidth: 0 }}><Text style={s.name}>{x.name}</Text><Text style={s.meta}>{x.text}</Text></View>
        <Pressable accessibilityRole="button" accessibilityLabel={`Remove ${x.name}`} hitSlop={10} testID={`entered-remove-${x.key}`} onPress={() => setAsking(x)}>
          <Text style={s.remove}>Remove</Text></Pressable>
      </View>)}
    </View>;
  };
  return <>
    <Pressable accessibilityRole="button" testID="entered-open" onPress={() => show(true)} style={s.open}>
      <View style={{ flex: 1 }}><Text style={s.openText}>Check the dates entered</Text><Text style={s.meta}>{enteredCount(list)}</Text></View>
      <ChevronRight size={18} color={G.accent} />
    </Pressable>
    {open && <Modal visible transparent animationType="slide" onRequestClose={() => (asking ? setAsking(null) : show(false))}>
      <View style={s.backdrop}>
        <Pressable style={{ flex: 1 }} onPress={() => show(false)} accessibilityLabel="Close" />
        <View style={s.sheet} testID="entered-sheet">
          <Text style={s.title}>Dates entered</Text>
          <Text style={[s.meta, { marginTop: 0 }]}>Nothing changes by looking. Use Remove only when an entry is wrong.</Text>
          <ScrollView style={{ flexGrow: 0, flexShrink: 1 }} contentContainerStyle={{ gap: 14, paddingVertical: 6 }}>
            {group("Visits", "visit")}{group("Dates", "date")}{group("Answers", "answer")}
            {!list.length && <Text style={s.meta}>Nothing entered yet.</Text>}
          </ScrollView>
          <Pressable accessibilityRole="button" testID="entered-close" onPress={() => show(false)} style={s.close}><Text style={s.closeText}>Close</Text></Pressable>
        </View>
      </View>
      {asking && <BlurCard testID="entered-ask" icon={Trash2} tone={G.redInk} title="Remove this entry?" busy={saving} error={error}
        message={`${asking.name}: ${asking.text[0].toLowerCase()}${asking.text.slice(1)}.\nThe dates of later visits may change.`} onBack={() => setAsking(null)}
        actions={[{ label: "Remove", tone: G.redInk, go: () => void onRemove(asking.remove).then((ok) => { if (ok) setAsking(null); }) },
          { label: "Keep", go: () => setAsking(null) }]} />}
      {children}
    </Modal>}
  </>;
}

const s = StyleSheet.create({
  open: { marginTop: 22, minHeight: 56, flexDirection: "row", alignItems: "center", gap: 10, paddingHorizontal: 14, paddingVertical: 11, borderWidth: 1, borderColor: G.line, borderRadius: 14, backgroundColor: "#FFFFFF" },
  openText: { color: G.accent, fontFamily: fonts.semibold, fontSize: 15 },
  backdrop: { flex: 1, backgroundColor: "rgba(15, 27, 45, 0.45)" },
  sheet: { maxHeight: "86%", gap: 10, paddingHorizontal: 18, paddingTop: 20, paddingBottom: 24, borderTopLeftRadius: 20, borderTopRightRadius: 20, backgroundColor: "#FFFFFF" },
  title: { color: G.ink, fontFamily: fonts.semibold, fontSize: 18 },
  group: { color: G.muted, fontFamily: fonts.semibold, fontSize: 11, letterSpacing: 1.2, textTransform: "uppercase" },
  row: { flexDirection: "row", alignItems: "center", gap: 12, paddingHorizontal: 14, paddingVertical: 12, borderWidth: 1, borderColor: G.line, borderRadius: 12 },
  name: { color: G.ink, fontFamily: fonts.semibold, fontSize: 15 },
  meta: { marginTop: 2, color: G.muted, fontFamily: fonts.regular, fontSize: 13, lineHeight: 18 },
  remove: { color: G.accent, fontFamily: fonts.semibold, fontSize: 14 },
  close: { minHeight: 46, borderRadius: 12, borderWidth: 1, borderColor: G.line, alignItems: "center", justifyContent: "center" },
  closeText: { color: G.ink, fontFamily: fonts.semibold, fontSize: 15 },
});
