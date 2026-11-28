// A trial's saved flow map (GET /trials/{id}/flowmap): the flowchart, every question with its answer, and the study-
// level events. A draft can be finished here: answer the questions, redraw the map with them (only the correction
// calls are new), save it again, and approve it once nothing blocks it. Patients can be enrolled only on an approved
// map. Patients already enrolled stay on the version they were enrolled on.
import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ActivityIndicator, Pressable, Text, View } from "react-native";
import { useLocalSearchParams, useRouter } from "expo-router";
import { useAuth } from "@/src/auth/AuthContext";
import { FlowButton, FlowScreen, flowStyles as f } from "@/src/features/kit/FlowScreen";
import { FOCUS as G } from "@/src/features/kit/focus";
import type { KitStage } from "@/src/features/kit/api";
import { FlowchartView } from "@/src/features/flowmap/FlowmapReview";
import { QuestionsPanel } from "@/src/features/flowmap/FlowmapQuestions";
import { Banner, EntryForm, s, SectionHead } from "@/src/features/flowmap/FlowmapForms";
import { addEntry, raisedSince, unapplied, type Answers } from "@/src/features/flowmap/model";
import {
  approveTrialFlowmap, deviceToday, errorText, getStudyRecord, redrawTrialFlowmap, saveStudyRecord,
} from "@/src/features/flowmap/patients";
import { short } from "@/src/features/flowmap/timeline";
import type { FlowMap, InputSpec } from "@/src/features/flowmap/types";
import { getTrialFlowmap, saveTrialFlowmap, waitForFlowmapJob, type FlowmapAnalysis, type SavedFlowmap } from "@/src/features/flowmap/upload";

type Tab = "flowchart" | "questions" | "study";
type Study = { record: { entries: any[] }; revision: number; studyInputs: InputSpec[] };

export default function FlowmapReviewScreen() {
  const router = useRouter();
  const { user } = useAuth();
  const { id, trialName } = useLocalSearchParams<{ id: string; trialName?: string }>();
  const trialId = String(id);
  const canEdit = ["sponsor", "cro", "pi"].includes(user?.role || "");
  const [saved, setSaved] = useState<SavedFlowmap | null>(null);
  const [map, setMap] = useState<FlowMap | null>(null);
  const [answers, setAnswers] = useState<Answers>({});
  const [drawn, setDrawn] = useState<FlowmapAnalysis | null>(null);
  const [stages, setStages] = useState<KitStage[] | null>(null);
  const [study, setStudy] = useState<Study | null>(null);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [loadError, setLoadError] = useState("");
  const [tab, setTab] = useState<Tab>("flowchart");
  const counter = useRef(0);

  const load = useCallback(() => {
    setLoadError("");
    getTrialFlowmap(trialId).then((doc) => { setSaved(doc); setMap(doc.map); setAnswers(doc.answers || {}); setDrawn(null); })
      .catch((e: any) => setLoadError(errorText(e, "Could not load this trial's flow map.")));
    getStudyRecord(trialId).then(setStudy).catch(() => setStudy(null));
  }, [trialId]);
  useEffect(load, [load]);

  // What the review shows: the redrawn map once there is one, else the saved map with any questions raised here.
  const shownMap = drawn ? drawn.map : map;
  const check = drawn ? drawn.check : saved?.check;
  const questions = ((shownMap?.questions ?? []) as any[]);
  const open = questions.filter((q) => !(answers[q.id]?.text || q.answer?.text)).length;
  // Answers the drawing stage has not applied yet: only questions the AI drew (not ones raised on this screen).
  const toApply = useMemo(() => {
    if (!saved) return {};
    const drawnOnly = { ...saved.map, questions: ((saved.map.questions ?? []) as any[]).filter((q) => !q.raisedBy) };
    return unapplied(drawnOnly, answers);
  }, [saved, answers]);
  const toApplyCount = Object.keys(toApply).length;

  const redraw = async () => {
    if (!saved) return;
    setBusy(true); setError(""); setStages(null);
    try {
      const drawnIds = new Set(((saved.map.questions ?? []) as any[]).filter((q) => !q.raisedBy).map((q) => q.id));
      const started = await redrawTrialFlowmap(trialId, Object.fromEntries(Object.entries(answers).filter(([qid]) => drawnIds.has(qid))));
      setStages(started.stages);
      setDrawn(await waitForFlowmapJob(started.job_id, (job) => setStages(job.stages)));
      setTab("flowchart");
    } catch (e: any) {
      setError(errorText(e, e?.message || "The map could not be redrawn."));
    } finally { setBusy(false); }
  };

  const saveDrawn = async (approve: boolean) => {
    if (!saved || !drawn || !map) return;
    setBusy(true); setError("");
    try {
      await saveTrialFlowmap(trialId, { fileSha256: drawn.fileSha256, action: approve ? "approve" : "draft", answers,
        raisedQuestions: raisedSince(drawn.map, map), expectedVersion: saved.version });
      load();
    } catch (e: any) {
      setError(errorText(e, "The flow map could not be saved."));
    } finally { setBusy(false); }
  };

  const approve = async () => {
    if (!saved) return;
    setBusy(true); setError("");
    try { await approveTrialFlowmap(trialId, saved.version); load(); }
    catch (e: any) { setError(errorText(e, "The flow map could not be approved.")); }
    finally { setBusy(false); }
  };

  const recordStudy = async (entry: any) => {
    if (!study) return;
    setBusy(true); setError("");
    try { setStudy({ ...study, ...(await saveStudyRecord(trialId, addEntry({ entries: study.record.entries, steps: [], answers: [], bookings: [] }, entry), study.revision)) }); }
    catch (e: any) { setError(errorText(e, "The study event could not be saved.")); }
    finally { setBusy(false); }
  };

  const blocking = check?.blocking ?? 0;
  const tabs: [Tab, string][] = [["flowchart", "Flowchart"], ["questions", `Questions · ${questions.length}`],
    ...(study?.studyInputs.length ? [["study", "Study events"] as [Tab, string]] : [])];

  return <FlowScreen title={trialName || "Flow map"} onBack={() => router.back()}
    eyebrow={saved ? `Flow map · version ${saved.version}` : "Flow map"}
    heading={saved?.details.title || (loadError ? "No flow map" : "Loading the flow map")}
    sub={saved ? `${saved.status === "approved" ? `Approved${saved.approvedAt ? ` ${short(saved.approvedAt.slice(0, 10))}` : ""}` : "Draft"} · ${open} open question${open === 1 ? "" : "s"}` : undefined}
    footer={saved && canEdit ? <>
      {!!error && <Text style={[f.error, { textAlign: "center" }]}>{error}</Text>}
      {drawn ? <>
        <FlowButton testID="flowmap-save-approve" label="Approve and save" loading={busy} disabled={busy || blocking > 0} onPress={() => void saveDrawn(true)} />
        <FlowButton testID="flowmap-save-draft" label="Save as draft" variant="secondary" disabled={busy} onPress={() => void saveDrawn(false)} />
      </> : <>
        {toApplyCount > 0 && <FlowButton testID="flowmap-redraw" label={`Redraw the map with ${toApplyCount} answer${toApplyCount === 1 ? "" : "s"}`}
          loading={busy} disabled={busy} onPress={() => void redraw()} />}
        {saved.status === "draft" && <FlowButton testID="flowmap-approve" label="Approve flow map" variant={toApplyCount ? "secondary" : undefined}
          loading={busy && !toApplyCount} disabled={busy || blocking > 0} onPress={() => void approve()} />}
      </>}
    </> : undefined}>
    {!saved && !loadError && <ActivityIndicator color={G.accent} style={{ marginTop: 32 }} />}
    {!!loadError && <View style={s.banners}><Banner tone="red" title="Could not open it." text={loadError} /></View>}
    {saved && shownMap && check && <>
      <View style={s.banners}>
        {drawn && <Banner tone="violet" title="Redrawn with your answers." text="Check the flowchart, then save it. Nothing changes for the trial until you do." />}
        {blocking > 0 ? <Banner tone="red" title={`${blocking} problem${blocking === 1 ? "" : "s"} block approval.`}
            text="Answer the questions they point to and redraw the map, or upload the protocol again." />
          : saved.status === "draft" && !drawn ? <Banner tone="amber" title="Draft." text="Patients can be enrolled once the map is approved." />
          : !drawn ? <Banner tone="green" title="Approved." text="Patients can be enrolled on this map." /> : null}
        {toApplyCount > 0 && !drawn && <Banner tone="violet" title="Answers wait to be applied."
          text="The AI applies them, quoting the protocol, when you redraw. Approving now keeps the map as it is." />}
      </View>
      {stages && busy && <View style={[s.card, { gap: 4 }]}>
        <Text style={s.title}>Redrawing</Text>
        {stages.map((st) => <Text key={st.id} style={s.meta}>{st.status === "done" ? "✓" : st.status === "run" ? "…" : "·"} {st.label}{st.detail ? ` · ${st.detail}` : ""}</Text>)}
      </View>}
      <View style={[f.chips, { marginTop: 20 }]}>
        {tabs.map(([key, label]) => {
          const on = tab === key;
          return <Pressable key={key} accessibilityRole="tab" accessibilityState={{ selected: on }} onPress={() => setTab(key)}
            style={[f.chip, on && f.chipOn]}><Text style={[f.chipText, on && f.chipTextOn]}>{label}</Text></Pressable>;
        })}
      </View>
      {tab === "flowchart" && <FlowchartView graph={check.graph} problems={check.problems} />}
      {tab === "questions" && (canEdit && !drawn && map
        ? <QuestionsPanel map={map} graph={check.graph} answers={answers} role={user?.role || ""} today={deviceToday()}
            onAnswers={setAnswers} onMap={setMap} />
        : <>
          <SectionHead title="Questions and answers" right={open ? `${open} open` : "all answered"} />
          <View style={{ gap: 10, marginTop: 6 }}>
            {questions.map((q) => {
              const answer = answers[q.id] ?? q.answer;
              return <View key={q.id} style={[s.card, { marginTop: 0 }]}>
                <Text style={s.title}>{q.id}: {q.text}</Text>
                <Text style={s.meta}>{answer?.text ? `“${answer.text}” · ${String(answer.by || "").toUpperCase()}${answer.date ? `, ${short(answer.date)}` : ""}`
                  : `Not answered yet${q.raisedBy ? ` · raised by ${String(q.raisedBy).toUpperCase()}` : ""}`}</Text>
              </View>;
            })}
          </View>
        </>)}
      {tab === "study" && study && <View>
        <SectionHead title="Study-level events" right="recorded once, for every participant" />
        <Text style={[s.meta, { marginTop: 8 }]}>Events such as enrolment closure change many participants&apos; schedules at once. The server applies them to everyone the map says they reach.</Text>
        {canEdit && study.studyInputs.map((i) => <EntryForm key={i.id} spec={i}
          nextId={() => `s${Date.now().toString(36)}${(counter.current++).toString(36)}`} onSave={(e) => void recordStudy(e)} />)}
        <SectionHead title="Recorded" right={`${study.record.entries.length}`} />
        {study.record.entries.map((e) => <Text key={e.id} style={s.meta}>{e.input}: {Object.values(e.dates as Record<string, string>).map((d) => short(d)).join(", ")}</Text>)}
      </View>}
    </>}
  </FlowScreen>;
}
