// A trial's saved schedule program (GET /trials/{id}/program): the review, answering what the protocol does not state
// (a new draft version; the saved tests rerun on the server with no AI), and approval once it is ready for use.
import React, { useCallback, useEffect, useState } from "react";
import { ActivityIndicator, Text, View } from "react-native";
import { useLocalSearchParams, useRouter } from "expo-router";
import { useAuth } from "@/src/auth/AuthContext";
import { FlowButton, FlowScreen, flowStyles as f } from "@/src/features/kit/FlowScreen";
import { FOCUS as G } from "@/src/features/kit/focus";
import { Banner, s } from "@/src/features/flowmap/FlowmapForms";
import { ReviewPanel } from "@/src/features/program/ProgramViews";
import { answerTrialProgram, approveTrialProgram, errorText, getTrialProgram, type SavedProgram } from "@/src/features/program/api";

const EDIT_ROLES = ["sponsor", "cro", "pi"];

export default function ProgramReviewScreen() {
  const router = useRouter();
  const { id, trialName } = useLocalSearchParams<{ id: string; trialName?: string }>();
  const { user } = useAuth();
  const editable = EDIT_ROLES.includes(user?.role || "");
  const [saved, setSaved] = useState<SavedProgram | null>(null);
  const [answers, setAnswers] = useState<Record<string, unknown>>({});
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);

  const load = useCallback(() => {
    setError("");
    getTrialProgram(String(id)).then((doc) => { setSaved(doc); setAnswers(doc.answers || {}); })
      .catch((e: any) => setError(errorText(e, "Couldn't load this trial's schedule program.")));
  }, [id]);
  useEffect(load, [load]);

  const changed = !!saved && JSON.stringify(answers) !== JSON.stringify(saved.answers || {});
  const run = async (action: () => Promise<SavedProgram>) => {
    setBusy(true); setError("");
    try { const doc = await action(); setSaved(doc); setAnswers(doc.answers || {}); }
    catch (e: any) { setError(errorText(e, "Couldn't save.")); }
    finally { setBusy(false); }
  };

  return <FlowScreen title={String(trialName || "Trial")} onBack={() => router.back()}
    eyebrow={saved ? `Schedule program · version ${saved.version} · ${saved.status}` : "Schedule program"}
    heading="Review the schedule program"
    sub="Follow the visit tree. Open Checks for approval details."
    footer={saved && editable ? <>
      {!!error && <Text style={f.error}>{error}</Text>}
      {changed && <FlowButton testID="program-save-answers" label="Save answers (the tests run again)" loading={busy}
        onPress={() => run(() => answerTrialProgram(String(id), answers, saved.version))} />}
      {!changed && saved.status !== "approved" && <FlowButton testID="program-approve" label="Approve" loading={busy}
        disabled={!saved.state.readyForUse} onPress={() => run(() => approveTrialProgram(String(id), saved.version))} />}
    </> : undefined}>
    {!saved && !error && <ActivityIndicator color={G.accent} style={{ marginTop: 32 }} />}
    {!!error && !saved && <View style={s.banners}><Banner tone="red" title="Couldn't load." text={error} /></View>}
    {saved && <>
      {saved.status === "approved" && <View style={s.banners}>
        <Banner tone="green" title="Approved." text="Patients can be enrolled. Changing an answer makes a new draft version; enrolled patients stay on theirs." />
      </View>}
      <ReviewPanel review={saved} answers={answers} editable={editable}
        onAnswer={(name, value) => setAnswers((a) => ({ ...a, [name]: value }))} />
    </>}
  </FlowScreen>;
}
