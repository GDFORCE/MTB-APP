// A trial's saved protocol brief and schedule template. Regenerating the template saves a new brief version.
import React, { useCallback, useEffect, useState } from "react";
import { ActivityIndicator, Pressable, Text, View } from "react-native";
import { useLocalSearchParams, useRouter } from "expo-router";
import { useAuth } from "@/src/auth/AuthContext";
import { FlowScreen, flowStyles as f } from "@/src/features/common/FlowScreen";
import { FOCUS as G } from "@/src/features/common/focus";
import { Banner, s } from "@/src/features/common/forms";
import { anchorName, BriefSchedule, scheduleHeading } from "@/src/features/brief/BriefViews";
import { untag } from "@/src/features/brief/timeline";
import { getTrialBrief, rewriteTemplateForFile, saveTrialBrief, waitForBriefJob, type SavedBrief } from "@/src/features/brief/api";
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
  const [progress, setProgress] = useState("");
  const [showDoc, setShowDoc] = useState(false);

  const load = useCallback(() => {
    setError("");
    getTrialBrief(String(id)).then(setSaved).catch((e: any) => setError(errorText(e, "Couldn't load this trial's protocol brief.")));
  }, [id]);
  useEffect(load, [load]);

  const rewrite = async () => {
    if (!saved) return;
    setBusy(true); setError(""); setProgress("Writing the schedule template…");
    try {
      const job = await rewriteTemplateForFile(saved.fileSha256);
      if (job.status !== "done") await waitForBriefJob(job.job_id);
      setSaved(await saveTrialBrief(String(id), saved.fileSha256, saved.version));
    } catch (e: any) {
      setError(errorText(e, e?.message || "Couldn't write the template."));
    } finally { setBusy(false); setProgress(""); }
  };

  return <FlowScreen title={String(trialName || "Trial")} onBack={() => router.back()}
    eyebrow={saved ? `Visit schedule · version ${saved.version}` : "Visit schedule"}
    heading={saved ? scheduleHeading(saved.view) : "Visit schedule"}
    sub={saved ? `${saved.view.protocol.title ? untag(saved.view.protocol.title) + ". " : ""}Dates count from ${anchorName(saved.view)}.` : undefined}>
    {!saved && !error && <ActivityIndicator color={G.accent} style={{ marginTop: 32 }} />}
    {!!error && <View style={s.banners}><Banner tone="red" title="Problem." text={error} /></View>}
    {!!progress && <View style={s.banners}><Banner tone="violet" title={progress} text="This can take several minutes." /></View>}
    {saved && <>
      <BriefSchedule view={{ ...saved.view, template: saved.template }} legend onRewrite={editable && saved.canEdit !== false ? rewrite : undefined} rewriting={busy} />
      <Pressable accessibilityRole="button" testID="brief-show-document" onPress={() => setShowDoc((v) => !v)} hitSlop={8}
        style={{ marginTop: 18 }}>
        <Text style={[s.bannerAction, { color: G.accent }]}>{showDoc ? "Hide the full brief document" : "Show the full brief document (brief.md)"}</Text>
      </Pressable>
      {showDoc && <View style={s.card}><Text selectable style={[f.hint, { color: G.ink }]}>{saved.briefMd}</Text></View>}
    </>}
  </FlowScreen>;
}
