// One visit (or one question) of a brief patient, opened from "Needs attention": what the visit is, its questions,
// and what happened - Done, Missed or Withdrawn. It saves the same patient record the full schedule screen does.
import React, { useEffect, useState } from "react";
import { ActivityIndicator, KeyboardAvoidingView, Modal, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from "react-native";
import { CalendarDays, ChevronLeft, ChevronRight, X } from "lucide-react-native";
import { colors, fonts } from "@/src/theme/tokens";
import { getPatientBrief, savePatientBrief } from "./api";
import { deviceToday, errorText } from "./recordApi";
import { addInput, addVisit, short, type ProgramRecord } from "./record";
import { askedAt, inputLabel, isEventDay, patientSections, plain, shortDate, type BInput, type BResult } from "./timeline";
import { eventEntries, leavingEvents, monthDays, outsideWindow, visitTiming } from "./visitUpdate";
import type { BriefPatient } from "./BriefPatientView";

export type SheetTarget = {
  patientId: string; title: string; subtitle: string;
  /** The visit occurrence to update, or the question to answer. */
  visit?: string; n?: number; input?: string; inputName?: string;
};
export type Saved = { title: string; detail: string };
type Status = "done" | "missed" | "withdrawn";
const OPTIONS: { id: Status; name: string; about: string }[] = [
  { id: "done", name: "Done", about: "The visit took place" },
  { id: "missed", name: "Missed", about: "The patient did not come" },
  { id: "withdrawn", name: "Withdrawn", about: "The patient left the study" },
];

export function VisitSheet({ target, onClose, onSaved, onFullSchedule }: {
  target: SheetTarget; onClose: () => void; onSaved: (saved: Saved, close: boolean) => void; onFullSchedule: () => void;
}) {
  const [today] = useState(deviceToday);
  const [data, setData] = useState<BriefPatient | null>(null);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const [status, setStatus] = useState<Status | null>(null);
  const [day, setDay] = useState("");
  const [eventId, setEventId] = useState("");
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [allEvents, setAllEvents] = useState(false);
  const [allTests, setAllTests] = useState(false);

  const o = data?.brief || null;
  const name = data?.patient.full_name || target.title;
  const under = target.subtitle || (name !== data?.patient.subject_id && data?.patient.subject_id) || "";
  const result = data?.schedule as BResult | undefined;
  const find = (d: BriefPatient | null) => (d?.schedule as BResult | undefined)?.visits?.find((v) => v.visit === target.visit && (v.n ?? 1) === (target.n ?? 1));
  const entry = find(data);
  const timing = entry ? visitTiming(entry, today) : null;
  const leaving = o ? leavingEvents(o) : { likely: [], other: [] };

  const pick = (next: Status, v = entry) => {
    setStatus(next); setError(""); setAnswers({}); setAllEvents(false);
    const planned = (v?.date || v?.latest || "").slice(0, 10);
    const overdue = !!v && visitTiming(v, today).kind === "overdue";
    setDay(next === "done" ? (overdue ? "" : today) : next === "missed" ? (planned && planned < today ? planned : today) : "");
    // One clear choice is filled in; with several (consent, sponsor decision, lost to follow-up) staff choose.
    setEventId(next === "withdrawn" && leaving.likely.length === 1 ? leaving.likely[0] : "");
  };

  useEffect(() => {
    let alive = true;
    getPatientBrief(target.patientId).then((d) => {
      if (!alive) return;
      setData(d);
      const v = find(d);
      // "Done" is chosen in advance only for a visit that is due now, never for a late or a coming one.
      if (v && !["overdue", "future"].includes(visitTiming(v, today).kind)) pick("done", v);
    }).catch((e) => { if (alive) setError(errorText(e, "Couldn't load this patient. Close this and try again.")); });
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [target.patientId, target.visit, target.n, target.input]);

  const save = async (change: (r: ProgramRecord) => ProgramRecord, title: string, close: boolean) => {
    if (!data || saving) return;
    setSaving(true); setError("");
    try {
      const next: BriefPatient = await savePatientBrief(target.patientId, change(data.record), data.revision);
      setData(next);
      const now = find(next);
      const gone = !!target.visit && (!now || !["planned", "waiting"].includes(now.status));
      onSaved({ title, detail: whatNext(next) }, close || gone);
    } catch (e) {
      setError(errorText(e, "Couldn't save. Check your connection and try again."));
      if ((e as any)?.response?.status === 409) getPatientBrief(target.patientId).then(setData).catch(() => {});
    } finally { setSaving(false); }
  };

  const spec = (id: string) => o?.inputs.find((i) => i.id === id);
  const event = o?.events.find((e) => e.id === eventId);
  const eventQs = (event?.inputs ?? []).map(spec).filter((i): i is BInput => !!i);
  const asked = eventQs.filter((i) => !(i.type === "date" && isEventDay(o!, eventId, i.id)));
  const empty = asked.filter((i) => !(answers[i.id] ?? "").trim());
  const questions = !o ? [] : target.input ? [spec(target.input)].filter((i): i is BInput => !!i)
    : (target.n ?? 1) === 1 && target.visit ? askedAt(o, target.visit, result?.notAsked, result?.askedAt) : [];
  const answered = (id: string) => { const e = data?.record.inputs[id]; return e?.length ? e[e.length - 1] : null; };
  const label = (i: BInput) => (i.id === target.input && target.inputName) || inputLabel(i);

  const ready = !!status && !!day && (status !== "withdrawn" || !!eventId);
  const visitName = entry?.name || target.visit || "Visit";
  const saveStatus = () => {
    if (!ready) return;
    if (status === "withdrawn") {
      const entries = eventEntries(eventId, day, eventQs, (id) => isEventDay(o!, eventId, id), answers, (v) => v || null);
      void save((r) => entries.reduce((x, e) => addInput(x, e.id, e.value, e.date), r), `${name}: ${plain(event?.name, 40)} saved`, true);
    } else void save((r) => addVisit(r, target.visit!, day, status!, target.n ?? 1), `${visitName} saved as ${status}`, true);
  };

  const tests = entry?.activities ?? [];
  const warning = entry && status === "done" && day ? outsideWindow(entry, day) : null;
  const tone = !timing ? colors.primary : timing.kind === "overdue" || timing.kind === "last" ? colors.destructive : timing.kind === "open" || timing.kind === "future" ? colors.mutedFg : colors.primary;
  const shownEvents = allEvents || !leaving.likely.length ? [...leaving.likely, ...leaving.other] : leaving.likely;

  return <Modal visible transparent animationType="slide" onRequestClose={onClose}>
    <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : undefined} style={s.backdrop}>
      <Pressable style={{ flex: 1, minHeight: 40 }} onPress={onClose} accessibilityLabel="Close" />
      <View style={s.sheet} testID="visit-sheet">
        <View style={s.handle} />
        <View style={s.head}>
          <View style={{ flex: 1 }}>
            <Text style={s.title}>{name}</Text>
            {!!under && <Text style={s.meta}>{under}</Text>}
          </View>
          <Pressable accessibilityRole="button" accessibilityLabel="Close" testID="visit-sheet-close" onPress={onClose} hitSlop={8} style={s.close}>
            <X size={18} color={colors.mutedFg} /></Pressable>
        </View>

        <ScrollView style={{ flexGrow: 0, flexShrink: 1 }} contentContainerStyle={{ paddingBottom: 12 }} keyboardShouldPersistTaps="handled">
          {!data && !error && <ActivityIndicator color={colors.primary} style={{ marginVertical: 32 }} />}
          {!!result?.error && <Text style={s.error}>The schedule could not be worked out. Open the full schedule to see why.</Text>}

          {!!entry && !!timing && <View style={s.visit}>
            <View style={s.between}>
              <Text style={s.visitName}>{visitName}{(target.n ?? 1) > 1 ? ` (${target.n})` : ""}</Text>
              <Text style={[s.pill, { color: tone, backgroundColor: `${tone}14` }]}>{timing.label}</Text>
            </View>
            <Text style={s.meta}>{entry.earliest && entry.latest && entry.earliest !== entry.latest
              ? `Allowed dates: ${shortDate(entry.earliest)} – ${shortDate(entry.latest)}` : entry.date ? `Planned for ${short(entry.date)}` : "No date yet"}</Text>
          </View>}

          {!!entry && !!o && <>
            <Text style={s.section}>WHAT HAPPENED?</Text>
            <View style={s.options}>
              {OPTIONS.filter((x) => x.id !== "withdrawn" || o.events.length).map((x, i) => {
                const on = status === x.id;
                return <Pressable key={x.id} testID={`visit-status-${x.id}`} accessibilityRole="radio" accessibilityState={{ checked: on }}
                  onPress={() => pick(x.id)} style={[s.option, i > 0 && s.line, on && { backgroundColor: colors.primary + "10" }]}>
                  <View style={[s.radio, on && s.radioOn]} />
                  <View style={{ flex: 1 }}><Text style={s.optionName}>{x.name}</Text><Text style={s.meta}>{x.about}</Text></View>
                </Pressable>;
              })}
            </View>

            {status === "withdrawn" && <>
              <Text style={s.section}>WHICH ONE? (FROM THE PROTOCOL)</Text>
              <View style={s.wrap}>
                {shownEvents.map((id) => <Choice key={id} on={eventId === id} label={plain(o.events.find((e) => e.id === id)?.name, 60)}
                  onPress={() => { setEventId(id); setAnswers({}); }} testID={`visit-event-${id}`} />)}
                {!allEvents && leaving.likely.length > 0 && leaving.other.length > 0 &&
                  <Pressable accessibilityRole="button" hitSlop={6} onPress={() => setAllEvents(true)}><Text style={[s.test, s.more, { paddingVertical: 11 }]}>Something else</Text></Pressable>}
              </View>
            </>}

            {!!status && (status !== "withdrawn" || !!eventId) && <>
              <Text style={s.section}>{status === "done" ? "DATE IT TOOK PLACE" : status === "missed" ? "DATE IT WAS MISSED" : "DATE IT HAPPENED"}</Text>
              <DayPicker key={`${status}${eventId}`} value={day} onChange={setDay} max={today} testID="visit-day" />
            </>}
            {status === "withdrawn" && !!eventId && asked.map((q) => <View key={q.id}>
              <Text style={s.question}>{inputLabel(q)}</Text>
              <Answer input={q} value={answers[q.id] ?? ""} onChange={(v) => setAnswers((a) => ({ ...a, [q.id]: v }))} />
            </View>)}

            {!!warning && <Text style={s.warn}>{warning}</Text>}
            {status === "missed" && timing?.kind === "future" && <Text style={s.warn}>This visit is not due yet.</Text>}
            {status === "missed" && <Text style={s.warn}>Missing a visit can change later dates, if the protocol says so.</Text>}
            {status === "withdrawn" && !!eventId && <Text style={[s.warn, s.warnRed]}>
              {`This changes the rest of the schedule, as the protocol says.${empty.length ? ` Still empty: ${empty.map((i) => inputLabel(i).toLowerCase()).join(", ")}. The schedule may wait for it.` : ""}`}</Text>}
          </>}

          {questions.length > 0 && <>
            <Text style={s.section}>{target.input ? "QUESTION" : `QUESTIONS · ${questions.length}`}</Text>
            {questions.map((q) => <Question key={`${q.id}:${data?.revision}`} input={q} label={label(q)} answered={answered(q.id)} saving={saving}
              defaultDay={timing?.kind === "overdue" ? "" : today} today={today}
              onSave={(value, date) => void save((r) => addInput(r, q.id, value, date), `${label(q)} saved`, !!target.input)} />)}
          </>}

          {tests.length > 0 && <>
            <Text style={s.section}>{`ASSESSMENTS · ${tests.length}`}</Text>
            <View style={s.wrap}>
              {(allTests ? tests : tests.slice(0, 4)).map((t, i) => <Text key={`${t}${i}`} style={s.test}>{t}</Text>)}
              {tests.length > 4 && <Pressable accessibilityRole="button" hitSlop={6} onPress={() => setAllTests(!allTests)}>
                <Text style={[s.test, s.more]}>{allTests ? "Show less" : `+${tests.length - 4} more`}</Text></Pressable>}
            </View>
          </>}
        </ScrollView>

        <View style={s.foot}>
          {!!error && <Text style={s.error}>{error}</Text>}
          {!!status && !!entry && <Pressable accessibilityRole="button" testID="visit-save" disabled={!ready || saving} onPress={saveStatus}
            style={[s.save, status !== "done" && { backgroundColor: colors.destructive }, (!ready || saving) && { opacity: 0.4 }]}>
            {saving ? <ActivityIndicator color="#FFFFFF" /> : <Text style={s.saveText}>{status === "withdrawn" ? "Save as withdrawn" : `Save as ${status}`}</Text>}
          </Pressable>}
          <Pressable accessibilityRole="button" testID="visit-full-schedule" hitSlop={8} onPress={onFullSchedule} style={s.full}>
            <Text style={s.fullText}>See full schedule</Text><ChevronRight size={16} color={colors.primary} /></Pressable>
        </View>
      </View>
    </KeyboardAvoidingView>
  </Modal>;
}

function whatNext(d: BriefPatient): string {
  const r = d.schedule as BResult;
  if (r.ended) return r.ended.date ? `Participation ends on ${short(r.ended.date)}` : "Participation has ended";
  const next = d.brief && !r.error ? patientSections(d.brief, r).next : null;
  return next ? `Next visit: ${next.name} on ${next.day} ${next.mon}` : "Schedule updated";
}

function Choice({ on, label, onPress, testID }: { on: boolean; label: string; onPress: () => void; testID?: string }) {
  return <Pressable testID={testID} accessibilityRole="radio" accessibilityState={{ checked: on }} onPress={onPress} style={[s.choice, on && s.choiceOn]}>
    <Text style={[s.choiceText, on && { color: "#FFFFFF" }]}>{label}</Text></Pressable>;
}

function Answer({ input, value, onChange }: { input: BInput; value: string; onChange: (v: string) => void }) {
  if (input.type === "date") return <DayPicker value={value} onChange={onChange} />;
  const options = input.type === "bool" ? ["yes", "no"] : input.choices ?? [];
  if (options.length) return <View style={s.wrap}>{options.map((c) => <Choice key={c} on={value === c} onPress={() => onChange(c)}
    label={input.type === "bool" ? (c === "yes" ? "Yes" : "No") : plain(c.replace(/_/g, " "), 60)} testID={`answer-${input.id}-${c}`} />)}</View>;
  return <TextInput value={value} onChangeText={onChange} keyboardType={input.type === "number" ? "decimal-pad" : "default"}
    placeholder={input.type === "number" ? "Number" : "Answer"} placeholderTextColor={colors.mutedFg} style={s.input} />;
}

function Question({ input, label, answered, saving, defaultDay, today, onSave }: {
  input: BInput; label: string; answered: { value: unknown; date: string } | null; saving: boolean; defaultDay: string; today: string;
  onSave: (value: unknown, date: string) => void;
}) {
  const [value, setValue] = useState("");
  const [day, setDay] = useState(defaultDay);
  const [open, setOpen] = useState(!answered);
  const isDate = input.type === "date";
  const number = input.type === "number";
  const ready = !!value.trim() && (isDate || !!day) && (!number || Number.isFinite(Number(value)));
  return <View style={s.card} testID={`visit-question-${input.id}`}>
    <Text style={[s.question, { marginTop: 0 }]}>{label}</Text>
    {!!answered && <View style={s.between}>
      <Text style={[s.meta, { flex: 1 }]}>{`Answered: ${isDate ? short(String(answered.value)) : String(answered.value).replace(/_/g, " ")} (${short(answered.date)})`}</Text>
      <Pressable accessibilityRole="button" hitSlop={10} onPress={() => setOpen(!open)}><Text style={s.fullText}>{open ? "Cancel" : "Change"}</Text></Pressable>
    </View>}
    {open && <>
      <Answer input={input} value={value} onChange={setValue} />
      {!!value && !isDate && <><Text style={s.small}>Date of this answer</Text><DayPicker value={day} onChange={setDay} max={today} /></>}
      {!!value && <Pressable accessibilityRole="button" testID={`visit-answer-save-${input.id}`} disabled={!ready || saving}
        onPress={() => onSave(number ? Number(value) : value, isDate ? value : day)} style={[s.answerSave, (!ready || saving) && { opacity: 0.4 }]}>
        <Text style={s.fullText}>Save answer</Text></Pressable>}
    </>}
  </View>;
}

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

/** A date shown as "13 Dec 2026"; tapping it opens a month to pick from. Days after `max` can't be picked. */
function DayPicker({ value, onChange, max, testID }: { value: string; onChange: (iso: string) => void; max?: string; testID?: string }) {
  const [open, setOpen] = useState(false);
  const at = (value || max || deviceToday()).split("-").map(Number);
  const [month, setMonth] = useState({ y: at[0], m: at[1] - 1 });
  const move = (by: number) => setMonth(({ y, m }) => { const d = new Date(Date.UTC(y, m + by, 1)); return { y: d.getUTCFullYear(), m: d.getUTCMonth() }; });
  return <View>
    <Pressable accessibilityRole="button" testID={testID} onPress={() => setOpen(!open)} style={[s.input, s.between]}>
      <Text style={[s.inputText, !value && { color: colors.mutedFg }]}>{value ? short(value) : "Pick the date"}</Text>
      <CalendarDays size={18} color={colors.primary} />
    </Pressable>
    {open && <View style={s.month}>
      <View style={s.between}>
        <Pressable accessibilityRole="button" accessibilityLabel="Month before" hitSlop={10} onPress={() => move(-1)} style={s.arrow}><ChevronLeft size={20} color={colors.primary} /></Pressable>
        <Text style={s.optionName}>{`${MONTHS[month.m]} ${month.y}`}</Text>
        <Pressable accessibilityRole="button" accessibilityLabel="Month after" hitSlop={10} onPress={() => move(1)} style={s.arrow}><ChevronRight size={20} color={colors.primary} /></Pressable>
      </View>
      <View style={s.grid}>
        {["M", "T", "W", "T", "F", "S", "S"].map((d, i) => <Text key={i} style={[s.cell, s.weekday]}>{d}</Text>)}
        {monthDays(month.y, month.m).map((iso, i) => {
          if (!iso) return <View key={i} style={s.cell} />;
          const off = !!max && iso > max, on = iso === value;
          return <Pressable key={iso} testID={`day-${iso}`} accessibilityRole="button" accessibilityLabel={short(iso)} disabled={off}
            onPress={() => { onChange(iso); setOpen(false); }} style={[s.cell, s.dayCell]}>
            <View style={[s.dayDot, on && { backgroundColor: colors.primary }]}>
              <Text style={[s.dayText, off && { color: colors.border }, on && { color: "#FFFFFF" }]}>{+iso.slice(8)}</Text></View></Pressable>;
        })}
      </View>
    </View>}
  </View>;
}

const s = StyleSheet.create({
  backdrop: { flex: 1, backgroundColor: "rgba(15,27,45,0.5)" },
  sheet: { maxHeight: "92%", backgroundColor: "#FFFFFF", borderTopLeftRadius: 24, borderTopRightRadius: 24, paddingHorizontal: 18, paddingTop: 10 },
  handle: { alignSelf: "center", width: 40, height: 4, borderRadius: 2, backgroundColor: colors.border, marginBottom: 14 },
  head: { flexDirection: "row", alignItems: "flex-start", gap: 12, marginBottom: 14 },
  title: { color: colors.foreground, fontFamily: fonts.bold, fontSize: 18, lineHeight: 23 },
  meta: { marginTop: 2, color: colors.mutedFg, fontFamily: fonts.regular, fontSize: 13 },
  close: { width: 36, height: 36, borderRadius: 18, backgroundColor: colors.background, alignItems: "center", justifyContent: "center" },
  visit: { padding: 14, borderRadius: 14, backgroundColor: colors.background },
  between: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 10 },
  visitName: { flex: 1, color: colors.foreground, fontFamily: fonts.bold, fontSize: 15 },
  pill: { paddingHorizontal: 9, paddingVertical: 4, borderRadius: 99, overflow: "hidden", fontFamily: fonts.bold, fontSize: 12 },
  section: { marginTop: 18, marginBottom: 8, color: colors.mutedFg, fontFamily: fonts.bold, fontSize: 12, letterSpacing: 0.8 },
  wrap: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
  test: { paddingHorizontal: 11, paddingVertical: 7, borderRadius: 14, overflow: "hidden", backgroundColor: colors.primary + "14", color: colors.primary, fontFamily: fonts.medium, fontSize: 13 },
  more: { backgroundColor: colors.background, color: colors.mutedFg },
  card: { padding: 14, marginBottom: 8, borderRadius: 14, borderWidth: 1, borderColor: colors.border },
  question: { marginTop: 14, marginBottom: 8, color: colors.foreground, fontFamily: fonts.semibold, fontSize: 15 },
  small: { marginTop: 12, marginBottom: 6, color: colors.mutedFg, fontFamily: fonts.medium, fontSize: 13 },
  choice: { minHeight: 44, minWidth: 72, justifyContent: "center", alignItems: "center", paddingHorizontal: 16, paddingVertical: 8, borderRadius: 12, borderWidth: 1, borderColor: colors.border, backgroundColor: "#FFFFFF" },
  choiceOn: { backgroundColor: colors.primary, borderColor: colors.primary },
  choiceText: { color: colors.foreground, fontFamily: fonts.semibold, fontSize: 14 },
  answerSave: { minHeight: 44, marginTop: 12, borderRadius: 12, alignItems: "center", justifyContent: "center", backgroundColor: colors.primary + "14" },
  options: { borderWidth: 1, borderColor: colors.border, borderRadius: 14, overflow: "hidden" },
  option: { minHeight: 56, flexDirection: "row", alignItems: "center", gap: 12, paddingHorizontal: 14, paddingVertical: 9 },
  line: { borderTopWidth: 1, borderTopColor: colors.border },
  radio: { width: 20, height: 20, borderRadius: 10, borderWidth: 2, borderColor: colors.mutedFg },
  radioOn: { borderWidth: 6, borderColor: colors.primary },
  optionName: { color: colors.foreground, fontFamily: fonts.bold, fontSize: 15 },
  input: { minHeight: 48, paddingHorizontal: 14, borderRadius: 12, borderWidth: 1, borderColor: colors.border, color: colors.foreground, fontFamily: fonts.medium, fontSize: 15 },
  inputText: { color: colors.foreground, fontFamily: fonts.semibold, fontSize: 15 },
  month: { marginTop: 8, padding: 10, borderRadius: 14, borderWidth: 1, borderColor: colors.border },
  arrow: { width: 36, height: 36, alignItems: "center", justifyContent: "center" },
  grid: { flexDirection: "row", flexWrap: "wrap" },
  cell: { width: `${100 / 7}%`, alignItems: "center", textAlign: "center" },
  weekday: { paddingVertical: 6, color: colors.mutedFg, fontFamily: fonts.medium, fontSize: 12 },
  dayCell: { height: 44, justifyContent: "center" },
  dayDot: { width: 36, height: 36, borderRadius: 18, alignItems: "center", justifyContent: "center" },
  dayText: { color: colors.foreground, fontFamily: fonts.medium, fontSize: 14 },
  warn: { marginTop: 12, paddingHorizontal: 12, paddingVertical: 9, borderRadius: 10, overflow: "hidden", color: "#8F5500", backgroundColor: "#8F550012", fontFamily: fonts.medium, fontSize: 13 },
  warnRed: { color: colors.destructive, backgroundColor: colors.destructive + "10" },
  error: { marginVertical: 8, color: colors.destructive, fontFamily: fonts.medium, fontSize: 13 },
  foot: { paddingTop: 10, paddingBottom: 24, borderTopWidth: 1, borderTopColor: colors.border },
  save: { minHeight: 50, borderRadius: 14, alignItems: "center", justifyContent: "center", backgroundColor: colors.primary },
  saveText: { color: "#FFFFFF", fontFamily: fonts.bold, fontSize: 15 },
  full: { minHeight: 44, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 2, marginTop: 4 },
  fullText: { color: colors.primary, fontFamily: fonts.semibold, fontSize: 14 },
});

/** "Saved" message shown for a few seconds at the bottom of the screen the sheet was opened from. */
export function SavedToast({ saved, onDone, bottom = 24 }: { saved: Saved; onDone: () => void; bottom?: number }) {
  useEffect(() => { const t = setTimeout(onDone, 5000); return () => clearTimeout(t); }, [saved, onDone]);
  return <Pressable accessibilityRole="alert" testID="visit-saved" onPress={onDone} style={[toast.box, { bottom }]}>
    <View style={toast.dot}><Text style={toast.tick}>✓</Text></View>
    <View style={{ flex: 1 }}><Text style={toast.title}>{saved.title}</Text><Text style={toast.detail}>{saved.detail}</Text></View>
  </Pressable>;
}
const toast = StyleSheet.create({
  box: { position: "absolute", left: 16, right: 16, flexDirection: "row", alignItems: "center", gap: 12, padding: 14, borderRadius: 16, backgroundColor: colors.primaryDeep, elevation: 8 },
  dot: { width: 30, height: 30, borderRadius: 15, alignItems: "center", justifyContent: "center", backgroundColor: "#1E7A46" },
  tick: { color: "#FFFFFF", fontFamily: fonts.bold, fontSize: 15 },
  title: { color: "#FFFFFF", fontFamily: fonts.bold, fontSize: 14 },
  detail: { marginTop: 1, color: "rgba(255,255,255,0.85)", fontFamily: fonts.regular, fontSize: 13 },
});
