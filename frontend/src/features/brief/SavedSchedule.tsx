// A hospital uploads a protocol (owner, 2026-12-27): which version it is when the file is not clear, and the pop-ups
// when the app has already read that protocol. Never who read it.
import React, { useState } from "react";
import { Pressable, StyleSheet, Text, TextInput, View } from "react-native";
import { FileCheck, Info } from "lucide-react-native";
import { BlurCard } from "@/src/components/BlurCard";
import { FlowButton, FlowScreen, flowStyles as f } from "@/src/features/common/FlowScreen";
import { FOCUS as G } from "@/src/features/common/focus";
import { fonts } from "@/src/theme/tokens";
import type { BriefConfirm, BriefMatch, BriefProtocol } from "./api";
import { dmyToIso } from "./record";
import { formatDmy } from "./RecordViews";
import { longDay, versionText, whyAsked } from "./versionWords";
import { isoToDmy } from "./timeline";

function Field({ label, value, onChange, placeholder, why, none, onNone, noneLabel, note, number, testID }: {
  label: string; value: string; onChange: (v: string) => void; placeholder: string; why: string; note?: string; number?: boolean; testID: string;
  none?: boolean; onNone?: () => void; noneLabel?: string;
}) {
  return <View style={{ gap: 6 }}>
    <Text style={f.label}>{label}</Text>
    <TextInput testID={testID} value={value} onChangeText={onChange} editable={!none} placeholder={none ? noneLabel : placeholder} placeholderTextColor={G.muted}
      keyboardType={number ? "number-pad" : "default"} style={[f.input, !!why && !value && !none && { borderColor: G.amberLine }, none && { backgroundColor: G.softLine }]} />
    {!!why && !none && <Text style={s.why}>{why}</Text>}
    {!!note && <Text style={f.hint}>{note}</Text>}
    {!!why && !!onNone && !value && <Pressable accessibilityRole="checkbox" accessibilityState={{ checked: !!none }} testID={`${testID}-none`} hitSlop={8} onPress={onNone}>
      <Text style={s.none}>{none ? "Undo" : noneLabel}</Text>
    </Pressable>}
  </View>;
}

/** "Which version is this?": only when the version, its date, the ID or the sponsor could not be read clearly. */
export function WhichVersion({ confirm, busy, error, onBack, onDone }: {
  confirm: BriefConfirm; busy: boolean; error: string; onBack: () => void; onDone: (p: BriefProtocol) => void;
}) {
  const [id, setId] = useState(confirm.protocolId);
  const [sponsor, setSponsor] = useState(confirm.sponsor);
  const [version, setVersion] = useState(confirm.version);
  const [day, setDay] = useState(isoToDmy(confirm.versionDate));
  const [none, setNone] = useState<string[]>([]);
  const toggle = (key: string) => setNone((x) => x.includes(key) ? x.filter((k) => k !== key) : [...x, key]);
  const iso = dmyToIso(day);
  const ready = !!id.trim() && !!sponsor.trim() && (!!version.trim() || none.includes("version")) && (!!iso || (!day && none.includes("versionDate")));
  return <FlowScreen title="Add trial" step={2} steps={5} onBack={onBack} eyebrow="Check the protocol" heading="Which version is this?"
    sub="We could not read this clearly in your file. Look at its first page and fill it in."
    footer={<>
      {!!error && <Text style={f.error}>{error}</Text>}
      <FlowButton testID="version-continue" label="Continue" disabled={!ready} loading={busy}
        onPress={() => onDone({ protocolId: id.trim(), sponsor: sponsor.trim(), version: version.trim(), versionDate: iso || "", none })} />
    </>}>
    <View style={{ marginTop: 20, gap: 14 }}>
      <Field testID="version-id" label="Protocol ID" value={id} onChange={setId} placeholder="For example: ABC-301" why={whyAsked(confirm, "protocolId")} />
      <Field testID="version-sponsor" label="Sponsor" value={sponsor} onChange={setSponsor} placeholder="As written on the first page" why={whyAsked(confirm, "sponsor")} />
      <Field testID="version-number" label="Version or amendment number" value={version} onChange={setVersion} placeholder="For example: Amendment 2"
        why={whyAsked(confirm, "version")} none={none.includes("version")} onNone={() => toggle("version")} noneLabel="The protocol has no version" />
      <Field testID="version-date" label="Version date" value={day} onChange={(v) => setDay(formatDmy(v))} placeholder="Day, month and year" number
        why={whyAsked(confirm, "versionDate")} none={none.includes("versionDate")} onNone={() => toggle("versionDate")} noneLabel="The protocol has no full date"
        note={iso ? longDay(iso) : day.length >= 10 ? "Not a real date." : ""} />
    </View>
  </FlowScreen>;
}

const Row = ({ label, value }: { label: string; value: string }) => <View style={s.row}>
  <Text style={s.rowLabel}>{label}</Text><Text style={s.rowValue}>{value}</Text>
</View>;

/** The pop-up over the reading screen: the same protocol is saved, or another version of it is. */
export function SavedSchedulePrompt({ match, other, busy, error, onChoice, onBack }: {
  match: BriefMatch; /** Another version is saved, not this one. */ other: boolean; busy: boolean; error: string;
  onChoice: (choice: "saved" | "again" | "read") => void; onBack: () => void;
}) {
  const different = match.different ?? [];
  if (other) return <BlurCard testID="other-version" icon={Info} tone={G.amberText} title="A different version of this protocol is in MyTrialBoard" busy={busy} error={error}
    message="We will read your file, because the visits may have changed." onBack={onBack} actions={[{ label: "Read my file", go: () => onChoice("read") }]}>
    <View style={s.box}><Row label="ID" value={match.protocolId} /><Row label="Your file" value={versionText(match)} /></View>
  </BlurCard>;
  return <BlurCard testID="saved-schedule" icon={FileCheck} tone={G.accent} title="This protocol is already in MyTrialBoard" busy={busy} error={error} onBack={onBack}
    message={different.length ? "Not everything is the same. Use the saved schedule?" : "Use the saved schedule?"}
    actions={[{ label: "Use saved schedule", go: () => onChoice("saved") }, { label: "Read it again", go: () => onChoice("again") }]}>
    <View style={s.box}>
      <Row label="ID" value={match.protocolId} />
      {!!match.title && !different.some((d) => d.what === "Title") && <Row label="Title" value={match.title} />}
      <Row label="Version" value={versionText(match)} />
    </View>
    {different.length > 0 && <View style={[s.box, s.differs]}>
      {different.map((d) => <View key={d.what} style={{ gap: 6 }}>
        <Text style={s.differsTitle}>{`${d.what} is different`}</Text>
        <Row label="Your file" value={d.yours} /><Row label="Saved" value={d.saved} />
      </View>)}
    </View>}
  </BlurCard>;
}

const s = StyleSheet.create({
  why: { color: G.amberText, fontFamily: fonts.medium, fontSize: 13, lineHeight: 18 },
  none: { color: G.accent, fontFamily: fonts.semibold, fontSize: 13, lineHeight: 18 },
  box: { alignSelf: "stretch", marginTop: 14, padding: 14, borderRadius: 12, backgroundColor: G.selected, gap: 8 },
  differs: { marginTop: 10, backgroundColor: G.amberBg, gap: 14 },
  differsTitle: { color: G.amberInk, fontFamily: fonts.semibold, fontSize: 13 },
  row: { flexDirection: "row", gap: 10 },
  rowLabel: { width: 62, color: G.muted, fontFamily: fonts.regular, fontSize: 13, lineHeight: 19 },
  rowValue: { flex: 1, color: G.ink, fontFamily: fonts.medium, fontSize: 14, lineHeight: 19 },
});
