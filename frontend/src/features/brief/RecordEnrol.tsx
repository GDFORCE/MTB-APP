// Add Patient on a schedule-program trial: what is known at enrolment (the entry visit's date, and the inputs decided
// at the start or at that visit) and the schedule the server works out from it. Everything later is entered on the
// patient's schedule when it happens.
import React, { useEffect, useRef, useState } from "react";
import { Text, View } from "react-native";
import { flowStyles as f } from "../common/FlowScreen";
import { addVisit, dmyToIso, entryVisitsFor, inputKind, offPathVisits, removeVisit, setInput, type ProgramEnrolment, type ProgramRecord, type ProgramResult } from "./record";
import { DateField, EnrolInput, ScheduleList } from "./RecordViews";
import { isoToDmy } from "./timeline";
import { deviceToday } from "./recordApi";
import { stillToCome } from "./visitUpdate";

export function ProgramEnrol({ enrolment, record, onRecord, canRecord, preview, previewError, renderPreview, onUnfinished }: {
  enrolment: ProgramEnrolment; record: ProgramRecord; onRecord: (r: ProgramRecord) => void; canRecord: boolean;
  preview: ProgramResult | null; previewError: string | null;
  /** True while a date or answer is only half typed, so the page does not go on without it. */
  onUnfinished?: (open: boolean) => void;
  /** Draw the preview another way (the protocol brief's timeline); the plain schedule list otherwise. */
  renderPreview?: (result: ProgramResult) => React.ReactNode;
}) {
  const [typed, setTyped] = useState<Record<string, string>>(() => Object.fromEntries(
    Object.entries(record.visits).map(([id, rows]) => [id, isoToDmy(rows?.find((o) => o.n === 1)?.date)])));
  const open = useRef(new Set<string>());
  const mark = (id: string, half: boolean) => {
    if (half) open.current.add(id); else open.current.delete(id);
    onUnfinished?.(open.current.size > 0);
  };
  useEffect(() => { onUnfinished?.(false); }, []); // eslint-disable-line react-hooks/exhaustive-deps
  const entry = entryVisitsFor(enrolment, record, preview);
  const off = offPathVisits(record, preview).join(",");
  // Without its dates a schedule cannot be worked out: that is something to fill in, not an error.
  const dateMissing = enrolment.startInputs.some((i) => inputKind(i) === "date" && !record.inputs[i.id]?.length);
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
    {entry.visits.map((v) => <View key={v.id}><DateField label={`${v.name || v.id} date (if it has taken place)`}
      testID={`program-entry-${v.id}`} value={typed[v.id] ?? ""}
      onChange={(value) => {
        setTyped((t) => ({ ...t, [v.id]: value }));
        const iso = dmyToIso(value);
        const usable = !!iso && !stillToCome(iso, deviceToday());        // a visit cannot have taken place on a day to come
        mark(v.id, !usable && !!value.trim());
        const without = removeVisit(record, v.id, 1);
        onRecord(iso && usable ? addVisit(without, v.id, iso, "done", 1) : without);
      }} />
      {!!stillToCome(dmyToIso(typed[v.id] ?? "") ?? "", deviceToday()) && <Text style={[f.error, { marginTop: 4 }]} testID="program-entry-ahead">
        {stillToCome(dmyToIso(typed[v.id] ?? "") ?? "", deviceToday())}</Text>}</View>)}
    {enrolment.startInputs.map((spec) => <EnrolInput key={spec.id} spec={spec} saved={record.inputs[spec.id]?.[0]}
      onAnswer={(answer, open) => { mark(spec.id, open); onRecord(setInput(record, spec.id, answer)); }} />)}
    {!!previewError && (dateMissing && preview?.error
      ? <Text style={f.hint} testID="program-dates-first">Enter the full date, as DD/MM/YYYY, to see their visits.</Text>
      : <Text style={f.error}>{previewError}</Text>)}
    {preview && !preview.error && <View style={{ gap: 6 }}>
      <Text style={f.sectionTitle}>Their schedule</Text>
      {renderPreview ? renderPreview(preview) : <ScheduleList result={preview} limit={8} />}
    </View>}
  </View>;
}
