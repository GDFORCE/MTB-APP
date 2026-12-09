// Add Patient on a schedule-program trial: what is known at enrolment (the entry visit's date, and the inputs decided
// at the start or at that visit) and the schedule the server works out from it. Everything later is entered on the
// patient's schedule when it happens.
import React, { useEffect, useState } from "react";
import { Pressable, Text, View } from "react-native";
import { flowStyles as f } from "../kit/FlowScreen";
import { FOCUS as G } from "../kit/focus";
import { s } from "../flowmap/FlowmapForms";
import { addInput, addVisit, dmyToIso, entryVisitsFor, offPathVisits, removeInput, removeVisit, short, type ProgramEnrolment, type ProgramRecord, type ProgramResult } from "./model";
import { DateField, InputForm, ScheduleList } from "./ProgramViews";

export function ProgramEnrol({ enrolment, record, onRecord, canRecord, preview, previewError, renderPreview }: {
  enrolment: ProgramEnrolment; record: ProgramRecord; onRecord: (r: ProgramRecord) => void; canRecord: boolean;
  preview: ProgramResult | null; previewError: string | null;
  /** Draw the preview another way (the protocol brief's timeline); the plain schedule list otherwise. */
  renderPreview?: (result: ProgramResult) => React.ReactNode;
}) {
  const [typed, setTyped] = useState<Record<string, string>>({});
  const names: Record<string, string> = Object.fromEntries(enrolment.inputs.map((i) => [i.id, i.name || i.id]));
  const entry = entryVisitsFor(enrolment, record, preview);
  const off = offPathVisits(record, preview).join(",");
  useEffect(() => {          // a first visit entered for another schedule (before the substudy was chosen) is dropped
    if (!off) return;
    let next = record;
    for (const v of off.split(",")) for (const o of record.visits[v] ?? []) next = removeVisit(next, v, o.n);
    onRecord(next);
  }, [off]); // eslint-disable-line react-hooks/exhaustive-deps

  if (!canRecord) return <Text style={[f.hint, { marginTop: 12 }]}>
    The PI or CRC enters what has happened on the patient&apos;s schedule after enrolment.
  </Text>;
  return <View style={{ marginTop: 12, gap: 12 }}>
    {entry.waitingFor.length > 0 && <Text style={f.hint} testID="program-entry-waiting">
      {`Answer ${entry.waitingFor.map((i) => i.name || i.id).join(", ")} first: it decides which visits this patient has.`}
    </Text>}
    {entry.visits.map((v) => <DateField key={v.id} label={`${v.name || v.id} date (if it has taken place)`}
      testID={`program-entry-${v.id}`} value={typed[v.id] ?? ""}
      onChange={(value) => {
        setTyped((t) => ({ ...t, [v.id]: value }));
        const iso = dmyToIso(value);
        const without = removeVisit(record, v.id, 1);
        onRecord(iso ? addVisit(without, v.id, iso, "done", 1) : without);
      }} />)}
    {enrolment.startInputs.map((spec) => <InputForm key={spec.id} spec={spec}
      onSave={(value, date) => onRecord(addInput(record, spec.id, value, date))} />)}
    {Object.entries(record.inputs).length > 0 && <View style={{ gap: 6 }}>
      <Text style={f.sectionTitle}>Entered now</Text>
      {Object.entries(record.inputs).flatMap(([iid, entries]) => entries.map((e, i) => <View key={`${iid}.${i}`} style={s.line}>
        <Text style={s.lineLabel}>{`${names[iid] || iid}: ${String(e.value)} (${short(e.date)})`}</Text>
        <Pressable accessibilityRole="button" onPress={() => onRecord(removeInput(record, iid, i))} hitSlop={8}>
          <Text style={[s.bannerAction, { color: G.accent }]}>Remove</Text>
        </Pressable>
      </View>))}
    </View>}
    {!!previewError && <Text style={f.error}>{previewError}</Text>}
    {preview && !preview.error && <View style={{ gap: 6 }}>
      <Text style={f.sectionTitle}>Their schedule</Text>
      {renderPreview ? renderPreview(preview) : <ScheduleList result={preview} limit={8} />}
    </View>}
  </View>;
}
