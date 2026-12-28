// Building blocks for a participant's record and schedule: date and value fields, the form that enters what
// happened, and the schedule as the server worked it out.
import React, { useState } from "react";
import { Pressable, Text, TextInput, View } from "react-native";
import { flowStyles as f } from "../common/FlowScreen";
import { FOCUS as G } from "../common/focus";
import { Banner, Chip, s } from "../common/forms";
import {
  dmyToIso, inputKind, scheduleRows, short, answerText, statusText, whenText, type InputSpec, type ProgramResult,
} from "./record";
import { isoToDmy } from "./timeline";

/** DD/MM/YYYY as typed, with the slashes put in. */
export function formatDmy(value: string): string {
  const digits = value.replace(/\D/g, "").slice(0, 8);
  return [digits.slice(0, 2), digits.slice(2, 4), digits.slice(4)].filter(Boolean).join("/");
}

export function DateField({ label, value, onChange, testID }: { label: string; value: string; onChange: (v: string) => void; testID?: string }) {
  const [typing, setTyping] = useState(false);
  const bad = !!value.trim() && !dmyToIso(value) && (value.length >= 10 || !typing);
  return <View style={s.field}>
    <Text style={s.label}>{label}</Text>
    <TextInput testID={testID} value={value} onChangeText={(v) => onChange(formatDmy(v))} onFocus={() => setTyping(true)} onBlur={() => setTyping(false)} placeholder="DD/MM/YYYY"
      placeholderTextColor={G.muted} keyboardType="number-pad" maxLength={10} style={s.input} />
    {bad && <Text style={s.error}>{value.length >= 10 ? "Not a real date." : "Finish the date: DD/MM/YYYY. It is not saved yet."}</Text>}
  </View>;
}

/** One value of an input, in the form its type takes. */
export function ValueField({ spec, value, onChange }: { spec: InputSpec; value: string; onChange: (v: string) => void }) {
  const kind = inputKind(spec);
  if (kind === "date") return <DateField label="Date" value={value} onChange={onChange} />;
  if (kind === "choice" || kind === "yes_no") {
    const options = kind === "yes_no" ? ["yes", "no"] : (spec.choices ?? []);
    return <View style={s.row}>{options.map((o) => <Chip key={o} label={kind === "yes_no" ? (o === "yes" ? "Yes" : "No") : o}
      on={value === o} onPress={() => onChange(value === o ? "" : o)} testID={`program-choice-${spec.id}-${o}`} />)}</View>;
  }
  return <TextInput value={value} onChangeText={onChange} keyboardType={kind === "number" ? "decimal-pad" : "default"}
    placeholder={kind === "number" ? `Number${spec.unit ? ` (${spec.unit})` : ""}` : "Value"} placeholderTextColor={G.muted}
    style={s.input} />;
}

/** One question of Add Patient. It keeps the answer as it is typed: there is no Save button to forget. */
export function EnrolInput({ spec, saved, onAnswer }: {
  spec: InputSpec; saved?: { value: unknown; date: string };
  /** ``unfinished``: something is typed that cannot be kept yet. */
  onAnswer: (answer: { value: unknown; date: string } | null, unfinished: boolean) => void;
}) {
  const kind = inputKind(spec);
  const [value, setValue] = useState(saved ? (kind === "date" ? isoToDmy(String(saved.value)) : String(saved.value)) : "");
  const [day, setDay] = useState(isoToDmy(saved?.date));
  const enter = (nextValue: string, nextDay: string) => {
    setValue(nextValue); setDay(nextDay);
    const iso = dmyToIso(kind === "date" ? nextValue : nextDay);
    const text = nextValue.trim();
    const ok = !!iso && !!text && !(kind === "number" && Number.isNaN(Number(text)));
    onAnswer(ok && iso ? { value: kind === "date" ? iso : kind === "number" ? Number(text) : text, date: iso } : null, !ok && !!(text || nextDay));
  };
  return <View style={s.card} testID={`program-input-${spec.id}`}>
    <Text style={s.title}>{spec.name || spec.id}</Text>
    {!!spec.by && <Text style={s.meta}>Entered by: {spec.by}</Text>}
    <ValueField spec={spec} value={value} onChange={(v) => enter(v, v || kind === "number" || kind === "text" ? day : "")} />
    {kind !== "date" && <DateField label="The day it happened or was decided" value={day} onChange={(v) => enter(value, v)} />}
    {!!saved && <Text style={[s.meta, { color: G.accent }]} testID={`program-saved-${spec.id}`}>{`✓ ${answerText(saved.value, saved.date)}`}</Text>}
    {!saved && kind !== "date" && !!value.trim() && !day && <Text style={s.error}>Enter the day too. Without it this answer is not saved.</Text>}
  </View>;
}

/** A participant's schedule as the server worked it out: every visit, its status, its date or window, why. */
export function ScheduleList({ result, limit }: { result: ProgramResult; limit?: number }) {
  if (result.error) return <View style={s.banners}><Banner tone="red" title="The schedule could not be worked out." text={result.error} /></View>;
  const rows = scheduleRows(result);
  const shown = limit ? rows.slice(0, limit) : rows;
  return <View>
    {(result.problems ?? []).length > 0 && <View style={s.banners}>
      <Banner tone="amber" title="The program's answer has problems:" text={(result.problems ?? []).join("; ")} />
    </View>}
    {result.ended && <View style={s.banners}>
      <Banner tone="violet" title={`Participation ends on ${short(result.ended.date)}.`} text={result.ended.why || ""} />
    </View>}
    {shown.map((e) => <View key={`${e.visit}#${e.n ?? 1}`} style={s.line} testID={`program-row-${e.visit}-${e.n ?? 1}`}>
      <View style={{ flex: 1, gap: 2 }}>
        <Text style={[s.title, e.status === "cancelled" && { color: G.muted, textDecorationLine: "line-through" }]}>
          {(e.name || e.visit) + ((e.n ?? 1) > 1 ? ` (${e.n})` : "")}
        </Text>
        {!!e.because && <Text style={s.meta}>{e.because}</Text>}
        {!!(e.tests ?? e.activities)?.length && <Text style={s.meta}>{(e.tests ?? e.activities)!.join(" · ")}</Text>}
      </View>
      <View style={{ alignItems: "flex-end", maxWidth: "48%" }}>
        <Text style={s.lineValue}>{whenText(e) || "—"}</Text>
        <Text style={[s.meta, e.status === "waiting" && { color: G.amberText }]}>{statusText(e.status)}</Text>
      </View>
    </View>)}
    {limit && rows.length > limit && <Text style={[f.hint, { marginTop: 8 }]}>And {rows.length - limit} more.</Text>}
    {(result.notes ?? []).map((n) => <Text key={n} style={[f.hint, { marginTop: 8 }]}>{n}</Text>)}
  </View>;
}
