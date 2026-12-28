// "Why?" for a saved visit that is changed, a visit outside its days and a missed one (2026-12-28, owner; screens 260
// and 261). The server decides whether a reason is needed and what the card shows (backend visit_reasons.py): the app
// saves with no reason first, and once more with the words typed. Nothing is saved before that.
import React, { useRef, useState } from "react";
import { ScrollView, StyleSheet, Text, TextInput, View } from "react-native";
import { Modal } from "@/src/components/Modal";
import { CalendarClock, PencilLine } from "lucide-react-native";
import { BlurCard } from "@/src/components/BlurCard";
import { MessageLayer } from "@/src/components/MessageLayer";
import { colors, fonts } from "@/src/theme/tokens";
import { errorText } from "@/src/api/errorText";
import { changedMeanwhile } from "./recordApi";
import { enoughWords, reasonNeeded, type ReasonAsk } from "./reasons";

/** Thrown when the person goes back instead of saying why: nothing was saved, and it is no error. */
export class NotSaid extends Error {}

type Waiting = { ask: ReasonAsk; send: (reason: string) => Promise<unknown>; done: (value: any) => void; stop: (e: unknown) => void };

/** `withReason(send)` saves and asks why when the server wants it; draw `card()` last inside the pop-up that is open, or
 * `card(true)` on a page without one. */
export function useReason() {
  const [waiting, setWaiting] = useState<Waiting | null>(null);
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const about = useRef("");                       // what the words typed are about: kept when the save has to be tried again

  const withReason = async <T,>(send: (reason: string) => Promise<T>): Promise<T> => {
    try { return await send(""); }
    catch (e) {
      const ask = reasonNeeded(e);
      if (!ask) throw e;
      const key = `${ask.kind}|${ask.title}|${ask.text}`;
      if (about.current !== key) { about.current = key; setText(""); }
      setError("");
      return new Promise<T>((done, stop) => setWaiting({ ask, send, done, stop }));
    }
  };
  const back = () => { if (waiting && !busy) { setWaiting(null); waiting.stop(new NotSaid()); } };
  const save = async () => {
    if (!waiting || busy || !enoughWords(text)) return;
    setBusy(true); setError("");
    try {
      const value = await waiting.send(text.trim());
      about.current = ""; setText(""); setWaiting(null);
      waiting.done(value);
    } catch (e: any) {
      const again = reasonNeeded(e);
      if (again) setWaiting({ ...waiting, ask: again });
      else if (changedMeanwhile(e)) { setWaiting(null); waiting.stop(e); }       // the newest record has to be read first
      else setError(e?.response ? errorText(e, "Couldn't save. Try again.") : "Not saved: no internet. What you wrote is still here.");
    } finally { setBusy(false); }
  };

  const card = (page = false) => {
    if (!waiting) return null;
    const { ask } = waiting;
    const changed = ask.kind === "changed";
    const body = <BlurCard testID="reason-card" icon={changed ? PencilLine : CalendarClock} title={ask.title} message={ask.text} busy={busy} error={error} onBack={back}
      actions={[{ label: busy ? "Saving…" : "Save", go: () => void save(), disabled: !enoughWords(text) },
        { label: ask.kind === "outside" ? "Change the date" : "Cancel", go: back }]}>
      <ScrollView nestedScrollEnabled style={s.scroll} contentContainerStyle={s.body} keyboardShouldPersistTaps="handled">
        {ask.changes.map((c, i) => <View key={i} style={{ gap: 4 }} testID={`reason-change-${i + 1}`}>
          {ask.changes.length > 1 && <Text style={s.what}>{c.what[0].toUpperCase() + c.what.slice(1)}</Text>}
          <View style={s.pair}>
            <View style={s.half}><Text style={s.label}>Was</Text><Text style={s.value}>{c.was}</Text></View>
            <View style={s.half}><Text style={s.label}>New</Text><Text style={s.value}>{c.now}</Text></View>
          </View>
        </View>)}
        <Text style={s.question}>{ask.question}</Text>
        <TextInput testID="reason-text" value={text} onChangeText={setText} multiline maxLength={1000} editable={!busy}
          accessibilityLabel={ask.question} placeholder="A few words" placeholderTextColor={colors.mutedFg} style={s.input} />
        <Text style={s.note}>Do not write the patient&apos;s name here.</Text>
      </ScrollView>
    </BlurCard>;
    return page ? <Modal visible transparent animationType="fade" onRequestClose={back}>{body}<MessageLayer inWindow /></Modal> : body;
  };
  return { withReason, card, asking: !!waiting };
}

const s = StyleSheet.create({
  scroll: { alignSelf: "stretch", flexGrow: 0, maxHeight: 340, marginTop: 10 },
  body: { gap: 8 },
  what: { color: colors.foreground, fontFamily: fonts.semibold, fontSize: 13 },
  pair: { flexDirection: "row", gap: 8 },
  half: { flex: 1, gap: 3 },
  label: { color: colors.mutedFg, fontFamily: fonts.medium, fontSize: 12 },
  value: { minHeight: 42, paddingHorizontal: 10, paddingVertical: 10, borderRadius: 10, borderWidth: 1, borderColor: colors.border, color: colors.foreground, fontFamily: fonts.medium, fontSize: 14 },
  question: { marginTop: 4, color: colors.foreground, fontFamily: fonts.semibold, fontSize: 14 },
  input: { minHeight: 76, padding: 12, borderRadius: 12, borderWidth: 1, borderColor: colors.border, color: colors.foreground, fontFamily: fonts.regular, fontSize: 15, textAlignVertical: "top" },
  note: { color: colors.mutedFg, fontFamily: fonts.regular, fontSize: 12 },
});
