// A flow-map patient for site staff: the schedule the server's follower worked out, and the forms that record what
// happened (events and values, decisions, visit statuses, bookings, site settings). Every save goes to the server,
// which checks it against the trial's approved map and returns the recomputed schedule. Nothing is worked out here.
import React, { useCallback, useMemo, useRef, useState } from "react";
import { ActivityIndicator, Pressable, Text, TextInput, View } from "react-native";
import { FlowScreen, flowStyles as f } from "../kit/FlowScreen";
import { FOCUS as G } from "../kit/focus";
import { AskForm, Banner, BookingForm, Chip, EntryForm, s, SectionHead, SiteSettingsForm, StepRecorder } from "./FlowmapForms";
import { ScheduleView } from "./FlowmapSchedule";
import { addAnswer, addEntry, correctEntry, setBooking, setStepStatus } from "./model";
import { deviceToday, type FlowmapPatientRecord } from "./patients";
import { namesOf, plain, short } from "./timeline";
import type { Entry, FlowRecord, Occurrence, SiteSettings } from "./types";

type Tab = "schedule" | "record" | "questions";

export function FlowmapPatientView({ data, loadError, canEdit, role, onBack, persist, confirmRule }: {
  data: FlowmapPatientRecord | null; loadError: string; canEdit: boolean; role: string; onBack: () => void;
  persist: (record: FlowRecord, site: SiteSettings) => Promise<void>; confirmRule: (id: string) => Promise<void>;
}) {
  const [tab, setTab] = useState<Tab>("schedule");
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [about, setAbout] = useState<string | undefined>();
  const counter = useRef(0);
  const nextId = useCallback(() => `e${Date.now().toString(36)}${(counter.current++).toString(36)}`, []);
  const names = useMemo(() => namesOf(data?.graph), [data?.graph]);

  const save = async (change: (r: FlowRecord) => FlowRecord, site?: SiteSettings) => {
    if (!data) return;
    setSaving(true); setError("");
    try { await persist(change(data.record), site ?? data.site); }
    catch (e: any) {
      const detail = e?.response?.data?.detail;
      setError(typeof detail === "string" ? detail : detail?.message || "Couldn't save. Reload the patient and try again.");
    } finally { setSaving(false); }
  };

  const title = data?.patient.subject_id || "Patient";
  const req = data?.requiredInputs;
  const occurrences: Occurrence[] = data?.schedule.occurrences ?? [];
  const affecting = (data?.schedule.reviewerQuestions ?? []).filter((q) => q.affectsThisSchedule);
  const clarifications = data?.schedule.clarifications ?? [];
  const openQuestions = affecting.filter((q) => !((data?.map.questions ?? []) as any[]).find((x) => x.id === q.id)?.answer?.text);
  const tabs: [Tab, string][] = [["schedule", "Schedule"], ...(canEdit ? [["record", "Record"] as [Tab, string]] : []),
    ["questions", `Questions${openQuestions.length + clarifications.length ? ` · ${openQuestions.length + clarifications.length}` : ""}`]];

  return <FlowScreen title={title} onBack={onBack}
    eyebrow={data ? `Flow map · version ${data.version}` : "Flow map"}
    heading={data?.patient.full_name || (loadError ? "Couldn't open this patient" : "Loading the schedule")}
    sub={data ? `Worked out for ${short(data.schedule.asOf || deviceToday())} from the trial's approved flow map.` : undefined}>
    {!data && !loadError && <ActivityIndicator color={G.accent} style={{ marginTop: 32 }} />}
    {!!loadError && <View style={s.banners}><Banner tone="red" title="Couldn't load the schedule." text={loadError} /></View>}
    {data && <>
      {data.latest && data.latest.version !== data.version && <View style={s.banners}>
        <Banner tone="violet" title={`This patient follows version ${data.version}.`}
          text={`Version ${data.latest.version} of the flow map is ${data.latest.status}. Patients stay on the version they were enrolled on.`} />
      </View>}
      {!!error && <View style={s.banners}><Banner tone="red" title="Not saved." text={error} /></View>}
      <View style={[f.chips, { marginTop: 18 }]}>
        {tabs.map(([key, label]) => <Pressable key={key} testID={`flowmap-patient-tab-${key}`} accessibilityRole="tab"
          accessibilityState={{ selected: tab === key }} onPress={() => setTab(key)} style={[f.chip, tab === key && f.chipOn]}>
          <Text style={[f.chipText, tab === key && f.chipTextOn]}>{label}</Text>
        </Pressable>)}
        {saving && <ActivityIndicator color={G.accent} />}
      </View>

      {tab === "schedule" && <ScheduleView result={data.schedule} graph={data.graph}
        onConfirm={(id) => { void confirmRule(id).catch((e: any) => setError(e?.response?.data?.detail || "Couldn't confirm the rule.")); }}
        onAsk={(o) => { setAbout(o.step); setTab("questions"); }} onOpenQuestions={() => setTab("questions")} />}

      {tab === "record" && canEdit && req && <View>
        <SiteSettingsForm needed={req.siteSettings} value={data.site} onChange={(site) => void save((r) => r, site)} />
        {req.inputs.length > 0 && <SectionHead title="What happened" right="events and values" />}
        {req.inputs.map((i) => <EntryForm key={i.id} spec={i} nextId={nextId} onSave={(e) => void save((r) => addEntry(r, e))} />)}
        {req.asks.length > 0 && <SectionHead title="Decisions" right="by the roles the protocol names" />}
        {req.asks.map((a) => <AskForm key={a.id} ask={a} role={role} today={deviceToday()}
          onSave={(answer) => void save((r) => addAnswer(r, answer))} />)}
        {req.stepRecording.length > 0 && <SectionHead title="Visits, doses and tasks" right="status and actual date" />}
        {req.stepRecording.map((st) => <StepRecorder key={st.step} step={st} occurrences={occurrences}
          onSave={(key, status, date) => void save((r) => setStepStatus(r, key, status, date))} />)}
        <BookingForm occurrences={occurrences} onSave={(key, date) => void save((r) => setBooking(r, key, date))} />
        <Corrections data={data} nextId={nextId} names={names} onSave={(original, entry, reason) => void save((r) => correctEntry(r, original, entry, reason))} />
      </View>}

      {tab === "questions" && <View>
        <SectionHead title="Doubts about this schedule" right={about ? `about ${names.label[about] ?? about}` : undefined} />
        {!affecting.length && !clarifications.length && <Text style={[s.meta, { marginTop: 8 }]}>Nothing in this patient&apos;s schedule waits for an answer.</Text>}
        {affecting.map((q) => {
          const answer = ((data.map.questions ?? []) as any[]).find((x) => x.id === q.id)?.answer;
          return <View key={q.id} style={s.card}>
            <Text style={s.title}>{q.id}: {q.text}</Text>
            <Text style={s.meta}>{answer?.text ? `Answered: “${answer.text}”` : "Not answered yet: answer it on the trial's flow map screen, then redraw and approve the map."}</Text>
          </View>;
        })}
        {clarifications.map((c) => <View key={c.about + c.reason} style={s.card}>
          <Text style={s.title}>{plain(c.question, names)}</Text>
          <Text style={s.meta}>{plain(c.reason, names)}{c.page ? ` · p. ${c.page}` : ""}</Text>
          {!!c.quote && <Text style={s.quote}>“{c.quote}”</Text>}
        </View>)}
      </View>}
    </>}
  </FlowScreen>;
}

/** A correction keeps the original: pick the entry, give the reason, record the right values. */
function Corrections({ data, nextId, names, onSave }: {
  data: FlowmapPatientRecord; nextId: () => string; names: ReturnType<typeof namesOf>;
  onSave: (original: string, entry: Entry, reason: string) => void;
}) {
  const replaced = new Set(data.record.entries.map((e) => e.supersedes).filter(Boolean));
  const live = data.record.entries.filter((e) => !replaced.has(e.id));
  const [pick, setPick] = useState<string | undefined>();
  const [reason, setReason] = useState("");
  const [error, setError] = useState("");
  if (!live.length) return null;
  const chosen = live.find((e) => e.id === pick);
  const spec = chosen && data.requiredInputs?.inputs.find((i) => i.id === chosen.input);
  return <View>
    <SectionHead title="Recorded so far" right={`${data.record.entries.length} entries · correct one if it is wrong`} />
    <View style={[s.row, { marginTop: 8 }]}>
      {live.map((e) => <Chip key={e.id} on={pick === e.id} onPress={() => setPick(pick === e.id ? undefined : e.id)}
        label={`${names.label[e.input] ?? e.input}: ${Object.values(e.dates).map((d) => short(d)).join(", ")}`} />)}
    </View>
    {chosen && spec && <View style={s.card}>
      <Text style={s.title}>Correct this entry</Text>
      <Text style={s.label}>Why it is being corrected</Text>
      <TextInput style={s.input} value={reason} onChangeText={setReason} placeholder="e.g. wrong date typed" />
      {!!error && <Text style={s.error}>{error}</Text>}
      <EntryForm spec={spec} nextId={nextId} onSave={(entry) => {
        if (!reason.trim()) { setError("Give the reason first."); return; }
        setError(""); onSave(chosen.id, entry, reason.trim()); setPick(undefined); setReason("");
      }} />
    </View>}
  </View>;
}
