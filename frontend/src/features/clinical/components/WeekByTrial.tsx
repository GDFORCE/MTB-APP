// "This week" on the Home of a hospital's or SMO's office: a small line for each trial with patients coming.
import React from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";
import { daysLine, patientsText, weekByTrial, weekOf, type NearVisit } from "../weekByTrial";

const SHOWN = 5;

export function WeekByTrial({ visits, today, startsOn, loading, onTrial, onAll }: {
  visits: NearVisit[]; today: string; startsOn: number; loading: boolean; onTrial: (id: string) => void; onAll: () => void;
}) {
  const week = weekOf(today, startsOn), { trials, patients } = weekByTrial(visits, week);
  return (
    <View testID="week-by-trial" style={s.card}>
      <View style={s.head}>
        <Text style={s.headText}>Patients coming, by trial</Text>
        <Text style={s.side}>{loading ? "–" : patientsText(patients)}</Text>
      </View>
      {trials.slice(0, SHOWN).map((one) => (
        <Pressable key={one.trialId} testID={`week-trial-${one.trialId}`} accessibilityRole="button" onPress={() => onTrial(one.trialId)}
          accessibilityLabel={`${one.code}, ${patientsText(one.patients)}, ${daysLine(one.days, today)}`} style={({ pressed }) => [s.row, pressed && { opacity: 0.7 }]}>
          <View style={s.top}>
            <Text style={s.code} numberOfLines={1}>{one.code}{one.title ? <Text style={s.title}>{`  ${one.title}`}</Text> : null}</Text>
            <Text style={s.count}>{patientsText(one.patients)}</Text>
          </View>
          <Text style={s.days} numberOfLines={1}>{daysLine(one.days, today)}</Text>
        </Pressable>
      ))}
      {!trials.length ? <Text style={s.empty}>{loading ? "Loading…" : "No patients are coming this week."}</Text> : null}
      {trials.length > SHOWN ? <Pressable testID="week-all" accessibilityRole="button" onPress={onAll} style={s.more}><Text style={s.moreText}>{`${trials.length - SHOWN} more trial${trials.length === SHOWN + 1 ? "" : "s"}`}</Text></Pressable> : null}
    </View>
  );
}

const s = StyleSheet.create({
  card: { backgroundColor: "#FFFFFF", borderRadius: 18, borderWidth: 1, borderColor: "#DDE3EA", overflow: "hidden" },
  head: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", paddingHorizontal: 14, paddingVertical: 10, backgroundColor: "#EDF1F6" },
  headText: { color: "#556275", fontSize: 12, fontWeight: "600" },
  side: { color: "#556275", fontSize: 12, fontWeight: "600" },
  row: { minHeight: 48, justifyContent: "center", paddingHorizontal: 14, paddingVertical: 7, borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: "#C9D2DD" },
  top: { flexDirection: "row", alignItems: "baseline", gap: 10 },
  code: { flex: 1, minWidth: 0, color: "#0F1B2D", fontSize: 13, fontWeight: "600" },
  title: { color: "#556275", fontWeight: "400" },
  count: { flexShrink: 0, color: "#0F1B2D", fontSize: 13, fontWeight: "600" },
  days: { marginTop: 2, color: "#556275", fontSize: 11.5 },
  empty: { paddingHorizontal: 14, paddingVertical: 14, color: "#556275", fontSize: 13 },
  more: { minHeight: 42, alignItems: "center", justifyContent: "center", borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: "#C9D2DD" },
  moreText: { color: "#1B5FC1", fontSize: 12.5, fontWeight: "600" },
});
