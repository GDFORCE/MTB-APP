// A patient's schedule as it looked on an earlier day (no. 273): opened from History, and by a sponsor or CRO from the trial.
// Read only. The server works it out from the record that stood on that day; when it was not kept, it says so.
import React, { useCallback, useEffect, useRef, useState } from "react";
import { ActivityIndicator, StyleSheet, Text, View } from "react-native";
import { useLocalSearchParams, useRouter } from "expo-router";
import { Info } from "lucide-react-native";
import { api } from "@/src/api/client";
import { useReconnect } from "@/src/hooks/use-reconnect";
import { fonts } from "@/src/theme/tokens";
import { FlowButton, FlowScreen, flowStyles as f } from "@/src/features/common/FlowScreen";
import { FOCUS as G } from "@/src/features/common/focus";
import { BriefTimeline } from "@/src/features/brief/BriefTimeline";
import { short } from "@/src/features/brief/record";
import { deviceToday, errorText } from "@/src/features/brief/recordApi";
import { patientSections, shortDate, type BOutline, type BResult } from "@/src/features/brief/timeline";
import { DayPicker } from "@/src/features/brief/VisitSheet";

type Shown = { day: string; subject: string; problem: string; before: string | null; after: string | null; schedule: BResult | null; brief: BOutline | null };

export default function EarlierDayScreen() {
  const router = useRouter();
  const params = useLocalSearchParams<{ id: string; day?: string }>();
  const id = String(params.id), today = deviceToday();
  const [day, setDay] = useState(params.day && params.day <= today ? params.day : today);
  const [got, setGot] = useState<Shown | null>(null);
  const [error, setError] = useState("");
  const asked = useRef("");

  const load = useCallback(() => {
    asked.current = day;
    setError("");
    api.get(`/patients/${id}/brief/on`, { params: { day } }).then((r) => { if (asked.current === day) setGot(r.data); })
      .catch((e: any) => { if (asked.current === day) setError(errorText(e, "Couldn't load this day.")); });
  }, [id, day]);
  useEffect(load, [load]);
  useReconnect(load);

  const here = got?.day === day ? got : null;
  const sections = here?.schedule && here.brief ? patientSections(here.brief, here.schedule).sections : null;
  const next = here ? here.after ?? (day < today ? today : null) : null;
  return <FlowScreen title={got?.subject || "Patient"} onBack={() => router.back()} heading={day === today ? "Schedule today" : `Schedule on ${short(day)}`}
    sub={day === today ? undefined : "As it looked at the end of that day"}
    footer={here ? <View style={{ flexDirection: "row", gap: 10 }}>
      <View style={{ flex: 1 }}>{!!here.before && <FlowButton testID="day-before" label={`‹ ${shortDate(here.before)}`} variant="secondary" onPress={() => setDay(here.before!)} />}</View>
      <View style={{ flex: 1 }}>{!!next && <FlowButton testID="day-after" label={`${next === today ? "Today" : shortDate(next)} ›`} variant="secondary" onPress={() => setDay(next)} />}</View>
    </View> : undefined}>
    <View style={{ marginTop: 14, gap: 6 }}>
      <Text style={f.hint}>Pick a day</Text>
      <DayPicker key={day} value={day} max={today} testID="pick-day" onChange={(iso) => { if (iso <= today) setDay(iso); }} />
    </View>
    {!here && !error && <ActivityIndicator color={G.accent} style={{ marginTop: 32 }} />}
    {!!error && <View style={{ marginTop: 16, gap: 12 }}><Text style={f.error}>{error}</Text><FlowButton label="Try again" variant="secondary" onPress={load} /></View>}
    {!!here && (here.problem ? <Text testID="day-problem" style={[f.hint, { marginTop: 18 }]}>{here.problem}</Text>
      : day < today && <View style={s.info} testID="earlier-version"><Info size={18} color="#1F5A97" /><Text style={s.infoText}>This is an earlier version. It cannot be changed.</Text></View>)}
    {!!sections && <BriefTimeline sections={sections} />}
  </FlowScreen>;
}

const s = StyleSheet.create({
  info: { flexDirection: "row", gap: 10, marginTop: 16, padding: 14, borderRadius: 12, backgroundColor: "#EAF2FB" },
  infoText: { flex: 1, color: "#1F4B7A", fontFamily: fonts.regular, fontSize: 14, lineHeight: 20 },
});
