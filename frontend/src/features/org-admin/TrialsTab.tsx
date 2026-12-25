// Organization admin, Trials: the organization's own trials, trials shared with it, and other organizations' trials
// its people have patients in (open to a hospital or an SMO; a sponsor asks). Patients appear only as numbers and initials (the server sends nothing else).
import React, { useState } from "react";
import { Pressable, StyleSheet, View } from "react-native";
import { useRouter } from "expo-router";
import { Archive, ArchiveRestore, ChevronRight, FlaskConical } from "lucide-react-native";
import { api } from "@/src/api/client";
import { errorText } from "@/src/api/errorText";
import { Body, Button, Small } from "@/src/components/ui";
import { ActionRow, Chips, ListGroup, SearchBox, TextAction } from "@/src/components/list-parts";
import { EditTrialSheet, EmptyCard, RequestAccessSheet, type OrgTrial } from "@/src/components/org-admin-kit";
import { formatVisitTiming, formatVisitWindow } from "@/src/lib/visit-timing";
import { colors, fonts } from "@/src/theme/tokens";
import { countStates, enrolledText, findTrials, plural, stateText, subjectCounts, trialGroups, trialState } from "./model";
import type { Ask } from "./OrgConsole";

const TONE: Record<string, string> = { active: colors.success, completed: colors.info, terminated: colors.destructive };

export function TrialsTab({ orgId, userId, trials, asked, creatorName, patientList, onNewTrial, onAddPatient, newTrialNote, ask, say, reload }: {
  orgId: string; userId?: string; trials: OrgTrial[];
  /** Trials this organization already asked for and waits for. */
  asked: Set<string>;
  creatorName: (id?: string) => string;
  /** Show the patients' numbers and initials, not only how many. */
  patientList: boolean;
  /** Only a hospital or an SMO adds trials and patients here. */
  onNewTrial?: () => void; onAddPatient?: () => void; newTrialNote?: string;
  ask: (q: Ask) => void; say: (words: string) => void; reload: () => Promise<void>;
}) {
  const router = useRouter();
  const [text, setText] = useState("");
  const [state, setState] = useState("all");
  const [opened, setOpened] = useState("");
  const [editing, setEditing] = useState<OrgTrial | null>(null);
  const [wanting, setWanting] = useState<OrgTrial | null>(null);

  const states = countStates(trials);
  const picked = states.some((x) => x.key === state) ? state : "all";
  const groups = trialGroups(findTrials(trials, { text, state: picked }));
  const open = (t: OrgTrial) => router.push({ pathname: "/(app)/clinical/trial-summary", params: { id: t.id } });
  const label = (t: OrgTrial) => t.protocol_id || t.title || "This trial";

  const archive = (t: OrgTrial) => ask(t.archived ? {
    icon: ArchiveRestore, title: `Bring back ${label(t)}?`, testID: "archive-trial", message: "The trial can be changed again.",
    yes: "Yes, bring it back", no: "Not now", failed: "Couldn't bring the trial back.",
    run: async () => { await api.post(`/org/${orgId}/trials/${t.id}/archive`, { archived: false }); say(`${label(t)} is back.`); },
  } : {
    icon: Archive, tone: colors.warning, title: `Archive ${label(t)}?`, testID: "archive-trial",
    message: `${t.enrolled ? `${t.enrolled === 1 ? "1 patient is" : `${t.enrolled} patients are`} enrolled: their visits can no longer be recorded. ` : ""}Everyone can still read it, but nobody can change it until you bring it back.`,
    yes: "Yes, archive it", no: "Keep it active", failed: "Couldn't archive the trial.",
    run: async () => { await api.post(`/org/${orgId}/trials/${t.id}/archive`, { archived: true }); say(`${label(t)} is archived.`); },
  });

  const words = (t: OrgTrial) => (
    <View style={{ flex: 1, minWidth: 0 }}>
      <Body weight="600" style={{ lineHeight: 21 }}>{t.title || "Untitled trial"}</Body>
      <Small style={s.line}>{[t.protocol_id, t.phase, t.condition].filter(Boolean).join(" · ")}</Small>
    </View>
  );
  const toggle = (t: OrgTrial, name: string) => (
    <TextAction testID={`trial-more-${t.id}`} label={opened === t.id ? `Hide ${name}` : name === "visits" ? "Visits" : "Patients"} onPress={() => setOpened(opened === t.id ? "" : t.id)} />
  );
  const openRow = (t: OrgTrial) => {
    const s1 = trialState(t), made = t.createdBy === userId ? "you" : creatorName(t.createdBy);
    return (
      <View key={t.id} testID={`trial-${t.id}`} style={s.row}>
        <Pressable accessibilityRole="button" onPress={() => open(t)} style={({ pressed }) => [s.top, pressed && { opacity: 0.7 }]}>
          <View style={{ flex: 1, minWidth: 0 }}>
            {words(t)}
            <Small style={s.line}>{`${enrolledText(t)} · ${plural(t.documentCount || 0, "document")}`}</Small>
            {made ? <Small style={s.line}>{`Added by ${made}`}</Small> : null}
          </View>
          <ChevronRight size={18} color={colors.mutedFg} />
        </Pressable>
        <ActionRow status={stateText(s1)} tone={TONE[s1]}>
          {toggle(t, "patients")}
          {t.permissions?.canEdit && !t.archived ? <TextAction testID={`trial-action-edit-${t.id}`} label="Edit" onPress={() => setEditing(t)} /> : null}
          {t.permissions?.canArchive ? <TextAction testID={`trial-action-${t.archived ? "unarchive" : "archive"}-${t.id}`} label={t.archived ? "Bring back" : "Archive"} onPress={() => archive(t)} /> : null}
        </ActionRow>
        {opened === t.id ? <Patients trial={t} list={patientList} /> : null}
      </View>
    );
  };

  return (
    <View>
      {onNewTrial || onAddPatient ? (
        <View style={{ marginBottom: 12 }}>
          <View style={{ flexDirection: "row", gap: 10 }}>
            {onNewTrial ? <Button testID="new-trial" variant="secondary" style={{ flex: 1 }} onPress={onNewTrial}>New trial</Button> : null}
            {onAddPatient ? <Button testID="add-patient" variant="secondary" style={{ flex: 1 }} onPress={onAddPatient}>Add patient</Button> : null}
          </View>
          {newTrialNote ? <Small testID="new-trial-note" style={{ marginTop: 8 }}>{newTrialNote}</Small> : null}
        </View>
      ) : null}
      {trials.length ? <>
        <SearchBox testID="trial-search" value={text} onChange={setText} placeholder="Search by trial name or number" />
        <Chips testID="trial-state" value={picked} onChange={setState} items={[{ key: "all", label: `All ${trials.length}` }, ...states.map((x) => ({ key: x.key, label: `${stateText(x.key)} ${x.count}` }))]} />
      </> : <EmptyCard icon={FlaskConical} title="No trials yet" subtitle="Trials your organization runs, or is given, appear here." />}
      {trials.length && !groups.own.length && !groups.shared.length && !groups.theirs.length && !groups.closed.length ? <EmptyCard title="No matching trials" subtitle="Try another search or filter." /> : null}

      {groups.own.length ? <ListGroup testID="trials-own" title="Your trials" side={plural(groups.own.reduce((n, t) => n + (t.enrolled || 0), 0), "patient")}>{groups.own.map(openRow)}</ListGroup> : null}
      {groups.shared.length ? <ListGroup testID="trials-shared" title="Shared with you" side="View only">{groups.shared.map(openRow)}</ListGroup> : null}
      {groups.theirs.length ? <ListGroup testID="trials-theirs" title="Other trials your people work on" note="Another organization runs these. You can open them, and you see only your own organization's patients.">{groups.theirs.map(openRow)}</ListGroup> : null}
      {groups.closed.length ? (
        <ListGroup testID="trials-closed" title="Other trials your people work on" note="You see only the visit names here. Ask the trial's owner to open the rest.">
          {groups.closed.map((t) => (
            <View key={t.id} testID={`trial-${t.id}`} style={s.row}>
              {words(t)}
              <ActionRow status={asked.has(t.id) ? "Asked, waiting" : "Not open to you"} tone={asked.has(t.id) ? colors.warning : colors.mutedFg}>
                {toggle(t, "visits")}
                {t.permissions?.canRequestAccess !== false && !asked.has(t.id) ? <TextAction testID={`trial-ask-${t.id}`} label="Ask for this trial" onPress={() => setWanting(t)} /> : null}
              </ActionRow>
              {opened === t.id ? <Visits trial={t} /> : null}
            </View>
          ))}
        </ListGroup>
      ) : null}

      {editing ? <EditTrialSheet trial={editing} orgId={orgId} onClose={() => setEditing(null)} onSaved={() => { setEditing(null); say("Trial saved."); void reload(); }} /> : null}
      {wanting ? <RequestAccessSheet trial={wanting} onClose={() => setWanting(null)} onSend={async (reason) => {
        try { await api.post(`/trials/${wanting.id}/access-requests`, { org_id: orgId, reason }); }
        catch (e) { throw { response: { data: { detail: errorText(e, "Couldn't send. Check your internet and try again.") } } }; }
        setWanting(null); say("Request sent."); await reload();
      }} /> : null}
    </View>
  );
}

function Patients({ trial, list }: { trial: OrgTrial; list: boolean }) {
  const people = trial.subjects || [], most = 8;
  if (!people.length) return <View style={s.more}><Small>No patients yet.</Small></View>;
  return (
    <View testID={`trial-patients-${trial.id}`} style={s.more}>
      <Small color={colors.foreground}>{subjectCounts(people)}</Small>
      {list ? people.slice(0, most).map((p, i) => (
        <View key={i} style={s.pair}><Small color={colors.foreground} style={s.code}>{[p.subject, p.initials].filter(Boolean).join("  ")}</Small><Small>{p.status ? stateText(p.status) : ""}</Small></View>
      )) : null}
      {list && people.length > most ? <Small>{`and ${people.length - most} more`}</Small> : null}
      {list ? <Small>Names are shown only to the patient&apos;s own study team.</Small> : null}
    </View>
  );
}

function Visits({ trial }: { trial: OrgTrial }) {
  const visits = trial.schedule || [], most = 8;
  if (!visits.length) return <View style={s.more}><Small>The visits of this trial are not published here.</Small></View>;
  return (
    <View testID={`trial-visits-${trial.id}`} style={s.more}>
      {visits.slice(0, most).map((v, i) => (
        <View key={i} style={s.pair}><Small color={colors.foreground} style={{ flex: 1 }}>{v.name || `Visit ${v.visit_number ?? i + 1}`}</Small><Small>{`${formatVisitTiming(v)} · ${formatVisitWindow(v, true)}`}</Small></View>
      ))}
      {visits.length > most ? <Small>{`and ${plural(visits.length - most, "more visit", "more visits")}`}</Small> : null}
    </View>
  );
}

const s = StyleSheet.create({
  row: { paddingTop: 12, paddingBottom: 6 },
  top: { flexDirection: "row", alignItems: "center", gap: 8 },
  line: { marginTop: 3 },
  more: { gap: 8, padding: 12, marginBottom: 8, borderRadius: 12, backgroundColor: colors.background },
  pair: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 12 },
  code: { fontFamily: fonts.mono },
});
