// The Patients page of a hospital's or SMO's office (2026-12-29): they only read this list, of everybody's patients. Three
// short lines for each: the number and how it stands, the trial and PI, and the visit that is late or next.
import React from "react";
import { StyleSheet, Text, View } from "react-native";
import { lateAndNext, type ListVisit } from "../lateAndNext";

type Row = { id: string; subject_id?: string; trial?: { protocol_id?: string; title?: string }; pi_name?: string; state: string; color: string;
  next_visit: ListVisit | null; overdue_visit: ListVisit | null; overdue_count: number };

export function OfficePatients({ rows, day }: { rows: Row[]; day: (iso?: string | null) => string }) {
  return <View style={s.card}>{rows.map((p, i) => {
    const { late, more, next } = lateAndNext(p);
    const visit = late ? `Late: ${late.name}, planned for ${day(late.scheduled_date)}${more ? ` · ${more}` : ""}`
      : next ? `Next: ${next.name}, ${day(next.scheduled_date)}` : "";
    return (
      <View key={p.id} testID={`patient-${p.id}`} style={[s.row, i > 0 && s.line]}>
        <View style={s.top}>
          <Text style={s.number} numberOfLines={1}>{`Patient ${p.subject_id || "without a number"}`}</Text>
          <Text style={[s.state, { color: p.color }]}>{p.state}</Text>
        </View>
        <Text style={s.under} numberOfLines={1}>{[p.trial?.protocol_id || p.trial?.title, p.pi_name || "No PI yet"].filter(Boolean).join(" · ")}</Text>
        {visit ? <Text style={[s.under, late && { color: "#C23030" }]} numberOfLines={2}>{visit}</Text> : null}
      </View>
    );
  })}</View>;
}

const s = StyleSheet.create({
  card: { backgroundColor: "#FFFFFF", borderRadius: 14, borderWidth: 1, borderColor: "#DDE3EA", overflow: "hidden" },
  row: { paddingHorizontal: 14, paddingVertical: 9 },
  line: { borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: "#C9D2DD" },
  top: { flexDirection: "row", alignItems: "baseline", gap: 10 },
  number: { flex: 1, minWidth: 0, color: "#0F1B2D", fontSize: 13.5, fontWeight: "600" },
  state: { flexShrink: 0, fontSize: 11.5, fontWeight: "600" },
  under: { marginTop: 2, color: "#556275", fontSize: 12, lineHeight: 17 },
});
