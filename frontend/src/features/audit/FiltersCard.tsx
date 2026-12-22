// The Audit Trail's filters as a floating card over the blurred list.
import React, { useCallback, useEffect, useState } from "react";
import { ActivityIndicator, BackHandler, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from "react-native";
import { BlurView } from "expo-blur";
import { CalendarDays, Check, ChevronLeft, ChevronRight, X } from "lucide-react-native";
import { Body, Small } from "@/src/components/ui";
import { monthDays } from "@/src/features/brief/visitUpdate";
import { colors, fonts } from "@/src/theme/tokens";
import { dateText, getOptions, NO_FILTERS, roleText, type Filters, type Options, type Preset } from "./api";

type Field = "organization" | "person" | "role" | "trial" | "patient";
const FIELDS: { key: Field; label: string; all: string; from: keyof Options }[] = [
  { key: "organization", label: "Organization", all: "All organizations", from: "organizations" }, { key: "person", label: "Person", all: "Everyone", from: "people" },
  { key: "role", label: "Role", all: "All roles", from: "roles" }, { key: "trial", label: "Trial", all: "All trials", from: "trials" }, { key: "patient", label: "Patient", all: "All patients", from: "patients" },
];
const PRESETS: { key: Preset; label: string }[] = [{ key: "today", label: "Today" }, { key: "7", label: "7 days" }, { key: "30", label: "30 days" }, { key: "all", label: "All" }, { key: "pick", label: "Pick dates" }];
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const plain = (iso: string) => dateText(new Date(+iso.slice(0, 4), +iso.slice(5, 7) - 1, +iso.slice(8, 10)));

/** `hide`: filters the opened list is already about (its person, its patient). */
export function FiltersCard({ value, hide, onClose, onApply }: { value: Filters; hide: string[]; onClose: () => void; onApply: (next: Filters) => void }) {
  const [draft, setDraft] = useState(value);
  const [options, setOptions] = useState<Options | null>(null);
  const [failed, setFailed] = useState(false);
  const [field, setField] = useState<Field | null>(null);        // the list being chosen from
  const [find, setFind] = useState("");
  const [side, setSide] = useState<"from" | "to" | null>(null);
  const now = new Date();
  const [month, setMonth] = useState({ y: now.getFullYear(), m: now.getMonth() });
  const load = useCallback(() => { setFailed(false); getOptions().then(setOptions).catch(() => setFailed(true)); }, []);
  useEffect(load, [load]);
  const back = useCallback(() => { if (field) { setField(null); setFind(""); } else onClose(); }, [field, onClose]);
  useEffect(() => { const sub = BackHandler.addEventListener("hardwareBackPress", () => { back(); return true; }); return () => sub.remove(); }, [back]);

  const list = (key: keyof Options) => (options?.[key] ?? []).map((o) => ({ id: o.id, label: key === "roles" ? roleText(o.label) : o.label }));
  const shown = FIELDS.filter((f) => !hide.includes(f.key) && options?.[f.from]);
  const active = FIELDS.find((f) => f.key === field);
  const choices = active ? list(active.from).filter((o) => o.label.toLowerCase().includes(find.trim().toLowerCase())) : [];
  const move = (by: number) => setMonth(({ y, m }) => { const d = new Date(y, m + by, 1); return { y: d.getFullYear(), m: d.getMonth() }; });
  const openSide = (next: "from" | "to") => {
    const at = draft[next] || draft.from || draft.to;
    if (at) setMonth({ y: +at.slice(0, 4), m: +at.slice(5, 7) - 1 });
    setSide(side === next ? null : next);
  };
  const choose = (id: string) => { setDraft({ ...draft, [active!.key]: id }); setField(null); setFind(""); };

  return (
    <View style={[StyleSheet.absoluteFill, s.layer]} accessibilityViewIsModal>
      <BlurView intensity={35} tint="dark" experimentalBlurMethod="dimezisBlurView" style={StyleSheet.absoluteFill} />
      <Pressable testID="audit-filters-backdrop" accessibilityLabel="Close" style={StyleSheet.absoluteFill} onPress={onClose} />
      <View testID="audit-filters-card" style={s.card}>
        <View style={s.head}>
          {active ? <Pressable testID="audit-filter-back" accessibilityRole="button" accessibilityLabel="Back" hitSlop={8} onPress={back} style={s.close}><ChevronLeft size={20} color={colors.foreground} /></Pressable> : null}
          <Body weight="700" style={s.title}>{active ? active.label : "Filters"}</Body>
          <Pressable testID="audit-filters-close" accessibilityRole="button" accessibilityLabel="Close" hitSlop={8} onPress={onClose} style={s.close}><X size={18} color={colors.mutedFg} /></Pressable>
        </View>
        {active ? <>
          {list(active.from).length > 8 ? <TextInput testID="audit-filter-find" value={find} onChangeText={setFind} placeholder={`Search ${active.label.toLowerCase()}`} placeholderTextColor={colors.mutedFg} style={s.find} /> : null}
          <ScrollView style={{ flexGrow: 0, flexShrink: 1 }} keyboardShouldPersistTaps="handled">
            {(find.trim() ? choices : [{ id: "", label: active.all }, ...choices]).map((o, i) => (
              <Pressable key={o.id || "all"} testID={`audit-option-${o.id || "all"}`} accessibilityRole="radio" accessibilityState={{ checked: draft[active.key] === o.id }} onPress={() => choose(o.id)} style={[s.option, i > 0 && s.line]}>
                <Body weight="600" style={{ flex: 1 }}>{o.label}</Body>{draft[active.key] === o.id ? <Check size={18} color={colors.primary} /> : null}
              </Pressable>
            ))}
            {find.trim() && !choices.length ? <Small style={{ paddingVertical: 14 }}>Nothing found.</Small> : null}
          </ScrollView>
        </> : <>
          <ScrollView style={{ flexGrow: 0, flexShrink: 1 }} keyboardShouldPersistTaps="handled">
            <Small weight="700" style={s.label}>Dates</Small>
            <View style={s.chips}>{PRESETS.map((p) => (
              <Pressable key={p.key} testID={`audit-dates-${p.key}`} accessibilityRole="button" accessibilityState={{ selected: draft.preset === p.key }} onPress={() => { setDraft({ ...draft, preset: p.key }); setSide(p.key === "pick" ? "from" : null); }} style={[s.chip, draft.preset === p.key && s.chipOn]}>
                <Small weight="700" color={draft.preset === p.key ? colors.white : colors.mutedFg}>{p.label}</Small></Pressable>))}</View>
            {draft.preset === "pick" ? <View style={s.dates}>{(["from", "to"] as const).map((k) => (
              <Pressable key={k} testID={`audit-date-${k}`} accessibilityRole="button" onPress={() => openSide(k)} style={[s.date, side === k && { borderColor: colors.primary }]}>
                <View style={{ flex: 1, minWidth: 0 }}><Small style={{ fontSize: 11 }}>{k === "from" ? "From" : "To"}</Small>
                  <Body weight="600" numberOfLines={1} style={{ fontSize: 14 }} color={draft[k] ? colors.foreground : colors.mutedFg}>{draft[k] ? plain(draft[k]) : "Any date"}</Body></View>
                <CalendarDays size={16} color={colors.primary} /></Pressable>))}</View> : null}
            {draft.preset === "pick" && side ? <View style={s.month}>
              <View style={s.between}>
                <Pressable accessibilityLabel="Month before" hitSlop={8} onPress={() => move(-1)} style={s.arrow}><ChevronLeft size={20} color={colors.primary} /></Pressable>
                <Body weight="700">{`${MONTHS[month.m]} ${month.y}`}</Body>
                <Pressable accessibilityLabel="Month after" hitSlop={8} onPress={() => move(1)} style={s.arrow}><ChevronRight size={20} color={colors.primary} /></Pressable>
              </View>
              <View style={s.grid}>
                {["M", "T", "W", "T", "F", "S", "S"].map((d, i) => <Text key={i} style={[s.cell, s.weekday]}>{d}</Text>)}
                {monthDays(month.y, month.m).map((iso, i) => {
                  if (!iso) return <View key={i} style={s.cell} />;
                  const off = side === "from" ? !!draft.to && iso > draft.to : !!draft.from && iso < draft.from, on = iso === draft[side];
                  return <Pressable key={iso} testID={`audit-day-${iso}`} accessibilityLabel={plain(iso)} disabled={off} onPress={() => { setDraft({ ...draft, [side]: iso }); setSide(side === "from" && !draft.to ? "to" : null); }} style={[s.cell, s.day]}>
                    <View style={[s.dot, on && { backgroundColor: colors.primary }]}><Text style={[s.dayText, off && { color: colors.border }, on && { color: colors.white }]}>{+iso.slice(8)}</Text></View></Pressable>;
                })}
              </View>
            </View> : null}
            {side ? null : shown.map((f) => (
              <View key={f.key}><Small weight="700" style={[s.label, { marginTop: 16 }]}>{f.label}</Small>
                <Pressable testID={`audit-pick-${f.key}`} accessibilityRole="button" onPress={() => setField(f.key)} style={s.select}>
                  <Body weight={draft[f.key] ? "600" : undefined} numberOfLines={1} style={{ flex: 1 }}>{list(f.from).find((o) => o.id === draft[f.key])?.label || f.all}</Body><ChevronRight size={18} color={colors.mutedFg} /></Pressable></View>))}
            {!options && !failed ? <ActivityIndicator color={colors.primary} style={{ marginTop: 20 }} /> : null}
            {failed ? <Pressable testID="audit-options-retry" onPress={load} hitSlop={6} style={{ marginTop: 16 }}><Small color={colors.destructive}>Couldn’t load the other filters. <Small weight="700" color={colors.primary}>Try again</Small></Small></Pressable> : null}
          </ScrollView>
          <View style={{ flexDirection: "row", gap: 10, marginTop: 18 }}>
            <Pressable testID="audit-filters-clear" accessibilityRole="button" onPress={() => { const keep = Object.fromEntries(hide.map((k) => [k, (value as any)[k] ?? ""])); setDraft({ ...NO_FILTERS, ...keep }); setSide(null); }} style={[s.button, { borderWidth: 1, borderColor: colors.border }]}><Body weight="700">Clear</Body></Pressable>
            <Pressable testID="audit-filters-apply" accessibilityRole="button" onPress={() => onApply(draft.preset === "pick" && !draft.from && !draft.to ? { ...draft, preset: "all" } : draft)} style={[s.button, { flex: 2, backgroundColor: colors.primaryDeep }]}><Body weight="700" color={colors.white}>Show results</Body></Pressable>
          </View>
        </>}
      </View>
    </View>
  );
}

const s = StyleSheet.create({
  layer: { zIndex: 20, elevation: 20, alignItems: "center", justifyContent: "center", padding: 20 },
  card: { width: "100%", maxWidth: 420, maxHeight: "88%", padding: 18, borderRadius: 24, backgroundColor: colors.card, shadowColor: "#0F1B2D", shadowOpacity: 0.25, shadowRadius: 30, shadowOffset: { width: 0, height: 14 }, elevation: 14 },
  head: { flexDirection: "row", alignItems: "center", gap: 12, marginBottom: 14 }, title: { flex: 1, fontSize: 19, lineHeight: 24 },
  close: { width: 36, height: 36, borderRadius: 18, backgroundColor: colors.background, alignItems: "center", justifyContent: "center" },
  label: { color: colors.foreground, marginBottom: 8 }, chips: { flexDirection: "row", flexWrap: "wrap", gap: 8 },
  chip: { minHeight: 36, paddingHorizontal: 14, borderRadius: 999, borderWidth: 1, borderColor: colors.border, alignItems: "center", justifyContent: "center" }, chipOn: { backgroundColor: colors.primary, borderColor: colors.primary },
  select: { minHeight: 48, flexDirection: "row", alignItems: "center", gap: 10, paddingHorizontal: 14, borderRadius: 14, borderWidth: 1, borderColor: colors.border },
  find: { minHeight: 46, marginBottom: 8, paddingHorizontal: 14, borderRadius: 14, borderWidth: 1, borderColor: colors.border, fontFamily: fonts.regular, fontSize: 14, color: colors.foreground },
  option: { minHeight: 48, flexDirection: "row", alignItems: "center", gap: 12, paddingVertical: 8 }, line: { borderTopWidth: 1, borderTopColor: colors.border },
  button: { flex: 1, minHeight: 50, borderRadius: 999, alignItems: "center", justifyContent: "center" },
  between: { flexDirection: "row", alignItems: "center", justifyContent: "space-between" },
  dates: { flexDirection: "row", gap: 10, marginTop: 12 },
  date: { flex: 1, minWidth: 0, minHeight: 54, flexDirection: "row", alignItems: "center", gap: 6, paddingHorizontal: 12, borderRadius: 14, borderWidth: 1, borderColor: colors.border },
  month: { marginTop: 10, padding: 8, borderRadius: 14, borderWidth: 1, borderColor: colors.border }, arrow: { width: 36, height: 36, alignItems: "center", justifyContent: "center" },
  grid: { flexDirection: "row", flexWrap: "wrap" }, cell: { width: `${100 / 7}%`, alignItems: "center", textAlign: "center" }, weekday: { paddingVertical: 6, color: colors.mutedFg, fontFamily: fonts.medium, fontSize: 12 },
  day: { height: 40, justifyContent: "center" }, dot: { width: 34, height: 34, borderRadius: 17, alignItems: "center", justifyContent: "center" }, dayText: { color: colors.foreground, fontFamily: fonts.medium, fontSize: 14 },
});
