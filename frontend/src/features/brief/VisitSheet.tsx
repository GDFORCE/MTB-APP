// One visit (or one question) of a brief patient, opened from "Needs attention": what the visit is, its questions,
// and what happened - Visit completed, Missed, Screen failure, Withdrawn or Dropout. "Study completed" is not
// offered: the server sets it by itself once the last visit is done. It saves the same patient record the full schedule screen does.
import React, { useEffect, useState } from "react";
import { ActivityIndicator, KeyboardAvoidingView, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from "react-native";
import { Modal } from "@/src/components/Modal";
import { CalendarDays, ChevronLeft, ChevronRight, X } from "lucide-react-native";
import { colors, fonts } from "@/src/theme/tokens";
import { getPatientBrief, previewBrief, savePatientBrief } from "./api";
import { CameThatDay, type Came } from "./CameThatDay";
import { NotSaid, useReason } from "./ReasonPopup";
import { NotEligibleSheet, type Failed } from "./NotEligibleSheet";
import { changedMeanwhile, deviceToday, errorText, LOADED_NEW } from "./recordApi";
import { addVisit, answerText, changeInput, currentInput, markLeft, short, type ProgramRecord } from "./record";
import { askedAt, inputLabel, isEventDay, patientSections, plain, shortDate, whenAsked, type BInput, type BResult } from "./timeline";
import { againByAnswer, endsScreening, endTitle, eventEntries, LEAVING, leavingChoices, leftTooEarly, monthDays, typedAnswers, visitOnDay, visitTiming, type AnswerDraft, type Leaving } from "./visitUpdate";
import type { BriefPatient } from "./BriefPatientView";
import { MessageLayer } from "@/src/components/MessageLayer";
import { SeenBy, VisitToDo } from "./VisitToDo";

export type SheetTarget = {
  patientId: string; title: string; subtitle: string;
  /** The visit occurrence to update, or the question to answer. */
  visit?: string; n?: number; input?: string; inputName?: string;
  /** Chosen before the sheet opened (on the patient's schedule). */
  leaving?: Leaving;
};
export type Saved = { title: string; detail: string };
type Status = "done" | "missed" | Leaving;
const NONE = "none";   // none of the protocol's events: taking part simply stops
/** What can have happened at a visit; the same list in the pop-up of an older trial (OlderVisitSheet). */
export const VISIT_RESULTS: { id: Status; name: string; about: string }[] = [
  { id: "done", name: "Visit completed", about: "The visit took place" },
  { id: "missed", name: "Missed", about: "The patient did not come" },
  { id: "screen_fail", ...LEAVING.screen_fail },
  { id: "withdrawn", ...LEAVING.withdrawn },
  { id: "dropout", ...LEAVING.dropout },
];

export function VisitSheet({ target, onClose, onSaved, onFullSchedule }: {
  target: SheetTarget; onClose: () => void; onSaved: (saved: Saved, close: boolean) => void; onFullSchedule?: () => void;
}) {
  const [today] = useState(deviceToday);
  const [data, setData] = useState<BriefPatient | null>(null);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState(false);
  const [status, setStatus] = useState<Status | null>(null);
  const [day, setDay] = useState("");
  const [eventId, setEventId] = useState("");
  const [answers, setAnswers] = useState<Record<string, string>>({});
  const [drafts, setDrafts] = useState<Record<string, AnswerDraft>>({});   // answers typed to the visit's own questions
  const [failed, setFailed] = useState<Failed | null>(null);   // the answer ends the study at screening: ask what happens next
  const [came, setCame] = useState<Came | null>(null);         // left on the day of a visit: did it take place?
  const reason = useReason();
  const [allEvents, setAllEvents] = useState(false);

  const o = data?.brief || null;
  const name = data?.patient.full_name || target.title;
  const under = target.subtitle || (name !== data?.patient.subject_id && data?.patient.subject_id) || "";
  const result = data?.schedule as BResult | undefined;
  const find = (d: BriefPatient | null) => (d?.schedule as BResult | undefined)?.visits?.find((v) => v.visit === target.visit && (v.n ?? 1) === (target.n ?? 1));
  const entry = find(data);
  const timing = entry ? visitTiming(entry, today) : null;
  const leaves = status === "screen_fail" || status === "withdrawn" || status === "dropout";
  const leaving = o && leaves ? leavingChoices(o, status) : { likely: [], other: [], pick: "" };

  const pick = (next: Status, v = entry, from = o) => {
    setStatus(next); setError(""); setAnswers({}); setAllEvents(false);
    const planned = (v?.date || v?.latest || "").slice(0, 10);
    const overdue = !!v && visitTiming(v, today).kind === "overdue";
    setDay(next === "done" ? (overdue ? "" : today) : next === "missed" ? (planned && planned < today ? planned : today) : "");
    // One clear choice is filled in; with several (consent, sponsor decision) staff choose. No events: nothing to choose.
    const gone = next === "done" || next === "missed" || !from ? null : leavingChoices(from, next);
    setEventId(!gone ? "" : !from!.events.length || (next === "screen_fail" && !gone.likely.length) ? NONE : gone.pick);
  };

  useEffect(() => {
    let alive = true;
    getPatientBrief(target.patientId).then((d) => {
      if (!alive) return;
      setData(d);
      const v = find(d);
      // "Done" is chosen in advance only for a visit that is due now, never for a late or a coming one, nor when only a
      // question was opened: the one button would then record the visit too.
      if (target.leaving) pick(target.leaving, v, d.brief || null);
      else if (v && !target.input && !["overdue", "future"].includes(visitTiming(v, today).kind)) pick("done", v);
    }).catch((e) => { if (alive) setError(errorText(e, "Couldn't load this patient. Close this and try again.")); });
    return () => { alive = false; };
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [target.patientId, target.visit, target.n, target.input]);

  // An answer that ends the study at screening is not saved before staff say what happens next (as on the full schedule).
  const saveAsked = async (change: (r: ProgramRecord) => ProgramRecord, title: string, close: boolean) => {
    const decided = typed.answers.filter((a) => a.input.type === "bool" || a.input.type === "choice");
    if (!data || saving) return;
    const again = o ? decided.map((a) => ({ a, event: againByAnswer(o, a.input.id, a.value) })).find((x) => x.event) : null;
    if (again) {                                          // "rescreen" given as the answer: on which day?
      setFailed({ input: again.a.input, title: o!.events.find((e) => e.id === again.event)?.name ?? "New screening", day: again.a.date.slice(0, 10), record: change(data.record), event: again.event });
      return;
    }
    if (decided.length) {
      setSaving(true); setError("");
      try {
        const record = change(data.record), after = (await previewBrief(data.patient.trial_id, record, data.patient.id)).schedule as BResult;
        if (endsScreening(result, after)) {
          const about = decided.find((a) => a.date.slice(0, 10) === (after.ended?.date || "").slice(0, 10)) ?? decided[decided.length - 1];
          const input = decided.find((a) => /eligib/i.test(a.input.id)) ?? about;
          setFailed({ input: input.input, title: endTitle(input.input, after.ended?.why), day: input.date, record });
          return;
        }
      } catch (e) { setError(errorText(e, "Couldn't save. Check your connection and try again.")); return; }
      finally { setSaving(false); }
    }
    await save(change, title, close);
  };

  const save = async (change: (r: ProgramRecord) => ProgramRecord, title: string, close: boolean) => {
    if (!data || saving) return;
    setSaving(true); setError("");
    try {
      const next: BriefPatient = await reason.withReason((why) => savePatientBrief(target.patientId, change(data.record), data.revision, why));
      setData(next); setDrafts({});
      const now = find(next);
      const gone = !!target.visit && (!now || !["planned", "waiting"].includes(now.status));
      onSaved({ title, detail: whatNext(next) }, close || gone);
    } catch (e) {
      if (e instanceof NotSaid) return;                 // they went back to the sheet: everything typed is still there
      // What was typed stays; only the record under it is the newest one.
      if (changedMeanwhile(e)) await getPatientBrief(target.patientId).then(setData).catch(() => {});
      setError(changedMeanwhile(e) ? LOADED_NEW : errorText(e, "Couldn't save. Check your connection and try again."));
    } finally { setSaving(false); }
  };

  const spec = (id: string) => o?.inputs.find((i) => i.id === id);
  const event = o?.events.find((e) => e.id === eventId);
  const eventQs = (event?.inputs ?? []).map(spec).filter((i): i is BInput => !!i);
  const asked = eventQs.filter((i) => !(i.type === "date" && isEventDay(o!, eventId, i.id)));
  const empty = asked.filter((i) => !(answers[i.id] ?? "").trim());
  const questions = !o ? [] : target.input ? [spec(target.input)].filter((i): i is BInput => !!i)
    : (target.n ?? 1) === 1 && target.visit ? askedAt(o, target.visit, result?.notAsked, result?.askedAt) : [];
  const answered = (id: string) => (data ? currentInput(data.record, id) : null);
  const label = (i: BInput) => (i.id === target.input && target.inputName) || inputLabel(i);

  // One button saves what happened and the answers typed. An answer is dated like the visit unless staff change it.
  const answerDay = day || (timing?.kind === "overdue" ? "" : today);
  const eventOwn = leaves && eventId !== NONE ? event?.inputs ?? [] : [];   // asked with the event itself
  const typed = typedAnswers(questions.filter((q) => !eventOwn.includes(q.id)), drafts, answerDay);
  const withAnswers = (r: ProgramRecord) => typed.answers.reduce(
    (next, a) => changeInput(next, a.input.id, a.value, a.date, whenAsked(o!, result, a.input, next.inputs)), r);
  const answerWord = typed.answers.length > 1 ? "answers" : "answer";
  const ready = !typed.incomplete && (status ? !!day && (!leaves || !!eventId) : typed.answers.length > 0);
  const visitName = entry?.name || target.visit || "Visit";
  const saveStatus = (tookPlace?: boolean) => {
    if (!ready) return;
    const also = typed.answers.length ? `, with the ${answerWord}` : "";
    if (!status) void saveAsked(withAnswers, typed.answers.length > 1 ? `${typed.answers.length} answers saved` : `${label(typed.answers[0].input)} saved`, !!target.input);
    else if (leaves) {
      const visit = tookPlace === undefined ? visitOnDay(result, data!.record, day, target) : null;
      if (visit) { setError(""); setCame(visit); return; }
      const entries = eventId === NONE ? [] : eventEntries(eventId, day, eventQs, (id) => isEventDay(o!, eventId, id), answers, (v) => v || null);
      void save((r) => markLeft(withAnswers(tookPlace && came ? addVisit(r, came.visit, day, "done", came.n) : r), { how: status, date: day, ...(eventId === NONE ? {} : { event: eventId }) }, entries, event?.inputs),
        `${name} saved as ${LEAVING[status].name.toLowerCase()}${tookPlace && came ? `, ${came.name} as completed` : ""}${also}`, true);
    } else void saveAsked((r) => withAnswers(addVisit(r, target.visit!, day, status as "done" | "missed", target.n ?? 1)),
      `${visitName} saved as ${status === "done" ? "completed" : "missed"}${also}`, true);
  };

  const tests = entry?.tests ?? entry?.activities ?? [];
  // A question opened on its own: the visit it is asked at, with what is to be done there while it is still to come.
  const asking = target.input ? spec(target.input) : undefined;
  const at = asking && !entry ? result?.visits?.find((v) => v.visit === (result.askedAt?.[asking.id] ?? asking.stage) && (v.n ?? 1) === 1) : undefined;
  const atOpen = !!at && (at.status === "planned" || at.status === "waiting");
  const warning = leaves && data ? leftTooEarly(result, data.record, day) : null;
  const tone = !timing ? colors.primary : timing.kind === "overdue" || timing.kind === "last" ? colors.destructive : timing.kind === "open" || timing.kind === "future" ? colors.mutedFg : colors.primary;
  // Leaving the study keeps the answers already typed on screen, as they are saved too.
  const shownQuestions = leaves ? questions.filter((q) => typed.answers.some((a) => a.input.id === q.id)) : questions;
  const shownEvents = allEvents || !leaving.likely.length ? [...leaving.likely, ...leaving.other] : leaving.likely;

  // One pop-up at a time: two open together do not work on every phone.
  if (failed && o) return <NotEligibleSheet failed={failed} outline={o} name={name} schedule={result} saving={saving} error={error}
    onCancel={() => { setFailed(null); setError(""); }} onSave={(record, title) => void save(() => record, title, true)}>{reason.card()}</NotEligibleSheet>;

  return <Modal visible transparent animationType="slide" onRequestClose={() => (came ? setCame(null) : onClose())}>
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
          <SeenBy pi={data?.pi} />
          {!!result?.error && <Text style={s.error}>The schedule could not be worked out. Open the full schedule to see why.</Text>}

          {!!entry && !!timing && <View style={s.visit}>
            <View style={s.between}>
              <Text style={s.visitName}>{visitName}{(target.n ?? 1) > 1 ? ` (${target.n})` : ""}</Text>
              <Text style={[s.pill, { color: tone, backgroundColor: `${tone}14` }]}>{timing.label}</Text>
            </View>
            <Text style={s.meta}>{entry.earliest && entry.latest && entry.earliest !== entry.latest
              ? `Allowed dates: ${shortDate(entry.earliest)} – ${shortDate(entry.latest)}` : entry.date ? `Planned for ${short(entry.date)}` : "No date yet"}</Text>
          </View>}

          {!leaves && <VisitToDo items={tests} />}

          {!!entry && !!o && <>
            <Text style={s.section}>WHAT HAPPENED?</Text>
            <View style={s.options}>
              {VISIT_RESULTS.filter((x) => x.id === "done" || x.id === "missed" || !data?.record.left).map((x, i) => {
                const on = status === x.id;
                return <Pressable key={x.id} testID={`visit-status-${x.id}`} accessibilityRole="radio" accessibilityState={{ checked: on }}
                  onPress={() => (on ? setStatus(null) : pick(x.id))} style={[s.option, i > 0 && s.line, on && { backgroundColor: colors.primary + "10" }]}>
                  <View style={[s.radio, on && s.radioOn]} />
                  <View style={{ flex: 1 }}><Text style={s.optionName}>{x.name}</Text><Text style={s.meta}>{x.about}</Text></View>
                </Pressable>;
              })}
            </View>

            {leaves && o.events.length > 0 && (status !== "screen_fail" || leaving.likely.length > 0) && <>
              <Text style={s.section}>WHICH ONE? (FROM THE PROTOCOL)</Text>
              <View style={s.wrap}>
                {shownEvents.map((id) => <Choice key={id} on={eventId === id} label={plain(o.events.find((e) => e.id === id)?.name, 60)}
                  onPress={() => { setEventId(id); setAnswers({}); }} testID={`visit-event-${id}`} />)}
                {!allEvents && leaving.likely.length > 0 && leaving.other.length > 0 &&
                  <Pressable accessibilityRole="button" hitSlop={6} onPress={() => setAllEvents(true)}><Text style={[s.test, s.more, { paddingVertical: 11 }]}>Show more</Text></Pressable>}
                <Choice on={eventId === NONE} label="None of these" onPress={() => { setEventId(NONE); setAnswers({}); }} testID="visit-event-none" />
              </View>
            </>}

            {!!status && (!leaves || !!eventId) && <>
              <Text style={s.section}>{status === "done" ? "DATE IT TOOK PLACE" : status === "missed" ? "DATE IT WAS MISSED" : status === "screen_fail" ? "DATE OF THE SCREEN FAILURE" : status === "withdrawn" ? "DATE THE PATIENT LEFT" : "DATE THE SITE DECIDED IT"}</Text>
              <DayPicker key={`${status}${eventId}`} value={day} onChange={setDay} max={today} testID="visit-day" />
            </>}
            {leaves && !!eventId && asked.map((q) => <View key={q.id}>
              <Text style={s.question}>{inputLabel(q)}</Text>
              <Answer input={q} value={answers[q.id] ?? ""} onChange={(v) => setAnswers((a) => ({ ...a, [q.id]: v }))} />
            </View>)}

            {!!warning && <Text style={s.warn}>{warning}</Text>}
            {status === "missed" && timing?.kind === "future" && <Text style={s.warn}>This visit is not due yet.</Text>}
            {status === "missed" && <Text style={s.warn}>Missing a visit can change later dates, if the protocol says so.</Text>}
            {leaves && eventId === NONE && <Text style={[s.warn, s.warnRed]}>All visits after this date will be cancelled. You can undo this on the full schedule.</Text>}
            {leaves && !!event && <Text style={[s.warn, s.warnRed]}>
              {`This changes the rest of the schedule, as the protocol says.${empty.length ? ` Still empty: ${empty.map((i) => inputLabel(i).toLowerCase()).join(", ")}. The schedule may wait for it.` : ""}`}</Text>}
          </>}

          {!!at && <View style={s.visit} testID="question-visit">
            <Text style={s.visitName}>{`Asked at ${at.name || at.visit}`}</Text>
            {!!at.date && <Text style={s.meta}>{at.status === "done" ? `This visit was done on ${short(at.date)}` : `Planned for ${short(at.date)}`}</Text>}
          </View>}

          {shownQuestions.length > 0 && <>
            <Text style={s.section}>{target.input ? "QUESTION" : `QUESTIONS · ${shownQuestions.length}`}</Text>
            {shownQuestions.map((q) => <Question key={q.id} input={q} label={label(q)} answered={answered(q.id)} today={today}
              draft={drafts[q.id]} day={drafts[q.id]?.day ?? answerDay}
              onChange={(next) => { setError(""); setDrafts((all) => { const { [q.id]: _, ...rest } = all; return next ? { ...rest, [q.id]: next } : rest; }); }} />)}
          </>}

          {atOpen && <VisitToDo items={at?.tests ?? at?.activities ?? []} />}
        </ScrollView>

        <View style={s.foot}>
          {!!error && <Text style={s.error}>{error}</Text>}
          {((!!status && !!entry) || typed.answers.length > 0) && <Pressable accessibilityRole="button" testID="visit-save" disabled={!ready || saving} onPress={() => saveStatus()}
            style={[s.save, !!status && status !== "done" && { backgroundColor: colors.destructive }, (!ready || saving) && { opacity: 0.4 }]}>
            {saving ? <ActivityIndicator color="#FFFFFF" /> : <Text style={s.saveText}>{!status ? `Save the ${answerWord}`
              : leaves ? `Save as ${LEAVING[status].name.toLowerCase()}${typed.answers.length ? `, with the ${answerWord}` : ""}`
              : typed.answers.length ? `Save the visit and the ${answerWord}` : `Save as ${status === "done" ? "completed" : status}`}</Text>}
          </Pressable>}
          {!!onFullSchedule && <Pressable accessibilityRole="button" testID="visit-full-schedule" hitSlop={8} onPress={onFullSchedule} style={s.full}>
            <Text style={s.fullText}>See full schedule</Text><ChevronRight size={16} color={colors.primary} /></Pressable>}
        </View>
      </View>
    </KeyboardAvoidingView>
    {came && leaves && <CameThatDay came={came} day={day} how={LEAVING[status].name} saving={saving} error={error} onAnswer={saveStatus} onBack={() => setCame(null)} />}
    {reason.card()}
    <MessageLayer inWindow />
  </Modal>;
}

function whatNext(d: BriefPatient): string {
  const r = d.schedule as BResult;
  if (r.completedOn) return "This was the last visit: study completed";
  if (r.lastMissedOn) return "This was the last visit. A missed last visit does not count as study completed";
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

function Question({ input, label, answered, today, draft, day, onChange }: {
  input: BInput; label: string; answered: { value: unknown; date: string } | null; today: string;
  /** What is typed, and the day it is saved with; null clears it. The sheet's one button saves it. */
  draft?: AnswerDraft; day: string; onChange: (draft: AnswerDraft | null) => void;
}) {
  const [changing, setChanging] = useState(false);
  const open = !answered || changing || !!draft;
  const value = draft?.value ?? "";
  const wrong = input.type === "number" && !!value.trim() && !Number.isFinite(Number(value));
  return <View style={s.card} testID={`visit-question-${input.id}`}>
    <Text style={[s.question, { marginTop: 0 }]}>{label}</Text>
    {!!answered && <View style={s.between}>
      <Text style={[s.meta, { flex: 1 }]}>{`Answered: ${answerText(answered.value, answered.date)}`}</Text>
      <Pressable accessibilityRole="button" hitSlop={10} onPress={() => { setChanging(!open); if (open) onChange(null); }}><Text style={s.fullText}>{open ? "Cancel" : "Change"}</Text></Pressable>
    </View>}
    {open && <>
      <Answer input={input} value={value} onChange={(v) => onChange(v ? { ...draft, value: v } : null)} />
      {wrong && <Text style={s.error}>Enter a number.</Text>}
      {!!value && input.type !== "date" && <><Text style={s.small}>Date of this answer</Text>
        <DayPicker value={day} onChange={(d) => onChange({ value, day: d })} max={today} testID={`visit-answer-day-${input.id}`} /></>}
    </>}
  </View>;
}

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

/** A date shown as "13 Dec 2026"; tapping it opens a month to pick from. Days after `max` or before `min` can't be picked. */
export function DayPicker({ value, onChange, min, max, testID }: { value: string; onChange: (iso: string) => void; min?: string; max?: string; testID?: string }) {
  const [open, setOpen] = useState(false);
  const at = (value || max || min || deviceToday()).split("-").map(Number);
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
          const off = (!!max && iso > max) || (!!min && iso < min), on = iso === value;
          return <Pressable key={iso} testID={`day-${iso}`} accessibilityRole="button" accessibilityLabel={short(iso)} disabled={off}
            onPress={() => { onChange(iso); setOpen(false); }} style={[s.cell, s.dayCell]}>
            <View style={[s.dayDot, on && { backgroundColor: colors.primary }]}>
              <Text style={[s.dayText, off && { color: colors.border }, on && { color: "#FFFFFF" }]}>{+iso.slice(8)}</Text></View></Pressable>;
        })}
      </View>
    </View>}
  </View>;
}

export const sheetStyles = StyleSheet.create({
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
const s = sheetStyles;

