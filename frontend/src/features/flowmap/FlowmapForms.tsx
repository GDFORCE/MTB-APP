// Input screens generated from a map's required inputs (stage B). Nothing here is specific to one protocol: each
// control comes from an input's value type, and each date from the input's own list of dates.
import React, { useState } from "react";
import { Pressable, StyleSheet, Text, TextInput, View } from "react-native";
import { fonts } from "@/src/theme/tokens";
import { FOCUS as G } from "../kit/focus";
import {
  buildAnswer, buildEntry, controlFor, dateFields, isDate, isDateTime, recordable, valueFields, WEEKDAYS,
} from "./model";
import type { AskSpec, Entry, FieldSpec, FlowRecord, InputSpec, Occurrence, SiteSettings, StepSpec } from "./types";

export function Chip({ label, on, onPress, testID }: { label: string; on?: boolean; onPress: () => void; testID?: string }) {
  return (
    <Pressable onPress={onPress} testID={testID} style={[s.chip, on && s.chipOn]} accessibilityRole="button"
               accessibilityState={{ selected: !!on }}>
      <Text style={[s.chipText, on && s.chipTextOn]}>{label}</Text>
    </Pressable>
  );
}

export function ValueInput({ spec, value, onChange, testID }: {
  spec: FieldSpec; value: string; onChange: (v: string) => void; testID?: string;
}) {
  const control = controlFor(spec.valueType);
  if (control === "switch")
    return <View style={s.row}>{["yes", "no"].map((v) => <Chip key={v} label={v} on={value === v} onPress={() => onChange(v)} />)}</View>;
  if (control === "choices" && spec.choices?.length)
    return <View style={s.row}>{spec.choices.map((v) => <Chip key={v} label={v.replace(/_/g, " ")} on={value === v} onPress={() => onChange(v)} />)}</View>;
  const placeholder = control === "date" ? "YYYY-MM-DD" : control === "datetime" ? "YYYY-MM-DDTHH:MM"
    : control === "number" ? (spec.unit ? `number (${spec.unit})` : "number") : "";
  return (
    <TextInput value={value} onChangeText={onChange} placeholder={placeholder} testID={testID} style={s.input}
               keyboardType={control === "number" ? "decimal-pad" : "default"} autoCapitalize="none" />
  );
}

function Labeled({ label, error, children }: { label: string; error?: string; children: React.ReactNode }) {
  return (
    <View style={s.field}>
      <Text style={s.label}>{label}</Text>
      {children}
      {error ? <Text style={s.error}>{error}</Text> : null}
    </View>
  );
}

/** Record one event or value. Each of the event's dates is asked for; the one hours count from needs its time. */
export function EntryForm({ spec, onSave, nextId }: { spec: InputSpec; onSave: (e: Entry) => void; nextId: () => string }) {
  const [form, setForm] = useState<Record<string, string>>({});
  const [errors, setErrors] = useState<Record<string, string>>({});
  const set = (k: string) => (v: string) => setForm((f) => ({ ...f, [k]: v }));
  const save = () => {
    const built = buildEntry(spec, form, nextId());
    if (!built.ok) { setErrors(built.errors); return; }
    setErrors({}); setForm({}); onSave(built.entry);
  };
  return (
    <View style={s.card}>
      <Text style={s.title}>{spec.name ?? spec.id}</Text>
      <Text style={s.meta}>Recorded by {(spec.recordedBy ?? []).join(", ") || "not stated"}
        {spec.neededBy.length ? ` · used by ${spec.neededBy.join(", ")}` : ""}</Text>
      {dateFields(spec).map((d) => (
        <Labeled key={d.role} label={`${d.role} date${d.withTime ? " and time" : ""}${d.required ? "" : " (if known)"}`}
                 error={errors[`date:${d.role}`]}>
          <ValueInput spec={{ valueType: d.withTime ? "time" : "date" }} value={form[`date:${d.role}`] ?? ""}
                      onChange={set(`date:${d.role}`)} testID={`entry-${spec.id}-${d.role}`} />
        </Labeled>
      ))}
      {valueFields(spec).map(([name, fs]) => (
        <Labeled key={name} label={name + (fs.unit ? ` (${fs.unit})` : "")} error={errors[`field:${name}`]}>
          <ValueInput spec={fs} value={form[`field:${name}`] ?? ""} onChange={set(`field:${name}`)} />
        </Labeled>
      ))}
      <Pressable onPress={save} style={s.button} testID={`entry-${spec.id}-save`}><Text style={s.buttonText}>Record</Text></Pressable>
    </View>
  );
}

/** A judgment or a doubt, answered only by the roles the protocol names. */
export function AskForm({ ask, role, today, onSave }: {
  ask: AskSpec; role: string; today: string; onSave: (a: FlowRecord["answers"][number]) => void;
}) {
  const [value, setValue] = useState("");
  const [error, setError] = useState<string | undefined>();
  const save = () => {
    const built = buildAnswer(ask, value, today, role);
    if (!built.ok) { setError(built.error); return; }
    setError(undefined); setValue(""); onSave(built.answer);
  };
  return (
    <View style={s.card}>
      <Text style={s.title}>{ask.text}</Text>
      <Text style={s.meta}>Answered by {(ask.roles ?? []).join(", ")} · you are signed in as {role}</Text>
      <Labeled label="Answer" error={error}>
        <ValueInput spec={ask.answer ?? { valueType: "text" }} value={value} onChange={setValue} />
      </Labeled>
      <Pressable onPress={save} style={s.button}><Text style={s.buttonText}>Answer</Text></Pressable>
    </View>
  );
}

/** What happened at a visit, call, dose or task: its status and actual date (with the time where it matters). */
export function StepRecorder({ step, occurrences, onSave }: {
  step: StepSpec; occurrences: Occurrence[]; onSave: (key: string, status: string, date?: string) => void;
}) {
  const open = recordable(occurrences, step.step);
  const [key, setKey] = useState<string | undefined>();
  const [status, setStatus] = useState("done");
  const [date, setDate] = useState("");
  const [error, setError] = useState<string | undefined>();
  if (!open.length) return null;
  const save = () => {
    const chosen = key ?? open[0].key;
    const needsTime = step.actualDate === "time";
    if (status === "done" && !(needsTime ? isDateTime(date) || isDate(date) : isDate(date))) {
      setError(needsTime ? "the actual date (and time, YYYY-MM-DDTHH:MM, if known)" : "the actual date: YYYY-MM-DD");
      return;
    }
    setError(undefined); setDate(""); onSave(chosen, status, date || undefined);
  };
  return (
    <View style={s.card}>
      <Text style={s.title}>{step.name ?? step.step}</Text>
      <View style={s.row}>{open.slice(0, 8).map((o) => (
        <Chip key={o.key} label={`${o.key.split("#")[1]} · ${o.target ?? "no date yet"}`} on={(key ?? open[0].key) === o.key}
              onPress={() => setKey(o.key)} />
      ))}</View>
      <View style={s.row}>{step.statuses.map((st) => <Chip key={st} label={st.replace("_", " ")} on={status === st}
                                                          onPress={() => setStatus(st)} />)}</View>
      <Labeled label={`Actual date${step.actualDate === "time" ? " and time" : ""}`} error={error}>
        <ValueInput spec={{ valueType: step.actualDate === "time" ? "time" : "date" }} value={date} onChange={setDate} />
      </Labeled>
      <Pressable onPress={save} style={s.button}><Text style={s.buttonText}>Save</Text></Pressable>
    </View>
  );
}

/** A booked appointment. It never moves the plan; the schedule warns if it is outside the window. */
export function BookingForm({ occurrences, onSave }: { occurrences: Occurrence[]; onSave: (key: string, date: string) => void }) {
  const open = occurrences.filter((o) => ["upcoming", "due", "overdue"].includes(o.status));
  const [key, setKey] = useState<string | undefined>();
  const [date, setDate] = useState("");
  const [error, setError] = useState<string | undefined>();
  if (!open.length) return null;
  return (
    <View style={s.card}>
      <Text style={s.title}>Book an appointment</Text>
      <View style={s.row}>{open.slice(0, 10).map((o) => <Chip key={o.key} label={o.name ?? o.key} on={(key ?? open[0].key) === o.key}
                                                             onPress={() => setKey(o.key)} />)}</View>
      <Labeled label="Booked for" error={error}>
        <ValueInput spec={{ valueType: "date" }} value={date} onChange={setDate} />
      </Labeled>
      <Pressable style={s.button} onPress={() => {
        if (!isDate(date)) { setError("use YYYY-MM-DD"); return; }
        setError(undefined); setDate(""); onSave(key ?? open[0].key, date);
      }}><Text style={s.buttonText}>Book</Text></Pressable>
    </View>
  );
}

/** Site settings, asked only when the protocol needs them (time zone, working days, holidays). */
export function SiteSettingsForm({ needed, value, onChange }: {
  needed: { setting: string; why: string }[]; value: SiteSettings; onChange: (v: SiteSettings) => void;
}) {
  const [holidays, setHolidays] = useState((value.holidays ?? []).join(", "));
  if (!needed.length) return null;
  const has = (k: string) => needed.some((n) => n.setting === k);
  return (
    <View style={s.card}>
      <Text style={s.title}>Site settings this protocol needs</Text>
      {needed.map((n) => <Text key={n.setting} style={s.meta}>{n.setting}: {n.why}</Text>)}
      {has("timezone") && (
        <Labeled label="Time zone (e.g. Europe/London)">
          <TextInput style={s.input} value={value.timezone ?? ""} autoCapitalize="none"
                     onChangeText={(tz) => onChange({ ...value, timezone: tz || undefined })} />
        </Labeled>
      )}
      {has("workingDays") && (
        <Labeled label="Working days">
          <View style={s.row}>{WEEKDAYS.map((d) => {
            const on = (value.workingDays ?? []).includes(d);
            return <Chip key={d} label={d} on={on} onPress={() => onChange({ ...value, workingDays:
              on ? (value.workingDays ?? []).filter((x) => x !== d) : [...(value.workingDays ?? []), d] })} />;
          })}</View>
        </Labeled>
      )}
      {has("holidays") && (
        <Labeled label="Holidays (YYYY-MM-DD, comma separated)">
          <TextInput style={s.input} value={holidays} onChangeText={setHolidays} autoCapitalize="none"
                     onBlur={() => onChange({ ...value, holidays: holidays.split(",").map((h) => h.trim()).filter(isDate) })} />
        </Labeled>
      )}
    </View>
  );
}

/** A notice above the schedule, in kit's colours (copied from kit/KitPatientView's Banner so kit stays unchanged). */
export function Banner({ tone, title, text, action, onAction }: {
  tone: "red" | "amber" | "violet" | "green"; title: string; text?: string; action?: string; onAction?: () => void;
}) {
  const c = { red: [G.redBg, "#F0C3B7", "#6E2414"], amber: ["#FDF7EA", "#E9CF97", "#5A3C00"], violet: [G.violetBg, "#CFC6EE", "#3B2F70"], green: [G.tag, "#C7D9BC", "#2A4721"] }[tone];
  return <View accessibilityRole="summary" style={[s.banner, { backgroundColor: c[0], borderColor: c[1] }]}>
    <Text style={[s.bannerText, { color: c[2] }]}><Text style={{ fontFamily: fonts.semibold }}>{title}</Text>{text ? ` ${text}` : ""}</Text>
    {!!action && <Pressable accessibilityRole="button" onPress={onAction} hitSlop={8}><Text style={[s.bannerAction, { color: c[2] }]}>{action}</Text></Pressable>}
  </View>;
}

/** A section head like the patient timeline's: title on the left, a short summary on the right. */
export function SectionHead({ title, right }: { title: string; right?: string }) {
  return <View style={s.sectionHead}>
    <Text style={s.sectionTitle}>{title}</Text>
    {!!right && <Text style={s.range}>{right}</Text>}
  </View>;
}

// Kit's "Focus" look (kit/focus.ts, kit/FlowScreen.tsx flowStyles): quiet greens on white, Figtree.
export const s = StyleSheet.create({
  card: { backgroundColor: "#FFFFFF", borderRadius: 12, borderWidth: 1, borderColor: G.line, padding: 14, marginTop: 12, gap: 8 },
  title: { fontFamily: fonts.semibold, fontSize: 15, lineHeight: 20, color: G.ink },
  meta: { fontFamily: fonts.regular, fontSize: 12, lineHeight: 17, color: G.muted },
  quote: { fontFamily: fonts.regular, fontSize: 12, lineHeight: 17, color: G.muted, fontStyle: "italic" },
  field: { gap: 6 },
  label: { color: G.ink, fontFamily: fonts.semibold, fontSize: 13 },
  input: { minHeight: 50, borderWidth: 1, borderColor: G.line, borderRadius: 12, paddingHorizontal: 14, paddingVertical: 12,
           color: G.ink, fontFamily: fonts.regular, fontSize: 15, backgroundColor: "#FFFFFF" },
  error: { color: G.error, fontFamily: fonts.medium, fontSize: 13, lineHeight: 18 },
  row: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
  chip: { minHeight: 40, paddingHorizontal: 14, justifyContent: "center", borderRadius: 999, borderWidth: 1, borderColor: G.line,
          backgroundColor: "#FFFFFF" },
  chipOn: { borderColor: G.accent, backgroundColor: G.accent },
  chipText: { color: G.ink, fontFamily: fonts.medium, fontSize: 14 },
  chipTextOn: { color: "#FFFFFF", fontFamily: fonts.semibold },
  button: { alignSelf: "flex-start", minHeight: 40, paddingHorizontal: 16, borderRadius: 10, backgroundColor: G.accent,
            justifyContent: "center", marginTop: 4 },
  buttonText: { color: "#FFFFFF", fontFamily: fonts.semibold, fontSize: 14 },
  secondary: { backgroundColor: "#FFFFFF", borderWidth: 1, borderColor: G.line },
  secondaryText: { color: G.ink },
  sectionHead: { flexDirection: "row", alignItems: "flex-end", justifyContent: "space-between", gap: 12, paddingTop: 24,
                 paddingBottom: 12, borderBottomWidth: 1, borderBottomColor: G.track, marginBottom: 6 },
  sectionTitle: { color: G.ink, fontFamily: fonts.semibold, fontSize: 18, flexShrink: 1 },
  range: { color: G.muted, fontFamily: fonts.regular, fontSize: 12, textAlign: "right", flexShrink: 1 },
  banners: { gap: 8, marginTop: 16 },
  banner: { flexDirection: "row", alignItems: "center", gap: 10, borderWidth: 1, borderRadius: 12, paddingHorizontal: 14, paddingVertical: 12 },
  bannerText: { flex: 1, fontFamily: fonts.regular, fontSize: 13, lineHeight: 18 },
  bannerAction: { fontFamily: fonts.semibold, fontSize: 13 },
  line: { flexDirection: "row", alignItems: "flex-start", gap: 12, paddingVertical: 12, borderBottomWidth: 1, borderBottomColor: G.softLine },
  lineLabel: { flex: 1, color: G.muted, fontFamily: fonts.medium, fontSize: 14 },
  lineValue: { flexShrink: 1, color: G.ink, fontFamily: fonts.semibold, fontSize: 14, textAlign: "right" },
});
