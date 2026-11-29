// Dev preview of the flow map system (stage B).
// What you can do on this screen:
// - pick a map;
// - review its flowchart;
// - record a participant's events, answers, visit statuses and bookings, using forms built from the map's required
//   inputs;
// - see the schedule the backend follower computes.
// The participant record lives only in this screen's memory. Storing it for real trials is stage D, which needs
// approval.
import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { Text, TextInput, View } from "react-native";
import { useRouter } from "expo-router";
import { FlowScreen } from "../kit/FlowScreen";
import { checkMap, followRecord, getExampleMap, listExampleMaps } from "./api";
import { FlowchartView } from "./FlowmapReview";
import { AskForm, Banner, BookingForm, Chip, EntryForm, s, SectionHead, SiteSettingsForm, StepRecorder } from "./FlowmapForms";
import { QuestionsPanel } from "./FlowmapQuestions";
import { ScheduleView } from "./FlowmapSchedule";
import { addAnswer, addEntry, confirmRule, EMPTY_RECORD, isDate, questionRows, setBooking, setStepStatus,
  type Answers } from "./model";
import type { CheckResult, FlowMap, FlowRecord, FollowResult, SiteSettings } from "./types";

const ROLES = ["pi", "crc", "sponsor", "admin"];
type Tab = "review" | "questions" | "record" | "schedule";
const TAB_LABEL: Record<Tab, string> = { review: "Review", questions: "Questions", record: "Record", schedule: "Schedule" };

export default function FlowmapPreview() {
  const router = useRouter();
  const [examples, setExamples] = useState<{ id: string; title: string }[]>([]);
  const [mapId, setMapId] = useState<string | undefined>();
  const [map, setMap] = useState<FlowMap | undefined>();
  const [check, setCheck] = useState<CheckResult | undefined>();
  const [record, setRecord] = useState<FlowRecord>(EMPTY_RECORD);
  const [study, setStudy] = useState<FlowRecord>(EMPTY_RECORD);
  const [site, setSite] = useState<SiteSettings>({});
  const [asOf, setAsOf] = useState(new Date().toISOString().slice(0, 10));
  const [role, setRole] = useState("pi");
  const [tab, setTab] = useState<Tab>("review");
  const [result, setResult] = useState<FollowResult | undefined>();
  const [answers, setAnswers] = useState<Answers>({});
  const [askAbout, setAskAbout] = useState<string | undefined>();
  const [error, setError] = useState<string | undefined>();
  const counter = useRef(0);
  const nextId = useCallback(() => `e${Date.now().toString(36)}${(counter.current++).toString(36)}`, []);

  useEffect(() => {
    listExampleMaps().then(setExamples).catch((e) => setError(`The preview API is not available: ${e?.message ?? e}. `
      + "It runs only when the server sets FLOWMAP_PREVIEW=1."));
  }, []);

  useEffect(() => {
    if (!mapId) return;
    setRecord(EMPTY_RECORD); setStudy(EMPTY_RECORD); setResult(undefined); setAnswers({});
    getExampleMap(mapId).then(setMap).catch((e) => setError(String(e?.message ?? e)));
  }, [mapId]);

  useEffect(() => {
    if (!map) return;
    checkMap(map).then(setCheck).catch((e) => setError(String(e?.message ?? e)));
  }, [map]);

  useEffect(() => {
    if (!map || !isDate(asOf)) return;
    followRecord(map, record, asOf, site, { entries: study.entries }).then(setResult)
      .catch((e) => setError(String(e?.response?.data?.detail ?? e?.message ?? e)));
  }, [map, record, study, site, asOf]);

  const req = check?.requiredInputs;
  const occurrences = useMemo(() => result?.occurrences ?? [], [result]);

  const title = (map?.protocol as { title?: string } | undefined)?.title;
  return (
    <FlowScreen title="Flow map preview" onBack={router.canGoBack() ? () => router.back() : undefined}
      eyebrow="Development preview" heading={title ?? "Pick an example map"}
      sub="Nothing is saved. Every date is worked out by the server's follower from the drawn map.">
      {error ? <View style={s.banners}><Banner tone="red" title="Something went wrong." text={error} /></View> : null}
      <View style={[s.row, { marginTop: 20 }]}>
        {examples.map((e) => <Chip key={e.id} label={e.title} on={mapId === e.id} onPress={() => setMapId(e.id)} />)}
      </View>
      {map && (
        <>
          <View style={[s.row, { marginTop: 16 }]}>
            {(["review", "questions", "record", "schedule"] as Tab[]).map((t) => {
              const open = t === "questions" ? questionRows(map, answers, result).filter((q) => !q.answer).length : 0;
              return <Chip key={t} label={open ? `${TAB_LABEL[t]} · ${open}` : TAB_LABEL[t]} on={tab === t} onPress={() => setTab(t)} testID={`tab-${t}`} />;
            })}
          </View>
          {tab === "review" && check && <FlowchartView graph={check.graph} problems={check.problems} />}
          {tab === "questions" && check && (
            <QuestionsPanel map={map} graph={check.graph} result={result} answers={answers} role={role} today={asOf}
                            about={askAbout} onAnswers={setAnswers} onMap={setMap} />
          )}
          {tab === "record" && req && (
            <View>
              <SectionHead title="Who is recording" right="for answering asks" />
              <View style={[s.row, { marginTop: 10 }]}>{ROLES.map((r) => <Chip key={r} label={r.toUpperCase()} on={role === r} onPress={() => setRole(r)} />)}</View>
              <SiteSettingsForm needed={req.siteSettings} value={site} onChange={setSite} />
              {req.inputs.length > 0 && <SectionHead title="What happened" right="events and values" />}
              {req.inputs.map((i) => <EntryForm key={i.id} spec={i} nextId={nextId}
                                                onSave={(e) => setRecord((r) => addEntry(r, e))} />)}
              {req.studyInputs.length > 0 && <SectionHead title="Study-level events" right="all participants" />}
              {req.studyInputs.map((i) => <EntryForm key={i.id} spec={i} nextId={nextId}
                                                     onSave={(e) => setStudy((r) => addEntry(r, e))} />)}
              {req.asks.length > 0 && <SectionHead title="Decisions" right="by the roles the protocol names" />}
              {req.asks.map((a) => <AskForm key={a.id} ask={a} role={role} today={asOf}
                                            onSave={(ans) => setRecord((r) => addAnswer(r, ans))} />)}
              {req.stepRecording.length > 0 && <SectionHead title="Visits, doses and tasks" right="status and actual date" />}
              {req.stepRecording.map((st) => <StepRecorder key={st.step} step={st} occurrences={occurrences}
                                                           onSave={(k, status, d) => setRecord((r) => setStepStatus(r, k, status, d))} />)}
              <BookingForm occurrences={occurrences} onSave={(k, d) => setRecord((r) => setBooking(r, k, d))} />
              <SectionHead title="Recorded so far" right={`${record.entries.length + record.steps.length} entries`} />
              <View style={{ gap: 4, marginTop: 8 }}>
                {record.entries.map((e) => <Text key={e.id} style={s.meta}>{e.input}: {Object.entries(e.dates).map(([k, v]) => `${k} ${v}`).join(", ")}
                  {Object.keys(e.fields).length ? ` · ${Object.entries(e.fields).map(([k, v]) => `${k} ${String(v)}`).join(", ")}` : ""}</Text>)}
                {record.steps.map((x) => <Text key={x.key} style={s.meta}>{x.key}: {x.status.replace("_", " ")} {x.date ?? ""}</Text>)}
              </View>
            </View>
          )}
          {tab === "schedule" && (
            <View>
              <View style={[s.field, { marginTop: 20 }]}>
                <Text style={s.label}>Schedule as of</Text>
                <TextInput style={s.input} value={asOf} onChangeText={setAsOf} autoCapitalize="none" accessibilityLabel="Schedule as of" />
              </View>
              {result && <ScheduleView result={result} graph={check?.graph} onConfirm={(id) => setMap((m) => (m ? confirmRule(m, id) : m))}
                onAsk={(o) => { setAskAbout(o.step); setTab("questions"); }} onOpenQuestions={() => setTab("questions")} />}
            </View>
          )}
        </>
      )}
    </FlowScreen>
  );
}
