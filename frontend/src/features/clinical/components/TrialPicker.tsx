import React, { useState } from "react";
import { ActivityIndicator, Keyboard, Pressable, StyleSheet, Text, TextInput, View } from "react-native";
import { Check, RefreshCw, Search, X } from "lucide-react-native";
import { fonts } from "@/src/theme/tokens";
import { FOCUS as G } from "@/src/features/common/focus";
import { FlowSheet, flowStyles as f } from "@/src/features/common/FlowScreen";
import { initialsOf } from "@/src/features/clinical/crcPis";
import { aboutTrial, trialStatus, type FilterTrial } from "@/src/features/clinical/trialFilters";
import { trialTone } from "@/src/features/clinical/trialTone";

type PickTrial = FilterTrial & { id: string };

/** The first page of Add Patient (owner, 2026-12-28): only the trials scroll; the search stays above them, and who the
 * patient goes to stays below. */
export function TrialSearch({ value, onChange, onTyping }: { value: string; onChange: (text: string) => void; onTyping: (on: boolean) => void }) {
  return <View style={s.search}>
    <Search size={18} color={G.muted} />
    <TextInput testID="trial-find" accessibilityLabel="Search trials" value={value} onChangeText={onChange} onFocus={() => onTyping(true)} onBlur={() => onTyping(false)}
      placeholder="Search trials" placeholderTextColor={G.muted} autoCorrect={false} returnKeyType="search" style={s.searchInput} />
    {!!value && <Pressable accessibilityRole="button" accessibilityLabel="Clear search" hitSlop={12} onPress={() => onChange("")}><X size={18} color={G.muted} /></Pressable>}
  </View>;
}

export function TrialOptions({ trials, chosen, onChoose }: { trials: PickTrial[]; chosen: string | null; onChoose: (id: string) => void }) {
  return <View style={s.list} accessibilityRole="radiogroup">
    {trials.map((trial) => {
      const on = trial.id === chosen, tone = trialTone(trial), about = aboutTrial(trial);
      return <Pressable key={trial.id} testID={`trial-opt-${trial.id}`} accessibilityRole="radio" accessibilityState={{ selected: on, checked: on }}
        onPress={() => { Keyboard.dismiss(); onChoose(trial.id); }} style={({ pressed }) => [s.card, on && s.cardOn, pressed && { opacity: 0.85 }]}>
        <View style={{ flex: 1, gap: 6 }}>
          <View style={s.top}>
            {!!trial.protocol_id && <View style={s.tag}><Text style={s.tagText} numberOfLines={1}>{trial.protocol_id}</Text></View>}
            <View style={[s.dot, { backgroundColor: tone }]} /><Text style={s.state} numberOfLines={1}>{trialStatus(trial)}</Text>
          </View>
          <Text style={s.title} numberOfLines={2}>{trial.title || trial.protocol_id || "Trial"}</Text>
          {!!about && <Text style={s.sub} numberOfLines={1}>{about}</Text>}
        </View>
        <Radio on={on} />
      </Pressable>;
    })}
  </View>;
}

const Radio = ({ on }: { on: boolean }) => <View style={[s.radio, on && s.radioOn]}>{on && <Check size={14} color="#FFFFFF" strokeWidth={3} />}</View>;

export type WhoOption = { id: string; name: string; /** Hospital and coordinator, or what the person does. */ notes: string[] };
/** The PI (or, for a PI, the coordinator) the new patient gets. One person: only shown. Several: Change opens the list. */
export function WhoGets({ role, options, chosen, onChoose, loading, error, onRetry, testID }: {
  role: string; options: WhoOption[]; chosen: string | null; onChoose: (id: string) => void; loading?: boolean; error?: string | null; onRetry: () => void; testID: string;
}) {
  const [open, setOpen] = useState(false);
  if (loading) return <View testID={`${testID}-loading`} style={s.who}><ActivityIndicator color={G.accent} /><Text style={f.hint}>Loading…</Text></View>;
  if (error) return <View testID={`${testID}-load-error`} style={[s.who, { backgroundColor: G.redBg }]}>
    <Text style={[f.error, { flex: 1 }]}>{error}</Text>
    <Pressable testID={`${testID}-retry`} accessibilityRole="button" hitSlop={12} onPress={onRetry} style={s.link}><RefreshCw size={14} color={G.accent} /><Text style={s.linkText}>Retry</Text></Pressable>
  </View>;
  if (!options.length) return null;
  const person = options.find((one) => one.id === chosen), several = options.length > 1;
  return <>
    <Pressable testID={`${testID}-who`} accessibilityRole={several || !person ? "button" : "text"} disabled={!several && !!person} onPress={() => setOpen(true)} style={s.who}>
      <View style={[s.avatar, !person && { backgroundColor: G.track }]}><Text style={s.avatarText}>{person ? initialsOf(person.name) : "?"}</Text></View>
      <View style={{ flex: 1 }}>
        <Text style={s.name} numberOfLines={1}>{person ? person.name : `Choose the ${role}`}</Text>
        <Text style={s.sub} numberOfLines={2}>{person ? [role.replace(/^./, (c) => c.toUpperCase()), ...person.notes].join(" · ") : `${options.length} people to choose from`}</Text>
      </View>
      {(several || !person) && <Text style={s.linkText}>{person ? "Change" : "Choose"}</Text>}
    </Pressable>
    <FlowSheet visible={open} title={`Choose the ${role}`} onClose={() => setOpen(false)}>
      {options.map((one) => {
        const on = one.id === chosen;
        return <Pressable key={one.id} testID={`${testID}-opt-${one.id}`} accessibilityRole="radio" accessibilityState={{ selected: on, checked: on }}
          onPress={() => { onChoose(one.id); setOpen(false); }} style={[s.card, on && s.cardOn]}>
          <View style={s.avatar}><Text style={s.avatarText}>{initialsOf(one.name)}</Text></View>
          <View style={{ flex: 1, gap: 2 }}><Text style={s.name}>{one.name}</Text>{one.notes.map((note) => <Text key={note} style={s.sub}>{note}</Text>)}</View>
          <Radio on={on} />
        </Pressable>;
      })}
    </FlowSheet>
  </>;
}

const s = StyleSheet.create({
  search: { flexDirection: "row", alignItems: "center", gap: 10, minHeight: 46, marginTop: 14, paddingHorizontal: 14, borderRadius: 14, backgroundColor: G.selected, borderWidth: 1, borderColor: G.line },
  searchInput: { flex: 1, paddingVertical: 0, color: G.ink, fontFamily: fonts.regular, fontSize: 15 },
  list: { gap: 12 },
  card: { flexDirection: "row", alignItems: "center", gap: 14, padding: 15, borderWidth: 1.5, borderColor: G.line, borderRadius: 18, backgroundColor: "#FFFFFF" },
  cardOn: { borderColor: G.accent, backgroundColor: G.selected },
  top: { flexDirection: "row", alignItems: "center", gap: 6 },
  tag: { flexShrink: 1, marginRight: 4, paddingHorizontal: 9, paddingVertical: 3, borderRadius: 8, backgroundColor: G.tag },
  tagText: { color: G.tagInk, fontFamily: fonts.bold, fontSize: 12, letterSpacing: 0.3 },
  dot: { width: 7, height: 7, borderRadius: 4 },
  state: { color: G.muted, fontFamily: fonts.medium, fontSize: 12 },
  title: { color: G.ink, fontFamily: fonts.semibold, fontSize: 16, lineHeight: 21 },
  sub: { color: G.muted, fontFamily: fonts.regular, fontSize: 13, lineHeight: 18 },
  radio: { width: 24, height: 24, borderRadius: 12, borderWidth: 2, borderColor: G.line, alignItems: "center", justifyContent: "center" },
  radioOn: { borderColor: G.accent, backgroundColor: G.accent },
  who: { flexDirection: "row", alignItems: "center", gap: 12, minHeight: 56, paddingHorizontal: 12, paddingVertical: 8, borderRadius: 14, backgroundColor: G.selected },
  avatar: { width: 38, height: 38, borderRadius: 12, alignItems: "center", justifyContent: "center", backgroundColor: G.tag },
  avatarText: { color: G.tagInk, fontFamily: fonts.bold, fontSize: 13 },
  name: { color: G.ink, fontFamily: fonts.semibold, fontSize: 15 },
  link: { flexDirection: "row", alignItems: "center", gap: 6 },
  linkText: { color: G.accent, fontFamily: fonts.semibold, fontSize: 14 },
});
