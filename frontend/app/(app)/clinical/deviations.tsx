// The visits of a trial that did not go as the protocol asks: done outside their days, or missed (2026-12-28, owner, no.
// 262). They get here by themselves, with the reason typed when the visit was saved. The page only shows them; the patient's
// PI and CRC tap one to write its reason. The server decides who reads and writes it (backend visit_lists.py).
import React, { useCallback, useState } from "react";
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from "react-native";
import { useLocalSearchParams, useRouter } from "expo-router";
import { CalendarX2, CircleCheck, Clock, Download, PencilLine, Plus } from "lucide-react-native";
import { api } from "@/src/api/client";
import { errorText } from "@/src/api/errorText";
import { BlurCard } from "@/src/components/BlurCard";
import { MessageLayer } from "@/src/components/MessageLayer";
import { Modal } from "@/src/components/Modal";
import { ScreenContainer, ScreenHeader } from "@/src/components/ScreenHeader";
import { useAuth } from "@/src/auth/AuthContext";
import { useLive } from "@/src/hooks/use-live";
import { useReconnect } from "@/src/hooks/use-reconnect";
import { downloadFile } from "@/src/lib/downloadFile";
import { say } from "@/src/lib/messages";
import { WhyCard } from "@/src/features/downloads/WhatFor";
import type { Why } from "@/src/features/downloads/why";
import { enoughWords } from "@/src/features/brief/reasons";
import { PiBottomNav } from "@/src/features/clinical/components/PiBottomNav";
import { howFar, howMany, question, type Deviation } from "@/src/features/clinical/deviationWords";
import { SponsorBottomNav } from "@/src/features/sponsor/components/SponsorBottomNav";
import { colors, fonts } from "@/src/theme/tokens";

const XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";

export default function Deviations() {
  const router = useRouter();
  const { user } = useAuth();
  const { id } = useLocalSearchParams<{ id: string }>();
  const [trial, setTrial] = useState("");
  const [items, setItems] = useState<Deviation[] | null>(null);
  const [error, setError] = useState("");
  const [writing, setWriting] = useState<Deviation | null>(null);
  const [text, setText] = useState("");
  const [saving, setSaving] = useState(false);
  const [notSaved, setNotSaved] = useState("");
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

  const write = (item: Deviation) => { setText(item.reason); setNotSaved(""); setWriting(item); };
  const save = async () => {
    if (!writing || saving || !enoughWords(text)) return;
    setSaving(true); setNotSaved("");
    try {
      await api.post(`/trials/${id}/deviations/reason`, { patient_id: writing.patient_id, key: writing.key, reason: text.trim() });
      setWriting(null); say("The reason is saved.");
      await load();
    } catch (e: any) { setNotSaved(e?.response ? errorText(e, "Couldn't save. Try again.") : "Not saved: no internet. What you wrote is still here."); }
    finally { setSaving(false); }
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

  // The trial's page, also when this one was opened by its address.
  const back = () => router.canGoBack() ? router.back() : router.replace({ pathname: "/(app)/clinical/trial-summary", params: { id } });
  const sponsor = user?.role === "sponsor" || user?.role === "cro";
  const role = user?.role === "crc" || user?.role === "smo" || user?.role === "site" ? user.role : "pi";

  return <ScreenContainer>
    <ScreenHeader eyebrow={trial || "Trial"} title="Deviations" onBack={back} />
    {!items ? <View style={s.middle}>{error ? <><Text style={[s.text, { textAlign: "center" }]}>{error}</Text>
      <Pressable testID="deviations-retry" accessibilityRole="button" onPress={() => void load()} style={s.retry}><Text style={s.retryText}>Try again</Text></Pressable></>
      : <ActivityIndicator color={colors.primary} />}</View>
      : !items.length ? <View testID="deviations-none" style={s.middle}><View style={[s.icon, s.iconBig, { backgroundColor: colors.success + "1A" }]}><CircleCheck size={28} color={colors.success} /></View>
        <Text style={s.visit}>No deviations</Text><Text style={[s.text, { textAlign: "center" }]}>Every recorded visit took place in its days.</Text></View>
      : <ScrollView testID="deviations-list" style={{ flex: 1 }} contentContainerStyle={s.page}>
        <View style={s.between}>
          <View style={{ flex: 1, gap: 2 }}><Text style={s.total}>{howMany(items)}</Text><Text style={s.text}>Visits missed or done outside their days.</Text></View>
          <Pressable testID="deviations-download" accessibilityRole="button" accessibilityLabel="Download list" hitSlop={10} onPress={() => { setFailed(""); setAsking(true); }} style={s.download}>
            <Download size={16} color={colors.primary} /><Text style={s.link}>Download</Text></Pressable>
        </View>
        {items.map((x) => {
          const missed = x.state === "missed", tone = missed ? colors.destructive : colors.warning, Icon = missed ? CalendarX2 : Clock, far = howFar(x);
          return <Pressable key={`${x.patient_id}:${x.key}`} testID={`deviation-${x.patient}-${x.key}`} accessibilityRole={x.can_add ? "button" : undefined}
            accessibilityHint={x.can_add ? "Opens the reason to write" : undefined} disabled={!x.can_add} onPress={() => write(x)} style={({ pressed }) => [s.card, pressed && { opacity: 0.85 }]}>
            <View style={s.top}>
              <View style={[s.icon, { backgroundColor: tone + "17" }]}><Icon size={19} color={tone} /></View>
              <View style={{ flex: 1 }}><Text style={s.patient}>Patient {x.patient}</Text><Text style={s.visit}>{x.visit}</Text></View>
              {!!far && <View style={[s.tag, { backgroundColor: tone + "17" }]}><Text style={[s.tagText, { color: tone }]}>{far}</Text></View>}
            </View>
            {x.state ? <View style={s.days}>
              <Cell label="Allowed days" value={x.allowed || "Not given"} />
              <View style={s.line} />
              <Cell label="Done on" value={x.done_on || "Not done"} />
            </View> : <Text style={s.text}>{x.what}</Text>}
            {x.reason ? <View style={s.between}>
              <View style={s.reason}><Text style={s.label}>{x.reason_by ? `Reason · ${x.reason_by}` : "Reason"}</Text><Text style={s.said}>{x.reason}</Text></View>
              {x.can_add && <PencilLine size={17} color={colors.primary} />}
            </View> : x.can_add ? <View style={s.add}><Plus size={16} color={colors.primary} /><Text style={s.link}>Add reason</Text></View>
              : <Text style={s.small}>No reason written yet</Text>}
          </Pressable>;
        })}
      </ScrollView>}
    {sponsor ? <SponsorBottomNav active="trials" /> : <PiBottomNav active="trials" calendarRole={role} role={role} />}
    {writing && <Modal visible transparent animationType="fade" onRequestClose={() => { if (!saving) setWriting(null); }}>
      <BlurCard testID="deviation-reason-card" icon={PencilLine} title={writing.reason ? "Change the reason" : "Add the reason"} message={`Patient ${writing.patient} · ${writing.visit}. ${writing.what}.`}
        busy={saving} error={notSaved} onBack={() => { if (!saving) setWriting(null); }}
        actions={[{ label: saving ? "Saving…" : "Save", go: () => void save(), disabled: !enoughWords(text) || text.trim() === writing.reason }, { label: "Cancel", go: () => setWriting(null) }]}>
        <View style={s.form}>
          <Text style={s.decided}>{question(writing)}</Text>
          <TextInput testID="deviation-reason" value={text} onChangeText={setText} multiline maxLength={1000} editable={!saving}
            accessibilityLabel={question(writing)} placeholder="A few words" placeholderTextColor={colors.mutedFg} style={s.input} />
          <Text style={s.small}>Do not write the patient&apos;s name here.</Text>
        </View>
      </BlurCard><MessageLayer inWindow />
    </Modal>}
    {asking && <WhyCard title="Download “Deviations”" busy={making} error={failed} onClose={() => setAsking(false)}
      actions={[{ label: making ? "Making the file…" : "PDF", go: (why) => void download(why, "pdf") }, { label: "Excel", go: (why) => void download(why, "xlsx") }]} />}
  </ScreenContainer>;
}

const Cell = ({ label, value }: { label: string; value: string }) => <View style={{ flex: 1, gap: 3 }}><Text style={s.label}>{label}</Text><Text style={s.value}>{value}</Text></View>;

const s = StyleSheet.create({
  middle: { flex: 1, alignItems: "center", justifyContent: "center", padding: 28, gap: 12 },
  page: { width: "100%", maxWidth: 720, alignSelf: "center", padding: 16, paddingBottom: 28, gap: 14 },
  between: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 14 },
  download: { flexDirection: "row", alignItems: "center", gap: 6 },
  link: { color: colors.primary, fontFamily: fonts.semibold, fontSize: 14 },
  card: { padding: 16, gap: 12, borderRadius: 20, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card },
  top: { flexDirection: "row", alignItems: "flex-start", gap: 12 },
  icon: { width: 40, height: 40, borderRadius: 13, alignItems: "center", justifyContent: "center" },
  iconBig: { width: 60, height: 60, borderRadius: 20 },
  patient: { color: colors.mutedFg, fontFamily: fonts.medium, fontSize: 12.5 },
  visit: { marginTop: 1, color: colors.foreground, fontFamily: fonts.semibold, fontSize: 15.5, lineHeight: 21 },
  tag: { paddingHorizontal: 10, paddingVertical: 4, borderRadius: 999 },
  tagText: { fontFamily: fonts.semibold, fontSize: 12 },
  days: { flexDirection: "row", gap: 14, padding: 12, borderRadius: 14, backgroundColor: colors.surface },
  line: { width: 1, backgroundColor: colors.border },
  label: { color: colors.mutedFg, fontFamily: fonts.medium, fontSize: 12 },
  value: { color: colors.foreground, fontFamily: fonts.semibold, fontSize: 14 },
  total: { color: colors.foreground, fontFamily: fonts.bold, fontSize: 17 },
  add: { minHeight: 44, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 6, borderRadius: 12, borderWidth: 1, borderStyle: "dashed", borderColor: colors.primary + "80", backgroundColor: colors.primary + "0A" },
  form: { alignSelf: "stretch", gap: 8, marginTop: 10 },
  input: { minHeight: 90, padding: 12, borderRadius: 12, borderWidth: 1, borderColor: colors.border, color: colors.foreground, fontFamily: fonts.regular, fontSize: 15, textAlignVertical: "top" },
  reason: { flex: 1, gap: 3, paddingLeft: 12, borderLeftWidth: 3, borderLeftColor: colors.border },
  said: { color: colors.foreground, fontFamily: fonts.regular, fontSize: 14, lineHeight: 20 },
  text: { color: colors.mutedFg, fontFamily: fonts.regular, fontSize: 13.5, lineHeight: 19 },
  small: { color: colors.mutedFg, fontFamily: fonts.medium, fontSize: 13 },
  decided: { color: colors.foreground, fontFamily: fonts.semibold, fontSize: 14 },
  retry: { paddingHorizontal: 20, paddingVertical: 12, borderRadius: 999, backgroundColor: colors.primary },
  retryText: { color: colors.white, fontFamily: fonts.semibold, fontSize: 14 },
});
