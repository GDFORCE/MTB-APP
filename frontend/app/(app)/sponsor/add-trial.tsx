import React, { useEffect, useRef, useState } from "react";
import { ActivityIndicator, Modal, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from "react-native";
import { useRouter } from "expo-router";
import * as DocumentPicker from "expo-document-picker";
import { ArrowRight, Check, FileText, Pencil, ShieldCheck, UploadCloud, X } from "lucide-react-native";
import { api } from "@/src/api/client";
import { useAuth } from "@/src/auth/AuthContext";
import { FOCUS as G } from "@/src/features/kit/focus";
import { FlowButton, FlowScreen, FlowSheet, flowStyles as f } from "@/src/features/kit/FlowScreen";
import { fonts } from "@/src/theme/tokens";
import { FlowchartView } from "@/src/features/flowmap/FlowmapReview";
import { QuestionsPanel } from "@/src/features/flowmap/FlowmapQuestions";
import { Banner } from "@/src/features/flowmap/FlowmapForms";
import { questionRows, raisedSince, unapplied, type Answers } from "@/src/features/flowmap/model";
import type { FlowMap } from "@/src/features/flowmap/types";
import {
  FlowmapAnalysisError, redrawWithAnswers, saveTrialFlowmap, startFlowmapAnalysis, waitForFlowmapJob,
  type FlowmapAnalysis, type FlowmapJob,
} from "@/src/features/flowmap/upload";
import { errorText, getReadiness, type ReadinessCheck } from "@/src/features/flowmap/patients";
import { ReviewPanel } from "@/src/features/program/ProgramViews";
import {
  getProgramReadiness, ProgramAnalysisError, saveTrialProgram, startProgramAnalysis, waitForProgramJob,
  errorText as programErrorText, type ProgramAnalysis,
} from "@/src/features/program/api";
import { untag } from "@/src/features/brief/timeline";
import {
  anchorName, anchorText, answeredCount, askedPerPatient, BriefQuestions, BriefSchedule, scheduleHeading, spanText,
} from "@/src/features/brief/BriefViews";
import {
  answerBriefQuestions, BriefAnalysisError, getBriefReadiness, rewriteTemplate, saveTrialBrief, startBriefAnalysis,
  waitForBriefJob, type BriefAnswer, type BriefJob, type BriefView,
} from "@/src/features/brief/api";

type Source = "registry" | "organization" | "upload";
type TrialStatus = "active" | "completed" | "terminated";
type Step = "id" | "analysing" | "questions" | "details" | "schedule" | "saved";
type Details = {
  ctri_number: string;
  title: string;
  phase: string;
  indications: string[];
  drug: string;
  duration: string;
  target_enrollment: string;
  total_visits: string;
  status: TrialStatus;
};
const EMPTY: Details = {
  ctri_number: "",
  title: "",
  phase: "",
  indications: [],
  drug: "",
  duration: "",
  target_enrollment: "",
  total_visits: "",
  status: "active",
};
const PHASES = [
  "Phase 1",
  "Phase 1/Phase 2",
  "Phase 2",
  "Phase 2/Phase 3",
  "Phase 3",
  "Phase 3/Phase 4",
  "Phase 4",
  "Post Marketing Servilliance",
  "BA/BE",
  "Not applicable",
];

const PHASE_ALIASES: Record<string, string> = {
  phasei: "Phase 1",
  phase1: "Phase 1",
  "phasei/phaseii": "Phase 1/Phase 2",
  "phasei/ii": "Phase 1/Phase 2",
  "phase1/phase2": "Phase 1/Phase 2",
  "phase1/2": "Phase 1/Phase 2",
  phaseii: "Phase 2",
  phase2: "Phase 2",
  "phaseii/phaseiii": "Phase 2/Phase 3",
  "phaseii/iii": "Phase 2/Phase 3",
  "phase2/phase3": "Phase 2/Phase 3",
  "phase2/3": "Phase 2/Phase 3",
  phaseiii: "Phase 3",
  phase3: "Phase 3",
  "phaseiii/phaseiv": "Phase 3/Phase 4",
  "phaseiii/iv": "Phase 3/Phase 4",
  "phase3/phase4": "Phase 3/Phase 4",
  "phase3/4": "Phase 3/Phase 4",
  phaseiv: "Phase 4",
  phase4: "Phase 4",
  postmarketingsurveillance: "Post Marketing Servilliance",
  postmarketingservilliance: "Post Marketing Servilliance",
  "ba/be": "BA/BE",
  babe: "BA/BE",
  bioavailabilitybioequivalence: "BA/BE",
  notapplicable: "Not applicable",
  "n/a": "Not applicable",
  na: "Not applicable",
};

function canonicalPhase(value: unknown) {
  const raw = String(value || "").trim();
  const key = raw.toLowerCase().replace(/[^a-z0-9/]/g, "");
  return PHASE_ALIASES[key] || raw;
}
const STATUSES: { value: TrialStatus; label: string }[] = [
  { value: "active", label: "Active" },
  { value: "completed", label: "Completed" },
  { value: "terminated", label: "Terminated" },
];
const CREATE_TRIAL_RESPONSIBILITIES = [
  "You are authorized by your organization to create and manage this trial.",
  "You have completed the required training on applicable regulations, GCP, and platform usage.",
  "You are a delegated member of the study team or an authorized organizational representative.",
  "The information entered will be accurate and maintained in accordance with applicable regulatory requirements and your organization's SOPs.",
];

function normalized(raw: any): Details {
  return {
    ctri_number: raw?.ctri_number || "",
    title: raw?.title || "",
    phase: canonicalPhase(raw?.phase),
    indications: Array.isArray(raw?.indications) ? raw.indications.filter(Boolean) : [],
    drug: raw?.drug || "",
    duration: raw?.duration || "",
    target_enrollment: raw?.target_enrollment == null ? "" : String(raw.target_enrollment),
    total_visits: raw?.total_visits == null ? "" : String(raw.total_visits),
    status: ["active", "completed", "terminated"].includes(raw?.status)
      ? raw.status
      : "active",
  };
}

export default function AddTrial() {
  const router = useRouter();
  const { user } = useAuth();
  const scrollRef = useRef<ScrollView>(null);
  const analysisRun = useRef(0);
  const [step, setStep] = useState<Step>("id");
  const [protocolId, setProtocolId] = useState("");
  const [details, setDetails] = useState<Details>(EMPTY);
  const [source, setSource] = useState<Source | null>(null);
  const [lookingUp, setLookingUp] = useState(false);
  const [showUpload, setShowUpload] = useState(false);
  const [picked, setPicked] = useState<any>(null);
  const [stages, setStages] = useState<FlowmapJob["stages"]>([]);
  const [uploadName, setUploadName] = useState("");
  const [showEdit, setShowEdit] = useState(false);
  const [flowmapApproved, setFlowmapApproved] = useState(false);
  const [err, setErr] = useState("");
  const [saving, setSaving] = useState(false);
  const [createdTrialId, setCreatedTrialId] = useState<string | null>(null);
  const [showCreateConfirmation, setShowCreateConfirmation] = useState(true);
  const [fm, setFm] = useState<FlowmapAnalysis | null>(null);
  const [fmMap, setFmMap] = useState<FlowMap | null>(null);
  const [fmAnswers, setFmAnswers] = useState<Answers>({});
  const [fmTab, setFmTab] = useState<"flowchart" | "questions">("flowchart");
  // The flow-map version saved with this trial so far (0 = none): "Save draft" then "Approve" saves version 2.
  const [fmSavedVersion, setFmSavedVersion] = useState(0);
  // What would stop or weaken a real (paid) run on this server, shown before the upload starts.
  const [fmReadiness, setFmReadiness] = useState<ReadinessCheck[]>([]);
  // Which engine reads the upload (the server's ADD_TRIAL_ENGINE): the schedule program (rule book + Python program,
  // backend program_routes.py) or the flow map. A server without the program routes uses the flow map.
  const [engine, setEngine] = useState<"brief" | "program" | "flowmap">("brief");
  // The protocol brief (the default engine): questions -> brief -> schedule template.
  const [bJob, setBJob] = useState<BriefJob | null>(null);
  const [bView, setBView] = useState<BriefView | null>(null);
  const [bAnswers, setBAnswers] = useState<Record<string, BriefAnswer>>({});
  const [bSavedVersion, setBSavedVersion] = useState(0);
  const [bReady, setBReady] = useState(false);
  const [bBusy, setBBusy] = useState(false);
  const [pg, setPg] = useState<ProgramAnalysis | null>(null);
  const [pgAnswers, setPgAnswers] = useState<Record<string, unknown>>({});
  const [pgSavedVersion, setPgSavedVersion] = useState(0);
  const [pgApproved, setPgApproved] = useState(false);
  useEffect(() => {
    getProgramReadiness()
      .then((r) => {
        setEngine(r.engine);
        if (r.engine === "brief") getBriefReadiness().then((b) => setFmReadiness(b.checks.filter((c) => !c.ok))).catch(() => setFmReadiness([]));
        else setFmReadiness(r.checks.filter((c) => !c.ok));
      })
      .catch(() => { setEngine("flowmap");
        getReadiness().then((r) => setFmReadiness(r.checks.filter((c) => !c.ok))).catch(() => setFmReadiness([])); });
  }, []);
  const pgUnanswered = pg ? pg.state.settings.declared.filter((x) => pgAnswers[x.name] == null || pgAnswers[x.name] === "") : [];
  // Approval needs everything but the settings to be in order (the answers are checked again by the server on save).
  const pgApprovable = !!pg && !pgUnanswered.length
    && !pg.state.blockers.some((b) => !b.includes("setting(s) the protocol does not state"));
  const uploadBlocked = fmReadiness.some((c) => c.blocking);
  const fmOpen = fm && fmMap ? questionRows(fmMap, fmAnswers).filter((q) => !q.answer).length : 0;
  const fmToApply = fm ? Object.keys(unapplied(fm.map, fmAnswers)).length : 0;

  const update = (patch: Partial<Details>) => setDetails((current) => ({ ...current, ...patch }));
  const go = (next: Step) => { setErr(""); setStep(next); scrollRef.current?.scrollTo({ y: 0, animated: false }); };

  const changeProtocolId = (value: string) => {
    setProtocolId(value);
    setSource(null);
    setDetails(EMPTY);
    setFm(null);
    setFmMap(null);
    setFmAnswers({});
    setPg(null);
    setPgAnswers({});
    setBJob(null); setBView(null); setBAnswers({});
    setErr("");
  };

  const lookup = async () => {
    const id = protocolId.trim();
    if (!id) return;
    setLookingUp(true);
    setErr("");
    try {
      const response = await api.get(`/protocols/lookup/${encodeURIComponent(id)}`);
      if (response.data?.found) {
        setProtocolId(response.data.protocol_id || id);
        setDetails(normalized(response.data.details));
        setSource(response.data.source === "organization" ? "organization" : "registry");
        go("details");
      } else {
        setPicked(null);
        setShowUpload(true);
      }
    } catch (error: any) {
      setErr(error?.response?.data?.detail || "Could not look up this protocol. Try again.");
    } finally {
      setLookingUp(false);
    }
  };

  const pick = async () => {
    const result = await DocumentPicker.getDocumentAsync({ type: "application/pdf", copyToCacheDirectory: true });
    if (!result.canceled) { setPicked(result.assets[0]); setErr(""); }
  };

  /** Run the flow-map pipeline on the upload (fresh) or redraw the map with the reviewer's answers. */
  const runFlowmap = async (startJob: () => Promise<Pick<FlowmapJob, "job_id" | "stages">>, fresh: boolean) => {
    const run = ++analysisRun.current;
    const raised = !fresh && fm && fmMap ? raisedSince(fm.map, fmMap) : [];
    setShowUpload(false);
    setStages([]);
    if (fresh) {
      setFm(null); setFmMap(null); setFmAnswers({}); setFmTab("flowchart");
      setUploadName(picked?.name || "protocol.pdf");
    }
    go("analysing");
    try {
      const started = await startJob();
      if (run !== analysisRun.current) return;
      setStages(started.stages);
      const result = await waitForFlowmapJob(started.job_id, (job) => { if (run === analysisRun.current) setStages(job.stages); });
      if (run !== analysisRun.current) return;
      setFm(result);
      setFmMap({ ...result.map, questions: [...(result.map.questions ?? []), ...raised] });
      if (!fresh) { go("schedule"); return; }
      const found = normalized({ title: result.details.title });
      setDetails((current) => (source === "registry" || source === "organization")
        ? { ...current, title: current.title || found.title } : found);
      if (!protocolId.trim() && result.details.protocol_number) setProtocolId(result.details.protocol_number);
      if (!source) setSource("upload");
      go(source === "registry" || source === "organization" ? "schedule" : "details");
    } catch (error: any) {
      if (run !== analysisRun.current) return;
      if (fresh) { go("id"); setShowUpload(true); } else go("schedule");
      setErr(error instanceof FlowmapAnalysisError ? error.message
        : errorText(error, "We could not read this protocol. Check the file and try again."));
    }
  };

  const redraw = () => fm && runFlowmap(() => redrawWithAnswers(fm.fileSha256, unapplied(fm.map, fmAnswers)), false);

  /** Read the upload into a schedule rule book and a schedule program (the program engine). */
  const runProgram = async () => {
    const run = ++analysisRun.current;
    setShowUpload(false);
    setStages([]);
    setPg(null); setPgAnswers({});
    setUploadName(picked?.name || "protocol.pdf");
    go("analysing");
    try {
      const started = await startProgramAnalysis(picked, protocolId.trim());
      if (run !== analysisRun.current) return;
      setStages(started.stages);
      const result = await waitForProgramJob(started.job_id, (job) => { if (run === analysisRun.current) setStages(job.stages); });
      if (run !== analysisRun.current) return;
      setPg(result);
      setPgAnswers(result.state.settings.answers || {});
      if (!source) setSource("upload");
      go(source === "registry" || source === "organization" ? "schedule" : "details");
    } catch (error: any) {
      if (run !== analysisRun.current) return;
      go("id"); setShowUpload(true);
      setErr(error instanceof ProgramAnalysisError ? error.message
        : programErrorText(error, "We could not read this protocol. Check the file and try again."));
    }
  };

  /** Follow a protocol-brief job to its questions or to the finished brief + template. */
  const followBrief = async (run: number, job: BriefJob) => {
    setStages(job.stages);
    const got = job.status === "questions" || (job.status === "done" && job.result) ? job
      : await waitForBriefJob(job.job_id, (j) => { if (run === analysisRun.current) setStages(j.stages); });
    if (run !== analysisRun.current) return;
    setBJob(got);
    if (got.status === "questions") { setBAnswers({}); go("questions"); return; }
    setBView(got.result || null);
    if (!source) setSource("upload");
    if (!details.title.trim() && got.result) update({ title: untag(got.result.protocol.title) });
    if (!protocolId.trim() && got.result?.protocol.id) setProtocolId(untag(got.result.protocol.id));
    go(source === "registry" || source === "organization" ? "schedule" : "details");
  };

  /** Read the upload into a protocol brief, ask the reviewer, then write the schedule template. */
  const runBrief = async () => {
    const run = ++analysisRun.current;
    setShowUpload(false); setStages([]); setBJob(null); setBView(null); setBAnswers({});
    setUploadName(picked?.name || "protocol.pdf");
    go("analysing");
    try {
      const started = await startBriefAnalysis(picked, protocolId.trim());
      if (run !== analysisRun.current) return;
      await followBrief(run, started);
    } catch (error: any) {
      if (run !== analysisRun.current) return;
      go("id"); setShowUpload(true);
      setErr(error instanceof BriefAnalysisError ? error.message : programErrorText(error, "We could not read this protocol. Check the file and try again."));
    }
  };

  const submitBriefAnswers = async () => {
    if (!bJob) return;
    const run = ++analysisRun.current;
    setBBusy(true); setErr("");
    try {
      const next = await answerBriefQuestions(bJob.job_id, bAnswers);
      if (run !== analysisRun.current) return;
      go("analysing");
      await followBrief(run, next);
    } catch (error: any) {
      if (run !== analysisRun.current) return;
      go("questions");
      setErr(error instanceof BriefAnalysisError ? error.message : programErrorText(error, "The answers could not be saved. Try again."));
    } finally { setBBusy(false); }
  };

  const rewriteBriefTemplate = async () => {
    if (!bJob) return;
    const run = ++analysisRun.current;
    setBBusy(true); setErr("");
    try {
      const next = await rewriteTemplate(bJob.job_id);
      go("analysing");
      await followBrief(run, next);
    } catch (error: any) {
      go("schedule");
      setErr(error instanceof BriefAnalysisError ? error.message : programErrorText(error, "The template could not be written."));
    } finally { setBBusy(false); }
  };

  const analyse = () => {
    if (!picked || uploadBlocked) return;
    if (engine === "brief") return runBrief();
    if (engine === "program") return runProgram();
    return runFlowmap(() => startFlowmapAnalysis(picked, protocolId.trim()), true);
  };

  const cancelAnalysis = () => { analysisRun.current += 1; go(fm || pg || bView ? "schedule" : bJob?.status === "questions" ? "questions" : "id"); };

  const indications = details.indications.map((item) => item.trim()).filter(Boolean);
  const missingRequired = [
    !details.title.trim() ? "Title" : "", !details.phase ? "Phase" : "", !indications.length ? "Indication" : "",
  ].filter(Boolean);

  const save = async (approve = false) => {
    if (missingRequired.length) { go("details"); setErr(`Add: ${missingRequired.join(", ")}.`); return; }
    if (approve && !pg && (!fm || !fmMap || fm.check.blocking)) return;
    if (approve && pg && !pgApprovable) return;
    setSaving(true);
    setErr("");
    try {
      const response = createdTrialId ? { data: { id: createdTrialId } } : await api.post("/trials", {
        title: details.title.trim(),
        protocol_id: protocolId.trim(),
        phase: details.phase,
        condition: indications.join(", "),
        indications,
        description: "",
        sponsor_name: "",
        drug: details.drug.trim(),
        duration: details.duration.trim(),
        target_enrollment: details.target_enrollment ? Number(details.target_enrollment) : null,
        total_visits: details.total_visits ? Number(details.total_visits) : null,
        ctri_number: details.ctri_number.trim(),
        status: details.status,
        recruitment_status: details.status === "active" ? "recruiting" : "closed",
      });
      const trialId = response.data.id;
      setCreatedTrialId(trialId);
      if (bView) {
        try {
          const savedB = await saveTrialBrief(trialId, bView.fileSha256, bSavedVersion);
          setBSavedVersion(savedB.version);
          setBReady(savedB.status === "ready");
        } catch (saveError: any) {
          setErr(`The trial was created, but its protocol brief could not be saved: ${
            programErrorText(saveError, saveError?.message || "unknown error")}. Press Save again to retry.`);
          return;
        }
      }
      if (pg) {
        try {
          const savedPg = await saveTrialProgram(trialId, {
            fileSha256: pg.fileSha256, action: approve ? "approve" : "draft", answers: pgAnswers,
            expectedVersion: pgSavedVersion,
          });
          setPgSavedVersion(savedPg.version);
          setPgApproved(savedPg.status === "approved");
        } catch (saveError: any) {
          setErr(`The trial was created, but its schedule program could not be saved: ${
            programErrorText(saveError, saveError?.message || "unknown error")}. Press Save again to retry.`);
          return;
        }
      }
      if (fm && fmMap) {
        try {
          const savedFm = await saveTrialFlowmap(trialId, {
            fileSha256: fm.fileSha256, action: approve ? "approve" : "draft", answers: fmAnswers,
            raisedQuestions: raisedSince(fm.map, fmMap), expectedVersion: fmSavedVersion,
          });
          setFmSavedVersion(savedFm.version);
          setFlowmapApproved(savedFm.status === "approved");
        } catch (saveError: any) {
          const detail = saveError?.response?.data?.detail;
          setErr(`The trial was created, but its flow map could not be saved: ${
            typeof detail === "string" ? detail : detail?.message || saveError?.message || "unknown error"}. Press Save again to retry.`);
          return;
        }
      }
      go("saved");
    } catch (error: any) {
      setErr(error?.response?.data?.detail || "Could not save this trial.");
    } finally {
      setSaving(false);
    }
  };

  const trialName = details.title.trim() || protocolId.trim();
  const openTrial = () => createdTrialId && router.replace({ pathname: "/(app)/clinical/trial-summary", params: { id: createdTrialId } });

  return <>
    {step === "id" && <FlowScreen title="Add trial" step={1} steps={5} onBack={() => router.back()} scrollRef={scrollRef}
      eyebrow="Protocol" heading="Enter the protocol ID"
      sub="If we have it on record, the details fill in. If not, you upload the protocol PDF.">
      <Text style={[f.label, { marginTop: 32 }]}>Protocol ID</Text>
      <View style={s.lookupRow}>
        <TextInput testID="trial-proto" value={protocolId} onChangeText={changeProtocolId} onSubmitEditing={lookup}
          placeholder="Enter protocol ID" placeholderTextColor={G.muted} autoCapitalize="characters"
          style={[f.input, s.lookupInput, !!protocolId && { borderColor: G.accent, borderWidth: 2 }]} />
        <Pressable testID="protocol-lookup" accessibilityRole="button" accessibilityLabel="Look up protocol"
          disabled={!protocolId.trim() || lookingUp} onPress={lookup}
          style={[s.lookupButton, (!protocolId.trim() || lookingUp) && { opacity: 0.4 }]}>
          {lookingUp ? <ActivityIndicator color="#FFFFFF" /> : <ArrowRight size={22} color="#FFFFFF" />}
        </Pressable>
      </View>
      <Text style={[f.hint, { marginTop: 10 }]}>For example an NCT number or your sponsor&apos;s study number.</Text>
      {!!err && !showUpload && <Text style={[f.error, { marginTop: 12 }]}>{err}</Text>}
    </FlowScreen>}

    {step === "analysing" && <FlowScreen title="Add trial" step={2} steps={5} scrollRef={scrollRef}
      eyebrow="Analysing" heading="Reading your protocol"
      sub={`${uploadName ? uploadName + " · " : ""}A long protocol can take 20 minutes or more.`}
      footer={<View style={s.analysingFooter}>
        <Text style={[f.hint, { flex: 1 }]}>Keep this screen open while we read it.</Text>
        <View style={{ width: 110 }}><FlowButton label="Cancel" variant="secondary" onPress={cancelAnalysis} /></View>
      </View>}>
      <View style={{ marginTop: 28 }}>
        {(stages.length ? stages : [{ id: "start", label: "Starting", status: "run", detail: "" }]).map((stage, index, all) =>
          <View key={stage.id} style={s.stage}>
            <View style={s.stageRail}>
              {stage.status === "done"
                ? <View style={[s.stageDot, s.stageDone]}><Check size={14} color="#FFFFFF" strokeWidth={3} /></View>
                : stage.status === "run"
                  ? <View style={s.stageDot}><ActivityIndicator size="small" color={G.accent} /></View>
                  : <View style={[s.stageDot, s.stageWait]} />}
              {index < all.length - 1 && <View style={[s.stageLine, stage.status === "done" && { backgroundColor: G.accent }]} />}
            </View>
            <View style={s.stageText}>
              <Text style={[s.stageLabel, stage.status === "wait" && { color: G.muted, fontFamily: fonts.medium }]}>{stage.label}</Text>
              <Text style={f.hint}>{stage.status === "wait" ? "Waiting" : stage.detail || (stage.status === "run" ? "Working…" : "Done")}</Text>
            </View>
          </View>)}
      </View>
    </FlowScreen>}

    {step === "details" && <FlowScreen title="Add trial" step={4} steps={5} onBack={() => go("id")} scrollRef={scrollRef}
      eyebrow="Trial details" heading="Are these details right?"
      sub={source === "upload" ? "Read from the protocol. Fix anything that is wrong." : "Found on record. Fix anything that is wrong."}
      footer={<>
        {!!missingRequired.length && <Text style={[f.hint, { textAlign: "center" }]}>Add {missingRequired.join(", ").toLowerCase()} to continue</Text>}
        <FlowButton testID="details-continue" label="Looks right" arrow disabled={!!missingRequired.length} onPress={() => go("schedule")} />
      </>}>
      <View style={{ marginTop: 24 }}>
        {[
          ["Protocol ID", protocolId.trim(), false],
          ["Title", details.title.trim(), true],
          ["Phase", details.phase, true],
          ["Indication", indications.join(", "), true],
          ...(bView ? [["Version", untag(bView.protocol.version), false]] : []),
          ["Study drug", details.drug.trim(), false],
          ["Sample size", details.target_enrollment, false],
          ...(details.ctri_number.trim() ? [["CTRI number", details.ctri_number.trim(), false]] : []),
        ].map(([label, value, required]) => <View key={String(label)} style={s.detailRow}>
          <Text style={s.detailLabel}>{label}</Text>
          <Text style={[s.detailValue, !value && { color: required ? G.error : G.amberText }]}>
            {value || (required ? "Required" : source === "upload" ? "Not in the protocol" : "Not given")}
          </Text>
        </View>)}
      </View>
      <Pressable testID="edit-details" accessibilityRole="button" onPress={() => setShowEdit(true)} style={s.editButton}>
        <Pencil size={16} color={G.accent} />
        <Text style={s.editText}>Edit details</Text>
      </Pressable>
      {!!err && <Text style={[f.error, { marginTop: 12 }]}>{err}</Text>}
    </FlowScreen>}

    {step === "questions" && bJob && <FlowScreen title="Add trial" step={3} steps={5} scrollRef={scrollRef}
      eyebrow="Questions" heading="Answer what the protocol leaves open"
      sub="Each answer changes visit dates, windows or which visits happen. The first option is what the brief assumed."
      footer={<>
        {!!err && <Text style={f.error}>{err}</Text>}
        <FlowButton testID="brief-answers-submit" loading={bBusy}
          label={`Use these answers (${answeredCount(bJob.questions ?? [], bAnswers)} of ${(bJob.questions ?? []).length})`}
          disabled={!answeredCount(bJob.questions ?? [], bAnswers)} onPress={submitBriefAnswers} />
      </>}>
      <BriefQuestions questions={bJob.questions ?? []} answers={bAnswers} onAnswers={setBAnswers} />
    </FlowScreen>}

    {step === "schedule" && bView && <FlowScreen title="Add trial" step={5} steps={5} onBack={() => go("details")} scrollRef={scrollRef}
      eyebrow="Visit schedule" heading={scheduleHeading(bView)}
      sub={`Check the schedule, then save. Dates count from ${anchorName(bView)}.`}
      footer={<>
        {!!err && <Text style={f.error}>{err}</Text>}
        <FlowButton testID="add-trial-submit" label="Save trial" loading={saving} disabled={bBusy} onPress={() => save()} />
      </>}>
      <BriefSchedule view={bView} onRewrite={saving ? undefined : rewriteBriefTemplate} rewriting={bBusy} />
    </FlowScreen>}

    {step === "schedule" && pg && <FlowScreen title="Add trial" step={5} steps={5} onBack={() => go("details")} scrollRef={scrollRef}
      eyebrow="Schedule program" heading="Review the schedule program"
      sub="Follow the visit tree. Open Checks for approval details."
      footer={<>
        {!!err && <Text style={f.error}>{err}</Text>}
        <FlowButton testID="add-trial-submit" label="Approve and save trial" loading={saving}
          disabled={!pgApprovable} onPress={() => save(true)} />
        <FlowButton label="Save as a draft" variant="secondary" disabled={saving} onPress={() => save()} />
      </>}>
      {pg.warnings.length > 0 && <View style={{ gap: 8, marginTop: 16 }}>
        {pg.warnings.map((w) => <Banner key={w} tone="amber" title="Note:" text={w} />)}
      </View>}
      <ReviewPanel review={pg} answers={pgAnswers} editable
        onAnswer={(name, value) => setPgAnswers((a) => ({ ...a, [name]: value }))} />
    </FlowScreen>}

    {step === "schedule" && !pg && !bView && <FlowScreen title="Add trial" step={5} steps={5} onBack={() => go("details")} scrollRef={scrollRef}
      eyebrow="Flow map"
      heading={fm ? "Review the flow map" : "No visit schedule yet"}
      sub={fm ? "Check each lane, step and rule against its page quote, and answer what the protocol leaves open."
        : "Upload the protocol PDF to build the visit schedule, or save the trial without one."}
      footer={<>
        {!!err && <Text style={f.error}>{err}</Text>}
        {fm ? <>
          {fmToApply > 0 && <FlowButton testID="flowmap-redraw" label={`Redraw the map with ${fmToApply} answer${fmToApply === 1 ? "" : "s"}`}
            variant="secondary" disabled={saving} onPress={redraw} />}
          <FlowButton testID="add-trial-submit" label="Approve flow map and save trial" loading={saving}
            disabled={!!fm.check.blocking} onPress={() => save(true)} />
          <FlowButton label="Save flow map draft" variant="secondary" disabled={saving} onPress={() => save()} />
        </> : <FlowButton testID="add-trial-submit" label="Save trial" loading={saving} onPress={() => save()} />}
      </>}>
      {fm && fmMap ? <>
        {fm.warnings.length > 0 && <View style={{ gap: 8, marginTop: 16 }}>
          {fm.warnings.map((w) => <Banner key={w} tone="amber" title="Note:" text={w} />)}
        </View>}
        <View style={[f.chips, { marginTop: 20 }]}>
          {([["flowchart", "Flowchart"], ["questions", fmOpen ? `Questions · ${fmOpen}` : "Questions"]] as const).map(([id, label]) => {
            const on = fmTab === id;
            return <Pressable key={id} testID={`flowmap-tab-${id}`} accessibilityRole="tab" accessibilityState={{ selected: on }}
              onPress={() => setFmTab(id)} style={[f.chip, on && f.chipOn]}>
              <Text style={[f.chipText, on && f.chipTextOn]}>{label}</Text>
            </Pressable>;
          })}
        </View>
        {fmTab === "flowchart"
          ? <FlowchartView graph={fm.check.graph} problems={fm.check.problems} />
          : <QuestionsPanel map={fmMap} graph={fm.check.graph} answers={fmAnswers} role={user?.role || "sponsor"}
              today={new Date().toISOString().slice(0, 10)} onAnswers={setFmAnswers} onMap={setFmMap} />}
      </> : <View style={{ marginTop: 24 }}>
        <FlowButton label="Upload protocol PDF" variant="secondary" onPress={() => { setPicked(null); setShowUpload(true); }} />
      </View>}
    </FlowScreen>}

    {step === "saved" && bView && <FlowScreen title="Add trial"
      footer={<>
        {(user?.role === "pi" || user?.role === "crc") && bReady
          ? <FlowButton label="Add first patient" onPress={() => createdTrialId && router.replace({
              pathname: "/(app)/clinical/add-patient", params: { trialId: createdTrialId } })} />
          : <FlowButton label="Open trial" onPress={openTrial} />}
        <FlowButton label="View visit schedule" variant="secondary" onPress={() => createdTrialId && router.replace({
          pathname: "/(app)/sponsor/brief-review", params: { id: createdTrialId, trialName } })} />
      </>}>
      <View style={s.savedIcon}><Check size={30} color={G.accent} strokeWidth={2.5} /></View>
      <Text style={s.savedEyebrow}>Saved</Text>
      <Text style={s.savedHeading}>{bReady ? `${trialName} is ready for patients` : `${trialName} is saved`}</Text>
      <Text style={s.savedSub}>{bReady
        ? `${bView.visits.length} visits${spanText(bView) ? ` over ${spanText(bView)}` : ""}. Each patient gets their own dates from their start date.`
        : "Generate the schedule template on the trial's visit schedule before enrolling patients."}</Text>
      <View style={s.savedCard}>
        {([["Protocol", [protocolId.trim(), details.phase].filter(Boolean).join(" · ")],
          ["Schedule starts at", anchorText(bView) || "Not stated"],
          ["Asked per patient", askedPerPatient(bView)]] as const).map(([k, v], i) =>
          <View key={k} style={[s.savedRow, i === 2 && { borderBottomWidth: 0 }]}><Text style={s.detailLabel}>{k}</Text>
            <Text style={s.savedValue}>{v}</Text></View>)}
      </View>
    </FlowScreen>}

    {step === "saved" && !bView && <FlowScreen title="Add trial" eyebrow="Saved"
      heading={pg ? (pgApproved ? `${trialName} is saved with its approved schedule program` : `${trialName} is saved with a schedule program draft`)
        : fm ? (flowmapApproved ? `${trialName} is saved with its approved flow map` : `${trialName} is saved with a flow map draft`)
        : `${trialName} is saved`}
      sub={pg ? (pgApproved ? "The trial is ready for patient enrolment." : "Approve the schedule program before enrolling patients.")
        : fm ? (flowmapApproved ? "The trial is ready for patient enrolment." : "Approve the flow map before enrolling patients.")
        : "It has no visit schedule yet."}
      footer={<>
        {(user?.role === "pi" || user?.role === "crc") && (flowmapApproved || pgApproved)
          ? <FlowButton label="Add first patient" onPress={() => createdTrialId && router.replace({
              pathname: "/(app)/clinical/add-patient", params: { trialId: createdTrialId } })} />
          : <FlowButton label="Open trial" onPress={openTrial} />}
        {!!fm && <FlowButton label="View the flow map" variant="secondary" onPress={() => createdTrialId && router.replace({
          pathname: "/(app)/sponsor/flowmap-review", params: { id: createdTrialId, trialName } })} />}
        {!!pg && <FlowButton label="View the schedule program" variant="secondary" onPress={() => createdTrialId && router.replace({
          pathname: "/(app)/sponsor/program-review", params: { id: createdTrialId, trialName } })} />}
      </>}>
      <View style={s.savedCard}>
        <View style={s.savedRow}><Text style={s.detailLabel}>Protocol</Text><Text style={s.savedValue}>{[protocolId.trim(), details.phase].filter(Boolean).join(" · ")}</Text></View>
        {!!pg && <View style={[s.savedRow, { borderBottomWidth: 0 }]}><Text style={s.detailLabel}>Schedule program</Text>
          <Text style={s.savedValue}>{`${pg.ruleBook.visits.length} visits · ${pg.ruleBook.rules.length} rules · ${pg.state.tests.passed}/${pg.state.tests.of} tests pass`}</Text></View>}
        {!!fm && <View style={[s.savedRow, { borderBottomWidth: 0 }]}><Text style={s.detailLabel}>Flow map</Text>
          <Text style={s.savedValue}>{(() => {
            const nodes = fm.check.graph.nodes;
            const lanes = nodes.filter((n) => n.type === "lane").length, steps = nodes.filter((n) => n.type === "step").length;
            return `${lanes} lane${lanes === 1 ? "" : "s"} · ${steps} step${steps === 1 ? "" : "s"} · ${fmOpen} open question${fmOpen === 1 ? "" : "s"}`;
          })()}</Text></View>}
      </View>
    </FlowScreen>}

    {/* Before anything is entered: the person confirms they may create a trial. */}
    <Modal visible={showCreateConfirmation} transparent animationType="fade" onRequestClose={() => router.back()}>
      <View style={s.backdrop}>
        <View style={s.dialog}>
          <View style={s.dialogIcon}><ShieldCheck size={24} color={G.accent} /></View>
          <Text style={s.dialogTitle}>Before you add a trial</Text>
          <ScrollView style={{ flexShrink: 1 }} contentContainerStyle={{ gap: 12, paddingTop: 12 }}>
            {CREATE_TRIAL_RESPONSIBILITIES.map((item, index) => <View key={item} style={s.point}>
              <Text style={s.pointNumber}>{index + 1}</Text>
              <Text style={[f.hint, { flex: 1, color: G.ink }]}>{item}</Text>
            </View>)}
          </ScrollView>
          <View style={s.dialogActions}>
            <View style={{ flex: 1 }}><FlowButton testID="cancel-create-trial" label="Cancel" variant="secondary" onPress={() => router.back()} /></View>
            <View style={{ flex: 1.6 }}><FlowButton testID="confirm-create-trial" label="I confirm" onPress={() => setShowCreateConfirmation(false)} /></View>
          </View>
        </View>
      </View>
    </Modal>

    <Modal visible={showUpload} transparent animationType="fade" onRequestClose={() => setShowUpload(false)}>
      <View style={s.backdrop}>
        <View style={s.dialog}>
          <View style={s.dialogTop}>
            <View style={s.dialogIcon}><FileText size={24} color={G.accent} /></View>
            <Pressable testID="close-protocol-upload" accessibilityRole="button" accessibilityLabel="Close" hitSlop={12} onPress={() => setShowUpload(false)}>
              <X size={20} color={G.muted} />
            </Pressable>
          </View>
          <Text style={s.dialogTitle}>{source === null && protocolId.trim() ? `${protocolId.trim()} is not on record` : "Upload the protocol"}</Text>
          <Text style={[f.hint, { fontSize: 15, lineHeight: 22, marginTop: 8 }]}>Upload the protocol PDF. We read it and build the visit schedule for you to check.</Text>
          {!!err && <Text style={[f.error, { marginTop: 12 }]}>{err}</Text>}
          {fmReadiness.map((c) => <Text key={c.id} testID={`flowmap-readiness-${c.id}`}
            style={[c.blocking ? f.error : f.hint, { marginTop: 10 }]}>{c.detail}</Text>)}
          <Pressable testID="upload-protocol" accessibilityRole="button" onPress={pick} style={s.dropZone}>
            <UploadCloud size={24} color={G.accent} />
            <Text style={s.dropTitle}>{picked ? "Choose a different file" : "Choose protocol PDF"}</Text>
            <Text style={f.hint}>PDF · up to 25 MB</Text>
          </Pressable>
          {!!picked && <View style={s.fileChip}>
            <Check size={18} color={G.accent} strokeWidth={2.5} />
            <Text style={s.fileName} numberOfLines={1}>{picked.name}</Text>
          </View>}
          <View style={{ marginTop: 20 }}>
            <FlowButton testID="analyse-protocol" label="Analyse protocol" disabled={!picked || uploadBlocked} onPress={analyse} />
          </View>
        </View>
      </View>
    </Modal>

    <FlowSheet visible={showEdit} title="Trial details" onClose={() => setShowEdit(false)}>
      <View style={{ gap: 6 }}>
        <Text style={f.label}>Title</Text>
        <TextInput testID="trial-title" value={details.title} onChangeText={(value) => update({ title: value })} multiline
          placeholder="Official study title" placeholderTextColor={G.muted} style={[f.input, { minHeight: 76, textAlignVertical: "top" }]} />
      </View>
      <View style={{ gap: 8 }}>
        <Text style={f.label}>Phase</Text>
        <View style={f.chips}>
          {PHASES.map((phase) => {
            const on = details.phase === phase;
            return <Pressable key={phase} accessibilityRole="radio" accessibilityState={{ selected: on }} onPress={() => update({ phase })} style={[f.chip, on && f.chipOn]}>
              <Text style={[f.chipText, on && f.chipTextOn]}>{phase}</Text>
            </Pressable>;
          })}
        </View>
      </View>
      <SheetField label="Indication" testID="trial-condition" value={details.indications.join(", ")} placeholder="e.g. Type 1 diabetes"
        onChange={(value) => update({ indications: value.split(",").map((item) => item.trimStart()) })} />
      <SheetField label="Study drug" testID="trial-drug" value={details.drug} placeholder="Optional" onChange={(value) => update({ drug: value })} />
      <SheetField label="Duration" testID="trial-duration" value={details.duration} placeholder="e.g. 18 months (optional)" onChange={(value) => update({ duration: value })} />
      <View style={{ flexDirection: "row", gap: 12 }}>
        <View style={{ flex: 1 }}><SheetField label="Sample size" testID="trial-sample-size" value={details.target_enrollment} placeholder="Optional"
          numeric onChange={(value) => update({ target_enrollment: value.replace(/\D/g, "") })} /></View>
        <View style={{ flex: 1 }}><SheetField label="CTRI number" testID="trial-ctri" value={details.ctri_number} placeholder="Optional"
          onChange={(value) => update({ ctri_number: value })} /></View>
      </View>
      <View style={{ gap: 8 }}>
        <Text style={f.label}>Status</Text>
        <View style={f.chips}>
          {STATUSES.map((status) => {
            const on = details.status === status.value;
            return <Pressable key={status.value} accessibilityRole="radio" accessibilityState={{ selected: on }} onPress={() => update({ status: status.value })} style={[f.chip, on && f.chipOn]}>
              <Text style={[f.chipText, on && f.chipTextOn]}>{status.label}</Text>
            </Pressable>;
          })}
        </View>
      </View>
      <FlowButton label="Done" onPress={() => setShowEdit(false)} />
    </FlowSheet>

  </>;
}

function SheetField({ label, value, onChange, placeholder, testID, numeric }: {
  label: string; value: string; onChange: (value: string) => void; placeholder: string; testID: string; numeric?: boolean;
}) {
  return <View style={{ gap: 6 }}>
    <Text style={f.label}>{label}</Text>
    <TextInput testID={testID} value={value} onChangeText={onChange} placeholder={placeholder} placeholderTextColor={G.muted}
      keyboardType={numeric ? "number-pad" : "default"} style={f.input} />
  </View>;
}

const s = StyleSheet.create({
  lookupRow: { flexDirection: "row", gap: 10, marginTop: 8 },
  lookupInput: { flex: 1, minHeight: 54, fontSize: 18, fontFamily: fonts.medium, letterSpacing: 1 },
  lookupButton: { width: 54, height: 54, borderRadius: 14, backgroundColor: G.accent, alignItems: "center", justifyContent: "center" },
  analysingFooter: { flexDirection: "row", alignItems: "center", gap: 12 },
  stage: { flexDirection: "row", gap: 14 },
  stageRail: { width: 24, alignItems: "center" },
  stageDot: { width: 24, height: 24, borderRadius: 12, alignItems: "center", justifyContent: "center" },
  stageDone: { backgroundColor: G.accent },
  stageWait: { borderWidth: 2, borderColor: G.line },
  stageLine: { flex: 1, width: 2, backgroundColor: G.track, marginVertical: 4 },
  stageText: { flex: 1, paddingTop: 1, paddingBottom: 20, gap: 2 },
  stageLabel: { color: G.ink, fontFamily: fonts.semibold, fontSize: 16 },
  detailRow: { flexDirection: "row", gap: 12, paddingVertical: 14, borderBottomWidth: 1, borderBottomColor: G.softLine },
  detailLabel: { width: 104, color: G.muted, fontFamily: fonts.regular, fontSize: 13, lineHeight: 20 },
  detailValue: { flex: 1, color: G.ink, fontFamily: fonts.medium, fontSize: 15, lineHeight: 21 },
  editButton: { flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 8, marginTop: 18, minHeight: 48, borderWidth: 1, borderColor: G.line, borderRadius: 14 },
  editText: { color: G.accent, fontFamily: fonts.semibold, fontSize: 15 },
  savedIcon: { width: 64, height: 64, borderRadius: 32, backgroundColor: G.tag, alignItems: "center", justifyContent: "center", marginTop: 72 },
  savedEyebrow: { color: G.accent, fontFamily: fonts.semibold, fontSize: 12, letterSpacing: 1.6, textTransform: "uppercase", marginTop: 28 },
  savedHeading: { color: G.ink, fontFamily: fonts.semibold, fontSize: 28, lineHeight: 35, letterSpacing: -0.4, marginTop: 12 },
  savedSub: { color: G.muted, fontFamily: fonts.regular, fontSize: 15, lineHeight: 22, marginTop: 12 },
  savedCard: { marginTop: 28, borderWidth: 1, borderColor: G.line, borderRadius: 14, paddingHorizontal: 16 },
  savedRow: { flexDirection: "row", gap: 12, paddingVertical: 12, borderBottomWidth: 1, borderBottomColor: G.softLine },
  savedValue: { flex: 1, color: G.ink, fontFamily: fonts.semibold, fontSize: 14, textAlign: "right" },
  backdrop: { flex: 1, backgroundColor: "rgba(22,53,42,0.45)", justifyContent: "center", padding: 20 },
  dialog: { width: "100%", maxWidth: 440, maxHeight: "92%", alignSelf: "center", backgroundColor: "#FFFFFF", borderRadius: 22, padding: 24 },
  dialogTop: { flexDirection: "row", alignItems: "flex-start", justifyContent: "space-between" },
  dialogIcon: { width: 48, height: 48, borderRadius: 14, backgroundColor: G.tag, alignItems: "center", justifyContent: "center" },
  dialogTitle: { color: G.ink, fontFamily: fonts.semibold, fontSize: 22, lineHeight: 28, marginTop: 16 },
  dialogActions: { flexDirection: "row", gap: 10, marginTop: 20 },
  point: { flexDirection: "row", gap: 10 },
  pointNumber: { width: 22, height: 22, borderRadius: 11, backgroundColor: G.tag, color: G.accent, textAlign: "center", lineHeight: 22, fontFamily: fonts.bold, fontSize: 11, overflow: "hidden" },
  dropZone: { marginTop: 20, alignItems: "center", gap: 6, paddingVertical: 22, paddingHorizontal: 16, borderWidth: 1.5, borderStyle: "dashed", borderColor: "#9DB8A6", borderRadius: 14, backgroundColor: "#F7FAF5" },
  dropTitle: { color: G.ink, fontFamily: fonts.semibold, fontSize: 15 },
  fileChip: { marginTop: 12, flexDirection: "row", alignItems: "center", gap: 10, padding: 12, borderRadius: 12, backgroundColor: G.selected },
  fileName: { flex: 1, color: G.ink, fontFamily: fonts.medium, fontSize: 14 },
});
