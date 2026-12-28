import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import {
  AccessibilityInfo,
  ActivityIndicator,
  Animated,
  Easing,
  KeyboardAvoidingView,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  Text,
  TextInput,
  View,
} from "react-native";
import { Modal } from "@/src/components/Modal";
import { useLive } from "@/src/hooks/use-live";
import { OfflineSign } from "@/src/components/OfflineSign";
import { useReconnect } from "@/src/hooks/use-reconnect";
import { RefreshControl } from "@/src/components/RefreshControl";
import * as DocumentPicker from "expo-document-picker";
import { useLocalSearchParams, useRouter } from "expo-router";
import {
  AlertTriangle,
  Archive,
  ArrowLeft,
  CalendarDays,
  CalendarX2,
  EyeOff,
  Check,
  ChevronRight,
  Download,
  Eye,
  FileClock,
  FileText,
  FileWarning,
  FolderDown,
  MapPin,
  MoreVertical,
  Pencil,
  RefreshCw,
  Target,
  Trash2,
  Upload,
  UserPlus,
  UserRoundCheck,
  Users,
  X,
} from "lucide-react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { api } from "@/src/api/client";
import { errorText } from "@/src/api/errorText";
import { BlurCard } from "@/src/components/BlurCard";
import { WholeTrial } from "@/src/features/downloads/WholeTrial";
import { KindOfTrial, type TrialKind } from "@/src/components/KindOfTrial";
import { useAuth } from "@/src/auth/AuthContext";
import { getCanonicalSchedules } from "@/src/features/uctsm/api";
import type { CanonicalScheduleRow } from "@/src/features/uctsm/api";
import { audienceLabel, uploadHint } from "@/src/features/clinical/trialDocuments";
import { endedAs, takesNewPatients, trialStatus } from "@/src/features/clinical/trialFilters";
import { RemovedSites, type RemovedSite } from "@/src/features/sponsor/RemovedSites";
import { getBlinding, type Blinding } from "@/src/features/blinding/api";
import { getTrialBrief, type SavedBrief } from "@/src/features/brief/api";
import type {
  RecruitmentFunnel,
  SponsorTrialSubject,
} from "@/src/features/sponsor/types";
import { downloadFile, uploadFile, type UploadedFile } from "@/src/lib/upload";
import { downloadFile as saveFile } from "@/src/lib/downloadFile";
import { howFar, whyNotOpened, whyNotSent } from "@/src/lib/uploadRules";
import {
  formatIsoCalendarDate,
} from "@/src/lib/visit-timing";
import { colors, fonts, shadows } from "@/src/theme/tokens";
import { MessageAnchor, MessageLayer } from "@/src/components/MessageLayer";
import { refused, say } from "@/src/lib/messages";
import { FUNNEL, studyState } from "@/src/features/patient/studyState";
import { AddPeopleSheet } from "@/src/features/trial-team/AddPeopleSheet";
import { TeamCards } from "@/src/features/trial-team/TeamCards";
import { NOBODY, type TeamMember } from "@/src/features/trial-team/words";

type Trial = {
  id: string;
  protocol_id: string;
  title: string;
  phase?: string;
  condition?: string;
  drug?: string;
  status?: string;
  description?: string;
  sponsor_name?: string;
  /** Set when a CRO added the trial; then sponsor_name is the sponsor it runs it for, if it gave one. */
  cro_name?: string;
  duration?: string;
  target_enrollment?: number;
  recruitment_status?: string;
  ctri_number?: string;
  trial_kind?: TrialKind;
  cdsco_number?: string;
  created_by?: string;
  created_by_name?: string;
  created_by_organization?: string;
  /** "view": another organization, or a colleague, shared this trial with the reader. */
  access?: "full" | "view";
  shared_by?: string;
  /** Read only for everyone until its administrator brings it back. */
  archived?: boolean;
  /** A sponsor or CRO runs it in the app. */
  has_sponsor?: boolean;
  own_org_type?: string;
  /** The reader's organization is the sponsor that added it: it may take the whole trial out as one file. */
  whole_trial?: boolean;
  /** The reader may put colleagues on this trial; nobody of their organization can open it yet. */
  can_add_people?: boolean;
  /** A sponsor took the reader's hospital out of it: only its own patients go on. */
  removed_here?: boolean;
  nobody_yet?: boolean;
  created_at?: string;
  updated_at?: string;
  updated_by_name?: string;
  visits?: VisitTemplate[];
};

type VisitTemplate = {
  id: string;
  visit_number?: number;
  name: string;
  day_offset?: number | null;
  day_end?: number | null;
  hour_offset?: number | null;
  hour_end?: number | null;
  hour_offset_basis?: "absolute" | "within_day" | null;
  relative_to?: string | null;
  relative_offset_days?: number | null;
  source_day_label?: string | null;
  source_timing_label?: string | null;
  anchor_study_day?: 0 | 1 | null;
  includes_day_zero?: boolean | null;
  window_days?: number;
  window_before?: number | null;
  window_after?: number | null;
};

type RecruitmentPayload = {
  recruitment: RecruitmentFunnel;
  sites: {
    id: string;
    name: string;
    address?: string;
    city?: string;
    state?: string;
    target_enrollment?: number;
    enrolled: number;
    enrollment_pct: number;
    department?: string;
    pi_name?: string;
    pi_email?: string;
    pi_phone?: string;
    crc_name?: string;
    /** A hospital of an SMO: everybody who works on the trial there. */
    pi_names?: string[]; crc_names?: string[];
    /** Patients without one clear hospital: listed, but no hospital. */
    unclear?: boolean;
    recruitment?: RecruitmentFunnel;
  }[];
  removed_sites?: RemovedSite[];
};

const peopleAt = (site: RecruitmentPayload["sites"][number]) => site.pi_names ? site.pi_names.length + (site.crc_names?.length ?? 0) : [site.pi_name, site.crc_name].filter(Boolean).length;

type Version = {
  id: string;
  version?: number;
  version_note?: string;
  /** Only for the visit schedule read from the protocol. */
  saved_at?: string;
  in_use?: boolean;
  created_at?: string;
  created_by_name?: string;
  document_name?: string;
};

const EMPTY_FUNNEL: RecruitmentFunnel = {
  screened: 0,
  screen_fail: 0,
  randomized: 0,
  active: 0,
  withdrawn: 0,
  dropout: 0,
  follow_up: 0,
  completed: 0,
  ended: 0,
};

function useReducedMotion() {
  const [reduced, setReduced] = useState(false);
  useEffect(() => {
    let mounted = true;
    AccessibilityInfo.isReduceMotionEnabled()
      .then((value) => mounted && setReduced(value))
      .catch(() => undefined);
    const subscription = AccessibilityInfo.addEventListener("reduceMotionChanged", setReduced);
    return () => {
      mounted = false;
      subscription.remove();
    };
  }, []);
  return reduced;
}

function dateLabel(value?: string) {
  if (!value) return "Not recorded";
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime())
    ? value
    : parsed.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

const scheduledDateLabel = (value?: string) => formatIsoCalendarDate(value, value || "Not recorded");

const SCHEDULE_STATUS_LABELS: Record<string, string> = {
  DRAFT: "Draft",
  VALIDATION_REQUIRED: "Needs review",
  IN_REVIEW: "In review",
  APPROVED: "Approved",
  REJECTED: "Rejected",
  EXTRACTED: "Extracted",
};
function scheduleStatusLabel(status: string) {
  return SCHEDULE_STATUS_LABELS[status]
    || status.replace(/_/g, " ").toLowerCase().replace(/^./, (c) => c.toUpperCase());
}

export default function TrialSummary() {
  const router = useRouter();
  const { id, download: wanted } = useLocalSearchParams<{ id?: string; download?: string }>();
  const { user } = useAuth();
  const reducedMotion = useReducedMotion();
  const [trial, setTrial] = useState<Trial | null>(null);
  const [recruitment, setRecruitment] = useState<RecruitmentPayload>({
    recruitment: EMPTY_FUNNEL,
    sites: [],
  });
  const [subjects, setSubjects] = useState<SponsorTrialSubject[]>([]);
  const [team, setTeam] = useState<TeamMember[]>([]);
  const [documents, setDocuments] = useState<UploadedFile[]>([]);
  const [versions, setVersions] = useState<Version[]>([]);
  const [canonicalSchedules, setCanonicalSchedules] = useState<CanonicalScheduleRow[]>([]);
  // The protocol brief saved by Add Trial (brief_routes.py); 404 (or no access) just means none.
  const [briefSaved, setBriefSaved] = useState<SavedBrief | null>(null);
  const [blind, setBlind] = useState<Blinding | null>(null);
  const [loading, setLoading] = useState(true);
  const [refreshing, setRefreshing] = useState(false);
  const [error, setError] = useState("");
  const [uploading, setUploading] = useState(false);
  const [uploaded, setUploaded] = useState("");            // "45 of 100 MB"
  const uploadStop = useRef<AbortController | null>(null);
  const [downloading, setDownloading] = useState<string | null>(null);
  const [showActions, setShowActions] = useState(false);
  const [whole, setWhole] = useState(false);
  useEffect(() => { if (wanted === "1") setWhole(true); }, [wanted]);      // the notice "Your file is ready" opens it at once
  const [paper, setPaper] = useState(false);                     // the visit schedule is being made as a PDF
  const [addingPeople, setAddingPeople] = useState(false);
  const [showEdit, setShowEdit] = useState(false);
  const [savingEdit, setSavingEdit] = useState(false);
  const [editForm, setEditForm] = useState({
    title: "",
    phase: "",
    condition: "",
    drug: "",
    duration: "",
    target_enrollment: "",
    ctri_number: "",
    trial_kind: "" as TrialKind,
    cdsco_number: "",
    recruitment_status: "",
    description: "",
    sponsor: "",
  });
  // What is wrong in the edit form, beside its button, and the fields it is about.
  const [editError, setEditError] = useState("");
  const [removing, setRemoving] = useState<UploadedFile | null>(null);
  const [removeBusy, setRemoveBusy] = useState(false);
  const [removeError, setRemoveError] = useState("");
  const change = (patch: Partial<typeof editForm>) => { setEditForm((current) => ({ ...current, ...patch })); setEditError(""); };
  const load = useCallback(async () => {
    if (!id) {
      setError("This trial link is missing its record ID.");
      setLoading(false);
      setRefreshing(false);
      return;
    }
    try {
      const [trialRes, recruitmentRes, subjectsRes, teamRes, docsRes, versionsRes] =
        await Promise.all([
          api.get(`/trials/${id}`),
          api.get(`/trials/${id}/recruitment`),
          api.get(`/trials/${id}/subjects`),
          api.get(`/trials/${id}/team`),
          api.get(`/trials/${id}/documents`),
          api.get(`/trials/${id}/versions`),
        ]);
      setError("");
      setTrial(trialRes.data);
      setRecruitment(recruitmentRes.data);
      setSubjects(Array.isArray(subjectsRes.data) ? subjectsRes.data : []);
      setTeam(Array.isArray(teamRes.data) ? teamRes.data : []);
      setDocuments(Array.isArray(docsRes.data) ? docsRes.data : []);
      setVersions(Array.isArray(versionsRes.data) ? versionsRes.data : []);
      // A trial with no protocol extracted yet has no canonical schedule -
      // that is a normal state, not a load failure, so it is fetched and
      // failed independently of everything else on this page.
      try {
        setCanonicalSchedules((await getCanonicalSchedules(id)).schedules || []);
      } catch {
        setCanonicalSchedules([]);
      }
      try {
        setBriefSaved(await getTrialBrief(id));
        setBlind(await getBlinding(id).catch(() => null));
      } catch {
        setBriefSaved(null);
      }
    } catch (e: any) {
      setError(e?.response?.data?.detail || "Couldn't load this trial summary.");
    } finally {
      setLoading(false);
      setRefreshing(false);
    }
  }, [id]);

  useLive(load, 0);
  useReconnect(load);

  const target = Number(trial?.target_enrollment || 0);
  const protocolDocument = useMemo(
    () => documents.find((document) => document.kind === "protocol") || documents.find((document) => /protocol/i.test(document.name)),
    [documents],
  );
  const sponsorLike = user?.role === "sponsor" || user?.role === "cro";
  const viewOnly = trial?.access === "view";
  const reader = { sponsorLike, smo: trial?.own_org_type === "smo", hasSponsor: !!trial?.has_sponsor };
  const staff = user?.role === "pi" || user?.role === "crc";
  // Hospital people see and count only their own organization's patients, unless the owner shared the trial with their
  // organization; then its administrators see all of it.
  const ownOnly = !sponsorLike && !(viewOnly && !!trial?.shared_by && (!staff || !!user?.org_admin));
  // A shared trial and an archived one are only to read.
  const works = !viewOnly && !trial?.archived;
  // The administrator of a hospital or an SMO adds patients and files too, as in their console.
  const hospitalAdmin = (user?.role === "site" || user?.role === "smo") && !!user.org_admin;
  const canAddPatient = works && !!trial && takesNewPatients(trial) && (staff || hospitalAdmin);
  const openBlinding = () => router.push({ pathname: "/(app)/clinical/blinding", params: { id: trial!.id } } as any);
  const canEdit = works && (sponsorLike || (user?.role === "pi" && trial?.created_by === user.id));
  const canUpload = works && (sponsorLike || staff || hospitalAdmin);

  // Doc 9 - a subject linked to the canonical engine opens the full schedule
  // there (activities, conditional requirements, confinement, anchor status)
  // instead of the flat visit_instances list this used to fetch inline -
  // same screen `clinical/visit-detail.tsx` already links to for one patient.
  const openSubject = (subject: SponsorTrialSubject) => {
    if (subject.brief_schedule) {
      // Worked out on the server by the trial's protocol-brief template. A sponsor or CRO sees visits and dates only.
      if (sponsorLike) { router.push({ pathname: "/(app)/clinical/earlier-day", params: { id: subject.id } } as any); return; }
      router.push({ pathname: "/(app)/clinical/brief-patient", params: { id: subject.id } });
      return;
    }
    if (!subject.uctsm_patient_id) {
      // No schedule engine for this patient: site staff still get the patient's page (details, contact, visits).
      if (!sponsorLike) router.push({ pathname: "/(app)/clinical/visit-detail", params: { id: subject.id } });
      return;
    }
    router.push({
      pathname: "/(app)/clinical/patient-schedule",
      params: { patientId: subject.uctsm_patient_id, patientName: subject.subject_id },
    });
  };

  // Opened right after Add Trial, or by a link, there is no page before this one: Back goes Home.
  const goBack = () => (router.canGoBack() ? router.back() : router.replace("/"));

  const uploadDocument = async () => {
    if (!trial || uploading || !canUpload) return;
    try {
      const result = await DocumentPicker.getDocumentAsync({
        type: [
          "application/pdf",
          "image/png",
          "image/jpeg",
          "application/vnd.openxmlformats-officedocument.wordprocessingml.document",
        ],
        copyToCacheDirectory: true,
      });
      if (result.canceled || !result.assets[0]) return;
      setUploading(true); setUploaded("");
      const asset = result.assets[0];
      const stop = new AbortController();
      uploadStop.current = stop;
      await uploadFile(
        {
          uri: asset.uri,
          name: asset.name || "Trial document",
          mimeType: asset.mimeType || undefined,
          file: asset.file,
          size: asset.size,
        },
        { scopeType: "trial", scopeId: trial.id },
        { signal: stop.signal, onProgress: (sent, total) => setUploaded(sent >= total && howFar(sent, total) ? "Almost done" : howFar(sent, total)) },
      );
      await load();
      say("Document uploaded to this trial.");
    } catch (e: any) {
      const words = whyNotSent(e);
      if (words) refused("The document was not added.", { detail: words });
    } finally {
      uploadStop.current = null;
      setUploading(false);
    }
  };

  const download = async (document = protocolDocument) => {
    if (!document) {
      refused("The protocol file is not in this trial's documents yet.");
      return;
    }
    setDownloading(document.id);
    try {
      await downloadFile(document);
      say(`${document.name} is ready.`);
    } catch (e: any) {
      refused("Couldn't open this document.", { detail: whyNotOpened(e) });
    } finally {
      setDownloading(null);
    }
  };

  const downloadSchedule = async () => {
    if (!trial || !briefSaved) return;
    setPaper(true);
    try {
      await saveFile(`/trials/${trial.id}/brief/pdf`, `${trial.protocol_id || "Trial"} visit schedule version ${briefSaved.version}.pdf`, "application/pdf");
      say("The visit schedule is downloaded.");
    } catch (e: any) {
      refused("Couldn't download the visit schedule.", { detail: whyNotOpened(e) });
    } finally {
      setPaper(false);
    }
  };

  const openEdit = () => {
    if (!trial || !canEdit) return;
    setEditForm({
      title: trial.title || "",
      phase: trial.phase || "",
      condition: trial.condition || "",
      drug: trial.drug || "",
      duration: trial.duration || "",
      target_enrollment: trial.target_enrollment ? String(trial.target_enrollment) : "",
      ctri_number: trial.ctri_number || "",
      trial_kind: trial.trial_kind || "",
      cdsco_number: trial.cdsco_number || "",
      recruitment_status: trial.recruitment_status || trial.status || "",
      description: trial.description || "",
      sponsor: trial.sponsor_name || "",
    });
    setEditError("");
    setShowEdit(true);
  };

  const saveEdit = async () => {
    if (!trial || savingEdit || !canEdit) return;
    const missing = ([["title", "title"], ["phase", "phase"], ["condition", "condition"]] as const).find(([key]) => !editForm[key].trim());
    if (missing) { setEditError(`Write a ${missing[1]} first.`); return; }
    const targetEnrollment = editForm.target_enrollment.trim()
      ? Number(editForm.target_enrollment)
      : null;                       // emptied: the trial has no target any more
    if (targetEnrollment !== null && (!Number.isInteger(targetEnrollment) || targetEnrollment < 0)) {
      setEditError("Target enrollment must be a whole number.");
      return;
    }
    setSavingEdit(true);
    try {
      await api.patch(`/trials/${trial.id}`, {
        title: editForm.title.trim(),
        phase: editForm.phase.trim(),
        condition: editForm.condition.trim(),
        drug: editForm.drug.trim(),
        duration: editForm.duration.trim(),
        target_enrollment: targetEnrollment,
        ctri_number: editForm.ctri_number.trim(),
        trial_kind: editForm.trial_kind,
        cdsco_number: editForm.cdsco_number.trim(),
        recruitment_status: editForm.recruitment_status.trim(),
        description: editForm.description.trim(),
        ...(user?.role === "cro" ? { sponsor_shown: editForm.sponsor.trim() } : {}),
      });
      setShowEdit(false);
      await load();
      say("Trial details updated.");
    } catch (e: any) {
      setEditError(errorText(e, "Couldn't save the changes. Try again."));
    } finally {
      setSavingEdit(false);
    }
  };

  const removeDocument = async () => {
    if (!removing || removeBusy) return;
    setRemoveBusy(true); setRemoveError("");
    try {
      await api.delete(`/files/${removing.id}`);
      setDocuments((now) => now.filter((document) => document.id !== removing.id));
      say(`${removing.name} was removed.`);
      setRemoving(null);
      void load();
    } catch (e) {
      setRemoveError(errorText(e, "Couldn't remove this document. Try again."));
    } finally {
      setRemoveBusy(false);
    }
  };

  if (loading) {
    return (
      <View style={s.center}>
        <ActivityIndicator size="large" color={colors.primary} />
        <Text style={s.muted}>Loading trial summary…</Text>
      </View>
    );
  }

  if (!trial || error) {
    return (
      <View style={s.center}>
        <AlertTriangle size={30} color={colors.destructive} />
        <Text style={s.error}>{error || "Trial not found."}</Text>
        <Pressable
          onPress={() => { setLoading(true); load(); }}
          style={s.primaryButton}
        >
          <RefreshCw size={16} color={colors.white} />
          <Text style={s.primaryButtonText}>Try again</Text>
        </Pressable>
        <Pressable testID="trial-back" accessibilityRole="button" onPress={goBack} hitSlop={10} style={{ marginTop: 14 }}>
          <Text style={{ color: colors.primary }}>Go back</Text>
        </Pressable>
      </View>
    );
  }

  return (
    <View style={s.page}>
      <SafeAreaView edges={["top"]} style={s.header}>
        <Pressable testID="trial-back" accessibilityRole="button" accessibilityLabel="Back" onPress={goBack} hitSlop={10}>
          <ArrowLeft size={20} color={colors.white} />
        </Pressable>
        <View style={{ flex: 1 }}>
          <Text numberOfLines={1} style={s.headerTitle}>{trial.protocol_id}</Text>
        </View>
        <OfflineSign size={32} />
        <Pressable
          testID="trial-actions-menu"
          accessibilityLabel="Trial actions"
          accessibilityState={{ expanded: showActions }}
          onPress={() => setShowActions(true)}
          hitSlop={10}
          style={s.headerAction}
        >
          <MoreVertical size={20} color={colors.white} />
        </Pressable>
      </SafeAreaView>
      <MessageAnchor />

      <ScrollView
        contentContainerStyle={s.content}
        showsVerticalScrollIndicator={false}
        refreshControl={
          <RefreshControl
            refreshing={refreshing}
            onRefresh={() => { setRefreshing(true); load(); }}
            tintColor={colors.primary}
          />
        }
      >
        {trial.archived ? (
          <View testID="archived" style={s.viewOnly}>
            <Archive size={18} color={colors.warning} />
            <View style={{ flex: 1 }}>
              <Text style={s.viewOnlyTitle}>{user?.organization ? `Archived at ${user.organization}` : "Archived"}</Text>
              <Text style={s.viewOnlyText}>{`Everything can still be read. Nothing can be changed and no patients can be added here until your administrator brings it back. ${sponsorLike ? "The" : "Other"} hospitals are not affected.`}</Text>
            </View>
          </View>
        ) : null}
        {viewOnly ? (
          <View testID="view-only" style={s.viewOnly}>
            <Eye size={18} color={colors.primary} />
            <View style={{ flex: 1 }}>
              <Text style={s.viewOnlyTitle}>{trial.shared_by ? "Only looking" : "View only"}</Text>
              <Text style={s.viewOnlyText}>{!trial.shared_by ? "Your organization has patients in this trial. Only those patients are shown."
                : `You can read this trial, but you do not work on it.${ownOnly ? " Only your own organization's patients are shown." : ""}`}</Text>
            </View>
          </View>
        ) : null}
        {canEdit && !trial.ctri_number && !trial.archived && (
          <Pressable testID="no-ctri" accessibilityRole="button" onPress={openEdit} style={s.viewOnly}>
            <FileWarning size={18} color={colors.warning} />
            <View style={{ flex: 1 }}><Text style={s.viewOnlyTitle}>CTRI number not entered yet</Text><Text style={s.viewOnlyText}>Tap to enter it.</Text></View>
          </Pressable>
        )}
        {!!blind?.blinded && (
          <Pressable testID="trial-blinded" accessibilityRole="button" disabled={!blind.canMark && !blind.canName && !blind.unblinded} onPress={openBlinding} style={s.viewOnly}>
            <EyeOff size={18} color={colors.primary} />
            <View style={{ flex: 1 }}><Text style={s.viewOnlyTitle}>Blinded trial</Text>
              <Text style={s.viewOnlyText}>{blind.unblinded ? "You are unblinded. Tap to enter and see the treatment groups." : blind.canName || blind.canMark ? "Tap to choose who may see the treatment groups." : "Only unblinded people see the treatment groups."}</Text></View>
          </Pressable>
        )}
        <Entrance index={0} reduced={reducedMotion}>
          <View style={s.hero}>
            <View style={s.between}>
              <View style={s.protocolPill}><Text style={s.protocol}>{trial.protocol_id}</Text></View>
              <View testID="trial-status" style={[s.statusPill, endedAs(trial) === "terminated" && s.statusPillEnded]}>
                <View style={[s.statusDot, endedAs(trial) === "terminated" && { backgroundColor: "#F2A3A3" }]} />
                <Text style={[s.statusText, endedAs(trial) === "terminated" && { color: "#FAD4D4" }]}>{trialStatus(trial)}</Text>
              </View>
            </View>
            <Text style={s.heroTitle}>{trial.title}</Text>
            <View style={s.detailGrid}>
              {!!trial.ctri_number && <Detail label="CTRI number" value={trial.ctri_number} />}
              {!!trial.trial_kind && <Detail label="Kind of trial" value={trial.trial_kind === "academic" ? "Academic" : "Regulatory"} />}
              {!!trial.cdsco_number && <Detail label="CDSCO number" value={trial.cdsco_number} />}
              {!!trial.phase && <Detail label="Phase" value={trial.phase} />}
              {!!trial.condition && <Detail label="Disease" value={trial.condition} />}
              {!!trial.drug && <Detail label="Drug" value={trial.drug} />}
              {!!trial.duration && <Detail label="Duration" value={trial.duration} />}
              {!!trial.cro_name && !!trial.sponsor_name && <Detail label="Sponsor" value={trial.sponsor_name} />}
              {!!trial.cro_name && <Detail label="CRO" value={trial.cro_name} />}
              {!!trial.visits?.length && <Detail label="Total visits" value={String(trial.visits.length)} />}
            </View>
            <View style={s.heroFooter}>
              <UserRoundCheck size={14} color="rgba(255,255,255,0.8)" />
              <Text style={s.heroFooterText}>{trial.created_by_name ? `Added by ${[trial.created_by_name, trial.created_by_organization].filter(Boolean).join(", ")}` : `Sponsor ${trial.sponsor_name || "not entered"}`}</Text>
              <Text style={s.heroFooterDate}>{dateLabel(trial.created_at)}</Text>
            </View>
          </View>
        </Entrance>

        <Entrance index={1} reduced={reducedMotion}>
          <Section title={ownOnly ? "Recruitment · Your organization" : "Recruitment · Across All Sites"} icon={Target}>
            <View style={s.metrics}>
              <Metric label={ownOnly ? "Your Sites" : "Total Sites"} value={String(recruitment.sites.filter((x) => !x.unclear).length)} />
              <Metric label="Sample Size" value={target ? String(target) : "—"} />
            </View>
            <Funnel data={recruitment.recruitment} />
          </Section>
        </Entrance>

        <Entrance index={2} reduced={reducedMotion}>
          <Section
            title="Sites · Recruitment Status"
            icon={MapPin}
            action={sponsorLike && works && user?.org_admin ? (
              <Pressable
                testID="add-site"
                onPress={() => router.push({ pathname: "/(app)/sponsor/sites", params: { add: "1", trialId: trial.id } })}
                style={s.inlineAction}
              >
                <Text style={s.inlineActionText}>Add Site</Text>
              </Pressable>
            ) : undefined}
          >
            {recruitment.sites.length ? recruitment.sites.map((site) => (
              <View key={site.id} style={s.siteCard}>
                <View style={s.between}>
                  <View style={{ flex: 1 }}>
                    <Text style={s.siteName}>{site.name}</Text>
                    {!![site.address, site.city, site.state].filter(Boolean).length && (
                      <View style={s.siteLocationRow}>
                        <MapPin size={11} color={colors.mutedFg} />
                        <Text style={s.siteMeta}>{[site.address, site.city, site.state].filter(Boolean).join(", ")}</Text>
                      </View>
                    )}
                    {site.unclear ? <Text style={s.siteMeta}>Check the PI and the coordinator of these patients.</Text>
                      : site.pi_names ? <>
                        <Text style={s.siteMeta}>PI: {site.pi_names.join(", ") || "none yet"}</Text>
                        {site.pi_names.length === 1 && !!site.pi_email && <Text style={s.siteMeta}>{site.pi_email}</Text>}
                        <Text style={s.siteMeta}>Coordinator: {site.crc_names?.join(", ") || "none yet"}</Text>
                      </> : <>
                        <Text style={s.siteMeta}>PI: {site.pi_name || "Not assigned"}{site.department ? `        Dept: ${site.department}` : ""}</Text>
                        {!!site.pi_email && <Text style={s.siteMeta}>{site.pi_email}</Text>}
                      </>}
                  </View>
                  {!!peopleAt(site) && (
                    <View style={s.sitePeoplePill}><Users size={11} color={colors.primaryDeep} /><Text style={s.sitePeopleText}>{peopleAt(site)}</Text></View>
                  )}
                </View>
                <Funnel data={site.recruitment || EMPTY_FUNNEL} compact />
              </View>
            )) : <Empty text={ownOnly ? "Your organization has no site in this trial yet." : "No trial sites are assigned yet."} />}
            {trial.removed_here && !sponsorLike ? <Empty text="Your hospital was removed from this trial. You keep your patients here. No new patients can be added." /> : null}
            {recruitment.removed_sites?.length ? <RemovedSites trialId={trial.id} sites={recruitment.removed_sites} onChanged={load} /> : null}
          </Section>
        </Entrance>

        <Entrance index={3} reduced={reducedMotion}>
          <Section
            title="Trial team"
            icon={Users}
            action={trial.can_add_people ? (
              <Pressable testID="add-person" accessibilityRole="button" onPress={() => setAddingPeople(true)} hitSlop={8} style={s.inlineAction}>
                <UserPlus size={13} color={colors.info} />
                <Text style={s.inlineActionText}>Add person</Text>
              </Pressable>
            ) : undefined}
          >
            {trial.nobody_yet ? <Empty text={NOBODY} /> : null}
            <TeamCards team={team} trialId={trial.id} trialName={trial.protocol_id || trial.title} orgAdmin={!!user?.org_admin} onChanged={load} />
            {!team.length && !trial.nobody_yet ? <Empty text="Assigned trial team members will appear here." /> : null}
          </Section>
        </Entrance>

        <Entrance index={4} reduced={reducedMotion}>
          <Section
            title="Patients"
            icon={UserRoundCheck}
            action={canAddPatient ? (
              <Pressable
                testID="add-patient"
                onPress={() => router.push({
                  pathname: "/(app)/clinical/add-patient",
                  params: { trialId: trial.id },
                })}
                style={s.inlineAction}
              >
                <UserPlus size={13} color={colors.info} />
                <Text style={s.inlineActionText}>Add Patient</Text>
              </Pressable>
            ) : undefined}
          >
            {subjects.length ? subjects.map((subject) => {
              const visit = subject.current_visit;
              const state = studyState(subject.current_visit?.status === "overdue" ? "overdue" : subject.status);
              return (
                <Pressable
                  key={subject.id}
                  testID={`subject-${subject.id}`}
                  onPress={() => openSubject(subject)}
                  // Only the patient's own PI and CRC open their page; a sponsor opens the de-identified schedule.
                  disabled={sponsorLike ? !(subject.uctsm_patient_id || subject.brief_schedule) : !subject.can_open}
                  style={s.subjectCard}
                >
                  <View style={s.between}>
                    <View style={s.subjectIdentity}>
                      <View style={s.subjectAvatar}>
                        <Text style={s.subjectAvatarText}>{subject.initials || "—"}</Text>
                      </View>
                      <View style={{ flex: 1 }}>
                        <Text style={s.subjectId}>{subject.subject_id}</Text>
                        <Text style={s.subjectMeta}>{subject.site} · {subject.visits_completed} {subject.visits_completed === 1 ? "visit" : "visits"} completed</Text>
                      </View>
                    </View>
                    <View style={[s.subjectStatusPill, { backgroundColor: state.color + "1A" }]}>
                      <Text style={[s.subjectStatus, { color: state.color }]}>{state.label}</Text>
                    </View>
                  </View>
                  <View style={s.patientVisitGrid}>
                    <PatientField label="VISIT NO." value={visit?.visit_number ? `Visit ${visit.visit_number}` : "—"} />
                    <PatientField label="VISIT NAME" value={visit?.name || "Not scheduled"} />
                    <PatientField label="VISIT TYPE" value={visit?.visit_type || "—"} />
                    <PatientField label="VISIT DATE" value={scheduledDateLabel(visit?.scheduled_date)} />
                  </View>
                  {(sponsorLike ? !!(subject.uctsm_patient_id || subject.brief_schedule) : subject.can_open) && (
                    <View style={s.subjectVisits}>
                      <Text style={s.viewScheduleLink}>
                        {subject.uctsm_patient_id || subject.brief_schedule ? "View protocol schedule ›" : "View patient ›"}
                      </Text>
                    </View>
                  )}
                </Pressable>
              );
            }) : <Empty text={ownOnly ? "Your organization has no patients in this trial yet." : "No patients are enrolled in this trial."} />}
            {!!subjects.length && (
              <Text style={s.privacy}>
                This summary uses study IDs and initials only. Direct patient identifiers remain within the clinical site.
              </Text>
            )}
          </Section>
        </Entrance>

        <Entrance index={5} reduced={reducedMotion}>
          <Section
            title="Visit schedule"
            icon={CalendarDays}
            // Only a trial with a schedule has versions to open: a trial without a saved brief (or older-engine
            // schedule) would land on the older engine's screen, whose protocol upload is switched off here.
            action={(briefSaved || canonicalSchedules.length > 0) && (
              // Screen H: which protocol/schedule version this trial's
              // patients are on. Visible to every role that can read the
              // trial, because a site has to be able to answer it too.
              // The single entry point for everything schedule-related -
              // viewing a draft, submitting it for review, approving or
              // rejecting it - so there is one path here, not several.
              <Pressable
                testID="open-schedule-versions"
                accessibilityRole="button"
                accessibilityLabel="Open protocol and schedule versions"
                onPress={() => router.push({
                  // A protocol-brief trial's schedule is its saved brief (the brief screen shows the current
                  // version); the schedule-versions screen belongs to the older schedule engine.
                  pathname: briefSaved ? "/(app)/sponsor/brief-review" : "/(app)/sponsor/schedule-versions",
                  params: { id: trial.id, trialName: trial.protocol_id || trial.title || "" },
                })}
                style={s.inlineAction}
              >
                <Text style={s.inlineActionText}>Versions</Text>
              </Pressable>
            )}
          >
            {briefSaved && (
              <Pressable
                testID="brief-schedule-summary"
                onPress={() => router.push({
                  pathname: "/(app)/sponsor/brief-review",
                  params: { id: trial.id, trialName: trial.protocol_id || trial.title || "" },
                })}
                style={s.versionRow}
              >
                <View style={s.versionBadge}><CalendarDays size={14} color={colors.primary} /></View>
                <View style={{ flex: 1 }}>
                  <Text style={s.versionTitle}>{`Visit schedule · version ${briefSaved.version}`}</Text>
                  <Text style={s.versionMeta}>
                    {`${briefSaved.view.visits.length} visits · ${briefSaved.view.inputs.length} inputs · `
                      + (briefSaved.status === "ready" ? "ready for patients" : "not ready yet")}
                  </Text>
                </View>
                <ChevronRight size={15} color={colors.mutedFg} />
              </Pressable>
            )}
            {briefSaved && (
              <Pressable testID="download-schedule" accessibilityRole="button" disabled={paper} onPress={() => void downloadSchedule()} style={s.versionRow}>
                <View style={s.versionBadge}>{paper ? <ActivityIndicator size="small" color={colors.primary} /> : <Download size={14} color={colors.primary} />}</View>
                <View style={{ flex: 1 }}>
                  <Text style={s.versionTitle}>Download</Text>
                  <Text style={s.versionMeta}>PDF with every visit, its days and tests, and who approved it</Text>
                </View>
              </Pressable>
            )}
            {canonicalSchedules.length ? canonicalSchedules.map((schedule) => (
              <Pressable
                key={schedule.schedule_version_id}
                testID={`schedule-summary-${schedule.schedule_version_id}`}
                onPress={() => router.push({
                  pathname: "/(app)/sponsor/protocol-schedule",
                  params: { id: trial.id, scheduleVersionId: schedule.schedule_version_id, trialName: trial.protocol_id || trial.title || "" },
                })}
                style={s.versionRow}
              >
                <View style={s.versionBadge}><Text style={s.versionBadgeText}>v{schedule.version_number}</Text></View>
                <View style={{ flex: 1 }}>
                  <Text style={s.versionTitle}>{schedule.name || "Schedule"}</Text>
                  <Text style={s.versionMeta}>
                    {scheduleStatusLabel(schedule.status)}
                    {schedule.patients ? ` · ${schedule.patients} patient${schedule.patients === 1 ? "" : "s"}` : ""}
                  </Text>
                </View>
                <ChevronRight size={15} color={colors.mutedFg} />
              </Pressable>
            )) : briefSaved ? null : <Empty text="This trial has no visit schedule, so it cannot take patients. Add the trial again with its protocol PDF." />}
          </Section>
        </Entrance>

        <Entrance index={6} reduced={reducedMotion}>
          <Section
            title="Documents"
            icon={FileClock}
          >
            {documents.length ? documents.map((document) => (
              <Pressable
                key={document.id}
                testID={`download-document-${document.id}`}
                onPress={() => download(document)}
                disabled={downloading === document.id}
                style={s.documentRow}
              >
                <View style={s.documentIcon}><FileText size={17} color={colors.info} /></View>
                <View style={{ flex: 1, minWidth: 0 }}>
                  <Text numberOfLines={1} style={s.documentName}>{document.name}</Text>
                  <Text style={s.documentMeta}>
                    {dateLabel((document as any).created_at)}
                    {document.size ? ` · ${Math.max(1, Math.round(document.size / 1024))} KB` : ""}
                  </Text>
                  {!!audienceLabel(document, reader) && (
                    <View testID={`document-audience-${document.id}`} style={[s.audience, document.audience !== "everyone" && s.audienceOwn]}>
                      <Text style={[s.audienceText, document.audience !== "everyone" && { color: colors.warning }]}>{audienceLabel(document, reader)}</Text>
                    </View>
                  )}
                </View>
                {downloading === document.id
                  ? <ActivityIndicator size="small" color={colors.info} />
                  : <Download size={16} color={colors.info} />}
                {document.can_remove && works && (
                  <Pressable testID={`remove-document-${document.id}`} accessibilityRole="button" accessibilityLabel={`Remove ${document.name}`} hitSlop={10}
                    onPress={() => { setRemoveError(""); setRemoving(document); }}>
                    <Text style={s.removeText}>Remove</Text>
                  </Pressable>
                )}
              </Pressable>
            )) : <Empty text="No persistent trial documents have been uploaded." />}

            <View style={s.versionDivider} />
            <Text style={s.smallCaps}>SCHEDULE VERSION HISTORY</Text>
            {versions.length ? versions.map((version) => (
              <View key={version.id} style={s.versionRow}>
                <View style={s.versionBadge}><Text style={s.versionBadgeText}>v{version.version || "—"}</Text></View>
                <View style={{ flex: 1 }}>
                  <Text style={s.versionTitle}>{version.saved_at ? `Version ${version.version}${version.in_use ? " · in use" : ""}`
                    : version.version_note || version.document_name || "Schedule version"}</Text>
                  <Text style={s.versionMeta}>
                    {version.saved_at ? `Saved on ${dateLabel(version.saved_at)}` : dateLabel(version.created_at)}
                    {version.created_by_name ? `${version.saved_at ? " by " : " · "}${version.created_by_name}` : ""}
                  </Text>
                </View>
              </View>
            )) : <Empty text="No schedule versions have been shared yet." />}
            {canUpload && (
              <Pressable
                testID="upload-document"
                onPress={uploadDocument}
                disabled={uploading}
                style={[s.uploadButton, uploading && s.disabled]}
              >
                {uploading
                  ? <ActivityIndicator size="small" color={colors.info} />
                  : <Upload size={14} color={colors.info} />}
                <Text style={s.uploadButtonText}>{uploading ? uploaded || "Uploading…" : "+ Upload Document"}</Text>
              </Pressable>
            )}
            {uploading && <Pressable testID="upload-cancel" accessibilityRole="button" onPress={() => uploadStop.current?.abort()} hitSlop={8} style={{ alignSelf: "center", paddingVertical: 8 }}>
              <Text style={s.uploadButtonText}>Cancel</Text>
            </Pressable>}
            {canUpload && <Text testID="upload-hint" style={s.uploadHint}>{uploadHint(reader)}</Text>}
          </Section>
        </Entrance>

        <Entrance index={7} reduced={reducedMotion}>
          <View style={s.actions}>
            {canEdit && (
              <Pressable testID="edit-trial" onPress={openEdit} style={s.secondaryButton}>
                <Pencil size={16} color={colors.primary} />
                <Text style={s.secondaryButtonText}>Edit Trial</Text>
              </Pressable>
            )}
            <Pressable
              testID="download-protocol"
              onPress={() => download()}
              disabled={!!downloading}
              style={[s.secondaryButton, !!downloading && s.disabled]}
            >
              <Download size={16} color={colors.primary} />
              <Text style={s.secondaryButtonText}>Download Protocol</Text>
            </Pressable>
          </View>
        </Entrance>
      </ScrollView>

      {whole && !!trial.whole_trial && <WholeTrial trialId={trial.id} onClose={() => setWhole(false)} />}
      {removing && <BlurCard testID="remove-document-card" icon={Trash2} tone={colors.destructive} title={`Remove ${removing.name}?`}
        message="Nobody in this trial will be able to open it any more." error={removeError} busy={removeBusy}
        onBack={removeBusy ? () => undefined : () => setRemoving(null)}
        actions={[{ label: removeBusy ? "Removing…" : "Remove", tone: colors.destructive, go: () => void removeDocument() }, { label: "Keep it", go: () => setRemoving(null) }]} />}
      {addingPeople ? <AddPeopleSheet trialId={trial.id} trialName={trial.protocol_id || trial.title} onClose={() => setAddingPeople(false)} onDone={load} /> : null}

      <Modal
        visible={showActions}
        transparent
        statusBarTranslucent
        animationType={reducedMotion ? "none" : "fade"}
        onRequestClose={() => setShowActions(false)}
      >
        <View style={s.actionMenuRoot}>
          <Pressable style={StyleSheet.absoluteFill} onPress={() => setShowActions(false)} />
          <View accessibilityRole="menu" style={s.actionMenu}>
            {canEdit && (
              <Pressable
                accessibilityRole="menuitem"
                onPress={() => { setShowActions(false); openEdit(); }}
                style={s.actionMenuItem}
              >
                <Pencil size={16} color={colors.mutedFg} />
                <Text style={s.actionMenuText}>Edit</Text>
              </Pressable>
            )}
            <Pressable
              accessibilityRole="menuitem"
              onPress={() => { setShowActions(false); void download(); }}
              style={s.actionMenuItem}
            >
              <Download size={16} color={colors.mutedFg} />
              <Text style={s.actionMenuText}>Download</Text>
            </Pressable>
            {!!trial.whole_trial && <Pressable
              testID="open-whole-trial"
              accessibilityRole="menuitem"
              onPress={() => { setShowActions(false); setWhole(true); }}
              style={s.actionMenuItem}
            >
              <FolderDown size={16} color={colors.mutedFg} />
              <Text style={s.actionMenuText}>Download the whole trial</Text>
            </Pressable>}
            {!!briefSaved && <Pressable
              testID="open-deviations"
              accessibilityRole="menuitem"
              onPress={() => { setShowActions(false); router.push({ pathname: "/(app)/clinical/deviations", params: { id: trial.id } } as any); }}
              style={s.actionMenuItem}
            >
              <CalendarX2 size={16} color={colors.mutedFg} />
              <Text style={s.actionMenuText}>Deviations</Text>
            </Pressable>}
            {!!blind && !blind.blinded && blind.canMark && blind.possible && <Pressable
              testID="open-blinding"
              accessibilityRole="menuitem"
              onPress={() => { setShowActions(false); openBlinding(); }}
              style={s.actionMenuItem}
            >
              <EyeOff size={16} color={colors.mutedFg} />
              <Text style={s.actionMenuText}>Mark as blinded</Text>
            </Pressable>}
          </View>
        </View>
        <MessageLayer inWindow />
      </Modal>

      <Modal
        visible={showEdit}
        transparent
        animationType={reducedMotion ? "none" : "slide"}
        onRequestClose={() => !savingEdit && setShowEdit(false)}
      >
        <KeyboardAvoidingView
          style={s.modalRoot}
          behavior={Platform.OS === "ios" ? "padding" : undefined}
        >
          <Pressable style={s.backdrop} onPress={() => !savingEdit && setShowEdit(false)} />
          <View style={s.editSheet}>
            <View style={s.sheetHandle} />
            <View style={s.sheetHeader}>
              <View style={{ flex: 1 }}>
                <Text style={s.sheetEyebrow}>TRIAL MANAGEMENT</Text>
                <Text style={s.sheetTitle}>Edit trial details</Text>
              </View>
              <Pressable onPress={() => setShowEdit(false)} disabled={savingEdit}>
                <X size={20} color={colors.foreground} />
              </Pressable>
            </View>
            <ScrollView
              contentContainerStyle={s.form}
              keyboardShouldPersistTaps="handled"
              showsVerticalScrollIndicator={false}
            >
              <EditField label="Title *" value={editForm.title} wrong={!!editError && !editForm.title.trim()} onChangeText={(value) => change({ title: value })} />
              {user?.role === "cro" && <EditField label="Sponsor" value={editForm.sponsor} onChangeText={(value) => change({ sponsor: value })} />}
              <View style={s.formRow}>
                <View style={{ flex: 1 }}><EditField label="Phase *" value={editForm.phase} wrong={!!editError && !editForm.phase.trim()} onChangeText={(value) => change({ phase: value })} /></View>
                <View style={{ flex: 1 }}><EditField label="Condition *" value={editForm.condition} wrong={!!editError && !editForm.condition.trim()} onChangeText={(value) => change({ condition: value })} /></View>
              </View>
              <View style={s.formRow}>
                <View style={{ flex: 1 }}><EditField label="Drug" value={editForm.drug} onChangeText={(value) => change({ drug: value })} /></View>
                <View style={{ flex: 1 }}><EditField label="Duration" value={editForm.duration} onChangeText={(value) => change({ duration: value })} /></View>
              </View>
              <EditField
                label="Target enrollment"
                value={editForm.target_enrollment}
                keyboardType="number-pad"
                onChangeText={(value) => change({ target_enrollment: value.replace(/\D/g, "") })}
              />
              <KindOfTrial kind={editForm.trial_kind} cdsco={editForm.cdsco_number} onChange={(trial_kind, cdsco_number) => change({ trial_kind, cdsco_number })} />
              <EditField label="CTRI number *" maxLength={60} placeholder="CTRI/2026/01/000000" value={editForm.ctri_number} onChangeText={(value) => change({ ctri_number: value })} />
              <EditField label="Recruitment status" value={editForm.recruitment_status} onChangeText={(value) => change({ recruitment_status: value })} />
              <EditField label="Description" value={editForm.description} onChangeText={(value) => change({ description: value })} multiline />
            </ScrollView>
            {!!editError && <View testID="edit-error" style={s.editError}><Text style={s.editErrorText}>{editError}</Text></View>}
            <View style={s.sheetActions}>
              <Pressable onPress={() => setShowEdit(false)} disabled={savingEdit} style={s.cancelButton}>
                <Text style={s.cancelText}>Cancel</Text>
              </Pressable>
              <Pressable onPress={saveEdit} disabled={savingEdit} style={[s.saveButton, savingEdit && s.disabled]}>
                {savingEdit ? <ActivityIndicator color={colors.white} /> : <Check size={17} color={colors.white} />}
                <Text style={s.saveText}>{savingEdit ? "Saving…" : "Save changes"}</Text>
              </Pressable>
            </View>
          </View>
        </KeyboardAvoidingView>
        <MessageLayer inWindow />
      </Modal>
    </View>
  );
}

function Entrance({
  index,
  reduced,
  children,
}: {
  index: number;
  reduced: boolean;
  children: React.ReactNode;
}) {
  const value = useRef(new Animated.Value(reduced ? 1 : 0)).current;
  useEffect(() => {
    if (reduced) {
      value.setValue(1);
      return;
    }
    Animated.timing(value, {
      toValue: 1,
      delay: index * 65,
      duration: 430,
      easing: Easing.out(Easing.cubic),
      useNativeDriver: true,
    }).start();
  }, [index, reduced, value]);
  return (
    <Animated.View
      style={{
        opacity: value,
        transform: [{
          translateY: value.interpolate({
            inputRange: [0, 1],
            outputRange: reduced ? [0, 0] : [14, 0],
          }),
        }],
      }}
    >
      {children}
    </Animated.View>
  );
}

function Section({
  title,
  icon: Icon,
  action,
  children,
}: {
  title: string;
  icon: any;
  action?: React.ReactNode;
  children: React.ReactNode;
}) {
  return (
    <View style={s.card}>
      <View style={s.sectionHead}>
        <View style={s.sectionIdentity}>
          <Icon size={16} color={colors.primary} />
          <Text style={s.sectionTitle}>{title}</Text>
        </View>
        {action}
      </View>
      {children}
    </View>
  );
}

function Detail({ label, value }: { label: string; value: string }) {
  return (
    <View style={s.detail}>
      <Text style={s.detailLabel}>{label}</Text>
      <Text numberOfLines={2} style={s.detailValue}>{value}</Text>
    </View>
  );
}

function PatientField({ label, value }: { label: string; value: string }) {
  return (
    <View style={s.patientField}>
      <Text style={s.patientFieldLabel}>{label}</Text>
      <Text numberOfLines={2} style={s.patientFieldValue}>{value}</Text>
    </View>
  );
}

function Metric({ label, value }: { label: string; value: string }) {
  return (
    <View style={s.metric}>
      <Text style={s.metricValue}>{value}</Text>
      <Text style={s.metricLabel}>{label}</Text>
    </View>
  );
}

function Funnel({ data, compact = false }: { data: RecruitmentFunnel; compact?: boolean }) {
  return (
    <View style={s.funnel}>
      {FUNNEL.map((field) => {
        return (
        <View key={field.key} style={[s.funnelCell, compact && s.funnelCellCompact, { backgroundColor: field.color + "1A" }]}>
          <Text style={[s.funnelValue, { color: field.color }]}>
            {Number(data?.[field.key] || 0)}
          </Text>
          <Text style={s.funnelLabel}>{field.label}</Text>
        </View>
      )})}
    </View>
  );
}

function EditField({
  label,
  multiline,
  wrong,
  ...props
}: React.ComponentProps<typeof TextInput> & { label: string; multiline?: boolean; wrong?: boolean }) {
  return (
    <View>
      <Text style={s.fieldLabel}>{label}</Text>
      <TextInput
        {...props}
        multiline={multiline}
        placeholderTextColor={colors.mutedFg}
        style={[s.input, multiline && s.textarea, wrong && s.inputWrong]}
      />
    </View>
  );
}

function Empty({ text }: { text: string }) {
  return <View style={s.empty}><Text style={s.emptyText}>{text}</Text></View>;
}

const s = StyleSheet.create({
  page: { flex: 1, backgroundColor: "#F5F7FA" },
  center: { flex: 1, padding: 28, alignItems: "center", justifyContent: "center", gap: 13, backgroundColor: colors.background },
  muted: { fontFamily: fonts.regular, fontSize: 12, color: colors.mutedFg },
  error: { textAlign: "center", fontFamily: fonts.regular, fontSize: 13, color: colors.destructive },
  header: { minHeight: 66, paddingHorizontal: 18, paddingTop: 7, paddingBottom: 11, flexDirection: "row", alignItems: "center", gap: 14, backgroundColor: "#0D2A4F" },
  headerEyebrow: { fontFamily: fonts.semibold, fontSize: 8, letterSpacing: 1.05, color: "rgba(255,255,255,0.62)" },
  headerTitle: { fontFamily: fonts.bold, fontSize: 14, color: colors.white },
  headerAction: { width: 34, height: 34, alignItems: "center", justifyContent: "center", borderRadius: 17 },
  content: { padding: 14, paddingBottom: 42, gap: 14 },
  hero: { padding: 18, borderRadius: 16, backgroundColor: "#123F80", ...shadows.sm },
  between: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 10 },
  protocolPill: { paddingHorizontal: 9, paddingVertical: 4, borderRadius: 999, backgroundColor: "rgba(255,255,255,0.13)" },
  protocol: { fontFamily: fonts.medium, fontSize: 9.5, color: colors.white },
  statusPill: { paddingHorizontal: 9, paddingVertical: 4, flexDirection: "row", alignItems: "center", gap: 4, borderRadius: 999, backgroundColor: "rgba(30,122,70,0.22)" },
  statusPillEnded: { backgroundColor: "rgba(194,48,48,0.55)" },
  statusDot: { width: 5, height: 5, borderRadius: 3, backgroundColor: "#79C58D" },
  statusText: { fontFamily: fonts.semibold, fontSize: 8.5, color: "#8FDA9F", textTransform: "capitalize" },
  heroTitle: { marginTop: 15, fontFamily: fonts.heading, fontSize: 17, lineHeight: 24, color: colors.white },
  heroTags: { flexDirection: "row", flexWrap: "wrap", gap: 6, marginTop: 12 },
  heroTag: { paddingHorizontal: 8, paddingVertical: 4, borderRadius: 999, backgroundColor: "rgba(255,255,255,0.16)" },
  heroTagText: { color: colors.white, fontFamily: fonts.semibold, fontSize: 8.5 },
  heroSponsor: { marginTop: 14, flexDirection: "row", alignItems: "center", gap: 6 },
  heroSponsorText: { flex: 1, fontFamily: fonts.medium, fontSize: 9.5, color: "rgba(255,255,255,0.88)" },
  detailGrid: { marginTop: 17, flexDirection: "row", flexWrap: "wrap", rowGap: 12 },
  detail: { width: "50%", paddingRight: 9 },
  detailLabel: { fontFamily: fonts.semibold, fontSize: 7.5, letterSpacing: 0.4, textTransform: "uppercase", color: "rgba(255,255,255,0.70)" },
  detailValue: { marginTop: 2, fontFamily: fonts.semibold, fontSize: 10.5, lineHeight: 14, color: colors.white },
  heroFooter: { marginTop: 15, paddingTop: 12, flexDirection: "row", alignItems: "center", gap: 6, borderTopWidth: 1, borderTopColor: "rgba(255,255,255,0.18)" },
  heroFooterText: { flex: 1, fontFamily: fonts.regular, fontSize: 8.5, color: "rgba(255,255,255,0.84)" },
  heroFooterDate: { width: 58, textAlign: "right", fontFamily: fonts.regular, fontSize: 8.5, color: "rgba(255,255,255,0.84)" },
  heroAudit: { display: "none", marginTop: 6, fontFamily: fonts.regular, fontSize: 8.5, lineHeight: 12, color: "rgba(255,255,255,0.62)" },
  card: { padding: 14, gap: 12, borderRadius: 15, borderWidth: 1, borderColor: "#DDE3EA", backgroundColor: "#FAFBFC", ...shadows.sm },
  sectionHead: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 8 },
  sectionIdentity: { flex: 1, flexDirection: "row", alignItems: "center", gap: 7 },
  sectionTitle: { fontFamily: fonts.semibold, fontSize: 12, color: colors.foreground },
  scheduleActions: { flexDirection: "row", alignItems: "center", gap: 8 },
  viewOnly: { flexDirection: "row", alignItems: "center", gap: 12, padding: 14, marginBottom: 12, borderRadius: 18, backgroundColor: colors.secondary },
  viewOnlyTitle: { fontFamily: fonts.bold, fontSize: 14, color: colors.foreground },
  viewOnlyText: { fontFamily: fonts.regular, fontSize: 13, color: colors.mutedFg, marginTop: 1 },
  inlineAction: { flexDirection: "row", alignItems: "center", gap: 4 },
  inlineActionText: { fontFamily: fonts.semibold, fontSize: 10.5, color: colors.info },
  metrics: { flexDirection: "row", gap: 8 },
  metric: { flex: 1, padding: 11, alignItems: "center", borderRadius: 12, backgroundColor: "#E3E9F1" },
  metricValue: { fontFamily: fonts.heading, fontSize: 17, color: "#123F80" },
  metricLabel: { marginTop: 2, fontFamily: fonts.regular, fontSize: 8.5, color: colors.mutedFg },
  funnel: { flexDirection: "row", flexWrap: "wrap", gap: 6 },
  funnelCell: { width: "23%", minHeight: 51, padding: 5, alignItems: "center", justifyContent: "center", borderRadius: 11, borderWidth: 1, borderColor: "#DDE3EA" },
  funnelCellCompact: { width: "23%", minHeight: 48 },
  funnelValue: { fontFamily: fonts.heading, fontSize: 14, color: colors.foreground },
  funnelLabel: { marginTop: 2, textAlign: "center", fontFamily: fonts.regular, fontSize: 7.5, color: colors.mutedFg },
  smallCaps: { fontFamily: fonts.semibold, fontSize: 8, letterSpacing: 0.9, color: colors.mutedFg },
  siteCard: { padding: 12, gap: 10, borderRadius: 16, borderWidth: 1, borderColor: "#DDE3EA", backgroundColor: "#E8EDF4" },
  siteName: { fontFamily: fonts.semibold, fontSize: 11.5, color: colors.foreground },
  siteMeta: { marginTop: 2, fontFamily: fonts.regular, fontSize: 8.5, lineHeight: 12, color: colors.mutedFg },
  siteLocationRow: { marginTop: 2, flexDirection: "row", alignItems: "center", gap: 3 },
  sitePeoplePill: { paddingHorizontal: 7, paddingVertical: 4, flexDirection: "row", alignItems: "center", gap: 3, borderRadius: 999, borderWidth: 1, borderColor: "#C9D2DD", backgroundColor: "#F6F8FB" },
  sitePeopleText: { fontFamily: fonts.mono, fontSize: 8, color: colors.primaryDeep },
  percent: { fontFamily: fonts.mono, fontSize: 10.5, color: colors.primary },
  subjectCard: { padding: 11, gap: 10, borderRadius: 16, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surface },
  subjectIdentity: { flex: 1, flexDirection: "row", alignItems: "center", gap: 9 },
  subjectAvatar: { width: 36, height: 36, alignItems: "center", justifyContent: "center", borderRadius: 13, backgroundColor: colors.primaryDeep },
  subjectAvatarText: { fontFamily: fonts.bold, fontSize: 10, color: colors.white },
  subjectId: { fontFamily: fonts.semibold, fontSize: 10.5, color: colors.foreground },
  subjectMeta: { marginTop: 3, fontFamily: fonts.regular, fontSize: 8.5, color: colors.mutedFg },
  subjectStatusPill: { paddingHorizontal: 8, paddingVertical: 4, borderRadius: 999 },
  subjectStatus: { fontFamily: fonts.semibold, fontSize: 8, color: colors.success },
  patientVisitGrid: { padding: 10, flexDirection: "row", flexWrap: "wrap", rowGap: 9, borderRadius: 13, backgroundColor: colors.card },
  patientField: { width: "50%", paddingRight: 8 },
  patientFieldLabel: { fontFamily: fonts.semibold, fontSize: 7.5, letterSpacing: 0.65, color: colors.mutedFg },
  patientFieldValue: { marginTop: 2, fontFamily: fonts.medium, fontSize: 9.5, lineHeight: 12, color: colors.foreground },
  subjectVisits: { paddingTop: 9, gap: 8, borderTopWidth: 1, borderTopColor: colors.border },
  viewScheduleLink: { color: colors.primary, fontFamily: fonts.semibold, fontSize: 12 },
  subjectVisitRow: { flexDirection: "row", alignItems: "center", gap: 9 },
  scheduleRow: { flexDirection: "row", alignItems: "center", gap: 10 },
  visitNumber: { width: 30, height: 30, alignItems: "center", justifyContent: "center", borderRadius: 11, backgroundColor: colors.secondary },
  visitNumberText: { fontFamily: fonts.mono, fontSize: 10, color: colors.primary },
  visitName: { fontFamily: fonts.semibold, fontSize: 10.5, color: colors.foreground },
  visitMeta: { marginTop: 2, fontFamily: fonts.regular, fontSize: 8.5, color: colors.mutedFg },
  visitStatus: { fontFamily: fonts.semibold, fontSize: 8, color: colors.mutedFg, textTransform: "capitalize" },
  privacy: { padding: 10, borderRadius: 12, fontFamily: fonts.regular, fontSize: 9.5, lineHeight: 14, color: colors.mutedFg, backgroundColor: colors.surface },
  documentRow: { paddingVertical: 9, flexDirection: "row", alignItems: "center", gap: 9, borderBottomWidth: 1, borderBottomColor: colors.border },
  documentIcon: { width: 34, height: 34, alignItems: "center", justifyContent: "center", borderRadius: 12, backgroundColor: colors.card },
  documentName: { fontFamily: fonts.semibold, fontSize: 10.5, color: colors.foreground },
  documentMeta: { marginTop: 3, fontFamily: fonts.regular, fontSize: 8.5, color: colors.mutedFg },
  versionDivider: { height: 1, backgroundColor: colors.border },
  versionRow: { padding: 10, flexDirection: "row", alignItems: "center", gap: 9, borderRadius: 14, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.surface },
  versionBadge: { width: 34, height: 34, alignItems: "center", justifyContent: "center", borderRadius: 12, backgroundColor: colors.secondary },
  versionBadgeText: { fontFamily: fonts.mono, fontSize: 9.5, color: colors.primary },
  versionTitle: { fontFamily: fonts.semibold, fontSize: 10.5, color: colors.foreground },
  versionMeta: { marginTop: 3, fontFamily: fonts.regular, fontSize: 8.5, color: colors.mutedFg },
  uploadButton: { minHeight: 38, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 5, borderRadius: 999, borderWidth: 1, borderColor: colors.info, backgroundColor: colors.card },
  audience: { alignSelf: "flex-start", marginTop: 5, paddingHorizontal: 8, paddingVertical: 3, borderRadius: 999, backgroundColor: colors.info + "14" },
  audienceOwn: { backgroundColor: colors.warning + "17" },
  audienceText: { fontFamily: fonts.medium, fontSize: 9.5, color: colors.info },
  uploadHint: { marginTop: 8, fontFamily: fonts.regular, fontSize: 10, lineHeight: 15, color: colors.mutedFg },
  uploadButtonText: { fontFamily: fonts.semibold, fontSize: 9.5, color: colors.info },
  empty: { paddingVertical: 14, alignItems: "center" },
  emptyText: { textAlign: "center", fontFamily: fonts.regular, fontSize: 10.5, color: colors.mutedFg },
  actions: { flexDirection: "row", gap: 9 },
  secondaryButton: { flex: 1, minHeight: 46, paddingHorizontal: 10, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 6, borderRadius: 999, borderWidth: 1, borderColor: colors.primary, backgroundColor: colors.card },
  secondaryButtonText: { fontFamily: fonts.semibold, fontSize: 10.5, color: colors.primary },
  primaryButton: { minHeight: 46, paddingHorizontal: 17, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 7, borderRadius: 999, backgroundColor: colors.primary },
  primaryWide: { minHeight: 47, marginTop: 9, paddingHorizontal: 12, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 7, borderRadius: 999, backgroundColor: colors.primary },
  primaryButtonText: { fontFamily: fonts.bold, fontSize: 11, color: colors.white },
  disabled: { opacity: 0.45 },
  actionMenuRoot: { flex: 1, alignItems: "flex-end", paddingTop: Platform.OS === "ios" ? 86 : 64, paddingRight: 14, backgroundColor: "rgba(15,27,45,0.18)" },
  actionMenu: { minWidth: 142, paddingVertical: 6, borderRadius: 15, backgroundColor: colors.card, ...shadows.md },
  actionMenuItem: { minHeight: 42, paddingHorizontal: 14, flexDirection: "row", alignItems: "center", gap: 10 },
  actionMenuText: { fontFamily: fonts.medium, fontSize: 12, color: colors.foreground },
  modalRoot: { flex: 1, justifyContent: "flex-end" },
  backdrop: { ...StyleSheet.absoluteFillObject, backgroundColor: "rgba(15,27,45,0.48)" },
  editSheet: { maxHeight: "92%", paddingTop: 10, borderTopLeftRadius: 28, borderTopRightRadius: 28, backgroundColor: colors.background, ...shadows.md },
  sheetHandle: { alignSelf: "center", width: 42, height: 4, marginBottom: 13, borderRadius: 2, backgroundColor: colors.border },
  sheetHeader: { paddingHorizontal: 18, paddingBottom: 14, flexDirection: "row", alignItems: "flex-start", gap: 12, borderBottomWidth: 1, borderBottomColor: colors.border },
  sheetEyebrow: { fontFamily: fonts.semibold, fontSize: 8.5, letterSpacing: 1.05, color: colors.primary },
  sheetTitle: { marginTop: 3, fontFamily: fonts.heading, fontSize: 20, color: colors.foreground },
  form: { padding: 18, gap: 13 },
  formRow: { flexDirection: "row", gap: 10 },
  fieldLabel: { marginBottom: 6, fontFamily: fonts.semibold, fontSize: 9, letterSpacing: 0.4, color: colors.mutedFg, textTransform: "uppercase" },
  input: { minHeight: 44, paddingHorizontal: 12, paddingVertical: 10, borderRadius: 14, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card, fontFamily: fonts.regular, fontSize: 12, color: colors.foreground, outlineStyle: "none" } as any,
  textarea: { minHeight: 88, textAlignVertical: "top" },
  inputWrong: { borderColor: colors.destructive, borderWidth: 1.5 },
  editError: { marginHorizontal: 18, marginTop: 10, padding: 11, borderRadius: 12, borderWidth: 1, borderColor: colors.destructive + "55", backgroundColor: colors.destructive + "12" },
  editErrorText: { fontFamily: fonts.semibold, fontSize: 12.5, lineHeight: 18, color: colors.destructive },
  removeText: { fontFamily: fonts.semibold, fontSize: 12, color: colors.destructive },
  sheetActions: { paddingHorizontal: 18, paddingTop: 12, paddingBottom: Platform.OS === "ios" ? 28 : 18, flexDirection: "row", gap: 10, borderTopWidth: 1, borderTopColor: colors.border, backgroundColor: colors.card },
  cancelButton: { flex: 1, minHeight: 47, alignItems: "center", justifyContent: "center", borderRadius: 999, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.background },
  cancelText: { fontFamily: fonts.semibold, fontSize: 11.5, color: colors.foreground },
  saveButton: { flex: 1.5, minHeight: 47, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 7, borderRadius: 999, backgroundColor: colors.primary },
  saveText: { fontFamily: fonts.bold, fontSize: 11.5, color: colors.white },
});
