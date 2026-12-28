// The visits of a trial that did not go as the protocol asks: done outside their days, or missed (2026-12-28, owner, no.
// 262). They get here by themselves, with the reason typed when the visit was saved. Only the patient's PI presses Minor,
// Major or None. The server decides who reads the reason (backend visit_lists.py).
import React, { useCallback, useState } from "react";
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, Text, View } from "react-native";
import { useLocalSearchParams, useRouter } from "expo-router";
import { Download } from "lucide-react-native";
import { api } from "@/src/api/client";
import { errorText } from "@/src/api/errorText";
import { ScreenHeader } from "@/src/components/ScreenHeader";
import { useAuth } from "@/src/auth/AuthContext";
import { useLive } from "@/src/hooks/use-live";
import { useReconnect } from "@/src/hooks/use-reconnect";
import { downloadFile } from "@/src/lib/downloadFile";
import { refused, say } from "@/src/lib/messages";
import { WhyCard } from "@/src/features/downloads/WhatFor";
import type { Why } from "@/src/features/downloads/why";
import { dayWords } from "@/src/features/brief/approval";
import { colors, fonts } from "@/src/theme/tokens";

type Decision = "minor" | "major" | "none";
type Item = { patient_id: string; key: string; patient: string; visit: string; what: string; reason: string; reason_by: string;
  decision: { what: Decision; by: string; at: string } | null; mine: boolean };
const WORDS: Record<Decision, string> = { minor: "Minor", major: "Major", none: "None" };
const XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";

export default function Deviations() {
  const router = useRouter();
  const { user } = useAuth();
  const { id } = useLocalSearchParams<{ id: string }>();
  const [trial, setTrial] = useState("");
  const [items, setItems] = useState<Item[] | null>(null);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState("");
  const [changing, setChanging] = useState("");                  // a decided one the PI wants to change
  const [asking, setAsking] = useState(false);
  const [making, setMaking] = useState(false);
  const [failed, setFailed] = useState("");

  const load = useCallback(async () => {
    try {
      const { data } = await api.get(`/trials/${id}/deviations`);
      setTrial(data.trial); setItems(data.items); setError("");
    } catch (e) { setError(errorText(e, "Couldn't load the deviations. Check your internet and try again.")); }
  }, [id]);
  useLive(load, 0);
  useReconnect(load);

  const decide = async (item: Item, decision: Decision) => {
    const key = `${item.patient_id}:${item.key}`;
    setSaving(key);
    try {
      await api.put(`/trials/${id}/deviations`, { patient_id: item.patient_id, key: item.key, decision });
      setChanging("");
      await load();
    } catch (e) { refused(errorText(e, "Couldn't save. Try again.")); await load(); }
    finally { setSaving(""); }
  };
  const download = async (why: Why, format: "pdf" | "xlsx") => {
    setMaking(true); setFailed("");
    try {
      const { data } = await api.post("/reports/generate", { type: "deviations", format, why, trial_ids: [id] });
      await downloadFile(`/reports/${data.id}/download`, data.name, format === "pdf" ? "application/pdf" : XLSX);
      setAsking(false); say("The list is downloaded.");
    } catch (e) { setFailed(errorText(e, "Couldn't make the file. Try again.")); }
    finally { setMaking(false); }
  };

  return <View style={{ flex: 1, backgroundColor: colors.background }}>
    <ScreenHeader eyebrow={trial || "Trial"} title="Deviations" onBack={() => router.canGoBack() ? router.back() : router.replace("/")} />
    {!items ? <View style={s.middle}>{error ? <><Text style={s.text}>{error}</Text>
      <Pressable testID="deviations-retry" accessibilityRole="button" onPress={() => void load()} style={s.retry}><Text style={s.retryText}>Try again</Text></Pressable></>
      : <ActivityIndicator color={colors.primary} />}</View>
      : <ScrollView testID="deviations-list" contentContainerStyle={s.page}>
        <Text style={s.text}>Visits done outside their days, or missed.{user?.role === "pi" ? " You decide for your own patients." : " The patient's PI decides."}</Text>
        {!items.length && <View style={s.card}><Text style={s.text}>No deviations. Every recorded visit took place in its days.</Text></View>}
        {items.map((x) => {
          const key = `${x.patient_id}:${x.key}`, open = x.mine && (!x.decision || changing === key);
          return <View key={key} testID={`deviation-${x.patient}-${x.key}`} style={s.card}>
            <View style={s.between}>
              <Text style={s.title}>{`${x.patient} · ${x.visit}`}</Text>
              <View style={[s.tag, !x.decision && s.tagOpen]}><Text style={[s.tagText, !x.decision && s.tagTextOpen]}>{x.decision ? WORDS[x.decision.what] : "PI to decide"}</Text></View>
            </View>
            <Text style={s.text}>{x.what}</Text>
            {!!x.reason && <Text style={s.reason}>{x.reason_by ? `${x.reason_by}: ${x.reason}` : x.reason}</Text>}
            {x.decision && <View style={s.between}><Text style={s.text}>{`${x.decision.by}, ${dayWords(x.decision.at)}`}</Text>
              {x.mine && !open && <Pressable testID="deviation-change" accessibilityRole="button" hitSlop={10} onPress={() => setChanging(key)}><Text style={s.change}>Change</Text></Pressable>}</View>}
            {open && <View style={s.buttons}>{(Object.keys(WORDS) as Decision[]).map((d) => <Pressable key={d} testID={`decide-${d}`} accessibilityRole="button"
              accessibilityState={{ selected: x.decision?.what === d }} disabled={!!saving} onPress={() => void decide(x, d)}
              style={[s.button, x.decision?.what === d && s.buttonOn, saving === key && { opacity: 0.5 }]}><Text style={s.buttonText}>{WORDS[d]}</Text></Pressable>)}</View>}
          </View>;
        })}
        {!!items.length && <Pressable testID="deviations-download" accessibilityRole="button" onPress={() => { setFailed(""); setAsking(true); }} style={s.download}>
          <Download size={17} color={colors.primary} /><Text style={s.change}>Download list</Text></Pressable>}
      </ScrollView>}
    {asking && <WhyCard title="Download “Deviations”" busy={making} error={failed} onClose={() => setAsking(false)}
      actions={[{ label: making ? "Making the file…" : "PDF", go: (why) => void download(why, "pdf") }, { label: "Excel", go: (why) => void download(why, "xlsx") }]} />}
  </View>;
}

const s = StyleSheet.create({
  middle: { flex: 1, alignItems: "center", justifyContent: "center", padding: 28, gap: 14 },
  page: { width: "100%", maxWidth: 720, alignSelf: "center", padding: 16, paddingBottom: 40, gap: 10 },
  card: { padding: 14, gap: 6, borderRadius: 16, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card },
  between: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 10 },
  title: { flex: 1, color: colors.foreground, fontFamily: fonts.semibold, fontSize: 15 },
  text: { flexShrink: 1, color: colors.mutedFg, fontFamily: fonts.regular, fontSize: 13.5, lineHeight: 19 },
  reason: { color: colors.foreground, fontFamily: fonts.regular, fontSize: 13.5, lineHeight: 19 },
  tag: { paddingHorizontal: 10, paddingVertical: 4, borderRadius: 999, backgroundColor: colors.surface },
  tagOpen: { backgroundColor: colors.warning + "1F" },
  tagText: { color: colors.mutedFg, fontFamily: fonts.semibold, fontSize: 12 },
  tagTextOpen: { color: colors.warning },
  buttons: { flexDirection: "row", gap: 8, marginTop: 4 },
  button: { flex: 1, minHeight: 44, alignItems: "center", justifyContent: "center", borderRadius: 12, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card },
  buttonOn: { borderColor: colors.primary, backgroundColor: colors.primary + "0F" },
  buttonText: { color: colors.primary, fontFamily: fonts.semibold, fontSize: 14 },
  change: { color: colors.primary, fontFamily: fonts.semibold, fontSize: 14 },
  download: { minHeight: 48, flexDirection: "row", gap: 8, alignItems: "center", justifyContent: "center", borderRadius: 14, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card },
  retry: { paddingHorizontal: 20, paddingVertical: 12, borderRadius: 999, backgroundColor: colors.primary },
  retryText: { color: colors.white, fontFamily: fonts.semibold, fontSize: 14 },
});
