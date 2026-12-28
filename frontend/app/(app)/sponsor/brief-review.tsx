// A trial's saved visit schedule. One that was never finished can be finished here by who uploaded the protocol.
import React, { useCallback, useEffect, useState } from "react";
import { ActivityIndicator, Text, View } from "react-native";
import { useLocalSearchParams, useRouter } from "expo-router";
import { Info } from "lucide-react-native";
import { useAuth } from "@/src/auth/AuthContext";
import { FlowButton, FlowScreen, flowStyles as f } from "@/src/features/common/FlowScreen";
import { FOCUS as G } from "@/src/features/common/focus";
import { Banner, s } from "@/src/features/common/forms";
import { anchorName, BriefSchedule, scheduleHeading, UnfinishedSchedule } from "@/src/features/brief/BriefViews";
import { untag } from "@/src/features/brief/timeline";
import { approvalLine } from "@/src/features/brief/approval";
import { getTrialBrief, finishScheduleOfFile, saveTrialBrief, waitForBriefJob, type SavedBrief } from "@/src/features/brief/api";
import { PatientNames } from "@/src/features/brief/PatientNames";
import { useStayWhile } from "@/src/auth/StillThere";
import { errorText } from "@/src/features/brief/recordApi";

const EDIT_ROLES = ["sponsor", "cro", "pi"];

export default function BriefReviewScreen() {
  const router = useRouter();
  const { id, trialName } = useLocalSearchParams<{ id: string; trialName?: string }>();
  const { user } = useAuth();
  const editable = EDIT_ROLES.includes(user?.role || "");
  const [saved, setSaved] = useState<SavedBrief | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState(false);
  const [written, setWritten] = useState(false);        // finished now, and waiting for "Approve and save"

  useStayWhile(busy);

  const load = useCallback(() => {
    setError("");
    getTrialBrief(String(id)).then(setSaved).catch((e: any) => setError(errorText(e, "Couldn't load this trial's visit schedule.")));
  }, [id]);
  useEffect(load, [load]);

  const finish = async () => {
    if (!saved) return;
    setBusy(true); setFailed(false);
    try {
      try {
        const job = await finishScheduleOfFile(saved.fileSha256);
        const done = job.status === "done" ? job : await waitForBriefJob(job.job_id);
        if (!done.result?.template) { setFailed(true); return; }
      } catch (e: any) {
        if (e?.response?.status !== 409) throw e;      // written in the meantime: it only has to be saved
      }
      setWritten(true);
    } catch { setFailed(true); }
    finally { setBusy(false); }
  };
  const approve = async () => {
    if (!saved) return;
    setBusy(true); setError("");
    try { await saveTrialBrief(String(id), saved.fileSha256, saved.version); setWritten(false); load(); }
    catch (e: any) { setError(errorText(e, "Couldn't save this schedule. Please try again.")); }
    finally { setBusy(false); }
  };

  return <FlowScreen title={String(trialName || "Trial")} onBack={() => router.back()}
    eyebrow={saved ? `Visit schedule · version ${saved.version}` : "Visit schedule"}
    heading={saved ? scheduleHeading(saved.view) : "Visit schedule"}
    sub={saved ? `${saved.view.protocol.title ? untag(saved.view.protocol.title) + ". " : ""}Dates count from ${anchorName(saved.view)}.` : undefined}>
    {!!saved && !!approvalLine(saved) && <Text testID="schedule-approved" style={[f.hint, { marginTop: 6 }]}>{approvalLine(saved)}</Text>}
    {!saved && !error && <ActivityIndicator color={G.accent} style={{ marginTop: 32 }} />}
    {!!error && <View style={s.banners}><Banner tone="red" title="Problem." text={error} /></View>}
    {!!saved?.onlyChangedBy && <View testID="only-sponsor-changes" style={{ flexDirection: "row", gap: 10, marginTop: 16, padding: 14, borderRadius: 12, backgroundColor: G.tag }}>
      <Info size={18} color={G.tagInk} style={{ marginTop: 1 }} />
      <Text style={[f.hint, { flex: 1, color: G.tagInk, fontSize: 14, lineHeight: 20 }]}>
        {`Only ${saved.onlyChangedBy} can change this schedule. You can add patients and record their visits.`}</Text>
    </View>}
    {saved && <>
      {!saved.view.template && written && <View testID="approve-finished" style={{ marginTop: 16, gap: 10 }}>
        <Text style={f.hint}>The schedule is finished. Check it, then approve and save.</Text>
        <FlowButton testID="schedule-approve" label="Approve and save" loading={busy} onPress={approve} />
      </View>}
      {!saved.view.template && !written && <UnfinishedSchedule onFinish={editable && saved.canFinish ? finish : undefined} busy={busy} failed={failed} />}
      {busy && !written && <Text style={[f.hint, { marginTop: 10 }]}>This can take several minutes. Keep this screen open.</Text>}
      {saved.version > 1 && <View style={{ marginTop: 16 }}><FlowButton testID="what-changed" variant="secondary" label={`What changed in version ${saved.version}`}
        onPress={() => router.push({ pathname: "/(app)/sponsor/schedule-changes", params: { id: String(id) } } as never)} /></View>}
      <BriefSchedule view={saved.view} legend pagesOf={{ trial: String(id) }} words={saved.visitWords}
        extra={saved.canEdit && <PatientNames trialId={String(id)} view={saved.view} words={saved.visitWords ?? {}}
          onSaved={(visitWords) => setSaved((now) => now && ({ ...now, visitWords }))} />} />
    </>}
  </FlowScreen>;
}
