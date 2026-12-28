import React, { useEffect, useRef, useState } from "react";
import { ActivityIndicator, BackHandler, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from "react-native";
import { Modal } from "@/src/components/Modal";
import { useLocalSearchParams, useRouter } from "expo-router";
import * as DocumentPicker from "expo-document-picker";
import { ArrowRight, Check, Copy, FileText, Pencil, ShieldCheck, UploadCloud, X } from "lucide-react-native";
import { api } from "@/src/api/client";
import { useAuth } from "@/src/auth/AuthContext";
import { BlurCard } from "@/src/components/BlurCard";
import { FOCUS as G } from "@/src/features/common/focus";
import { FlowButton, FlowScreen, FlowSheet, flowStyles as f } from "@/src/features/common/FlowScreen";
import { fonts } from "@/src/theme/tokens";
import { errorText as programErrorText } from "@/src/features/brief/recordApi";
import { untag } from "@/src/features/brief/timeline";
import {
  anchorName, anchorText, answeredCount, askedPerPatient, BriefQuestions, BriefSchedule, scheduleHeading, spanText, UnfinishedSchedule,
} from "@/src/features/brief/BriefViews";
import {
  answerBriefQuestions, BriefAnalysisError, chooseSavedSchedule, confirmBriefProtocol, getBriefJob, getBriefReadiness, listTrialDrafts, finishSchedule, saveTrialBrief,
  readBriefAgain, startBriefAnalysis, updateTrialDraft, waitForBriefJob, type BriefAnswer, type BriefJob, type BriefView,
} from "@/src/features/brief/api";
import { useStayWhile } from "@/src/auth/StillThere";
import { approvedBy } from "@/src/features/brief/approval";
import { SavedSchedulePrompt, WhichVersion } from "@/src/features/brief/SavedSchedule";
import { briefJobStopped, longDay } from "@/src/features/brief/versionWords";
import { KindOfTrial, type TrialKind } from "@/src/components/KindOfTrial";
import { ChooseTeam } from "@/src/features/trial-team/ChooseTeam";
import { chosenBody, type Candidates } from "@/src/features/trial-team/words";

type Source = "registry" | "organization" | "upload";
type TrialStatus = "active" | "completed" | "terminated";
type Step = "id" | "analysing" | "version" | "questions" | "details" | "schedule" | "team" | "saved";
type Details = {
  ctri_number: string;
  trial_kind: TrialKind;
  cdsco_number: string;
  title: string;
  phase: string;
  indications: string[];
  drug: string;
  duration: string;
  target_enrollment: string;
  total_visits: string;
  status: TrialStatus;
  /** A CRO only: the sponsor it runs the trial for. Shown, and opens nothing for anybody. */
  sponsor: string;
};
const EMPTY: Details = {
  ctri_number: "",
  trial_kind: "",
  cdsco_number: "",
  title: "",
  phase: "",
  indications: [],
  drug: "",
  duration: "",
  target_enrollment: "",
  total_visits: "",
  status: "active",
  sponsor: "",
};
const PHASES = [
  "Phase 1",
  "Phase 1/Phase 2",
  "Phase 2",
  "Phase 2/Phase 3",
  "Phase 3",
  "Phase 3/Phase 4",
  "Phase 4",
  "Post Marketing Surveillance",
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
  postmarketingsurveillance: "Post Marketing Surveillance",
  postmarketingservilliance: "Post Marketing Surveillance",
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
    trial_kind: raw?.trial_kind || "",
    cdsco_number: raw?.cdsco_number || "",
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
    sponsor: raw?.sponsor || "",
  };
}

/** Of the answers kept earlier, the ones to questions that are open now. */
function fitting(job: BriefJob, answers?: Record<string, BriefAnswer>): Record<string, BriefAnswer> {
  return Object.fromEntries((job.questions ?? []).filter((q) => answers?.[q.id]).map((q) => [q.id, answers![q.id]]));
}

/** Keeps the text as it is typed (a comma can be erased again); the list is made from it. */
function IndicationField({ value, onChange }: { value: string[]; onChange: (value: string[]) => void }) {
  const [text, setText] = useState(value.join(", "));
  return <SheetField label="Indication" testID="trial-condition" value={text} placeholder="e.g. Type 1 diabetes"
    onChange={(next) => { setText(next); onChange(next.split(",").map((item) => item.trim()).filter(Boolean)); }} />;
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
  const [stages, setStages] = useState<BriefJob["stages"]>([]);
  const [uploadName, setUploadName] = useState("");
  const [showEdit, setShowEdit] = useState(false);
  const [err, setErr] = useState("");
  // The organization's own trial with this protocol ID (without an id when only the save found it).
  const [same, setSame] = useState<{ id?: string; protocol_id?: string; title: string } | null>(null);
  const [duplicateOk, setDuplicateOk] = useState(false);
  const [saving, setSaving] = useState(false);
  const [createdTrialId, setCreatedTrialId] = useState<string | null>(null);
  const createdWith = useRef("");      // the details the created trial holds
  // An administrator who is not a PI or CRC says who works on the trial: without that nobody could open it.
  const asksTeam = (user?.role === "site" || user?.role === "smo") && !createdTrialId;
  const steps = asksTeam ? 6 : 5;
  const [people, setPeople] = useState<Candidates | null>(null);
  const [team, setTeam] = useState<string[]>([]);
  const chosen = people ? team.filter((id) => people.people.some((p) => p.id === id)) : [];
  const [showCreateConfirmation, setShowCreateConfirmation] = useState(true);
  // What would stop or weaken a real (paid) run on this server, shown before the upload starts.
  const [readiness, setReadiness] = useState<{ id: string; ok: boolean; blocking: boolean; detail: string }[]>([]);
  // The protocol brief: questions -> brief -> schedule.
  const [bJob, setBJob] = useState<BriefJob | null>(null);
  const [bView, setBView] = useState<BriefView | null>(null);
  /** The file was no study protocol: nothing was sent (no. 238). */
  const [refused, setRefused] = useState<{ message: string; pages: number } | null>(null);
  const [bAnswers, setBAnswers] = useState<Record<string, BriefAnswer>>({});
  const [bSavedVersion, setBSavedVersion] = useState(0);
  const [approved, setApproved] = useState("");
  const [bReady, setBReady] = useState(false);
  const [bBusy, setBBusy] = useState(false);
  const [finishFailed, setFinishFailed] = useState(false);
  // The analysed file, kept on the server as this user's draft until the trial is saved (home dashboard asks).
  const [draftSha, setDraftSha] = useState("");
  const [resuming, setResuming] = useState(false);
  const { draft: draftParam } = useLocalSearchParams<{ draft?: string }>();
  const resumed = useRef(false);
  useEffect(() => {
    getBriefReadiness().then((b) => setReadiness(b.checks.filter((c) => !c.ok))).catch(() => setReadiness([]));
  }, []);
  const keepDraft = (patch: { details?: Details; protocolId?: string; source?: Source | null; trialId?: string; team?: string[]; answers?: Record<string, BriefAnswer> }, sha = draftSha) => {
    if (!sha) return;
    updateTrialDraft(sha, { details: patch.details, protocolId: patch.protocolId, source: patch.source ?? undefined, trialId: patch.trialId, team: patch.team, answers: patch.answers }).catch(() => {});
  };
  // Opened from the dashboard's "This trial is not saved" pop-up: pick up where the user left off.
  useEffect(() => {
    const sha = typeof draftParam === "string" ? draftParam : "";
    if (!sha || resumed.current) return;
    resumed.current = true;
    setShowCreateConfirmation(false);   // confirmed before the upload that made this draft
    setResuming(true);
    (async () => {
      try {
        const d = (await listTrialDrafts()).find((x) => x.fileSha256 === sha);
        if (!d?.jobId) { setErr("This unsaved trial is no longer available. Upload the protocol again."); return; }
        setDraftSha(sha); setUploadName(d.fileName || "");
        if (d.trialId) setCreatedTrialId(d.trialId);     // made before, but its schedule could not be attached: this one is finished
        // First what was typed or looked up before: the questions come before the details, and need them too.
        setProtocolId(d.protocolId || "");
        setSource((d.source as Source) || null);
        setTeam(d.team || []);
        if (d.details) setDetails(normalized(d.details));
        const job = await getBriefJob(d.jobId);
        setBJob(job); setStages(job.stages);
        if (job.status === "questions") { setBAnswers(fitting(job, d.answers)); go("questions"); return; }
        // It stopped after the questions were answered: the answers are kept, and the reading goes on from there.
        if (job.status === "failed" && job.asked?.length) { go("questions"); return; }
        if (job.status !== "done" || !job.result) {
          setErr(job.error?.message || "This protocol was not read to the end. Upload it again: what was already read is reused.");
          return;
        }
        setBView(job.result);
        if (!d.details) setDetails(fromProtocol(EMPTY, job.result));
        if (!d.protocolId) setProtocolId(untag(job.result.protocol.id || ""));
        setSource((d.source as Source) || "upload");
        go(d.details ? "schedule" : "details");
      } catch (error: any) {
        setErr(programErrorText(error, "Couldn't open the unsaved trial."));
      } finally { setResuming(false); }
    })();
  }, [draftParam]);
  // What was picked or typed under the questions is kept with the unsaved trial, also when the app is closed.
  const waitingAnswers = useRef<{ sha: string; answers: Record<string, BriefAnswer> } | null>(null);
  const sendAnswers = useRef(() => {});
  sendAnswers.current = () => {
    const kept = waitingAnswers.current;
    waitingAnswers.current = null;
    if (kept) keepDraft({ answers: kept.answers }, kept.sha);
  };
  const changeAnswers = (answers: Record<string, BriefAnswer>) => {
    setBAnswers(answers); setErr("");
    if (bJob?.fileSha256) waitingAnswers.current = { sha: bJob.fileSha256, answers };
  };
  useEffect(() => {
    const timer = setTimeout(() => sendAnswers.current(), 700);
    return () => clearTimeout(timer);
  }, [bAnswers]);
  useEffect(() => () => sendAnswers.current(), []);
  const uploadBlocked = readiness.some((c) => c.blocking);

  const update = (patch: Partial<Details>) => setDetails((current) => ({ ...current, ...patch }));
  /** The title, and for a CRO the sponsor, as the protocol says them; only where nothing was typed. */
  const fromProtocol = (now: Details, view: BriefView): Details => ({
    ...now, title: now.title.trim() ? now.title : untag(view.protocol.title),
    sponsor: now.sponsor.trim() || user?.role !== "cro" ? now.sponsor : untag(view.protocol.sponsor || ""),
  });
  const go = (next: Step) => { setErr(""); setStep(next); scrollRef.current?.scrollTo({ y: 0, animated: false }); };

  const changeProtocolId = (value: string) => {
    setProtocolId(value);
    setSource(null);
    setDetails(EMPTY);
    setBJob(null); setBView(null); setBAnswers({});
    setCreatedTrialId(null); setBSavedVersion(0);      // another protocol is another trial, never saved onto the first one
    setErr("");
  };

  // The protocol of this page was read already (to its questions, or to its end).
  const canGoOn = !!bView || bJob?.status === "questions" || (bJob?.status === "failed" && !!bJob.asked?.length);
  const goOn = () => go(bJob?.status === "questions" || (!bView && bJob?.asked?.length) ? "questions" : "details");

  /** `again`: the person was told the organization already has this trial and wants another one. */
  const lookup = async (again = false) => {
    const id = protocolId.trim();
    if (!id) return;
    if (canGoOn || source) { goOn(); return; }      // came back to this page: what was typed stays, nothing is asked a second time
    setLookingUp(true);
    setErr("");
    try {
      const response = await api.get("/protocols/lookup", { params: { protocol_id: id } });   // an ID can have a slash in it
      if (response.data?.existing && !again) { setSame(response.data.existing); return; }
      if (response.data?.found) {
        setProtocolId(response.data.protocol_id || id);
        setDetails(normalized(response.data.details));
        setSource(response.data.source === "organization" ? "organization" : "registry");
        go("details");
      } else {
        upload();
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

  /** Follow a protocol-brief job to its questions or to the finished brief + template. */
  const followBrief = async (run: number, job: BriefJob) => {
    setStages(job.stages);
    const got = briefJobStopped(job) ? job
      : await waitForBriefJob(job.job_id, (j) => { if (run === analysisRun.current) setStages(j.stages); });
    if (run !== analysisRun.current) return;
    setBJob(got);
    if (got.fileSha256) setDraftSha(got.fileSha256);     // reading it again, or a copy, has its own
    if (got.status === "confirm") { go("version"); return; }
    if (got.status === "match" || got.status === "different") return;     // the pop-up over this screen
    if (got.status === "questions") {
      if (source && got.fileSha256) keepDraft({ details, protocolId: protocolId.trim(), source }, got.fileSha256);
      const kept = await listTrialDrafts().then((all) => all.find((d) => d.fileSha256 === got.fileSha256)?.answers, () => undefined);
      if (run !== analysisRun.current) return;
      setBAnswers((now) => fitting(got, { ...kept, ...now })); go("questions"); return;
    }
    setBView(got.result || null);
    if (!source) setSource("upload");
    const read = got.result;
    if (read) setDetails((now) => fromProtocol(now, read));
    if (!protocolId.trim() && got.result?.protocol.id) setProtocolId(untag(got.result.protocol.id));
    if (source && got.result?.fileSha256) keepDraft({ details, protocolId: protocolId.trim(), source }, got.result.fileSha256);
    go(source === "registry" || source === "organization" ? "schedule" : "details");
  };

  /** Read the upload into a protocol brief, ask the reviewer, then write the schedule template. */
  const runBrief = async () => {
    const run = ++analysisRun.current;
    setShowUpload(false); setRefused(null); setStages([]); setBJob(null); setBView(null); setBAnswers({});
    setUploadName(picked?.name || "protocol.pdf");
    go("analysing");
    try {
      const started = await startBriefAnalysis(picked, protocolId.trim());
      if (run !== analysisRun.current) return;
      if (started.fileSha256) setDraftSha(started.fileSha256);
      await followBrief(run, started);
    } catch (error: any) {
      if (run !== analysisRun.current) return;
      const why = error?.response?.data?.detail;
      if (why?.code === "not_a_protocol") { setRefused({ message: why.message, pages: why.pages || 0 }); return; }      // said on this page
      go("id"); setShowUpload(true);
      setErr(error instanceof BriefAnalysisError ? error.message : programErrorText(error, "We could not read this protocol. Check the file and try again."));
    }
  };

  /** Send what the person said, then follow the job on. An error is shown where they said it; one of the reading, at the start. */
  const answerJob = async (send: (jobId: string) => Promise<BriefJob>, back: Step, failed: string) => {
    if (!bJob) return;
    const run = ++analysisRun.current;
    const askedNow = [...(bJob.asked ?? []), ...(bJob.questions ?? []).filter((q) => bAnswers[q.id]).map((q) => ({ ...q, answer: bAnswers[q.id] }))];
    let sent = false;
    setBBusy(true); setErr("");
    try {
      const next = await send(bJob.job_id);
      if (run !== analysisRun.current) return;
      sent = true;
      setBJob(next); go("analysing"); setBBusy(false);
      await followBrief(run, next);
    } catch (error: any) {
      if (run !== analysisRun.current) return;
      // The reading stopped after the answers were sent: this page offers to go on with it (bJob "failed").
      if (sent && back === "questions") setBJob((job) => job && ({ ...job, status: "failed", asked: job.asked?.length ? job.asked : askedNow }));
      go(sent && back !== "questions" ? "id" : back);
      setErr(error instanceof BriefAnalysisError ? error.message : programErrorText(error, failed));
    } finally { if (run === analysisRun.current) setBBusy(false); }
  };
  const submitBriefAnswers = () => answerJob((id) => answerBriefQuestions(id, bAnswers), "questions", "The answers could not be saved. Try again.");
  const readAgain = () => answerJob(readBriefAgain, "questions", "The reading could not go on. Try again.");
  const stopped = bJob?.status === "failed";
  // Its answer comes by itself, so nobody touches the page for a while.
  useStayWhile(bBusy || (step === "analysing" && !stopped && bJob?.status !== "match" && bJob?.status !== "different"));
  // Answered already: shown again, in the order they were asked.
  const asked = bJob?.asked ?? [];

  /** Writes only what is missing. Paid, so it starts on a press only. */
  const finish = async () => {
    if (!bJob) return;
    const run = ++analysisRun.current;
    setBBusy(true); setErr(""); setFinishFailed(false);
    try {
      const started = await finishSchedule(bJob.job_id);
      const got = briefJobStopped(started) ? started : await waitForBriefJob(started.job_id);
      if (run !== analysisRun.current) return;
      setBJob(got); setStages(got.stages);
      if (got.result) setBView(got.result);
      setFinishFailed(!got.result?.template);
    } catch {
      if (run === analysisRun.current) setFinishFailed(true);
    } finally { if (run === analysisRun.current) setBBusy(false); }
  };

  const analyse = () => {
    if (!picked || uploadBlocked) return;
    return runBrief();
  };

  const otherFile = () => { analysisRun.current += 1; setRefused(null); go("id"); upload(); };
  const cancelAnalysis = () => { analysisRun.current += 1; go(bView ? "schedule" : bJob?.status === "questions" ? "questions" : "id"); setBBusy(false); };

  // One step back, for the arrow and the phone's Back button alike. False: this page has none, the phone leaves Add Trial.
  const stepBack = (): boolean => {
    if (saving || (bBusy && step !== "analysing")) return true;
    if (step === "questions" || step === "version") go("id");
    else if (step === "details") go(asked.length ? "questions" : "id");
    else if (step === "schedule") go("details");
    else if (step === "team") go("schedule");
    else if (step !== "analysing") return false;        // while it reads, only Cancel leaves the page
    return true;
  };
  const back = useRef(stepBack);
  back.current = stepBack;
  useEffect(() => {
    const listener = BackHandler.addEventListener("hardwareBackPress", () => back.current());
    return () => listener.remove();
  }, []);

  const indications = details.indications.map((item) => item.trim()).filter(Boolean);
  const missingRequired = [
    !details.title.trim() ? "Title" : "", !details.phase ? "Phase" : "", !indications.length ? "Indication" : "",
  ].filter(Boolean);

  const upload = () => { setPicked(null); setShowUpload(true); };

  const save = async (again = duplicateOk) => {
    // No trial without a schedule (owner, 2026-12-28): nothing is made or changed before the protocol was read.
    if (!bView?.template) { go("schedule"); return; }
    if (missingRequired.length) { go("details"); setErr(`Add: ${missingRequired.join(", ")}.`); return; }
    if (asksTeam && !chosen.length) { go("team"); return; }
    setSaving(true);
    setErr("");
    try {
      const typed = {
        title: details.title.trim(),
        phase: details.phase,
        condition: indications.join(", "),
        indications,
        drug: details.drug.trim(),
        duration: details.duration.trim(),
        target_enrollment: details.target_enrollment ? Number(details.target_enrollment) : null,
        total_visits: details.total_visits ? Number(details.total_visits) : null,
        ctri_number: details.ctri_number.trim(),
        trial_kind: details.trial_kind || "",
        cdsco_number: (details.cdsco_number || "").trim(),
        status: details.status,
        ...(user?.role === "cro" ? { sponsor_shown: details.sponsor.trim() } : {}),
        recruitment_status: details.status === "active" ? "recruiting" : "closed",
      };
      // Created already, but its schedule could not be saved: what was changed since goes to that trial.
      const response = createdTrialId
        ? createdWith.current === JSON.stringify(typed) ? null : await api.patch(`/trials/${createdTrialId}`, typed)
        : await api.post("/trials", { ...typed, protocol_id: protocolId.trim(), description: "", sponsor_name: "", approved: true, allow_duplicate: again, draft: bView.fileSha256,
          ...(asksTeam && people ? (({ people: team, invitations: team_invitations }) => ({ team, team_invitations }))(chosenBody(people.people, chosen)) : {}) });
      const trialId: string = createdTrialId || response?.data.id;
      createdWith.current = JSON.stringify(typed);
      setCreatedTrialId(trialId);
      // Read again meanwhile: the new reading's draft knows the trial too.
      if (createdTrialId) keepDraft({ trialId }, bView.fileSha256);
      try {
        const savedB = await saveTrialBrief(trialId, bView.fileSha256, bSavedVersion);
        setBSavedVersion(savedB.version);
        setBReady(savedB.status === "ready");
        setApproved(savedB.approved ? approvedBy(savedB.approved) : "");
      } catch (saveError: any) {
        setErr(`The trial was created, but its visit schedule could not be saved: ${
          programErrorText(saveError, saveError?.message || "unknown error")}. Press Approve and save again to retry.`);
        return;
      }
      go("saved");
    } catch (error: any) {
      // Only this save answers 409: the organization already has the protocol ID (a draft, or a colleague was quicker).
      if (error?.response?.status === 409) setSame({ title: error.response.data?.detail || "" });
      else setErr(error?.response?.data?.detail || "Could not save this trial.");
    } finally {
      setSaving(false);
    }
  };

  const trialName = details.title.trim() || protocolId.trim();
  const openTrial = () => createdTrialId && router.replace({ pathname: "/(app)/clinical/trial-summary", params: { id: createdTrialId } });

  return <>
    {step === "id" && <FlowScreen title="Add trial" step={1} steps={steps} onBack={() => router.back()} scrollRef={scrollRef}
      eyebrow="Protocol" heading="Enter the protocol ID"
      sub="If we have it on record, the details fill in. If not, you upload the protocol PDF.">
      <Text style={[f.label, { marginTop: 32 }]}>Protocol ID</Text>
      <View style={s.lookupRow}>
        <TextInput testID="trial-proto" value={protocolId} onChangeText={changeProtocolId} onSubmitEditing={() => void lookup()}
          placeholder="Enter protocol ID" placeholderTextColor={G.muted} autoCapitalize="characters"
          style={[f.input, s.lookupInput, !!protocolId && { borderColor: G.accent, borderWidth: 2 }]} />
        <Pressable testID="protocol-lookup" accessibilityRole="button" accessibilityLabel="Look up protocol"
          disabled={!protocolId.trim() || lookingUp} onPress={() => void lookup()}
          style={[s.lookupButton, (!protocolId.trim() || lookingUp) && { opacity: 0.4 }]}>
          {lookingUp ? <ActivityIndicator color="#FFFFFF" /> : <ArrowRight size={22} color="#FFFFFF" />}
        </Pressable>
      </View>
      <Text style={[f.hint, { marginTop: 10 }]}>For example an NCT number or your sponsor&apos;s study number.</Text>
      {resuming && <View style={{ flexDirection: "row", gap: 10, alignItems: "center", marginTop: 16 }}>
        <ActivityIndicator color={G.accent} /><Text style={f.hint}>Opening your unsaved trial…</Text></View>}
      {!!err && !showUpload && <Text style={[f.error, { marginTop: 12 }]}>{err}</Text>}
      {canGoOn && <View style={{ marginTop: 24 }}>
        <FlowButton testID="go-on" label={`Go on with ${uploadName || protocolId.trim() || "this protocol"}`} arrow onPress={goOn} />
      </View>}
    </FlowScreen>}

    {step === "analysing" && !!refused && <FlowScreen title="Add trial" step={2} steps={steps} onBack={otherFile} scrollRef={scrollRef} heading="Reading the protocol"
      footer={<FlowButton testID="choose-another-file" label="Choose another file" onPress={otherFile} />}>
      <View style={s.refusedFile}>
        <FileText size={22} color={G.muted} />
        <View style={{ flex: 1, minWidth: 0 }}>
          <Text style={s.stageLabel} numberOfLines={2}>{uploadName}</Text>
          {!!refused.pages && <Text style={f.hint}>{`${refused.pages} page${refused.pages === 1 ? "" : "s"}`}</Text>}
        </View>
      </View>
      <View testID="not-a-protocol" style={s.refused}><Text style={s.refusedText}>{refused.message}</Text></View>
    </FlowScreen>}

    {step === "analysing" && !refused && <FlowScreen title="Add trial" step={2} steps={steps} scrollRef={scrollRef}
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

    {step === "details" && <FlowScreen title="Add trial" step={4} steps={steps} onBack={stepBack} scrollRef={scrollRef}
      eyebrow="Trial details" heading="Are these details right?"
      sub={source === "upload" ? "Read from the protocol. Fix anything that is wrong." : "Found on record. Fix anything that is wrong."}
      footer={<>
        {!!missingRequired.length && <Text style={[f.hint, { textAlign: "center" }]}>Add {missingRequired.join(", ").toLowerCase()} to continue</Text>}
        <FlowButton testID="details-continue" label="Looks right" arrow disabled={!!missingRequired.length} onPress={() => { keepDraft({ details, protocolId: protocolId.trim(), source }); go("schedule"); }} />
      </>}>
      <View style={{ marginTop: 24 }}>
        {[
          ["Protocol ID", protocolId.trim(), false],
          ["Title", details.title.trim(), true],
          ["Phase", details.phase, true],
          ["Indication", indications.join(", "), true],
          ...(bView ? [["Version", untag(bView.protocol.version), false]] : []),
          ...(bView?.protocol.versionDate ? [["Version date", longDay(bView.protocol.versionDate), false]] : []),
          ...(user?.role === "cro" ? [["Sponsor", details.sponsor.trim(), false]] : []),
          ["Study drug", details.drug.trim(), false],
          ["Sample size", details.target_enrollment, false],
          ["Kind of trial", details.trial_kind === "academic" ? "Academic" : details.trial_kind ? "Regulatory" : "", false],
          ...(details.cdsco_number ? [["CDSCO number", details.cdsco_number.trim(), false]] : []),
          ["CTRI number", details.ctri_number.trim(), false],
        ].map(([label, value, required]) => <View key={String(label)} style={s.detailRow}>
          <Text style={s.detailLabel}>{label}</Text>
          <Text style={[s.detailValue, !value && { color: required ? G.error : G.amberText }]}>
            {value || (required ? "Required" : ["CTRI number", "Kind of trial"].includes(String(label)) ? "Not entered yet" : source === "upload" ? "Not in the protocol" : "Not given")}
          </Text>
        </View>)}
      </View>
      <Pressable testID="edit-details" accessibilityRole="button" onPress={() => setShowEdit(true)} style={s.editButton}>
        <Pencil size={16} color={G.accent} />
        <Text style={s.editText}>Edit details</Text>
      </Pressable>
      {!!err && <Text style={[f.error, { marginTop: 12 }]}>{err}</Text>}
    </FlowScreen>}

    {step === "questions" && bJob && bJob.status !== "questions" && <FlowScreen title="Add trial" step={3} steps={steps} onBack={stepBack} scrollRef={scrollRef}
      eyebrow="Questions" heading="Your answers"
      sub={stopped ? undefined : "These answers are in the schedule already."}
      footer={stopped ? <>
        <View testID="reading-stopped" style={s.stopped}>
          <Text style={s.stoppedText}>The reading stopped. Your answers are kept.</Text>
          {!!err && <Text style={[s.stoppedText, { fontFamily: fonts.regular }]}>{err}</Text>}
        </View>
        <FlowButton testID="read-again" label="Read again" loading={bBusy} onPress={() => void readAgain()} />
        <FlowButton testID="upload-another" label="Upload another file" variant="secondary" disabled={bBusy} onPress={() => { go("id"); upload(); }} />
      </> : <FlowButton testID="answers-continue" label="Continue" arrow onPress={() => go("details")} />}>
      <BriefQuestions questions={asked} answers={Object.fromEntries(asked.map((q) => [q.id, q.answer]))} />
    </FlowScreen>}

    {step === "questions" && bJob?.status === "questions" && <FlowScreen title="Add trial" step={3} steps={steps} onBack={stepBack} scrollRef={scrollRef}
      eyebrow="Questions" heading="Answer what the protocol leaves open"
      sub="Each answer changes visit dates, windows or which visits happen. The first option is what we recommend."
      footer={<>
        {!!err && <Text style={f.error}>{err}</Text>}
        <FlowButton testID="brief-answers-submit" loading={bBusy}
          label={`Use these answers (${answeredCount(bJob.questions ?? [], bAnswers)} of ${(bJob.questions ?? []).length})`}
          disabled={!answeredCount(bJob.questions ?? [], bAnswers)} onPress={() => submitBriefAnswers()} />
      </>}>
      <BriefQuestions questions={bJob.questions ?? []} answers={bAnswers} onAnswers={changeAnswers} />
    </FlowScreen>}

    {step === "version" && bJob?.confirm && <WhichVersion key={bJob.job_id} confirm={bJob.confirm} busy={bBusy} error={err} onBack={stepBack}
      onDone={(protocol) => answerJob((id) => confirmBriefProtocol(id, protocol), "version", "This could not be saved. Try again.")} />}

    {step === "schedule" && bView && <FlowScreen title="Add trial" step={5} steps={steps} onBack={stepBack} scrollRef={scrollRef}
      eyebrow="Visit schedule" heading={scheduleHeading(bView)}
      sub={!bView.template ? `We read the protocol. Dates count from ${anchorName(bView)}.` : bJob?.fromSaved ? "Your own copy of the saved schedule. Check it, then approve and save. Your changes stay in your organization."
        : `Check the schedule, then approve and save. Dates count from ${anchorName(bView)}.`}
      footer={<>
        {!!err && <Text style={f.error}>{err}</Text>}
        {!bView.template ? <UnfinishedSchedule onFinish={finish} busy={bBusy} failed={finishFailed} /> : asksTeam ? <FlowButton testID="schedule-continue" label="Continue" arrow disabled={bBusy} onPress={() => go("team")} />
          : <FlowButton testID="add-trial-submit" label="Approve and save" loading={saving} disabled={bBusy} onPress={() => save()} />}
      </>}>
      <BriefSchedule view={bView} pagesOf={bJob ? { job: bJob.job_id } : undefined} />
    </FlowScreen>}

    {step === "team" && bView && <FlowScreen title="Add trial" step={6} steps={6} onBack={stepBack} scrollRef={scrollRef}
      eyebrow="Trial team" heading="Who works on this trial?"
      sub={people?.nobody_works_here ? undefined : "Choose at least one PI or coordinator. They can open the trial at once and add the others."}
      footer={<>
        {!!err && <Text style={f.error}>{err}</Text>}
        <FlowButton testID="add-trial-submit" label="Approve and save" loading={saving} disabled={bBusy || !chosen.length} onPress={() => save()} />
      </>}>
      <ChooseTeam from={people} onLoaded={setPeople} picked={chosen} busy={saving}
        onPicked={(ids) => { setTeam(ids); setErr(""); keepDraft({ team: ids }); }}
        onInvite={() => router.push({ pathname: "/(app)/clinical/invite-member", params: { from: "add-trial" } })} />
    </FlowScreen>}

    {step === "schedule" && !bView && <FlowScreen title="Add trial" step={5} steps={steps} onBack={stepBack} scrollRef={scrollRef}
      eyebrow="Visit schedule" heading="No visit schedule yet"
      sub="Upload the protocol PDF. We build the visit schedule from it, and then you can save the trial."
      footer={<>
        {!!err && !showUpload && <Text style={f.error}>{err}</Text>}
        <FlowButton testID="schedule-upload" label="Upload protocol PDF" onPress={upload} />
      </>} />}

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
      <Text style={s.savedEyebrow}>Approved and saved</Text>
      <Text style={s.savedHeading}>{bReady ? `${trialName} is ready for patients` : `${trialName} is saved`}</Text>
      <Text style={s.savedSub}>{bReady
        ? `${bView.visits.length} visits${spanText(bView) ? ` over ${spanText(bView)}` : ""}. Each patient gets their own dates from their start date.`
        : "This schedule is not ready yet. No patients can be added."}</Text>
      <View style={s.savedCard}>
        {([["Protocol", [protocolId.trim(), details.phase].filter(Boolean).join(" · ")],
          ["Schedule starts at", anchorText(bView) || "Not stated"],
          ["Asked per patient", askedPerPatient(bView)], ["Approved by", approved]] as const).map(([k, v], i) =>
          <View key={k} style={[s.savedRow, i === 3 && { borderBottomWidth: 0 }]}><Text style={s.detailLabel}>{k}</Text>
            <Text style={s.savedValue}>{v}</Text></View>)}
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
          {uploadBlocked ? <>
            <View testID="reading-not-possible" style={[s.stopped, { marginTop: 14 }]}>
              <Text style={s.stoppedText}>Reading protocols is not possible right now. Please try again later or write to support.</Text>
            </View>
            <View style={{ marginTop: 20 }}><FlowButton label="Close" variant="secondary" onPress={() => setShowUpload(false)} /></View>
          </> : <>
          <Text style={[f.hint, { fontSize: 15, lineHeight: 22, marginTop: 8 }]}>Upload the protocol PDF. We read it and build the visit schedule for you to check.</Text>
          {!!err && <Text style={[f.error, { marginTop: 12 }]}>{err}</Text>}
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
            <FlowButton testID="analyse-protocol" label="Analyse protocol" disabled={!picked} onPress={analyse} />
          </View>
          </>}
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
      <IndicationField value={details.indications} onChange={(value) => update({ indications: value })} />
      {user?.role === "cro" && <SheetField label="Sponsor" testID="trial-sponsor" value={details.sponsor} placeholder="The company you run it for (optional)" onChange={(value) => update({ sponsor: value })} />}
      <SheetField label="Study drug" testID="trial-drug" value={details.drug} placeholder="Optional" onChange={(value) => update({ drug: value })} />
      <SheetField label="Duration" testID="trial-duration" value={details.duration} placeholder="e.g. 18 months (optional)" onChange={(value) => update({ duration: value })} />
      <View style={{ flexDirection: "row", gap: 12 }}>
        <View style={{ flex: 1 }}><SheetField label="Sample size" testID="trial-sample-size" value={details.target_enrollment} placeholder="Optional"
          numeric onChange={(value) => update({ target_enrollment: value.replace(/\D/g, "") })} /></View>
        <View style={{ flex: 1 }}><SheetField label="CTRI number *" testID="trial-ctri" value={details.ctri_number} placeholder="Can be added later"
          onChange={(value) => update({ ctri_number: value })} /></View>
      </View>
      <KindOfTrial kind={details.trial_kind || ""} cdsco={details.cdsco_number || ""} onChange={(trial_kind, cdsco_number) => update({ trial_kind, cdsco_number })} />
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

    {step === "analysing" && (bJob?.status === "match" || bJob?.status === "different") && !!bJob.match && <SavedSchedulePrompt
      match={bJob.match} other={bJob.status === "different"} busy={bBusy} error={err} onBack={cancelAnalysis}
      onChoice={(choice) => answerJob((id) => chooseSavedSchedule(id, choice), "analysing", "This did not work. Try again.")} />}

    {same && <BlurCard testID="same-protocol" icon={Copy} tone={G.accent} title={same.id === "" ? "Your company has this trial" : "You already have this trial"} onBack={() => setSame(null)}
      message={same.id ? `Your organization already has ${same.protocol_id}: ${same.title}` : same.title}
      actions={[
        ...(same.id ? [{ label: "Open that trial", go: () => { setSame(null); router.replace({ pathname: "/(app)/clinical/trial-summary", params: { id: same.id } }); } }] : []),
        { label: "Add it again anyway", go: () => { setDuplicateOk(true); setSame(null); void (same.id !== undefined ? lookup(true) : save(true)); } },
        { label: "Go back", go: () => setSame(null) },
      ]} />}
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
  stopped: { padding: 14, borderRadius: 14, gap: 4, backgroundColor: "rgba(194,48,48,0.09)" },
  stoppedText: { color: G.error, fontFamily: fonts.semibold, fontSize: 14, lineHeight: 20 },
  lookupRow: { flexDirection: "row", gap: 10, marginTop: 8 },
  lookupInput: { flex: 1, minHeight: 54, fontSize: 18, fontFamily: fonts.medium, letterSpacing: 1 },
  lookupButton: { width: 54, height: 54, borderRadius: 14, backgroundColor: G.accent, alignItems: "center", justifyContent: "center" },
  refusedFile: { flexDirection: "row", alignItems: "center", gap: 12, marginTop: 24, padding: 14, borderRadius: 12, borderWidth: 1, borderColor: G.line },
  refused: { marginTop: 14, padding: 14, borderRadius: 12, backgroundColor: G.redBg },
  refusedText: { color: G.redInk, fontFamily: fonts.medium, fontSize: 15, lineHeight: 22 },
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
  backdrop: { flex: 1, backgroundColor: "rgba(15,27,45,0.45)", justifyContent: "center", padding: 20 },
  dialog: { width: "100%", maxWidth: 440, maxHeight: "92%", alignSelf: "center", backgroundColor: "#FFFFFF", borderRadius: 22, padding: 24 },
  dialogTop: { flexDirection: "row", alignItems: "flex-start", justifyContent: "space-between" },
  dialogIcon: { width: 48, height: 48, borderRadius: 14, backgroundColor: G.tag, alignItems: "center", justifyContent: "center" },
  dialogTitle: { color: G.ink, fontFamily: fonts.semibold, fontSize: 22, lineHeight: 28, marginTop: 16 },
  dialogActions: { flexDirection: "row", gap: 10, marginTop: 20 },
  point: { flexDirection: "row", gap: 10 },
  pointNumber: { width: 22, height: 22, borderRadius: 11, backgroundColor: G.tag, color: G.accent, textAlign: "center", lineHeight: 22, fontFamily: fonts.bold, fontSize: 11, overflow: "hidden" },
  dropZone: { marginTop: 20, alignItems: "center", gap: 6, paddingVertical: 22, paddingHorizontal: 16, borderWidth: 1.5, borderStyle: "dashed", borderColor: "#A3B8D9", borderRadius: 14, backgroundColor: "#F7FAFE" },
  dropTitle: { color: G.ink, fontFamily: fonts.semibold, fontSize: 15 },
  fileChip: { marginTop: 12, flexDirection: "row", alignItems: "center", gap: 10, padding: 12, borderRadius: 12, backgroundColor: G.selected },
  fileName: { flex: 1, color: G.ink, fontFamily: fonts.medium, fontSize: 14 },
});
