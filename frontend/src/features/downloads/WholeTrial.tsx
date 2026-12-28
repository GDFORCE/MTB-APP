// The whole trial as one download (2026-12-28, owner, no. 314): only for the sponsor that added the trial. The server makes the
// file in the background and sends a notice; until its 7 days are over it can be downloaded from here.
import React, { useCallback, useEffect, useState } from "react";
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from "react-native";
import { Check, FolderDown } from "lucide-react-native";
import { api } from "@/src/api/client";
import { errorText } from "@/src/api/errorText";
import { BlurCard } from "@/src/components/BlurCard";
import { dayWords } from "@/src/features/brief/approval";
import { downloadFile } from "@/src/lib/downloadFile";
import { say } from "@/src/lib/messages";
import { whyNotOpened } from "@/src/lib/uploadRules";
import { colors, fonts } from "@/src/theme/tokens";
import { WhyCard } from "./WhatFor";
import type { Why } from "./why";

type Part = "protocol" | "visits" | "changes" | "approvals";
type Ready = { id: string; status: "preparing" | "ready" | "failed"; name: string; size?: number | null; until?: string | null };
const PARTS: [Part, string][] = [
  ["protocol", "Protocol and all versions of the schedule"], ["visits", "All visits, planned and real (patient numbers only)"],
  ["changes", "Every change, by whom and when"], ["approvals", "Signatures and approvals"],
];
const TITLE = "Download the whole trial";
const mb = (size: number) => size < 1048576 ? `${Math.max(1, Math.round(size / 1024))} KB` : `${(size / 1048576).toFixed(1)} MB`;

export function WholeTrial({ trialId, onClose }: { trialId: string; onClose: () => void }) {
  const [file, setFile] = useState<Ready | null | undefined>(undefined);      // undefined: not asked yet
  const [again, setAgain] = useState(false);
  const [parts, setParts] = useState<Part[]>(PARTS.map(([key]) => key));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const path = `/trials/${trialId}/whole-trial`;

  const load = useCallback(async () => {
    try { setFile((await api.get(path)).data.file); setError(""); }
    catch (e) { setError(errorText(e, "Couldn't load this. Check your internet and try again.")); }
  }, [path]);
  useEffect(() => { void load(); }, [load]);
  useEffect(() => {                                            // someone who waits here sees it appear
    if (file?.status !== "preparing") return;
    const timer = setInterval(() => void load(), 5000);
    return () => clearInterval(timer);
  }, [file?.status, load]);

  const prepare = async (why: Why) => {
    setBusy(true); setError("");
    try { setFile((await api.post(path, { parts, why })).data.file); setAgain(false); }
    catch (e) { setError(errorText(e, "Couldn't start. Try again.")); }
    finally { setBusy(false); }
  };
  const take = async (ready: Ready) => {
    setBusy(true); setError("");
    try { await downloadFile(`/whole-trial/${ready.id}/file`, ready.name, "application/zip"); say("The whole trial is downloaded."); onClose(); }
    catch (e) { setError(`Couldn't download the file. ${whyNotOpened(e)}`); void load(); }
    finally { setBusy(false); }
  };
  const card = { testID: "whole-trial-card", icon: FolderDown, title: TITLE, busy, error, onBack: busy ? () => undefined : onClose };
  const close = { label: "Close", go: onClose };

  if (file === undefined) return <BlurCard {...card} message="" actions={error ? [{ label: "Try again", go: () => void load() }, close] : [close]}>
    {!error && <ActivityIndicator color={colors.primary} style={{ marginTop: 8 }} />}</BlurCard>;
  if (file && !again && file.status === "preparing") return <BlurCard {...card} actions={[close]}
    message="The file is being made. You can go on working: a notice tells you when it is ready."><ActivityIndicator color={colors.primary} style={{ marginTop: 14 }} /></BlurCard>;
  if (file && !again && file.status === "ready") return <BlurCard {...card}
    message={`The file is ready${file.size ? ` (${mb(file.size)})` : ""}. Only you can open it${file.until ? `, until ${dayWords(file.until)}` : ""}.`}
    actions={[{ label: busy ? "Downloading…" : "Download", go: () => void take(file) }, { label: "Prepare a new file", go: () => { setError(""); setAgain(true); } }, close]} />;
  return <WhyCard title={TITLE} message={file?.status === "failed" && !again ? "The last file could not be made. Please try again." : ""} error={error} busy={busy} onClose={onClose}
    actions={[{ label: busy ? "Starting…" : "Prepare the file", go: (why) => parts.length ? void prepare(why) : setError("Choose at least one part.") }]}>
    <View style={{ gap: 2 }}>{PARTS.map(([key, label]) => {
      const on = parts.includes(key);
      return <Pressable key={key} testID={`part-${key}`} accessibilityRole="checkbox" accessibilityState={{ checked: on }} disabled={busy} style={s.row}
        onPress={() => { setError(""); setParts(on ? parts.filter((p) => p !== key) : PARTS.map(([k]) => k).filter((k) => k === key || parts.includes(k))); }}>
        <View style={[s.box, on && s.boxOn]}>{on && <Check size={14} color={colors.white} strokeWidth={3} />}</View><Text style={s.name}>{label}</Text>
      </Pressable>;
    })}</View>
    <Text style={s.note}>PDF and Excel files in one zip.</Text>
  </WhyCard>;
}

const s = StyleSheet.create({
  row: { minHeight: 44, flexDirection: "row", alignItems: "center", gap: 11 },
  box: { width: 22, height: 22, borderRadius: 6, borderWidth: 1.5, borderColor: colors.input, alignItems: "center", justifyContent: "center" },
  boxOn: { borderColor: colors.primary, backgroundColor: colors.primary },
  name: { flex: 1, color: colors.foreground, fontFamily: fonts.medium, fontSize: 14, lineHeight: 19 },
  note: { color: colors.mutedFg, fontFamily: fonts.regular, fontSize: 12.5 },
});
