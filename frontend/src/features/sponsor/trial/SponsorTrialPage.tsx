// The page of a trial for the people of a sponsor (owner, 2026-12-28): the same facts and buttons as the page everybody
// else has (clinical/trial-summary, which reads and changes everything), small and in four tabs: Overview, Hospitals
// (each with its numbers and its team), Patients by hospital, Documents.
import React, { useState } from "react";
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, Text, View } from "react-native";
import { useRouter } from "expo-router";
import { Archive, ChevronDown, ChevronRight, ChevronUp, Download, Eye, EyeOff, FileText, FileWarning, MoreVertical, Pencil, Plus, Upload, type LucideIcon } from "lucide-react-native";
import { RefreshControl } from "@/src/components/RefreshControl";
import { ScreenContainer, ScreenHeader } from "@/src/components/ScreenHeader";
import type { Blinding } from "@/src/features/blinding/api";
import type { SavedBrief } from "@/src/features/brief/api";
import { audienceLabel, uploadHint, type Reader } from "@/src/features/clinical/trialDocuments";
import { endedAs } from "@/src/features/clinical/trialFilters";
import { dateLabel, scheduledDateLabel, scheduleStatusLabel, type RecruitmentPayload, type Trial, type Version } from "@/src/features/clinical/trialPage";
import { studyState } from "@/src/features/patient/studyState";
import { Act, c, Empty, Numbers, Panel, State, Waiting } from "@/src/features/sponsor/compact";
import { RemovedSites } from "@/src/features/sponsor/RemovedSites";
import type { SponsorTrialSubject } from "@/src/features/sponsor/types";
import { COMPACT, TeamCards } from "@/src/features/trial-team/TeamCards";
import type { TeamMember } from "@/src/features/trial-team/words";
import type { CanonicalScheduleRow } from "@/src/features/uctsm/api";
import type { UploadedFile } from "@/src/lib/upload";
import { colors, fonts } from "@/src/theme/tokens";
import { byHospital, FIRST, NOT_KNOWN, patientsWord, peopleLine, withSites } from "./byHospital";

type Person = TeamMember & { hospitals?: string[] };
type Subject = SponsorTrialSubject & { hospital?: string };
type Site = RecruitmentPayload["sites"][number];

type Props = {
  trial: Trial; status: string; recruitment: RecruitmentPayload; team: Person[]; subjects: Subject[]; documents: UploadedFile[]; versions: Version[];
  schedules: CanonicalScheduleRow[]; brief: SavedBrief | null; blind: Blinding | null; reader: Reader; orgAdmin: boolean; organization: string;
  canEdit: boolean; canUpload: boolean; canRemove: boolean; canAddSite: boolean;
  refreshing: boolean; onRefresh: () => void; onChanged: () => Promise<void> | void; onBack: () => void;
  /** Missing when the menu would be empty. */
  onMenu?: () => void; menuOpen: boolean; onEdit: () => void; onBlinding: () => void; onAddPerson?: () => void; onSubject: (subject: Subject) => void;
  onSchedule: () => void; savingSchedule: boolean; onDocument: (document: UploadedFile) => void; opening: string | null; onRemove: (document: UploadedFile) => void;
  onUpload: () => void; uploading: boolean; uploaded: string; onStopUpload: () => void;
};

type Tab = "overview" | "hospitals" | "patients" | "documents";

export function SponsorTrialPage(p: Props) {
  const router = useRouter();
  const [tab, setTab] = useState<Tab>("overview");
  const { trial, recruitment, brief, blind } = p;
  const viewOnly = trial.access === "view";
  const grouped = byHospital(recruitment.hospitals ?? [], p.team, p.subjects);
  const ours = grouped.others.find((one) => one.name === p.organization)?.people ?? [], others = grouped.others.filter((one) => one.name !== p.organization);
  const hospitals = withSites(grouped.hospitals, recruitment.sites);
  const alone = hospitals.length === 1, sites = recruitment.sites.filter((one) => !one.unclear).length;
  const ended = endedAs(trial);
  const stateColor = ended === "terminated" ? colors.destructive : trial.archived ? colors.mutedFg : ended ? colors.info : colors.success;
  const people = (list: Person[]) => <View style={{ paddingHorizontal: 12 }}><TeamCards grouped look={COMPACT} team={list} trialId={trial.id} trialName={trial.protocol_id || trial.title} orgAdmin={p.orgAdmin} onChanged={p.onChanged} /></View>;
  const schedule = { id: trial.id, trialName: trial.protocol_id || trial.title || "" };
  const details: [string, string | undefined][] = [
    ["CTRI number", trial.ctri_number], ["Kind of trial", trial.trial_kind && (trial.trial_kind === "academic" ? "Academic" : "Regulatory")], ["CDSCO number", trial.cdsco_number],
    ["Phase", trial.phase], ["Disease", trial.condition], ["Drug", trial.drug], ["Duration", trial.duration], ["Sponsor", trial.cro_name && trial.sponsor_name], ["CRO", trial.cro_name],
    ["Total visits", trial.visits?.length ? String(trial.visits.length) : ""],
    ["Added by", trial.created_by_name ? [trial.created_by_name, trial.created_by_organization].filter(Boolean).join(", ") : trial.sponsor_name || "Not entered"], ["Added on", dateLabel(trial.created_at)],
  ];
  const shownDetails = details.filter(([, value]) => value);
  const tabs: [Tab, string, number | null][] = [["overview", "Overview", null], ["hospitals", "Hospitals", sites], ["patients", "Patients", p.subjects.length], ["documents", "Documents", p.documents.length]];

  const overview = <>
    <Panel title="Recruitment">
      <View style={s.facts}>
        <Fact value={String(recruitment.recruitment.screened || 0)} label="Screened" />
        <Fact value={Number(trial.target_enrollment || 0) ? String(trial.target_enrollment) : "–"} label="Sample size" line />
        <Fact value={String(sites)} label={sites === 1 ? "Hospital" : "Hospitals"} line />
      </View>
      <View style={c.line}><Numbers data={recruitment.recruitment} /></View>
    </Panel>

    <Panel title="Our team" action={p.onAddPerson ? <Act testID="add-person" icon={Plus} label="Add person" onPress={p.onAddPerson} /> : null}>
      {ours.length ? <View style={{ marginTop: -1 }}>{people(ours)}</View> : <Empty text="Nobody is named here yet." />}
      <Text testID="team-who-sees" style={[c.small, c.line, { paddingHorizontal: 12, paddingVertical: 8 }]}>Members see only the trials they add or are given. Administrators see all.</Text>
    </Panel>

    <Panel title="Visit schedule" action={brief || p.schedules.length ? <Act testID="open-schedule-versions" label="Versions"
      onPress={() => router.push({ pathname: brief ? "/(app)/sponsor/brief-review" : "/(app)/sponsor/schedule-versions", params: schedule } as any)} /> : null}>
      {brief ? <Row first testID="brief-schedule-summary" title={`Version ${brief.version}`}
        text={`${brief.view.visits.length} visits · ${brief.view.inputs.length} inputs · ${brief.status === "ready" ? "ready for patients" : "not ready yet"}`}
        onPress={() => router.push({ pathname: "/(app)/sponsor/brief-review", params: schedule })} /> : null}
      {brief ? <Row testID="download-schedule" title="Download as PDF" text="Every visit, its days and tests, and who approved it" busy={p.savingSchedule} end={<Download size={15} color={colors.primary} />} onPress={p.onSchedule} /> : null}
      {p.schedules.map((one, i) => <Row key={one.schedule_version_id} first={!brief && !i} testID={`schedule-summary-${one.schedule_version_id}`} title={`${one.name || "Schedule"} · v${one.version_number}`}
        text={[scheduleStatusLabel(one.status), one.patients ? patientsWord(one.patients) : ""].filter(Boolean).join(" · ")}
        onPress={() => router.push({ pathname: "/(app)/sponsor/protocol-schedule", params: { ...schedule, scheduleVersionId: one.schedule_version_id } } as any)} />)}
      {!brief && !p.schedules.length ? <Empty text="This trial has no visit schedule, so it cannot take patients. Add the trial again with its protocol PDF." /> : null}
    </Panel>

    <Panel title="Trial details" action={p.canEdit ? <Act testID="edit-trial" icon={Pencil} label="Edit" onPress={p.onEdit} /> : null}>
      {shownDetails.map(([label, value], i) => <View key={label} style={[s.detail, i > 0 && c.line]}><Text style={s.detailLabel}>{label}</Text><Text style={s.detailValue}>{value}</Text></View>)}
    </Panel>

    <Panel title="Schedule history">
      {p.versions.map((one, i) => <Row key={one.id} first={!i} title={one.saved_at ? `Version ${one.version}${one.in_use ? " · in use" : ""}` : [`v${one.version || "–"}`, one.version_note || one.document_name || "Schedule version"].join(" · ")}
        text={`${one.saved_at ? `Saved on ${dateLabel(one.saved_at)}` : dateLabel(one.created_at)}${one.created_by_name ? ` by ${one.created_by_name}` : ""}`} />)}
      {!p.versions.length ? <Empty text="No schedule versions yet." /> : null}
    </Panel>
  </>;

  const hospitalsTab = <>
    <Panel title="Hospitals" action={p.canAddSite ? <Act testID="add-site" icon={Plus} label="Add Site" onPress={() => router.push({ pathname: "/(app)/sponsor/sites", params: { add: "1", trialId: trial.id } })} /> : null}>
      {hospitals.map((one, i) => (
        <Fold key={one.name} first={!i} testID={`site-${one.site?.id ?? one.name}`} title={one.name} open={alone} empty={!one.site && !one.people.length}
          text={[one.name === NOT_KNOWN ? "" : peopleLine(one.people), one.place || [one.site?.city, one.site?.state].filter(Boolean).join(", "), one.removed ? "Removed from the trial" : "", one.archived ? "This hospital archived the trial" : ""].filter(Boolean).join(" · ")}
          side={String(one.site?.recruitment?.screened ?? one.patients.length)} sideLabel="patients">
          {one.site ? <><Numbers data={one.site.recruitment} /><SiteWords site={one.site} nobody={!one.people.length} /></> : null}
          {one.people.length ? people(one.people) : null}
        </Fold>
      ))}
      {!hospitals.length ? <Empty text="No hospitals yet. Add the first one." /> : null}
    </Panel>
    {recruitment.removed_sites?.length ? <RemovedSites trialId={trial.id} sites={recruitment.removed_sites} onChanged={() => void p.onChanged()} /> : null}
    {others.length ? <Panel title="Other people on this trial">
      {others.map((one, i) => <Fold key={one.name} first={!i} testID={`team-${one.name}`} title={one.name}
        side={String(one.people.length)} sideLabel={one.people.length === 1 ? "person" : "people"}>{people(one.people)}</Fold>)}
    </Panel> : null}
  </>;

  const patientsTab = <View>
    <Panel>
      {grouped.hospitals.filter((one) => one.patients.length).map((one, i) => (
        <Fold key={one.name} first={!i} testID={`patients-${one.name}`} title={one.name} open={alone || p.subjects.length <= FIRST} side={String(one.patients.length)} sideLabel={one.patients.length === 1 ? "patient" : "patients"}
          text={[one.place, one.removed ? "Removed from the trial" : "", one.archived ? "This hospital archived the trial" : ""].filter(Boolean).join(" · ")}>
          <Patients rows={one.patients} archived={one.archived} onOpen={p.onSubject} /></Fold>
      ))}
      {!p.subjects.length ? <Empty text="No patients are enrolled in this trial." /> : null}
    </Panel>
    {p.subjects.length ? <Text style={c.hint}>You see study numbers only. Names stay with the hospital.</Text> : null}
  </View>;

  const documentsTab = <View>
    <Panel title="Documents" action={p.canUpload && !p.uploading ? <Act testID="upload-document" icon={Upload} label="Upload" onPress={p.onUpload} /> : null}>
      {p.uploading ? <View style={c.row}><ActivityIndicator size="small" color={colors.primary} /><Text style={[c.title, { flex: 1 }]}>{p.uploaded || "Uploading…"}</Text>
        <Act testID="upload-cancel" label="Cancel" onPress={p.onStopUpload} /></View> : null}
      {p.documents.map((one, i) => (
        <Row key={one.id} first={!i && !p.uploading} testID={`download-document-${one.id}`} icon={FileText} title={one.name} busy={p.opening === one.id} onPress={() => p.onDocument(one)}
          text={[dateLabel((one as any).created_at), one.size ? `${Math.max(1, Math.round(one.size / 1024))} KB` : "", audienceLabel(one, p.reader)].filter(Boolean).join(" · ")}
          end={one.can_remove && p.canRemove ? <Pressable testID={`remove-document-${one.id}`} accessibilityRole="button" accessibilityLabel={`Remove ${one.name}`} hitSlop={10} onPress={() => p.onRemove(one)}>
            <Text style={[c.actText, { color: colors.destructive }]}>Remove</Text></Pressable> : <Download size={15} color={colors.primary} />} />
      ))}
      {!p.documents.length && !p.uploading ? <Empty text="No documents yet." /> : null}
    </Panel>
    {p.canUpload ? <Text testID="upload-hint" style={c.hint}>{uploadHint(p.reader)}</Text> : null}
  </View>;

  return (
    <View style={{ flex: 1 }}>
      <ScreenContainer>
        <ScreenHeader eyebrow="Trial" title={trial.protocol_id || "Trial"} onBack={p.onBack} right={p.onMenu ? (
          <Pressable testID="trial-actions-menu" accessibilityRole="button" accessibilityLabel="Trial actions" accessibilityState={{ expanded: p.menuOpen }} onPress={p.onMenu} hitSlop={10} style={s.menu}>
            <MoreVertical size={18} color={colors.white} /></Pressable>) : undefined} />
        <View style={s.top}>
          <Text numberOfLines={2} style={s.title}>{trial.title}</Text>
          <State testID="trial-status" text={p.status} color={stateColor} />
        </View>
        <View accessibilityRole="tablist" style={s.tabs}>
          {tabs.map(([key, label, count]) => <Pressable key={key} testID={`trial-tab-${key}`} accessibilityRole="tab" accessibilityState={{ selected: tab === key }} onPress={() => setTab(key)} style={[s.tab, tab === key && s.tabOn]}>
            <Text numberOfLines={1} style={[s.tabText, tab === key && { color: colors.primary, fontFamily: fonts.semibold }]}>{label}{count === null ? null : <Text style={s.tabCount}>{` ${count}`}</Text>}</Text></Pressable>)}
        </View>
        <ScrollView key={tab} style={{ flex: 1 }} contentContainerStyle={c.page} showsVerticalScrollIndicator={false}
          refreshControl={<RefreshControl refreshing={p.refreshing} onRefresh={p.onRefresh} tintColor={colors.primary} />}>
          {trial.archived ? <Note testID="archived" icon={Archive} tone={colors.warning} title={p.organization ? `Archived at ${p.organization}` : "Archived"}
            text="Everything can still be read. Nothing can be changed and no patients can be added here until your administrator brings it back. The hospitals are not affected." /> : null}
          {viewOnly ? <Note testID="view-only" icon={Eye} title={trial.shared_by ? "Only looking" : "View only"}
            text={trial.shared_by ? "You can read this trial, but you do not work on it." : "Your organization has patients in this trial. Only those patients are shown."} /> : null}
          {tab === "overview" && p.canEdit && !trial.ctri_number && !trial.archived ? <Note testID="no-ctri" icon={FileWarning} tone={colors.warning} title="CTRI number not entered yet" onPress={p.onEdit} /> : null}
          {tab === "overview" && blind?.blinded ? <Note testID="trial-blinded" icon={EyeOff} title="Blinded trial"
            text={blind.unblinded ? "You are unblinded. Tap to enter and see the treatment groups." : blind.canName || blind.canMark ? "Tap to choose who may see the treatment groups." : "Only unblinded people see the treatment groups."}
            onPress={blind.canMark || blind.canName || blind.unblinded ? p.onBlinding : undefined} /> : null}
          {tab === "overview" ? overview : tab === "hospitals" ? hospitalsTab : tab === "patients" ? patientsTab : documentsTab}
        </ScrollView>
      </ScreenContainer>
    </View>
  );
}

/** Before the trial is there: loading, or why it could not be read. */
SponsorTrialPage.Waiting = function TrialWaiting({ error, onRetry, onBack }: { error: string; onRetry: () => void; onBack: () => void }) {
  return <ScreenContainer><ScreenHeader eyebrow="Trial" title="Trial" onBack={onBack} /><Waiting error={error} onRetry={onRetry} /></ScreenContainer>;
};

function Note({ icon: Icon, tone = colors.primary, title, text, onPress, testID }: { icon: LucideIcon; tone?: string; title: string; text?: string; onPress?: () => void; testID: string }) {
  return <Pressable testID={testID} accessibilityRole={onPress ? "button" : undefined} disabled={!onPress} onPress={onPress} style={({ pressed }) => [s.note, { borderLeftColor: tone }, pressed && c.pressed]}>
    <Icon size={15} color={tone} /><View style={{ flex: 1 }}><Text style={c.title}>{title}</Text>{text ? <Text style={c.small}>{text}</Text> : null}</View>
    {onPress ? <ChevronRight size={15} color={colors.mutedFg} /> : null}</Pressable>;
}

/** One line of a panel; a tap opens what is in it. */
function Fold({ first, title, text, side, sideLabel, open = false, empty = false, children, testID }: {
  first?: boolean; title: string; text?: string; side: string; sideLabel: string; /** Open until it is closed. */ open?: boolean; /** Nothing to open. */ empty?: boolean; children: React.ReactNode; testID: string;
}) {
  const [chosen, setChosen] = useState<boolean | null>(null);
  const on = !empty && (chosen ?? open), Arrow = on ? ChevronUp : ChevronDown;
  return (
    <View style={!first && c.line}>
      <Pressable testID={testID} accessibilityRole="button" accessibilityLabel={`${title}, ${side} ${sideLabel}`} accessibilityState={{ expanded: on, disabled: empty }} disabled={empty} onPress={() => setChosen(!on)}
        style={({ pressed }) => [c.row, on && { backgroundColor: colors.background }, pressed && c.pressed]}>
        <View style={{ flex: 1, minWidth: 0 }}><Text numberOfLines={2} style={c.title}>{title}</Text>{text ? <Text style={c.small}>{text}</Text> : null}</View>
        <View style={{ alignItems: "flex-end" }}><Text style={s.side}>{side}</Text><Text style={s.sideLabel}>{side === "1" && sideLabel === "patients" ? "patient" : sideLabel}</Text></View>
        {empty ? <View style={{ width: 15 }} /> : <Arrow size={15} color={colors.mutedFg} />}
      </Pressable>
      {on ? <View style={c.line}>{children}</View> : null}
    </View>
  );
}

function Patients({ rows, archived, onOpen }: { rows: Subject[]; /** By their hospital: it has no next visits here. */ archived: boolean; onOpen: (subject: Subject) => void }) {
  const [all, setAll] = useState(false);
  return <>
    {(all ? rows : rows.slice(0, FIRST)).map((one, i) => {
      const visit = one.current_visit, state = studyState(visit?.status === "overdue" ? "overdue" : one.status), opens = !!(one.uctsm_patient_id || one.brief_schedule);
      const next = visit ? [visit.visit_number && !visit.name.startsWith(`Visit ${visit.visit_number}`) ? `Visit ${visit.visit_number}` : "", visit.name, scheduledDateLabel(visit.scheduled_date), visit.visit_type].filter(Boolean).join(" · ") : archived ? "Trial archived" : "No visit planned";
      return (
        <Pressable key={one.id} testID={`subject-${one.id}`} accessibilityRole={opens ? "button" : undefined} disabled={!opens} onPress={() => onOpen(one)} style={({ pressed }) => [c.row, i > 0 && c.line, pressed && c.pressed]}>
          <View style={{ flex: 1, minWidth: 0 }}>
            <Text style={c.title}>{one.subject_id ? `Patient ${one.subject_id}` : "No number yet"}</Text>
            <Text style={c.small}>{next}</Text>
          </View>
          <View style={{ alignItems: "flex-end" }}><State text={state.label} color={state.color} /><Text style={c.small}>{`${one.visits_completed} visit${one.visits_completed === 1 ? "" : "s"} done`}</Text></View>
          {opens ? <ChevronRight size={15} color={colors.mutedFg} /> : <View style={{ width: 15 }} />}
        </Pressable>
      );
    })}
    {!all && rows.length > FIRST ? <Pressable testID="show-all" accessibilityRole="button" onPress={() => setAll(true)} style={[s.more, c.line]}><Text style={c.actText}>{`Show all ${rows.length}`}</Text></Pressable> : null}
  </>;
}

/** What the team below does not say: the address and the department, and that nobody is there. */
function SiteWords({ site, nobody }: { site: Site; nobody: boolean }) {
  const lines = site.unclear ? ["Check the PI and the coordinator of these patients."] : [
    nobody ? `PI: ${(site.pi_names ?? [site.pi_name]).filter(Boolean).join(", ") || "Not assigned"}` : "", site.department ? `Department: ${site.department}` : "", site.address || ""].filter(Boolean);
  return lines.length ? <View style={[c.line, s.words]}>{lines.map((line) => <Text key={line} style={c.small}>{line}</Text>)}</View> : null;
}

const Fact = ({ value, label, line }: { value: string; label: string; line?: boolean }) => <View style={[s.fact, line && s.factLine]}><Text style={s.factValue}>{value}</Text><Text style={s.sideLabel}>{label}</Text></View>;

function Row({ first, icon: Icon, title, text, busy, end, onPress, testID }: { first?: boolean; icon?: LucideIcon; title: string; text: string; busy?: boolean; /** Instead of the arrow. */ end?: React.ReactNode; onPress?: () => void; testID?: string }) {
  return <Pressable testID={testID} accessibilityRole={onPress ? "button" : undefined} disabled={!onPress || busy} onPress={onPress} style={({ pressed }) => [c.row, !first && c.line, pressed && c.pressed]}>
    {Icon ? <Icon size={16} color={colors.mutedFg} /> : null}
    <View style={{ flex: 1, minWidth: 0 }}><Text numberOfLines={2} style={c.title}>{title}</Text><Text style={c.small}>{text}</Text></View>
    {busy ? <ActivityIndicator size="small" color={colors.primary} /> : end !== undefined ? end : onPress ? <ChevronRight size={15} color={colors.mutedFg} /> : null}
  </Pressable>;
}

const s = StyleSheet.create({
  menu: { width: 32, height: 32, borderRadius: 8, alignItems: "center", justifyContent: "center", backgroundColor: colors.overlay10 },
  top: { paddingHorizontal: 16, paddingTop: 11, paddingBottom: 7, gap: 3, alignItems: "flex-start", backgroundColor: colors.card },
  title: { color: colors.foreground, fontFamily: fonts.semibold, fontSize: 15, lineHeight: 20 },
  tabs: { paddingHorizontal: 8, flexDirection: "row", justifyContent: "space-between", borderBottomWidth: 1, borderBottomColor: colors.border, backgroundColor: colors.card },
  tab: { minHeight: 40, paddingHorizontal: 8, justifyContent: "center", borderBottomWidth: 2, borderBottomColor: "transparent" },
  tabOn: { borderBottomColor: colors.primary },
  tabText: { color: colors.mutedFg, fontFamily: fonts.medium, fontSize: 12.5 },
  tabCount: { fontFamily: fonts.regular, fontSize: 11.5 },
  note: { minHeight: 40, paddingHorizontal: 11, paddingVertical: 9, flexDirection: "row", alignItems: "center", gap: 9, borderRadius: 8, borderWidth: 1, borderLeftWidth: 3, borderColor: colors.border, backgroundColor: colors.card },
  facts: { paddingVertical: 10, flexDirection: "row" },
  fact: { flex: 1, alignItems: "center" },
  factLine: { borderLeftWidth: StyleSheet.hairlineWidth, borderLeftColor: colors.input },
  factValue: { color: colors.foreground, fontFamily: fonts.bold, fontSize: 17, lineHeight: 21 },
  side: { color: colors.foreground, fontFamily: fonts.bold, fontSize: 13.5, lineHeight: 17 },
  sideLabel: { color: colors.mutedFg, fontFamily: fonts.regular, fontSize: 11, lineHeight: 14 },
  detail: { paddingHorizontal: 12, paddingVertical: 8, flexDirection: "row", gap: 12 },
  detailLabel: { width: 96, color: colors.mutedFg, fontFamily: fonts.regular, fontSize: 12, lineHeight: 17 },
  detailValue: { flex: 1, color: colors.foreground, fontFamily: fonts.medium, fontSize: 12.5, lineHeight: 17 },
  words: { paddingHorizontal: 12, paddingVertical: 8, gap: 1 },
  more: { minHeight: 40, alignItems: "center", justifyContent: "center" },
});
