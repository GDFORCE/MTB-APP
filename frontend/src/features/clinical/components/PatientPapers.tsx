// The fields for a parent, guardian or helper and for the signed consent, the same in Add Patient and in the Details sheet.
import React from "react";
import { Pressable, StyleSheet, Text, TextInput, View } from "react-native";
import { Check } from "lucide-react-native";
import { flowStyles as f } from "@/src/features/common/FlowScreen";
import { FOCUS as G } from "@/src/features/common/focus";
import { formatDmy } from "@/src/features/brief/RecordViews";
import { indianMobileDigits, sanitizeName } from "@/src/lib/validators";
import { fonts } from "@/src/theme/tokens";
import { FOR_A_CHILD, FOR_AN_ADULT, formatTime, type Consent, type Guardian } from "../patientPapers";

export function Tick({ on, onPress, label, testID }: { on: boolean; onPress: () => void; label: string; testID?: string }) {
  return <Pressable testID={testID} accessibilityRole="checkbox" accessibilityState={{ checked: on }} onPress={onPress} hitSlop={6} style={s.tick}>
    <View style={[s.box, on && s.boxOn]}>{on && <Check size={14} color="#FFFFFF" strokeWidth={3} />}</View>
    <Text style={s.tickText}>{label}</Text>
  </Pressable>;
}

export function PhoneBox({ value, onChange, testID }: { value: string; onChange: (v: string) => void; testID?: string }) {
  return <View style={s.pair}>
    <View style={s.prefix}><Text style={f.label}>+91</Text></View>
    <TextInput testID={testID} accessibilityLabel="Phone" value={value} onChangeText={(v) => onChange(indianMobileDigits(v))} placeholder="10-digit mobile number"
      placeholderTextColor={G.muted} keyboardType="phone-pad" style={[f.input, { flex: 1 }]} />
  </View>;
}

/** `age` is set for a patient under 18: then the fields are always there. `phone` is left out where it has its own field. */
export function GuardianFields({ age, value, onChange, phone, onPhone }: {
  age: number | null; value: Guardian | null; onChange: (g: Guardian | null) => void; phone?: string; onPhone?: (v: string) => void;
}) {
  const minor = age !== null, g = value ?? { name: "", relation: "" };
  return <View testID="guardian" style={s.group}>
    {minor ? <View style={s.yellow}><Text testID="guardian-minor" style={s.yellowText}>{`This patient is ${age}. A parent or guardian must use the app for them.`}</Text></View>
      : <Tick testID="guardian-helper" on={!!value} label="Somebody helps this patient and uses the app for them" onPress={() => onChange(value ? null : { name: "", relation: "" })} />}
    {(minor || !!value) && <>
      <View style={s.field}>
        <Text style={f.label}>{minor ? "Name of parent or guardian" : "Name of the helper"}</Text>
        <TextInput testID="guardian-name" value={g.name} onChangeText={(v) => onChange({ ...g, name: sanitizeName(v) })} placeholder="Full name"
          placeholderTextColor={G.muted} autoCapitalize="words" style={f.input} />
      </View>
      <View style={s.field}>
        <Text style={f.label}>Relation</Text>
        <View style={f.chips}>{(minor ? FOR_A_CHILD : FOR_AN_ADULT).map((r) => <Pressable key={r} testID={`guardian-${r}`} accessibilityRole="radio"
          accessibilityState={{ selected: g.relation === r }} onPress={() => onChange({ ...g, relation: r })} style={[f.chip, g.relation === r && f.chipOn]}>
          <Text style={[f.chipText, g.relation === r && f.chipTextOn]}>{r}</Text></Pressable>)}</View>
      </View>
      {!!onPhone && <View style={s.field}>
        <Text style={f.label}>Their phone</Text>
        <PhoneBox testID="guardian-phone" value={phone ?? ""} onChange={onPhone} />
      </View>}
      <Text style={f.hint}>They get the sign-in, the reminders and the messages. The record keeps the patient&apos;s own name.</Text>
    </>}
  </View>;
}

export function ConsentFields({ value, onChange }: { value: Consent; onChange: (c: Consent) => void }) {
  const box = (label: string, key: "date" | "time" | "version", placeholder: string, format: (v: string) => string) => <View style={[s.field, { flex: key === "date" ? 1.4 : 1 }]}>
    <Text style={f.label}>{label}</Text>
    <TextInput testID={`consent-${key}`} accessibilityLabel={`Signed consent: ${label}`} value={value[key]} onChangeText={(v) => onChange({ ...value, [key]: format(v) })}
      placeholder={placeholder} placeholderTextColor={G.muted} keyboardType={key === "version" ? "default" : "number-pad"} maxLength={key === "version" ? 40 : undefined}
      style={[f.input, { paddingHorizontal: 10 }]} />
  </View>;
  return <View testID="consent" style={{ gap: 10 }}>
    <Text style={s.head}>Signed consent</Text>
    <View style={s.pair}>
      {box("Date", "date", "DD/MM/YYYY", formatDmy)}
      {box("Time", "time", "10:40", formatTime)}
      {box("Version", "version", "2.0", (v) => v)}
    </View>
    <Tick testID="consent-video" on={value.video} label="Video recording is needed (vulnerable person)" onPress={() => onChange({ ...value, video: !value.video })} />
  </View>;
}

const s = StyleSheet.create({
  group: { gap: 14 },
  field: { gap: 6 },
  head: { color: G.ink, fontFamily: fonts.semibold, fontSize: 15 },
  pair: { flexDirection: "row", gap: 8 },
  prefix: { minWidth: 56, minHeight: 50, borderRadius: 12, borderWidth: 1, borderColor: G.line, backgroundColor: G.selected, alignItems: "center", justifyContent: "center" },
  yellow: { padding: 14, borderRadius: 12, backgroundColor: G.amberBg },
  yellowText: { color: G.amberInk, fontFamily: fonts.semibold, fontSize: 14, lineHeight: 20 },
  tick: { flexDirection: "row", alignItems: "flex-start", gap: 10, minHeight: 32, paddingVertical: 4 },
  box: { width: 22, height: 22, borderRadius: 6, borderWidth: 1.5, borderColor: G.line, alignItems: "center", justifyContent: "center", backgroundColor: "#FFFFFF" },
  boxOn: { backgroundColor: G.accent, borderColor: G.accent },
  tickText: { flex: 1, color: G.ink, fontFamily: fonts.regular, fontSize: 14, lineHeight: 21 },
});
