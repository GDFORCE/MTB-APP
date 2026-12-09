// A schedule-program patient for site staff: the schedule the trial's program worked out on the server, and the forms
// that enter what happened (visits done or missed, dates, decisions, answers, values). Every save goes to the server,
// which checks the record against the trial's rule book, keeps the record it replaces, and returns the new schedule.
import React, { useState } from "react";
import { ActivityIndicator, Pressable, Text, View } from "react-native";
import { FlowScreen, flowStyles as f } from "../kit/FlowScreen";
import { FOCUS as G } from "../kit/focus";
import { Banner, Chip, s, SectionHead } from "../flowmap/FlowmapForms";
import { deviceToday, type ProgramPatient } from "./api";
import { addInput, addVisit, dmyToIso, removeInput, removeVisit, scheduleRows, short, type ProgramRecord } from "./model";
import { DateField, InputForm, ScheduleList } from "./ProgramViews";

type Tab = "schedule" | "record";

export function ProgramPatientView({ data, loadError, canEdit, onBack, persist, engineLabel = "Schedule program" }: {
  data: ProgramPatient | null; loadError: string; canEdit: boolean; onBack: () => void; engineLabel?: string;
  persist: (record: ProgramRecord) => Promise<void>;
}) {
  const [tab, setTab] = useState<Tab>("schedule");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");

  const save = async (change: (r: ProgramRecord) => ProgramRecord) => {
    if (!data) return;
    setSaving(true); setError("");
    try { await persist(change(data.record)); }
    catch (e: any) {
      const detail = e?.response?.data?.detail;
      setError(typeof detail === "string" ? detail : detail?.message || "Couldn't save. Reload the patient and try again.");
    } finally { setSaving(false); }
  };

  const tabs: [Tab, string][] = [["schedule", "Schedule"], ...(canEdit ? [["record", "Record"] as [Tab, string]] : [])];
  return <FlowScreen title={data?.patient.subject_id || "Patient"} onBack={onBack}
    eyebrow={data ? `${engineLabel} · version ${data.version}` : engineLabel}
    heading={data?.patient.full_name || data?.patient.subject_id || (loadError ? "Couldn't open this patient" : "Loading the schedule")}
    sub={data ? `Worked out for ${short(data.schedule.asOf || deviceToday())} by the trial's ${engineLabel === "Schedule program"
      ? "approved schedule program" : "schedule template"}.` : undefined}>
    {!data && !loadError && <ActivityIndicator color={G.accent} style={{ marginTop: 32 }} />}
    {!!loadError && <View style={s.banners}><Banner tone="red" title="Couldn't load the schedule." text={loadError} /></View>}
    {data && <>
      {data.latest && data.latest.version !== data.version && <View style={s.banners}>
        <Banner tone="violet" title={`This patient follows version ${data.version}.`}
          text={`Version ${data.latest.version} of the ${engineLabel.toLowerCase()} is ${data.latest.status}. Patients stay on the version they were enrolled on.`} />
      </View>}
      {!!error && <View style={s.banners}><Banner tone="red" title="Not saved." text={error} /></View>}
      <View style={[f.chips, { marginTop: 18 }]}>
        {tabs.map(([key, label]) => <Pressable key={key} testID={`program-patient-tab-${key}`} accessibilityRole="tab"
          accessibilityState={{ selected: tab === key }} onPress={() => setTab(key)} style={[f.chip, tab === key && f.chipOn]}>
          <Text style={[f.chipText, tab === key && f.chipTextOn]}>{label}</Text>
        </Pressable>)}
        {saving && <ActivityIndicator color={G.accent} />}
      </View>
      {tab === "schedule" && <ScheduleList result={data.schedule} />}
      {tab === "record" && canEdit && <RecordTab data={data} saving={saving} save={save} />}
    </>}
  </FlowScreen>;
}

function RecordTab({ data, saving, save }: {
  data: ProgramPatient; saving: boolean; save: (change: (r: ProgramRecord) => ProgramRecord) => Promise<void>;
}) {
  const visits = data.enrolment?.visits ?? [];
  const inputs = data.enrolment?.inputs ?? [];
  const names: Record<string, string> = Object.fromEntries([...visits, ...inputs].map((x) => [x.id, x.name || x.id]));
  // The visits the schedule expects next come first: they are the ones usually recorded.
  const due = scheduleRows(data.schedule).filter((e) => e.status === "planned" || e.status === "waiting").map((e) => e.visit);
  const order = [...new Set([...due, ...visits.map((v) => v.id)])];
  const [visit, setVisit] = useState<string>("");
  const [day, setDay] = useState("");
  const [status, setStatus] = useState<"done" | "missed">("done");
  const dayIso = dmyToIso(day);
  const record = data.record;

  return <View>
    <SectionHead title="A visit took place" right="or was missed" />
    <View style={s.card}>
      <Text style={s.label}>Which visit</Text>
      <View style={s.row}>{order.slice(0, 30).map((id) => <Chip key={id} label={names[id] || id} on={visit === id}
        onPress={() => setVisit(id)} testID={`program-visit-${id}`} />)}</View>
      <View style={s.row}>
        <Chip label="Done" on={status === "done"} onPress={() => setStatus("done")} />
        <Chip label="Missed" on={status === "missed"} onPress={() => setStatus("missed")} />
      </View>
      <DateField label="Date" value={day} onChange={setDay} testID="program-visit-date" />
      <Pressable accessibilityRole="button" disabled={!visit || !dayIso || saving} testID="program-visit-save"
        onPress={() => { if (visit && dayIso) void save((r) => addVisit(r, visit, dayIso, status)).then(() => setDay("")); }}
        style={[s.button, (!visit || !dayIso || saving) && { opacity: 0.4 }]}>
        <Text style={s.buttonText}>Save visit</Text>
      </Pressable>
    </View>

    <SectionHead title="Something happened" right="a date, a decision, an answer" />
    {inputs.map((spec) => <InputForm key={spec.id} spec={spec} saving={saving}
      onSave={(value, date) => void save((r) => addInput(r, spec.id, value, date))} />)}

    <SectionHead title="Entered so far" right="a removal keeps the earlier record on the server" />
    {Object.entries(record.visits).flatMap(([vid, occ]) => occ.map((o) => <View key={`${vid}#${o.n}`} style={s.line}>
      <Text style={s.lineLabel}>{`${names[vid] || vid}${o.n > 1 ? ` (${o.n})` : ""}: ${o.status} on ${short(o.date)}`}</Text>
      <Pressable accessibilityRole="button" disabled={saving} onPress={() => void save((r) => removeVisit(r, vid, o.n))} hitSlop={8}>
        <Text style={[s.bannerAction, { color: G.accent }]}>Remove</Text>
      </Pressable>
    </View>))}
    {Object.entries(record.inputs).flatMap(([iid, entries]) => entries.map((e, i) => <View key={`${iid}.${i}`} style={s.line}>
      <Text style={s.lineLabel}>{`${names[iid] || iid}: ${String(e.value)} (${short(e.date)})`}</Text>
      <Pressable accessibilityRole="button" disabled={saving} onPress={() => void save((r) => removeInput(r, iid, i))} hitSlop={8}>
        <Text style={[s.bannerAction, { color: G.accent }]}>Remove</Text>
      </Pressable>
    </View>))}
    {!Object.keys(record.visits).length && !Object.keys(record.inputs).length && <Text style={f.hint}>Nothing entered yet.</Text>}
  </View>;
}
