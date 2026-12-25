// A protocol-brief patient for site staff, drawn as the "Visit schedule designs" patient timeline (TlDecision /
// TlInputs): "Next: <visit> on <date>", the timeline with done / next / overdue / waiting / cancelled visits, the
// questions asked at each visit as cards right after it (answered there), tap a visit to record it done or missed,
// and "+ Event" for something that happened. Every save goes to the server, which checks the record, keeps the one it
// replaces and returns the new schedule worked out by the trial's checked template.
import React, { useState } from "react";
import { ActivityIndicator, KeyboardAvoidingView, Modal, Platform, Pressable, ScrollView, StyleSheet, Text, View } from "react-native";
import { History } from "lucide-react-native";
import { fonts } from "@/src/theme/tokens";
import { FlowScreen, flowStyles as f } from "@/src/features/common/FlowScreen";
import { FOCUS as G } from "@/src/features/common/focus";
import { Banner, s as fs, SectionHead } from "@/src/features/common/forms";
import { deviceToday, type ProgramPatient } from "@/src/features/brief/recordApi";
import { DateField, ValueField } from "@/src/features/brief/RecordViews";
import { addInput, addVisit, answerText, dmyToIso, removeInput, removeVisit, short, type ProgramRecord } from "@/src/features/brief/record";
import { eventEntries } from "./visitUpdate";
import { BriefTimeline, CardGroup, InputCard } from "./BriefTimeline";
import { eventRows, eventsAtVisit, generalInputs, inputLabel, isEventDay, isoToDmy, neededDates, participationOver, patientSections, pendingEventDates, plain, shortDate, type BOutline, type BResult, type BRow } from "./timeline";

/** "Needed: consent_signed for V2" -> "Enter consent signed (for V2)"; other notes in plain words. */
const plainNote = (n: string) => {
  const m = /^Needed: (\w+) for (.+)$/.exec(n);
  return m ? `Enter ${m[1].replace(/_/g, " ")} (for ${m[2]})` : plain(n, 110);
};

export type BriefPatient = ProgramPatient & { brief?: BOutline | null };

export function BriefPatientView({ data, loadError, canEdit, onBack, onHistory, persist }: {
  data: BriefPatient | null; loadError: string; canEdit: boolean; onBack: () => void; onHistory?: () => void;
  persist: (record: ProgramRecord) => Promise<void>;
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
  const [showEntered, setShowEntered] = useState(false);
  const [showNotes, setShowNotes] = useState(false);
  const [showOther, setShowOther] = useState(false);

  const save = async (change: (r: ProgramRecord) => ProgramRecord) => {
    if (!data) return false;
    setSaving(true); setError("");
    try { await persist(change(data.record)); return true; }
    catch (e: any) {
      const detail = e?.response?.data?.detail;
      setError(typeof detail === "string" ? detail : detail?.message || "Couldn't save. Reload the patient and try again.");
      return false;
    } finally { setSaving(false); }
  };

  const o = data?.brief || null;
  const laid = o && data && !data.schedule.error ? patientSections(o, data.schedule as BResult) : null;
  const answered = (id: string) => {
    const e = data?.record.inputs[id];
    return e?.length ? answerText(e[e.length - 1].value, e[e.length - 1].date) : null;
  };
  // Once participation is over (e.g. answered "not eligible"), nothing new is asked: only answers already given stay,
  // so a wrong one can be changed, and no events or visits are offered.
  const over = !!data && !data.schedule.error && participationOver({ asOf: data.schedule.asOf || deviceToday(), ended: data.schedule.ended });
  const stillAsked = (inputs: BOutline["inputs"]) => (over ? inputs.filter((i) => answered(i.id)) : inputs);
  const card = (i: BOutline["inputs"][number], inset = true) => <InputCard key={i.id} input={i} inset={inset} saving={saving}
    answered={answered(i.id)} onSave={canEdit ? (value, date) => void save((r) => addInput(r, i.id, value, date)) : undefined} />;

  // What is already recorded for this visit occurrence, so the open visit shows it instead of an empty form.
  const recordedAt = (row: BRow) => (row.visit ? (data?.record.visits[row.visit] || []).find((x) => x.n === row.n) || null : null);

  const afterRow = (row: BRow) => {
    if (open !== row.key) return null;
    const cancelled = row.dot === "struck";
    const recording = canEdit && !!row.visit && !cancelled;
    const rowInputs = stillAsked(row.inputs);
    const dayIso = dmyToIso(visitDay);
    const recorded = recordedAt(row);
    return <View>
      {recording && <View style={st.record} testID={`brief-record-${row.key}`}>
        <Text style={st.recordTitle}>{`Record ${row.name}`}</Text>
        {recorded && <View style={[fs.row, { alignItems: "center" }]}>
          <Text style={[fs.meta, { flex: 1, color: recorded.status === "missed" ? G.redInk : G.accent, fontFamily: fonts.semibold }]}
            testID={`brief-recorded-${row.key}`}>
            {`${recorded.status === "missed" ? "Missed" : "Done"} on ${short(recorded.date)}`}</Text>
          <Pressable accessibilityRole="button" testID={`brief-visit-change-${row.key}`} hitSlop={8}
            onPress={() => { setChanging(changing === row.key ? null : row.key); setVisitDay(isoToDmy(recorded.date)); }}>
            <Text style={st.eventBtnText}>{changing === row.key ? "Cancel" : "Change"}</Text>
          </Pressable>
        </View>}
        {/* Once recorded, the date and buttons are hidden until the site asks to change them. */}
        {(!recorded || changing === row.key) && <>
          <DateField label="Date it took place (or was missed)" value={visitDay} onChange={setVisitDay} testID="brief-visit-date" />
          <View style={fs.row}>
            {(["done", "missed"] as const).map((status) => <Pressable key={status} accessibilityRole="button" disabled={!dayIso || saving}
              testID={`brief-visit-${status}`} style={[st.btn, status === "done" ? st.btnDone : st.btnMissed, (!dayIso || saving) && { opacity: 0.4 }]}
              onPress={async () => { if (dayIso && row.visit && await save((r) => addVisit(r, row.visit!, dayIso, status, row.n))) { setVisitDay(isoToDmy(dayIso)); setChanging(null); } }}>
              <Text style={[st.btnText, status === "missed" && { color: G.redInk }]}>{status === "done" ? "Done" : "Missed"}</Text>
            </Pressable>)}
          </View>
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

  const next = laid?.next;
  const heading = !data ? (loadError ? "Couldn't open this patient" : "Loading the schedule")
    : next ? `Next: ${next.name} on ${next.day} ${next.mon}` : data.schedule.ended?.date ? `Ended on ${shortDate(data.schedule.ended.date)}`
    : data.patient.full_name || data.patient.subject_id || "Schedule";
  const sched = data?.schedule as BResult | undefined;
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
  const eventReady = !!eventId && !!eventIso;  // not every question applies to every case, so none is forced
  const saveEvent = async () => {
    if (!eventId || !eventIso) return;
    const ok = await save((r) => {
      return eventEntries(eventId, eventIso, eventQs, (id) => isEventDay(o!, eventId, id), eventAnswers, dmyToIso)
        .reduce((next, e) => addInput(next, e.id, e.value, e.date), r);
    });
    if (ok) closeEvent();
  };

  function closeEvent() { setEventAt(null); setEventRow(null); setEventId(""); setEventDay(""); setEventAnswers({}); }
  // Opened from a visit: the day defaults to that visit's date and the events the protocol ties to it come first.
  function openEvent(row: BRow | null) {
    setEventAt(row ? row.key : "top"); setEventRow(row); setEventId(""); setEventAnswers({});
    setEventDay(row ? (dmyToIso(visitDay) ? visitDay : isoToDmy(row.iso)) : "");
  }

  // "Something happened": a bottom pop-up in two steps - pick what happened, then the day and that event's own questions.
  function eventModal() {
    const row = eventRow;
    const at = row && o ? eventsAtVisit(o, row) : null;
    const sections: [string, string[]][] = (at
      ? [["For this visit in the protocol", at.here] as [string, string[]], ...groups.map(([t, ids]) => [t, ids.filter((id) => at.other.includes(id))] as [string, string[]])]
      : groups).filter(([, ids]) => ids.length > 0);
    const effect = (id: string) => plain((events.find((e) => e.id === id)?.effects ?? [])[0]?.effect, 110);
    return <Modal visible transparent animationType="slide" onRequestClose={closeEvent}>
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
            <Pressable accessibilityRole="button" disabled={!eventReady || saving} testID="brief-event-save"
              onPress={() => void saveEvent()} style={[st.btn, st.btnDone, { flex: 0 }, (!eventReady || saving) && { opacity: 0.4 }]}>
              {saving ? <ActivityIndicator color="#FFFFFF" /> : <Text style={st.btnText}>Save</Text>}
            </Pressable>
          </View>}
        </View>
      </KeyboardAvoidingView>
    </Modal>;
  }

  return <FlowScreen title={data?.patient.subject_id || "Patient"} onBack={onBack}
    right={canEdit && !over && events.length ? <Pressable accessibilityRole="button" testID="brief-add-event" onPress={() => (eventAt === "top" ? closeEvent() : openEvent(null))} style={st.eventBtn}>
      <Text style={st.eventBtnText}>+ Event</Text></Pressable> : undefined}
    eyebrow={data ? `${data.patient.full_name || data.patient.subject_id || ""} · Visit schedule` : "Visit schedule"}
    heading={heading}
    sub={laid ? `${laid.done} of ${laid.total} visits done · schedule as of ${short(data?.schedule.asOf || deviceToday())}` : undefined}>
    {!data && !loadError && <ActivityIndicator color={G.accent} style={{ marginTop: 32 }} />}
    {!!loadError && <View style={fs.banners}><Banner tone="red" title="Couldn't load the schedule." text={loadError} /></View>}
    {data && <>
      {onHistory && <Pressable accessibilityRole="button" testID="brief-history" onPress={onHistory} style={st.historyBtn}>
        <History size={15} color={G.accent} /><Text style={st.eventBtnText}>History</Text></Pressable>}
      {data.latest && data.latest.version !== data.version && <View style={fs.banners}>
        <Banner tone="violet" title={`This patient follows version ${data.version}.`}
          text={`Version ${data.latest.version} of the protocol brief is ${data.latest.status}. Patients stay on the version they were enrolled on.`} />
      </View>}
      {!!error && <View style={fs.banners}><Banner tone="red" title="Not saved." text={error} /></View>}
      {!!data.schedule.error && <View style={fs.banners}><Banner tone="red" title="The schedule could not be worked out." text={data.schedule.error} /></View>}
      {data.schedule.ended && <View style={fs.banners}><Banner tone="violet" title={`Participation ends on ${short(data.schedule.ended.date || "")}.`} text={plain(data.schedule.ended.why, 90) + (over ? " Nothing more is asked for this patient; answers already entered can still be changed." : "")} /></View>}

      {canEdit && !over && needed.length + pending.length > 0 && <View style={{ marginTop: 12, gap: 8 }} testID="brief-pending-dates">
        <Text style={st.recordTitle}>Still to enter</Text>
        {needed.map((n) => <View key={n.input.id} style={{ gap: 4 }} testID={`brief-needed-${n.input.id}`}>
          <Text style={fs.meta}>{`${n.visits} ${n.visits === 1 ? "visit has" : "visits have"} no date until this is entered.`}</Text>
          {card(n.input, false)}
        </View>)}
        {pending.map((p) => <View key={`${p.event}-${p.input.id}`} style={{ gap: 4 }} testID={`brief-pending-${p.input.id}`}>
          <Text style={fs.meta}>{`For the ${plain(p.eventName, 40).toLowerCase()} on ${short(p.eventDate)}. Visits that depend on it have no date until it is entered.`}</Text>
          <InputCard input={p.input} inset={false} saving={saving}
            onSave={(value, date) => void save((r) => addInput(r, p.input.id, value, date))} />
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

      {canEdit && <>
        <Pressable accessibilityRole="button" onPress={() => setShowEntered((v) => !v)} hitSlop={8} style={{ marginTop: 20 }}>
          <Text style={[fs.bannerAction, { color: G.accent }]}>{showEntered ? "Hide what has been entered" : "Show what has been entered"}</Text>
        </Pressable>
        {showEntered && <View style={{ marginTop: 8 }}>
          {Object.entries(data.record.visits).flatMap(([vid, occ]) => occ.map((x) => <View key={`${vid}#${x.n}`} style={fs.line}>
            <Text style={fs.lineLabel}>{`${vid}${x.n > 1 ? ` (${x.n})` : ""}: ${x.status} on ${short(x.date)}`}</Text>
            <Pressable accessibilityRole="button" disabled={saving} onPress={() => void save((r) => removeVisit(r, vid, x.n))} hitSlop={8}>
              <Text style={[fs.bannerAction, { color: G.accent }]}>Remove</Text></Pressable>
          </View>))}
          {Object.entries(data.record.inputs).flatMap(([iid, entries]) => entries.map((e, i) => <View key={`${iid}.${i}`} style={fs.line}>
            <Text style={fs.lineLabel}>{`${o ? inputLabel({ id: iid } as any) : iid}: ${answerText(e.value, e.date)}`}</Text>
            <Pressable accessibilityRole="button" disabled={saving} onPress={() => void save((r) => removeInput(r, iid, i))} hitSlop={8}>
              <Text style={[fs.bannerAction, { color: G.accent }]}>Remove</Text></Pressable>
          </View>))}
          {!Object.keys(data.record.visits).length && !Object.keys(data.record.inputs).length && <Text style={f.hint}>Nothing entered yet.</Text>}
        </View>}
      </>}
      {eventAt !== null && canEdit && !over && eventModal()}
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
  groupTitle: { color: G.muted, fontFamily: fonts.semibold, fontSize: 11, letterSpacing: 1.2, textTransform: "uppercase", marginTop: 4 },
  qTitle: { color: G.ink, fontFamily: fonts.semibold, fontSize: 14 },
  recordTitle: { color: G.ink, fontFamily: fonts.semibold, fontSize: 15 },
  btn: { flex: 1, minHeight: 44, borderRadius: 10, alignItems: "center", justifyContent: "center", paddingHorizontal: 16 },
  btnDone: { backgroundColor: G.accent },
  btnMissed: { borderWidth: 1, borderColor: G.redInk, backgroundColor: "#FFFFFF" },
  btnText: { color: "#FFFFFF", fontFamily: fonts.semibold, fontSize: 15 },
});
