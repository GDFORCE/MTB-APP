// A protocol-brief patient for site staff, drawn as the "Visit schedule designs" patient timeline (TlDecision /
// TlInputs): "Next: <visit> on <date>", the timeline with done / next / overdue / waiting / cancelled visits, the
// questions asked at each visit as cards right after it (answered there), tap a visit to record it done or missed,
// and "+ Event" for something that happened. Every save goes to the server, which checks the record, keeps the one it
// replaces and returns the new schedule worked out by the trial's checked template.
import React, { useState } from "react";
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from "react-native";
import { fonts } from "@/src/theme/tokens";
import { FlowScreen, flowStyles as f } from "@/src/features/common/FlowScreen";
import { FOCUS as G } from "@/src/features/common/focus";
import { Banner, Chip, s as fs, SectionHead } from "@/src/features/common/forms";
import { deviceToday, type ProgramPatient } from "@/src/features/brief/recordApi";
import { DateField, ValueField } from "@/src/features/brief/RecordViews";
import { addInput, addVisit, dmyToIso, removeInput, removeVisit, short, type ProgramRecord } from "@/src/features/brief/record";
import { BriefTimeline, CardGroup, InputCard, TONE } from "./BriefTimeline";
import { conditionGroups, eventRows, eventsAtVisit, generalInputs, inputLabel, isoToDmy, participationOver, patientSections, plain, shortDate, type BOutline, type BResult, type BRow } from "./timeline";

/** "Needed: consent_signed for V2" -> "Enter consent signed (for V2)"; other notes in plain words. */
const plainNote = (n: string) => {
  const m = /^Needed: (\w+) for (.+)$/.exec(n);
  return m ? `Enter ${m[1].replace(/_/g, " ")} (for ${m[2]})` : plain(n, 110);
};

export type BriefPatient = ProgramPatient & { brief?: BOutline | null };

export function BriefPatientView({ data, loadError, canEdit, onBack, persist }: {
  data: BriefPatient | null; loadError: string; canEdit: boolean; onBack: () => void;
  persist: (record: ProgramRecord) => Promise<void>;
}) {
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [open, setOpen] = useState<string | null>(null);         // the visit row being recorded
  const [visitDay, setVisitDay] = useState("");
  const [eventAt, setEventAt] = useState<string | null>(null);  // where the event form is open: "top" or a visit row key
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
    return e?.length ? `${String(e[e.length - 1].value)} (${short(e[e.length - 1].date)})` : null;
  };
  // Once participation is over (e.g. answered "not eligible"), nothing new is asked: only answers already given stay,
  // so a wrong one can be changed, and no events or visits are offered.
  const over = !!data && !data.schedule.error && participationOver({ asOf: data.schedule.asOf || deviceToday(), ended: data.schedule.ended });
  const stillAsked = (inputs: BOutline["inputs"]) => (over ? inputs.filter((i) => answered(i.id)) : inputs);
  const card = (i: BOutline["inputs"][number], inset = true) => <InputCard key={i.id} input={i} inset={inset} saving={saving}
    answered={answered(i.id)} onSave={canEdit ? (value, date) => void save((r) => addInput(r, i.id, value, date)) : undefined} />;

  // Every protocol rule that concerns the opened visit, grouped by its state for this patient.
  const rulesAt = (row: BRow) => {
    const groups = conditionGroups(row.conditions || []);
    if (!groups.length) return null;
    return <View style={st.rules} testID={`brief-rules-${row.key}`}>
      <Text style={st.recordTitle}>{`Protocol rules at ${row.name}`}</Text>
      {groups.map((g) => <View key={g.state} style={{ gap: 6 }}>
        <Text style={[st.groupTitle, { color: TONE[g.tone].fg }]}>{`${g.label} · ${g.items.length}`}</Text>
        {g.items.map((c) => <Text key={c.rule} style={f.hint} testID={`brief-rule-${row.key}-${c.rule}`}>
          {`${c.rule} ${plain(c.text, 160)}${c.note ? ` (${plain(c.note, 90)})` : ""}`}</Text>)}
      </View>)}
    </View>;
  };

  const afterRow = (row: BRow) => {
    if (open !== row.key) return null;
    const cancelled = row.dot === "struck";
    const recording = canEdit && !!row.visit && !cancelled;
    const rowInputs = stillAsked(row.inputs);
    const dayIso = dmyToIso(visitDay);
    return <View>
      {rulesAt(row)}
      {recording && <View style={st.record} testID={`brief-record-${row.key}`}>
        <Text style={st.recordTitle}>{`Record ${row.name}`}</Text>
        <DateField label="Date it took place (or was missed)" value={visitDay} onChange={setVisitDay} testID="brief-visit-date" />
        <View style={fs.row}>
          {(["done", "missed"] as const).map((status) => <Pressable key={status} accessibilityRole="button" disabled={!dayIso || saving}
            testID={`brief-visit-${status}`} style={[st.btn, status === "done" ? st.btnDone : st.btnMissed, (!dayIso || saving) && { opacity: 0.4 }]}
            onPress={async () => { if (dayIso && row.visit && await save((r) => addVisit(r, row.visit!, dayIso, status, row.n))) { setOpen(null); setVisitDay(""); } }}>
            <Text style={[st.btnText, status === "missed" && { color: G.redInk }]}>{status === "done" ? "Done" : "Missed"}</Text>
          </Pressable>)}
        </View>
      </View>}
      {recording && rowInputs.length > 0 && <CardGroup keyName={row.key}>{rowInputs.map((i) => card(i))}</CardGroup>}
      {recording && !over && events.length > 0 && (eventAt === row.key ? eventSheet(row)
        : <Pressable accessibilityRole="button" testID={`brief-visit-event-${row.key}`} onPress={() => openEvent(row)} style={st.visitEventBtn}>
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
  const general = o ? stillAsked(generalInputs(o, sched?.notAsked ?? [], sched?.askedAt ?? {})) : [];
  const events = o?.events ?? [];
  // The events grouped by what they do, so the list reads at a glance.
  const rows = o ? eventRows(o) : [];
  const groups: [string, string[]][] = [
    ["Ends the schedule", rows.filter((e) => e.tag.text === "Ends schedule").map((e) => e.id)],
    ["Adds or changes visits", rows.filter((e) => e.tag.text === "Adds visits" || e.tag.text === "Changes dates").map((e) => e.id)],
    ["Other", rows.filter((e) => e.tag.text === "Dates unchanged").map((e) => e.id)],
  ];
  const eventIso = dmyToIso(eventDay);
  // The event's own questions (a withdrawal's exit reason, an implant outcome): the schedule only changes once they are
  // answered, so they are asked here. Date questions take the event's day; ones answered before can be left as they are.
  const picked = events.find((e) => e.id === eventId);
  const specOf = (id: string) => o?.inputs.find((i) => i.id === id);
  const eventQs = (picked?.inputs ?? []).map(specOf).filter((i): i is BOutline["inputs"][number] => !!i);
  const asked = eventQs.filter((i) => i.type !== "date");
  const missing = asked.filter((i) => !(eventAnswers[i.id] ?? "").trim() && !data?.record.inputs[i.id]?.length);
  const eventReady = !!eventId && !!eventIso;  // not every question applies to every case, so none is forced
  const saveEvent = async () => {
    if (!eventId || !eventIso) return;
    const ok = await save((r) => {
      let next = addInput(r, eventId, eventIso, eventIso);
      for (const i of eventQs) {
        if (i.type === "date") next = addInput(next, i.id, eventIso, eventIso);
        else if ((eventAnswers[i.id] ?? "").trim()) next = addInput(next, i.id, i.type === "number" ? Number(eventAnswers[i.id]) : eventAnswers[i.id], eventIso);
      }
      return next;
    });
    if (ok) closeEvent();
  };

  function closeEvent() { setEventAt(null); setEventId(""); setEventDay(""); setEventAnswers({}); }
  // Opened from a visit: the day defaults to that visit's date and the events the protocol ties to it come first.
  function openEvent(row: BRow | null) {
    setEventAt(row ? row.key : "top"); setEventId(""); setEventAnswers({});
    setEventDay(row ? (dmyToIso(visitDay) ? visitDay : isoToDmy(row.iso)) : "");
  }

  function eventSheet(row: BRow | null) {
    const at = row && o ? eventsAtVisit(o, row) : null;
    const chips = (ids: string[]) => <View style={fs.row}>{events.filter((e) => ids.includes(e.id)).map((e) => <Chip key={e.id}
      label={plain(e.name, 40)} on={eventId === e.id} onPress={() => { setEventId(e.id); setEventAnswers({}); }} testID={`brief-event-pick-${e.id}`} />)}</View>;
    const sections: [string, string[]][] = at
      ? [["For this visit in the protocol", at.here], ...groups.map(([t, ids]) => [t, ids.filter((id) => at.other.includes(id))] as [string, string[]])]
      : groups;
    return <View style={[st.eventSheet, row && { marginLeft: 70, marginTop: 0, marginBottom: 16 }]} testID={row ? `brief-event-sheet-${row.key}` : "brief-event-sheet"}>
      <View style={[fs.row, { justifyContent: "space-between", alignItems: "center" }]}>
        <Text style={st.recordTitle}>{row ? `Something happened at ${row.name}` : "Something happened"}</Text>
        <Pressable accessibilityRole="button" onPress={closeEvent} hitSlop={8} testID="brief-event-cancel">
          <Text style={[fs.bannerAction, { color: G.accent }]}>Cancel</Text></Pressable>
      </View>
      {sections.map(([title, ids]) => ids.length > 0 && <View key={title} style={{ gap: 6 }}>
        <Text style={st.groupTitle}>{title}</Text>
        {chips(ids)}
      </View>)}
      {!!eventId && <Text style={fs.meta}>{plain((events.find((e) => e.id === eventId)?.effects ?? [])[0]?.effect, 120)}</Text>}
      <DateField label={row ? "The day it happened (the visit's date unless changed)" : "The day it happened"} value={eventDay} onChange={setEventDay} testID="brief-event-date" />
      {asked.map((i) => <View key={i.id} style={{ gap: 6 }} testID={`brief-event-q-${i.id}`}>
        <Text style={st.qTitle}>{inputLabel(i)}</Text>
        {!!answered(i.id) && <Text style={fs.meta}>{`Entered before: ${answered(i.id)}. Leave it, or change it here.`}</Text>}
        <ValueField spec={{ id: i.id, name: inputLabel(i), type: i.type === "bool" ? "yes_no" : i.type, choices: i.choices ?? null } as any}
          value={eventAnswers[i.id] ?? ""} onChange={(v) => setEventAnswers((a) => ({ ...a, [i.id]: v }))} />
      </View>)}
      {!!eventId && !!eventQs.filter((i) => i.type === "date").length && <Text style={fs.meta}>
        {`${eventQs.filter((i) => i.type === "date").map((i) => inputLabel(i)).join(", ")}: saved as the day it happened.`}</Text>}
      {!!eventId && !!eventIso && missing.length > 0 && <Text style={f.hint}>{`Not answered yet: ${missing.map((i) => inputLabel(i).toLowerCase()).join(", ")}. The schedule changes only once the answers it needs are in.`}</Text>}
      <Pressable accessibilityRole="button" disabled={!eventReady || saving} testID="brief-event-save"
        onPress={() => void saveEvent()}
        style={[st.btn, st.btnDone, { alignSelf: "stretch" }, (!eventReady || saving) && { opacity: 0.4 }]}>
        <Text style={st.btnText}>Save event</Text>
      </Pressable>
    </View>;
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
      {data.latest && data.latest.version !== data.version && <View style={fs.banners}>
        <Banner tone="violet" title={`This patient follows version ${data.version}.`}
          text={`Version ${data.latest.version} of the protocol brief is ${data.latest.status}. Patients stay on the version they were enrolled on.`} />
      </View>}
      {!!error && <View style={fs.banners}><Banner tone="red" title="Not saved." text={error} /></View>}
      {!!data.schedule.error && <View style={fs.banners}><Banner tone="red" title="The schedule could not be worked out." text={data.schedule.error} /></View>}
      {data.schedule.ended && <View style={fs.banners}><Banner tone="violet" title={`Participation ends on ${short(data.schedule.ended.date || "")}.`} text={plain(data.schedule.ended.why, 90) + (over ? " Nothing more is asked for this patient; answers already entered can still be changed." : "")} /></View>}

      {eventAt === "top" && canEdit && !over && eventSheet(null)}

      {saving && <ActivityIndicator color={G.accent} style={{ marginTop: 12 }} />}
      {laid && <BriefTimeline sections={laid.sections} after={afterRow}
        onPressRow={(row) => { if (row.visit && (canEdit || (row.conditions || []).length)) { setOpen(open === row.key ? null : row.key); setVisitDay(""); } }} />}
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
            <Text style={fs.lineLabel}>{`${o ? inputLabel({ id: iid } as any) : iid}: ${String(e.value)} (${short(e.date)})`}</Text>
            <Pressable accessibilityRole="button" disabled={saving} onPress={() => void save((r) => removeInput(r, iid, i))} hitSlop={8}>
              <Text style={[fs.bannerAction, { color: G.accent }]}>Remove</Text></Pressable>
          </View>))}
          {!Object.keys(data.record.visits).length && !Object.keys(data.record.inputs).length && <Text style={f.hint}>Nothing entered yet.</Text>}
        </View>}
      </>}
    </>}
  </FlowScreen>;
}

const st = StyleSheet.create({
  eventBtn: { minHeight: 36, paddingHorizontal: 12, borderRadius: 999, borderWidth: 1, borderColor: G.line, backgroundColor: "#FFFFFF", justifyContent: "center" },
  eventBtnText: { color: G.accent, fontFamily: fonts.semibold, fontSize: 13 },
  visitEventBtn: { marginLeft: 70, marginBottom: 16, borderWidth: 1, borderStyle: "dashed", borderColor: "#F0C3B7", borderRadius: 12, padding: 12, gap: 4, backgroundColor: "#FFFFFF" },
  eventSheet: { marginTop: 16, borderWidth: 1.5, borderColor: "#F0C3B7", backgroundColor: "#FFF8F6", borderRadius: 12, padding: 14, gap: 10 },
  rules: { marginLeft: 70, marginBottom: 12, borderWidth: 1, borderColor: G.line, borderRadius: 12, padding: 14, gap: 10, backgroundColor: "#FFFFFF" },
  record: { marginLeft: 70, marginBottom: 16, borderWidth: 1, borderColor: G.line, borderRadius: 12, padding: 14, gap: 10, backgroundColor: G.selected },
  groupTitle: { color: G.muted, fontFamily: fonts.semibold, fontSize: 11, letterSpacing: 1.2, textTransform: "uppercase", marginTop: 4 },
  qTitle: { color: G.ink, fontFamily: fonts.semibold, fontSize: 14 },
  recordTitle: { color: G.ink, fontFamily: fonts.semibold, fontSize: 15 },
  btn: { flex: 1, minHeight: 44, borderRadius: 10, alignItems: "center", justifyContent: "center", paddingHorizontal: 16 },
  btnDone: { backgroundColor: G.accent },
  btnMissed: { borderWidth: 1, borderColor: G.redInk, backgroundColor: "#FFFFFF" },
  btnText: { color: "#FFFFFF", fontFamily: fonts.semibold, fontSize: 15 },
});
