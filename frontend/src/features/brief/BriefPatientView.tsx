// A protocol-brief patient for site staff, drawn as the "Visit schedule designs" patient timeline (TlDecision /
// TlInputs): "Next: <visit> on <date>", the timeline with done / next / overdue / waiting / cancelled visits, the
// questions asked at each visit as cards right after it (answered there), tap a visit to record it completed, missed,
// screen failure, withdrawn or dropout (VisitSheet), and "+ Event" for something that happened. Every save goes to the server, which checks the record, keeps the one it
// replaces and returns the new schedule worked out by the trial's checked template.
import React, { useState } from "react";
import { ActivityIndicator, KeyboardAvoidingView, Platform, Pressable, ScrollView, StyleSheet, Text, View } from "react-native";
import { Modal } from "@/src/components/Modal";
import { History, UserRound } from "lucide-react-native";
import { fonts } from "@/src/theme/tokens";
import { FlowScreen, flowStyles as f } from "@/src/features/common/FlowScreen";
import { FOCUS as G } from "@/src/features/common/focus";
import { Banner, s as fs, SectionHead } from "@/src/features/common/forms";
import { changedMeanwhile, deviceToday, errorText, LOADED_NEW, type ProgramPatient } from "@/src/features/brief/recordApi";
import { DateField, ValueField } from "@/src/features/brief/RecordViews";
import { addInput, addVisit, answerText, changeInput, currentInput, dmyToIso, short, undoLeft, type ProgramRecord } from "@/src/features/brief/record";
import { againByAnswer, againChoices, againQuestions, allowedDates, endsScreening, endTitle, eventEntries, LEAVING, screenAgain, stillToCome, undoAgain, visitOnDay, type Leaving } from "./visitUpdate";
import { previewBrief } from "./api";
import { CameThatDay, type Came } from "./CameThatDay";
import { EnteredDates } from "./EnteredSheet";
import { BlindedLine } from "@/src/features/blinding/BlindedLine";
import { HeardOfIt, heardNow, heardReady, saveSerious, SeriousList, SeriousSheet, seriousKey } from "./SeriousEvent";
import { isSerious } from "./seriousDeadlines";
import { NotEligibleSheet, type Failed } from "./NotEligibleSheet";
import { NotSaid, useReason } from "./ReasonPopup";
import { reasonLine, reasonsAt } from "./reasons";
import { newerVersion } from "./versionWords";
import { DayPicker, VisitSheet } from "./VisitSheet";
import { BriefTimeline, CardGroup, InputCard } from "./BriefTimeline";
import { doneText, eventRows, eventsAtVisit, generalInputs, inputLabel, isEventDay, isoToDmy, neededDates, participationOver, patientSections, pendingEventDates, plain, shortDate, whenAsked, type BAgain, type BOutline, type BResult, type BRow } from "./timeline";

/** "Needed: consent_signed for V2" -> "Enter consent signed (for V2)"; other notes in plain words. */
const plainNote = (n: string) => {
  const m = /^Needed: (\w+) for (.+)$/.exec(n);
  return m ? `Enter ${m[1].replace(/_/g, " ")} (for ${m[2]})` : plain(n, 110);
};

const NOT_REACHED = "Couldn't save. Check your connection and try again.";
const NO_INTERNET = "Not saved: no internet. Your answer is still here.";

export type BriefPatient = ProgramPatient & { brief?: BOutline | null };

export function BriefPatientView({ data, loadError, canEdit, onBack, onHistory, onDetails, persist, reload }: {
  data: BriefPatient | null; loadError: string; canEdit: boolean; onBack: () => void; onHistory?: () => void;
  /** Name, birth date, phone and consents, for the patient's own PI and CRC. */
  onDetails?: () => void;
  /** Saves; when somebody else saved first, it shows the newest record before it throws. */
  persist: (record: ProgramRecord, reason: string) => Promise<void>;
  /** Reads the patient again after Screen failure, Withdrawn or Dropout was saved in the pop-up. */
  reload: () => void;
}) {
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [open, setOpen] = useState<string | null>(null);         // the visit row being recorded
  const [visitDay, setVisitDay] = useState("");
  const [changing, setChanging] = useState<string | null>(null);  // a recorded visit whose date is being changed
  const [eventAt, setEventAt] = useState<string | null>(null);  // where the event form is open: "top" or a visit row key
  const [eventRow, setEventRow] = useState<BRow | null>(null);  // the visit the pop-up was opened from
  const [eventId, setEventId] = useState("");
  const [eventDay, setEventDay] = useState("");
  const [eventAnswers, setEventAnswers] = useState<Record<string, string>>({});
  const [leaving, setLeaving] = useState<{ how: Leaving; row: BRow } | null>(null);   // the pop-up for how the patient left
  const [failed, setFailed] = useState<Failed | null>(null);   // did not pass screening: what happens next is asked first
  const [moving, setMoving] = useState("");                    // the new day of a planned new screening
  const [came, setCame] = useState<Came | null>(null);         // an event that ends the study, on the day of a visit
  const [showEntered, setShowEntered] = useState(false);
  const [showNotes, setShowNotes] = useState(false);
  const [showOther, setShowOther] = useState(false);
  const [serious, setSerious] = useState(false);               // the pop-up of a serious adverse event the protocol has no event for
  const [seriousAt, setSeriousAt] = useState(0);               // grows when one was entered, so the list is read again
  const [heard, setHeard] = useState({ id: "", ...heardNow() });
  const reason = useReason();

  /** Saves; "" once saved, else why not; null when they went back instead of saying why. */
  const attempt = async (change: (r: ProgramRecord) => ProgramRecord): Promise<string | null> => {
    if (!data) return "Not saved.";
    setSaving(true); setError("");
    try { await reason.withReason((why) => persist(change(data.record), why)); return ""; }
    catch (e: any) { return e instanceof NotSaid ? null : changedMeanwhile(e) ? LOADED_NEW : e?.response ? errorText(e, "Couldn't save. Try again.") : NOT_REACHED; }
    finally { setSaving(false); }
  };
  const save = async (change: (r: ProgramRecord) => ProgramRecord) => {
    const why = await attempt(change);
    if (why) setError(why);
    return why === "";
  };
  /** At a question's card: the answer typed there is still in it, so the reason stands there too. */
  const saveCard = async (change: (r: ProgramRecord) => ProgramRecord) => {
    const why = await attempt(change);
    return why && (why === NOT_REACHED ? NO_INTERNET : why === LOADED_NEW ? why : `Not saved. ${why}`);
  };

  // An answer that ends the study while the patient is being screened is not saved yet: the sheet first asks what
  // happens next. So the patient is never told "ended" and then "back".
  // null: not saved, and the pop-up that opened asks for more.
  const saveAnswer = async (input: BOutline["inputs"][number], value: unknown, date: string): Promise<string | null> => {
    if (!data?.brief) return null;
    const next = changeInput(data.record, input.id, value, date, whenAsked(data.brief, data.schedule as BResult, input, data.record.inputs));
    const event = againByAnswer(data.brief, input.id, value);       // "rescreen": on which day?
    if (event) { setFailed({ input, title: plain(data.brief.events.find((e) => e.id === event)?.name, 40), day: date, record: next, event }); return null; }
    if (input.type === "bool" || input.type === "choice") {
      setSaving(true); setError("");
      try {
        const after = (await previewBrief(data.patient.trial_id, next, data.patient.id)).schedule as BResult;
        if (endsScreening(data.schedule as BResult, after)) {
          setFailed({ input, title: endTitle(input, after.ended?.why), day: date, record: next });
          return null;
        }
      } catch (e: any) { return e?.response ? `Not saved. ${errorText(e, "Try again.")}` : NO_INTERNET; }
      finally { setSaving(false); }
    }
    return saveCard(() => next);
  };

  const o = data?.brief || null;
  const laid = o && data && !data.schedule.error ? patientSections(o, data.schedule as BResult, data.record.inputs) : null;
  const answered = (id: string) => {
    const e = data ? currentInput(data.record, id) : null;
    return e ? answerText(e.value, e.date) : null;
  };
  // Once participation is over (e.g. answered "not eligible"), nothing new is asked: only answers already given stay,
  // so a wrong one can be changed, and no events or visits are offered.
  const over = !!data && !data.schedule.error && participationOver({ asOf: data.schedule.asOf || deviceToday(), ended: data.schedule.ended });
  const stillAsked = (inputs: BOutline["inputs"]) => (over ? inputs.filter((i) => answered(i.id)) : inputs);
  const card = (i: BOutline["inputs"][number], inset = true) => <InputCard key={i.id} input={i} inset={inset} saving={saving}
    answered={answered(i.id)} onSave={canEdit ? (value, date) => saveAnswer(i, value, date) : undefined} />;

  // What is already recorded for this visit occurrence, so the open visit shows it instead of an empty form.
  const recordedAt = (row: BRow) => (row.visit ? (data?.record.visits[row.visit] || []).find((x) => x.n === row.n) || null : null);

  const afterRow = (row: BRow) => {
    if (open !== row.key) return null;
    const cancelled = row.dot === "struck";
    const recording = canEdit && !!row.visit && !cancelled;
    const rowInputs = stillAsked(row.inputs);
    const dayIso = dmyToIso(visitDay);
    const recorded = recordedAt(row);
    const planned = (data?.schedule as BResult | undefined)?.visits?.find((v) => v.visit === row.visit && (v.n ?? 1) === row.n);
    // A recorded visit's own date is the day it took place, not the day it was planned for.
    const dates = planned ? { ...planned, date: recorded ? null : planned.date } : null;
    const ahead = dayIso ? stillToCome(dayIso, data?.schedule.asOf || deviceToday()) : "";
    return <View>
      {recording && <View style={st.record} testID={`brief-record-${row.key}`}>
        <Text style={st.recordTitle}>{`Record ${row.name}`}</Text>
        {recorded && <View style={[fs.row, { alignItems: "center" }]}>
          <Text style={[fs.meta, { flex: 1, color: recorded.status === "missed" ? G.redInk : G.accent, fontFamily: fonts.semibold }]}
            testID={`brief-recorded-${row.key}`}>
            {`${recorded.status === "missed" ? "Missed" : "Completed"} on ${short(recorded.date)}`}</Text>
          <Pressable accessibilityRole="button" testID={`brief-visit-change-${row.key}`} hitSlop={8}
            onPress={() => { setChanging(changing === row.key ? null : row.key); setVisitDay(isoToDmy(recorded.date)); }}>
            <Text style={st.eventBtnText}>{changing === row.key ? "Cancel" : "Change"}</Text>
          </Pressable>
        </View>}
        {reasonsAt(data?.reasons, row.visit, row.n).map((r, i) => { const said = reasonLine(r); return <View key={i} style={st.why} testID={`brief-reason-${row.key}-${i + 1}`}>
          <Text style={[fs.meta, { fontFamily: fonts.semibold }]}>{said.title}</Text>
          <Text style={st.whyText}>{said.text}</Text>
          <Text style={fs.meta}>{said.by}</Text>
        </View>; })}
        {/* Once recorded, the date and buttons are hidden until the site asks to change them. */}
        {(!recorded || changing === row.key) && <>
          {!!dates && !!allowedDates(dates) && <Text style={[fs.meta, { fontSize: 13 }]} testID="brief-allowed-dates">{allowedDates(dates)}</Text>}
          <DateField label="Date it took place (or was missed)" value={visitDay} onChange={setVisitDay} testID="brief-visit-date" />
          {!!ahead && <Text style={st.ahead} testID="brief-date-ahead">{ahead}</Text>}
          <View style={fs.row}>
            {(["done", "missed"] as const).map((status) => <Pressable key={status} accessibilityRole="button" disabled={!dayIso || !!ahead || saving}
              testID={`brief-visit-${status}`} style={[st.btn, { paddingHorizontal: 8 }, status === "done" ? [st.btnDone, { flex: 1.4 }] : st.btnMissed, (!dayIso || !!ahead || saving) && { opacity: 0.4 }]}
              onPress={async () => { if (dayIso && row.visit && await save((r) => addVisit(r, row.visit!, dayIso, status, row.n))) { setVisitDay(isoToDmy(dayIso)); setChanging(null); } }}>
              <Text style={[st.btnText, status === "missed" && { color: G.redInk }]}>{status === "done" ? "Visit completed" : "Missed"}</Text>
            </Pressable>)}
          </View>
          {!over && !data?.record.left && <View style={{ gap: 8 }}>
            <Text style={[fs.meta, { marginTop: 4 }]}>Or the patient left the study:</Text>
            {(["screen_fail", "withdrawn", "dropout"] as const).map((how) => <Pressable key={how} accessibilityRole="button" disabled={saving}
              testID={`brief-visit-${how}`} style={[st.btn, st.btnLeft]} onPress={() => setLeaving({ how, row })}>
              <Text style={[st.btnText, { color: G.ink }]}>{LEAVING[how].name}</Text>
              <Text style={st.btnAbout}>{LEAVING[how].about}</Text>
            </Pressable>)}
          </View>}
        </>}
      </View>}
      {recording && rowInputs.length > 0 && <CardGroup keyName={row.key}>{rowInputs.map((i) => card(i))}</CardGroup>}
      {recording && !over && events.length > 0 && (<Pressable accessibilityRole="button" testID={`brief-visit-event-${row.key}`} onPress={() => openEvent(row)} style={st.visitEventBtn}>
          <Text style={st.eventBtnText}>{`+ Something happened at ${row.name}`}</Text>
          {eventsAtVisit(o!, row).here.length > 0 && <Text style={fs.meta}>
            {`Protocol events for this visit: ${eventsAtVisit(o!, row).here.map((id) => plain(events.find((e) => e.id === id)?.name, 30)).join(", ")}`}</Text>}
        </Pressable>)}
    </View>;
  };

  // After the patient left, only a visit that follows (a follow-up) is "next", not the one that was planned until then.
  const endedOn = data?.record.left?.date ?? data?.schedule.ended?.date ?? "";
  const next = laid?.next && !(over && (laid.next.iso ?? "") <= endedOn.slice(0, 10)) ? laid.next : null;
  const sched = data?.schedule as BResult | undefined;
  const heading = !data ? (loadError ? "Couldn't open this patient" : "Loading the schedule")
    : sched?.completedOn ? "Study completed"
    : sched?.lastMissedOn ? "Last visit missed"
    : next ? `Next: ${next.name} on ${next.day} ${next.mon}` : data.schedule.ended?.date ? `Ended on ${shortDate(endedOn)}`
    : data.patient.full_name || data.patient.subject_id || "Schedule";
  const loose = o ? stillAsked(generalInputs(o, sched?.notAsked ?? [], sched?.askedAt ?? {})) : [];
  const needed = o && data && !over ? neededDates(o, loose, sched?.pending, data.record.inputs) : [];
  const general = loose.filter((i) => !needed.some((n) => n.input.id === i.id));   // each is asked in one place
  const events = o?.events ?? [];
  const pending = o && data ? pendingEventDates(o, data.record.inputs) : [];
  // The events grouped by what they do, so the list reads at a glance.
  const rows = o ? eventRows(o) : [];
  const groups: [string, string[]][] = [
    ["Ends the schedule", rows.filter((e) => e.tag.text === "Ends schedule").map((e) => e.id)],
    ["Adds or changes visits", rows.filter((e) => e.tag.text === "Adds visits" || e.tag.text === "Changes dates").map((e) => e.id)],
    ["Other", rows.filter((e) => e.tag.text === "Dates unchanged").map((e) => e.id)],
  ];
  const eventIso = dmyToIso(eventDay);
  // The event's own questions (a withdrawal's exit reason, an implant outcome): the schedule only changes once they are
  // answered, so they are asked here. Only the date that IS the event's day is filled in; any other date (a resume
  // date) is asked, may be left empty and is then listed under "Still to enter". Ones answered before can be left.
  const picked = events.find((e) => e.id === eventId);
  const specOf = (id: string) => o?.inputs.find((i) => i.id === id);
  const eventQs = (picked?.inputs ?? []).map(specOf).filter((i): i is BOutline["inputs"][number] => !!i);
  const sameDay = eventQs.filter((i) => i.type === "date" && isEventDay(o!, eventId, i.id));
  const asked = eventQs.filter((i) => !sameDay.includes(i));
  // A date belongs to this occurrence only, so one entered for an earlier occurrence does not count.
  const missing = asked.filter((i) => !(eventAnswers[i.id] ?? "").trim() && (i.type === "date" || !data?.record.inputs[i.id]?.length));
  // The protocol's own event for a serious adverse event also gets the two deadlines (no. 263).
  const pickedSerious = !!picked && isSerious(picked.name);
  const eventReady = !!eventId && !!eventIso && (!pickedSerious || heardReady(eventIso, heard));  // not every question applies to every case, so none is forced
  const saveEvent = async (tookPlace?: boolean) => {
    if (!eventId || !eventIso) return;
    // An event that ends the study cancels what is still open, also the visit of that same day.
    const visit = tookPlace === undefined && rows.find((e) => e.id === eventId)?.tag.text === "Ends schedule"
      ? visitOnDay(sched, data!.record, eventIso, { visit: eventRow?.visit ?? undefined, n: eventRow?.n }) : null;
    if (visit) { setError(""); setCame(visit); return; }
    if (pickedSerious) {                       // sent twice it stays one entry, so a refused record can be saved again
      setSaving(true); setError("");
      try { await saveSerious(data!.patient.id, heard.id, eventIso, heard, eventId); setSeriousAt((n) => n + 1); }
      catch (e) { setError(errorText(e, NOT_REACHED)); return; }
      finally { setSaving(false); }
    }
    const ok = await save((from) => {
      const r = tookPlace && came ? addVisit(from, came.visit, eventIso, "done", came.n) : from;
      return eventEntries(eventId, eventIso, eventQs, (id) => isEventDay(o!, eventId, id), eventAnswers, dmyToIso)
        .reduce((next, e) => addInput(next, e.id, e.value, e.date), r);
    });
    if (ok) closeEvent();
  };

  // While the pop-up is open it hides the page, so a refused save says why inside it.
  const eventOpen = eventAt !== null && canEdit;
  function closeEvent() { setError(""); setCame(null); setEventAt(null); setEventRow(null); setEventId(""); setEventDay(""); setEventAnswers({}); }
  // Opened from a visit: the day defaults to that visit's date and the events the protocol ties to it come first.
  function openEvent(row: BRow | null) {
    setError(""); setEventAt(row ? row.key : "top"); setEventRow(row); setEventId(""); setEventAnswers({});
    setHeard({ id: seriousKey(), ...heardNow() });
    setEventDay(row ? (dmyToIso(visitDay) ? visitDay : isoToDmy(row.iso)) : "");
  }

  // "Something happened": a bottom pop-up in two steps - pick what happened, then the day and that event's own questions.
  function eventModal() {
    const row = eventRow;
    const at = row && o ? eventsAtVisit(o, row) : null;
    const own = !over && events.some((e) => isSerious(e.name));
    const sections: [string, string[]][] = over ? [] : (at
      ? [["For this visit in the protocol", at.here] as [string, string[]], ...groups.map(([t, ids]) => [t, ids.filter((id) => at.other.includes(id))] as [string, string[]])]
      : groups).filter(([, ids]) => ids.length > 0);
    const effect = (id: string) => plain((events.find((e) => e.id === id)?.effects ?? [])[0]?.effect, 110);
    return <Modal visible transparent animationType="slide" onRequestClose={() => (came ? setCame(null) : closeEvent())}>
      <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : undefined} style={st.backdrop}>
        <Pressable style={{ flex: 1 }} onPress={closeEvent} accessibilityLabel="Close" />
        <View style={st.sheet} testID={row ? `brief-event-sheet-${row.key}` : "brief-event-sheet"}>
          <View style={st.handle} />
          <View style={st.sheetHead}>
            <View style={{ flex: 1 }}>
              <Text style={st.sheetTitle}>{picked ? plain(picked.name, 60) : "What happened?"}</Text>
              <Text style={fs.meta}>{row ? `At ${row.name}` : "For this patient"}</Text>
            </View>
            <Pressable accessibilityRole="button" onPress={closeEvent} hitSlop={10} testID="brief-event-cancel" style={st.close}>
              <Text style={st.closeText}>✕</Text></Pressable>
          </View>

          <ScrollView style={{ flexGrow: 0 }} contentContainerStyle={{ gap: 14, paddingBottom: 8 }} keyboardShouldPersistTaps="handled">
            {!picked && over && <Text style={fs.meta}>This patient has left. Only a serious adverse event can still be entered.</Text>}
            {!picked && !own && <Pressable accessibilityRole="button" testID="brief-event-pick-serious" style={st.option} onPress={() => { closeEvent(); setSerious(true); }}>
              <View style={{ flex: 1, gap: 2 }}>
                <Text style={st.optionName}>Serious adverse event</Text>
                <Text style={fs.meta}>Visits stay as they are. Two reports are due.</Text>
              </View>
              <Text style={st.chevron}>›</Text>
            </Pressable>}
            {!picked && sections.map(([title, ids]) => <View key={title} style={{ gap: 8 }}>
              <Text style={st.groupTitle}>{title}</Text>
              {events.filter((e) => ids.includes(e.id)).map((e) => <Pressable key={e.id} accessibilityRole="button"
                testID={`brief-event-pick-${e.id}`} style={st.option} onPress={() => { setEventId(e.id); setEventAnswers({}); }}>
                <View style={{ flex: 1, gap: 2 }}>
                  <Text style={st.optionName}>{plain(e.name, 60)}</Text>
                  {!!effect(e.id) && <Text style={fs.meta} numberOfLines={2}>{effect(e.id)}</Text>}
                </View>
                <Text style={st.chevron}>›</Text>
              </Pressable>)}
            </View>)}

            {!!picked && <>
              <Pressable accessibilityRole="button" onPress={() => { setEventId(""); setEventAnswers({}); }} hitSlop={8} testID="brief-event-repick">
                <Text style={st.eventBtnText}>‹ Pick something else</Text></Pressable>
              {!!effect(picked.id) && <Text style={fs.meta}>{effect(picked.id)}</Text>}
              <DateField label="The day it happened" value={eventDay} onChange={setEventDay} testID="brief-event-date" />
              {pickedSerious && <HeardOfIt happened={eventIso} heard={heard} onChange={(h) => setHeard({ id: heard.id, ...h })} />}
              {asked.map((i) => <View key={i.id} style={{ gap: 6 }} testID={`brief-event-q-${i.id}`}>
                <Text style={st.qTitle}>{inputLabel(i)}</Text>
                {i.type !== "date" && !!answered(i.id) && <Text style={fs.meta}>{`Entered before: ${answered(i.id)}`}</Text>}
                <ValueField spec={{ id: i.id, name: inputLabel(i), type: i.type === "bool" ? "yes_no" : i.type, choices: i.choices ?? null } as any}
                  value={eventAnswers[i.id] ?? ""} onChange={(v) => setEventAnswers((a) => ({ ...a, [i.id]: v }))} />
              </View>)}
              {asked.some((i) => i.type === "date") && <Text style={fs.meta}>A date not known yet can be left empty and entered later.</Text>}
            </>}
          </ScrollView>

          {!!picked && <View style={{ gap: 8, paddingTop: 8 }}>
            {!!eventIso && missing.length > 0 && <Text style={f.hint}>{`Still to answer: ${missing.map((i) => inputLabel(i).toLowerCase()).join(", ")}`}</Text>}
            {!!error && <View testID="brief-event-error"><Banner tone="red" title="Not saved." text={error} /></View>}
            <Pressable accessibilityRole="button" disabled={!eventReady || saving} testID="brief-event-save"
              onPress={() => void saveEvent()} style={[st.btn, st.btnDone, { flex: 0 }, (!eventReady || saving) && { opacity: 0.4 }]}>
              {saving ? <ActivityIndicator color="#FFFFFF" /> : <Text style={st.btnText}>Save</Text>}
            </Pressable>
          </View>}
        </View>
      </KeyboardAvoidingView>
      {came && !!eventIso && <CameThatDay came={came} day={eventIso} how={plain(picked?.name, 40)} saving={saving} error={error} onAnswer={(yes) => void saveEvent(yes)} onBack={() => setCame(null)} />}
      {reason.card()}
    </Modal>;
  }

  // The patient's earlier screenings; the newest one still waits while one of its questions is open.
  const earlier = data && !data.schedule.error ? sched?.again ?? [] : [];
  const openQuestions = o && data && !over ? againQuestions(o, data.record) : [];
  const againEvent = (id: string) => o?.screeningAgain?.events.find((e) => e.event === id);
  const allowed = o && data ? againChoices(o, data.record) : null;
  const canGoOn = canEdit && over && !!sched?.endedAtScreening && !!allowed && (allowed.open.length > 0 || !data?.record.left)
    && (!data?.record.left || data.record.left.how === "screen_fail");

  function againCard(x: BAgain, i: number) {
    const last = i === earlier.length - 1;
    const waits = last && !over && openQuestions.length > 0;
    const spec = againEvent(x.event);
    return <View key={`${x.event}-${x.date}`} style={[st.again, waits && st.againOpen]} testID={`brief-again-${i + 1}`}>
      <Text style={st.recordTitle}>{`${x.name} on ${short(x.date)}`}</Text>
      {waits && <Text style={[fs.meta, { color: G.amberInk }]}>This patient is still in the study. The later visits wait for the new result.</Text>}
      <View style={{ gap: 2 }}>
        <Text style={st.groupTitle}>{earlier.length > 1 && i > 0 ? "The screening before" : "First screening"}</Text>
        {x.visits.map((v) => <Text key={`${v.name}${v.date}`} style={fs.meta}>{`${v.name}: ${v.status === "missed" ? "missed" : "done"} on ${short(v.date)}`}</Text>)}
        {x.answers.map((a, k) => <Text key={k} style={fs.meta}>{`${a.name}: ${answerText(a.value, a.date)}`}</Text>)}
        {!!x.how && <Text style={fs.meta}>{`Marked as ${LEAVING[x.how as Leaving]?.name.toLowerCase() ?? x.how}`}</Text>}
      </View>
      {canEdit && last && !!spec && <View style={{ gap: 8 }}>
        <View style={{ flexDirection: "row", gap: 20 }}>
          {waits && <Pressable accessibilityRole="button" hitSlop={8} testID="brief-again-move" onPress={() => setMoving(moving ? "" : x.date)}>
            <Text style={st.eventBtnText}>{moving ? "Cancel" : "Change the day"}</Text></Pressable>}
          {!moving && <Pressable accessibilityRole="button" hitSlop={8} disabled={saving} testID="brief-again-undo" onPress={() => void save((r) => undoAgain(r, spec, x.date))}>
            <Text style={st.eventBtnText}>Chosen by mistake? Undo</Text></Pressable>}
        </View>
        {!!moving && <DayPicker value={moving} min={x.failed || undefined} testID="brief-again-day" onChange={(iso) => {
          if (iso === x.date) setMoving(""); else void save((r) => screenAgain(r, spec, iso, x.date)).then((ok) => { if (ok) setMoving(""); });
        }} />}
      </View>}
      {waits && <View style={{ gap: 8 }}>
        <Text style={[st.recordTitle, { marginTop: 6 }]}>After the new screening</Text>
        {openQuestions.map((q) => card(q, false))}
      </View>}
    </View>;
  }

  return <FlowScreen title={data?.patient.subject_id || "Patient"} onBack={onBack}
    right={canEdit && data ? <Pressable accessibilityRole="button" testID="brief-add-event" onPress={() => (eventAt === "top" ? closeEvent() : openEvent(null))} style={st.eventBtn}>
      <Text style={st.eventBtnText}>+ Event</Text></Pressable> : undefined}
    eyebrow={data ? `${data.patient.full_name || data.patient.subject_id || ""} · Visit schedule` : "Visit schedule"}
    heading={heading}
    sub={laid ? `${doneText(laid)} · schedule as of ${short(data?.schedule.asOf || deviceToday())}` : undefined}>
    {!data && !loadError && <ActivityIndicator color={G.accent} style={{ marginTop: 32 }} />}
    {!!loadError && <View style={fs.banners}><Banner tone="red" title="Couldn't load the schedule." text={loadError} /></View>}
    {data && <>
      {!!data.blinded && <BlindedLine patientId={data.patient.id} blinded={data.blinded} onOpened={reload} />}
      <View style={{ flexDirection: "row", flexWrap: "wrap", columnGap: 8 }}>
        {onDetails && <Pressable accessibilityRole="button" testID="brief-details" onPress={onDetails} style={st.historyBtn}>
          <UserRound size={15} color={G.accent} /><Text style={st.eventBtnText}>Details</Text></Pressable>}
        {onHistory && <Pressable accessibilityRole="button" testID="brief-history" onPress={onHistory} style={st.historyBtn}>
          <History size={15} color={G.accent} /><Text style={st.eventBtnText}>History</Text></Pressable>}
      </View>
      {canEdit && <SeriousList patientId={data.patient.id} version={seriousAt} />}
      {data.latest && data.latest.version !== data.version && <View style={fs.banners}>
        <Banner tone="violet" {...newerVersion(data.version, data.latest)} />
      </View>}
      {!!error && !eventOpen && !failed && !showEntered && <View style={fs.banners}><Banner tone="red" title="Not saved." text={error} /></View>}
      {!!data.schedule.error && <View style={fs.banners}><Banner tone="red" title="The schedule could not be worked out." text={data.schedule.error} /></View>}
      {data.record.left && <View style={fs.banners} testID="brief-left">
        <Banner tone="red" title={`${LEAVING[data.record.left.how].name} on ${short(data.record.left.date)}.`} text={`${LEAVING[data.record.left.how].about}.`} />
        {canEdit && <Pressable accessibilityRole="button" testID="brief-left-undo" disabled={saving} hitSlop={8} style={{ paddingVertical: 8 }}
          onPress={() => void save((r) => undoLeft(r, events.find((e) => e.id === r.left?.event)?.inputs ?? []))}>
          <Text style={st.eventBtnText}>Marked by mistake? Undo</Text></Pressable>}
      </View>}
      {!!sched?.completedOn && <View style={fs.banners} testID="brief-completed">
        <Banner tone="violet" title="Study completed." text={`The last visit took place on ${short(sched.completedOn)}.`} /></View>}
      {!!sched?.lastMissedOn && <View style={fs.banners} testID="brief-last-missed">
        <Banner tone="violet" title={`Last visit missed on ${short(sched.lastMissedOn)}.`} text="This patient is not counted as completed." /></View>}
      {data.schedule.ended && !sched?.completedOn && !(data.record.left && (!data.record.left.event || data.record.left.date === data.schedule.ended.date)) && <View style={fs.banners}><Banner tone="violet" title={`Participation ends on ${short(data.schedule.ended.date || "")}.`} text={plain(data.schedule.ended.why, 90).replace(/[.\s]*$/, ".") + (over ? " Nothing more is asked for this patient; answers already entered can still be changed." : "")} /></View>}

      {canGoOn && <View style={{ marginTop: 10 }}>
        <Pressable accessibilityRole="button" testID="brief-what-next" style={[st.btn, st.btnNext]}
          onPress={() => { setError(""); setFailed({ input: null, title: endTitle(null, `screening ${data.schedule.ended?.why ?? ""}`), day: (data.record.left?.date || data.schedule.ended?.date || deviceToday()).slice(0, 10), record: data.record }); }}>
          <Text style={[st.btnText, { color: G.accent }]}>{allowed!.open.length ? `The protocol allows: ${allowed!.open.map((e) => plain(e.name, 40)).join(", ")}` : "Say why the patient leaves"}</Text>
        </Pressable>
      </View>}
      {earlier.length > 0 && <View style={{ marginTop: 14, gap: 10 }}>{earlier.map(againCard)}</View>}

      {canEdit && !over && needed.length + pending.length > 0 && <View style={{ marginTop: 12, gap: 8 }} testID="brief-pending-dates">
        <Text style={st.recordTitle}>Still to enter</Text>
        {needed.map((n) => <View key={n.input.id} style={{ gap: 4 }} testID={`brief-needed-${n.input.id}`}>
          <Text style={fs.meta}>{`${n.visits} ${n.visits === 1 ? "visit has" : "visits have"} no date until this is entered.`}</Text>
          {card(n.input, false)}
        </View>)}
        {pending.map((p) => <View key={`${p.event}-${p.input.id}`} style={{ gap: 4 }} testID={`brief-pending-${p.input.id}`}>
          <Text style={fs.meta}>{`For the ${plain(p.eventName, 40).toLowerCase()} on ${short(p.eventDate)}. Visits that depend on it have no date until it is entered.`}</Text>
          <InputCard input={p.input} inset={false} saving={saving}
            onSave={(value, date) => saveCard((r) => addInput(r, p.input.id, value, date))} />
        </View>)}
      </View>}


      {saving && <ActivityIndicator color={G.accent} style={{ marginTop: 12 }} />}
      {laid && <BriefTimeline sections={laid.sections} after={afterRow}
        onPressRow={(row) => { if (row.visit && canEdit) { setOpen(open === row.key ? null : row.key); setChanging(null); const was = recordedAt(row); setVisitDay(was ? isoToDmy(was.date) : ""); } }} />}
      {!laid && !data.schedule.error && !o && <Text style={[f.hint, { marginTop: 16 }]}>This trial's brief outline is missing.</Text>}
      {(data.schedule.notes ?? []).length > 0 && <View style={{ marginTop: 18, gap: 6 }}>
        <Pressable accessibilityRole="button" onPress={() => setShowNotes((v) => !v)} hitSlop={8} testID="brief-notes-toggle">
          <Text style={[fs.bannerAction, { color: G.accent }]}>{showNotes ? "Hide notes"
            : `${(data.schedule.notes ?? []).length} note${(data.schedule.notes ?? []).length === 1 ? "" : "s"} on this schedule`}</Text>
        </Pressable>
        {showNotes && [...new Set((data.schedule.notes ?? []).map((n) => plainNote(n)))].map((n) => <Text key={n} style={f.hint}>{`• ${n}`}</Text>)}
      </View>}

      {canEdit && general.length > 0 && <View style={{ marginTop: 18 }}>
        <Pressable accessibilityRole="button" onPress={() => setShowOther((v) => !v)} hitSlop={8} testID="brief-other-toggle">
          <Text style={[fs.bannerAction, { color: G.accent }]}>{showOther ? "Hide other things to record" : over ? `Answers entered · ${general.length}` : `Other things to record · ${general.length}`}</Text>
        </Pressable>
        {showOther && general.map((i) => card(i, false))}
      </View>}

      {canEdit && <EnteredDates outline={o} result={sched && !data.schedule.error ? sched : null} record={data.record} saving={saving} error={error}
        onRemove={save} onOpen={(on) => { setShowEntered(on); setError(""); }}>{reason.card()}</EnteredDates>}
      {eventOpen && eventModal()}
      {serious && canEdit && <SeriousSheet patientId={data.patient.id} onClose={() => setSerious(false)} onSaved={() => { setSerious(false); setSeriousAt((n) => n + 1); }} />}
      {failed && o && canEdit && <NotEligibleSheet failed={failed} outline={o} name={data.patient.full_name || data.patient.subject_id || "Patient"} schedule={sched}
        saving={saving} error={error} onCancel={() => { setFailed(null); setError(""); }}
        onSave={(record) => void save(() => record).then((ok) => { if (ok) { setFailed(null); setOpen(null); } })}>{reason.card()}</NotEligibleSheet>}
      {!eventOpen && !showEntered && !failed && reason.card(true)}
      {leaving && canEdit && <VisitSheet onClose={() => setLeaving(null)} onSaved={() => { setLeaving(null); setOpen(null); reload(); }}
        target={{ patientId: data.patient.id, title: data.patient.full_name || data.patient.subject_id || "Patient", subtitle: data.patient.subject_id || "",
          visit: leaving.row.visit ?? undefined, n: leaving.row.n, leaving: leaving.how }} />}
    </>}
  </FlowScreen>;
}

const st = StyleSheet.create({
  eventBtn: { minHeight: 36, paddingHorizontal: 12, borderRadius: 999, borderWidth: 1, borderColor: G.line, backgroundColor: "#FFFFFF", justifyContent: "center" },
  historyBtn: { alignSelf: "flex-start", minHeight: 36, marginTop: 12, paddingHorizontal: 14, borderRadius: 999, borderWidth: 1, borderColor: G.line, backgroundColor: "#FFFFFF", flexDirection: "row", alignItems: "center", gap: 6 },
  eventBtnText: { color: G.accent, fontFamily: fonts.semibold, fontSize: 13 },
  visitEventBtn: { marginLeft: 70, marginBottom: 16, borderWidth: 1, borderStyle: "dashed", borderColor: "#F0C3B7", borderRadius: 12, padding: 12, gap: 4, backgroundColor: "#FFFFFF" },
  backdrop: { flex: 1, backgroundColor: "rgba(15, 27, 45, 0.45)" },
  sheet: { backgroundColor: "#FFFFFF", borderTopLeftRadius: 20, borderTopRightRadius: 20, paddingHorizontal: 20, paddingTop: 8, paddingBottom: 24, maxHeight: "88%", gap: 12 },
  handle: { alignSelf: "center", width: 40, height: 4, borderRadius: 2, backgroundColor: G.line, marginBottom: 4 },
  sheetHead: { flexDirection: "row", alignItems: "flex-start", gap: 12 },
  sheetTitle: { color: G.ink, fontFamily: fonts.semibold, fontSize: 18 },
  close: { width: 32, height: 32, borderRadius: 16, backgroundColor: G.selected, alignItems: "center", justifyContent: "center" },
  closeText: { color: G.ink, fontFamily: fonts.semibold, fontSize: 14 },
  option: { flexDirection: "row", alignItems: "center", gap: 10, borderWidth: 1, borderColor: G.line, borderRadius: 12, paddingVertical: 12, paddingHorizontal: 14, backgroundColor: "#FFFFFF" },
  optionName: { color: G.ink, fontFamily: fonts.semibold, fontSize: 15 },
  chevron: { color: G.muted, fontSize: 22, fontFamily: fonts.regular },
  record: { marginLeft: 70, marginBottom: 16, borderWidth: 1, borderColor: G.line, borderRadius: 12, padding: 14, gap: 10, backgroundColor: G.selected },
  why: { gap: 1, paddingLeft: 10, borderLeftWidth: 2, borderColor: G.line },
  whyText: { color: G.ink, fontFamily: fonts.regular, fontSize: 14, lineHeight: 19 },
  groupTitle: { color: G.muted, fontFamily: fonts.semibold, fontSize: 11, letterSpacing: 1.2, textTransform: "uppercase", marginTop: 4 },
  qTitle: { color: G.ink, fontFamily: fonts.semibold, fontSize: 14 },
  recordTitle: { color: G.ink, fontFamily: fonts.semibold, fontSize: 15 },
  btn: { flex: 1, minHeight: 44, borderRadius: 10, alignItems: "center", justifyContent: "center", paddingHorizontal: 16 },
  btnDone: { backgroundColor: G.accent },
  btnMissed: { borderWidth: 1, borderColor: G.redInk, backgroundColor: "#FFFFFF" },
  btnLeft: { flex: 0, alignItems: "flex-start", borderWidth: 1, borderColor: G.line, backgroundColor: "#FFFFFF", paddingVertical: 8 },
  btnNext: { flex: 0, borderWidth: 1, borderColor: G.accent, backgroundColor: "#FFFFFF", paddingVertical: 8 },
  again: { gap: 10, padding: 14, borderRadius: 12, borderWidth: 1, borderColor: G.line, backgroundColor: "#FFFFFF" },
  againOpen: { borderColor: G.amberLine, backgroundColor: "#FFFBF2" },
  btnAbout: { color: G.muted, fontFamily: fonts.regular, fontSize: 13 },
  ahead: { color: "#B42318", fontFamily: fonts.semibold, fontSize: 13, lineHeight: 18 },
  btnText: { color: "#FFFFFF", fontFamily: fonts.semibold, fontSize: 15 },
});
