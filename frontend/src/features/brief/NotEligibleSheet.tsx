// "Not eligible. What happens next?" (2026-12-27, owner): before a patient who did not pass screening leaves the study,
// staff are shown what this protocol itself allows (a new screening, a repeated test), with its page. Only then come the
// three ways to leave. With no such rule in the protocol only those three are shown: a repeat is never made up.
import React, { useState } from "react";
import { ActivityIndicator, KeyboardAvoidingView, Platform, Pressable, ScrollView, StyleSheet, Text, View } from "react-native";
import { Modal } from "@/src/components/Modal";
import { X } from "lucide-react-native";
import { colors, fonts } from "@/src/theme/tokens";
import { CameThatDay, type Came } from "./CameThatDay";
import { addVisit, markLeft, short, type ProgramRecord } from "./record";
import { inputLabel, pagesText, type BInput, type BOutline, type BResult } from "./timeline";
import { againChoices, againDay, answerInstead, LEAVING, leftTooEarly, screenAgain, timesText, visitOnDay, type Leaving } from "./visitUpdate";
import { DayPicker } from "./VisitSheet";

export type Failed = {
  /** The question just answered; none when the sheet is opened later, from the patient's page. */
  input?: BInput | null; title: string;
  /** The day the patient did not pass. */
  day: string;
  /** The record with that answer in it: nothing is saved before Save is pressed here. */
  record: ProgramRecord;
  /** The protocol's event the answer itself asks for ("rescreen"): chosen already, only its day is missing. */
  event?: string | null;
};

export function NotEligibleSheet({ failed, outline, name, schedule, saving, error, onCancel, onSave, children }: {
  failed: Failed; outline: BOutline; name: string; saving: boolean; error: string;
  /** The schedule as it was before the answer: which visit was planned for that day. */
  schedule?: BResult | null;
  onCancel: () => void; onSave: (record: ProgramRecord, title: string) => void;
  /** A card over this pop-up (why something saved is changed). */
  children?: React.ReactNode;
}) {
  const { open, used, answers } = againChoices(outline, failed.record, failed.input?.id);
  const other = failed.input ? answers : [];                      // an answer can only take the place of one just given
  const marked = !!failed.record.left;
  const asked = open.find((e) => e.event === failed.event);
  const [choice, setChoice] = useState(asked ? `event:${asked.event}` : "");
  const [day, setDay] = useState(asked ? againDay(asked, failed.day) : "");
  const event = open.find((e) => choice === `event:${e.event}`);
  const answer = other.find((a) => choice === `answer:${a.value}`);
  const leaving = (["screen_fail", "withdrawn", "dropout"] as const).find((how) => choice === how);
  const ready = !!answer || !!leaving || (!!event && !!day && day >= failed.day);

  const [came, setCame] = useState<Came | null>(null);   // the patient did not pass on the day of a visit: did it take place?
  const early = leaving ? leftTooEarly(schedule, failed.record, failed.day) : null;
  const save = (tookPlace?: boolean) => {
    if (!ready || saving) return;
    const visit = tookPlace === undefined && !answer ? visitOnDay(schedule, failed.record, failed.day) : null;
    if (visit) { setCame(visit); return; }
    const record = tookPlace && came ? addVisit(failed.record, came.visit, failed.day, "done", came.n) : failed.record;
    if (event) onSave(screenAgain(record, event, day), `${event.name} planned for ${short(day)}`);
    else if (answer) onSave(answerInstead(failed.record, answer.input, answer.value), `${inputLabel({ id: answer.input } as BInput)}: ${answer.value}`);
    else if (leaving) onSave(markLeft(record, { how: leaving as Leaving, date: failed.day }), `${name} saved as ${LEAVING[leaving].name.toLowerCase()}`);
  };

  const option = (id: string, title: string, about: string, note: string, extra?: React.ReactNode) => {
    const on = choice === id;
    return <View key={id} style={[s.option, on && s.optionOn]}>
      <Pressable testID={`next-${id}`} accessibilityRole="radio" accessibilityState={{ checked: on }} style={s.optionHead}
        onPress={() => { setChoice(id); const e = open.find((x) => `event:${x.event}` === id); setDay(e ? againDay(e, failed.day) : ""); }}>
        <View style={{ flex: 1, gap: 2 }}>
          <Text style={s.optionName}>{title}</Text>
          {!!about && <Text style={s.meta}>{about}</Text>}
          {!!note && <Text style={[s.meta, { fontFamily: fonts.semibold }]}>{note}</Text>}
        </View>
        <View style={[s.radio, on && s.radioOn]} />
      </Pressable>
      {on && extra}
    </View>;
  };
  const page = (pages: number[]) => (pages.length ? `Protocol, ${pagesText(pages).replace(/^p\./, pages.length > 1 ? "pages" : "page")}` : "Protocol");

  return <Modal visible transparent animationType="slide" onRequestClose={() => (came ? setCame(null) : onCancel())}>
    <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : undefined} style={s.backdrop}>
      <Pressable style={{ flex: 1, minHeight: 40 }} onPress={onCancel} accessibilityLabel="Close" />
      <View style={s.sheet} testID="not-eligible-sheet">
        <View style={s.handle} />
        <View style={s.head}>
          <View style={{ flex: 1 }}>
            <Text style={s.title}>{`${failed.title}. What happens next?`}</Text>
            <Text style={s.meta}>{`${name} · ${short(failed.day)}`}</Text>
          </View>
          <Pressable accessibilityRole="button" accessibilityLabel="Close" onPress={onCancel} hitSlop={8} style={s.close}><X size={18} color={colors.mutedFg} /></Pressable>
        </View>
        <ScrollView style={{ flexGrow: 0, flexShrink: 1 }} contentContainerStyle={{ gap: 8, paddingBottom: 12 }} keyboardShouldPersistTaps="handled">
          {open.length + other.length + used.length > 0 && <Text style={[s.section, { marginTop: 0 }]}>THE PROTOCOL ALLOWS</Text>}
          {open.map((e) => option(`event:${e.event}`, e.name, e.text, [timesText(e.times), page(e.pages)].filter(Boolean).join(" · "),
            <View style={{ paddingHorizontal: 14, paddingBottom: 14 }}>
              <Text style={s.label}>{e.dateInput ? "Day of the new screening" : "Day it is repeated"}</Text>
              <DayPicker value={day} onChange={setDay} min={failed.day} testID="next-day" />
              <Text style={[s.meta, { marginTop: 8 }]}>{e.afterDays != null
                ? `The protocol says ${e.afterDays} day${e.afterDays === 1 ? "" : "s"} after the first one. You can change the day.`
                : "The protocol gives no fixed number of days, so you choose the day."}</Text>
              <Text style={s.meta}>The patient stays in the study. The later visits wait for the new result.</Text>
            </View>))}
          {other.map((a) => option(`answer:${a.value}`, a.value[0].toUpperCase() + a.value.slice(1), a.text, page(a.pages),
            <Text style={[s.meta, { paddingHorizontal: 14, paddingBottom: 14 }]}>Saved as the answer. The patient stays in the study.</Text>))}
          {used.map((e) => <View key={e.event} style={[s.option, s.usedUp]} testID={`next-used-${e.event}`}>
            <Text style={[s.optionName, { color: colors.mutedFg }]}>{e.name}</Text>
            <Text style={s.meta}>{`Already used. The protocol allows it ${e.times === 1 ? "once" : `${e.times} times`} · ${page(e.pages)}`}</Text>
          </View>)}
          {!marked && <>
            <Text style={s.section}>{open.length + other.length > 0 ? "OR THE PATIENT LEAVES THE STUDY" : "THE PATIENT LEAVES THE STUDY"}</Text>
            {(["screen_fail", "withdrawn", "dropout"] as const).map((how) => option(how, LEAVING[how].name, LEAVING[how].about, ""))}
          </>}
        </ScrollView>
        {!!early && <Text style={s.warn}>{early}</Text>}
        {!!error && <Text style={s.error} testID="next-error">{error}</Text>}
        <View style={s.foot}>
          <Pressable accessibilityRole="button" testID="next-cancel" disabled={saving} onPress={onCancel} style={[s.btn, s.btnCancel]}><Text style={[s.btnText, { color: colors.foreground }]}>Cancel</Text></Pressable>
          <Pressable accessibilityRole="button" testID="next-save" disabled={!ready || saving} onPress={() => save()} style={[s.btn, (!ready || saving) && { opacity: 0.4 }]}>
            {saving ? <ActivityIndicator color="#FFFFFF" /> : <Text style={s.btnText}>Save</Text>}</Pressable>
        </View>
        {!!failed.input && <Text style={[s.meta, { textAlign: "center", paddingBottom: 18 }]}>Cancel saves nothing: the question stays open.</Text>}
      </View>
    </KeyboardAvoidingView>
    {came && <CameThatDay came={came} day={failed.day} how={leaving ? LEAVING[leaving].name : failed.title} saving={saving} error={error} onAnswer={save} onBack={() => setCame(null)} />}
    {children}
  </Modal>;
}

const s = StyleSheet.create({
  backdrop: { flex: 1, backgroundColor: "rgba(15,27,45,0.5)" },
  sheet: { maxHeight: "92%", backgroundColor: "#FFFFFF", borderTopLeftRadius: 24, borderTopRightRadius: 24, paddingHorizontal: 18, paddingTop: 10 },
  handle: { alignSelf: "center", width: 40, height: 4, borderRadius: 2, backgroundColor: colors.border, marginBottom: 14 },
  head: { flexDirection: "row", alignItems: "flex-start", gap: 12, marginBottom: 14 },
  title: { color: colors.foreground, fontFamily: fonts.bold, fontSize: 18, lineHeight: 24 },
  meta: { color: colors.mutedFg, fontFamily: fonts.regular, fontSize: 13, lineHeight: 18 },
  close: { width: 36, height: 36, borderRadius: 18, backgroundColor: colors.background, alignItems: "center", justifyContent: "center" },
  section: { marginTop: 12, color: colors.mutedFg, fontFamily: fonts.bold, fontSize: 12, letterSpacing: 0.8 },
  option: { borderWidth: 1, borderColor: colors.border, borderRadius: 14, backgroundColor: "#FFFFFF" },
  optionOn: { borderColor: colors.primary, backgroundColor: colors.primary + "0D" },
  optionHead: { minHeight: 56, flexDirection: "row", alignItems: "center", gap: 12, paddingHorizontal: 14, paddingVertical: 11 },
  optionName: { color: colors.foreground, fontFamily: fonts.bold, fontSize: 15 },
  usedUp: { paddingHorizontal: 14, paddingVertical: 11, gap: 2, backgroundColor: colors.background },
  radio: { width: 20, height: 20, borderRadius: 10, borderWidth: 2, borderColor: colors.mutedFg },
  radioOn: { borderWidth: 6, borderColor: colors.primary },
  label: { marginBottom: 6, color: colors.foreground, fontFamily: fonts.semibold, fontSize: 14 },
  warn: { marginTop: 8, paddingHorizontal: 12, paddingVertical: 9, borderRadius: 10, overflow: "hidden", color: "#8F5500", backgroundColor: "#8F550012", fontFamily: fonts.medium, fontSize: 13 },
  error: { marginVertical: 8, color: colors.destructive, fontFamily: fonts.medium, fontSize: 13 },
  foot: { flexDirection: "row", gap: 10, paddingTop: 10, paddingBottom: 12, borderTopWidth: 1, borderTopColor: colors.border },
  btn: { flex: 1, minHeight: 50, borderRadius: 14, alignItems: "center", justifyContent: "center", backgroundColor: colors.primary },
  btnCancel: { backgroundColor: "#FFFFFF", borderWidth: 1, borderColor: colors.border },
  btnText: { color: "#FFFFFF", fontFamily: fonts.bold, fontSize: 15 },
});
