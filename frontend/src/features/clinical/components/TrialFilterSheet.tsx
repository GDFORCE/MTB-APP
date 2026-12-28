// The My Trials filter sheet: status, phase and sponsor, each list made from the trials themselves.
import React from "react";
import { Pressable, ScrollView, StyleSheet, Text, View } from "react-native";
import { Modal } from "@/src/components/Modal";
import { Check, X } from "lucide-react-native";
import { colors, fonts } from "@/src/theme/tokens";
import { activeCount, GROUPS, NO_FILTERS, optionsFor, toggle, type FilterTrial, type TrialFilters } from "@/src/features/clinical/trialFilters";

export function TrialFilterSheet({ trials, filters, query, shown, onChange, onClose }: {
  trials: FilterTrial[]; filters: TrialFilters; query: string; shown: number;
  onChange: (next: TrialFilters) => void; onClose: () => void;
}) {
  return <Modal visible transparent animationType="slide" onRequestClose={onClose}>
    <View style={s.backdrop}>
      <Pressable style={{ flex: 1, minHeight: 60 }} onPress={onClose} accessibilityLabel="Close filters" />
      <View style={s.sheet} testID="trial-filter-sheet">
        <View style={s.handle} />
        <View style={s.head}>
          <Text style={s.title}>Filter trials</Text>
          {activeCount(filters) > 0 && <Pressable testID="trial-filter-clear" accessibilityRole="button" hitSlop={10} onPress={() => onChange(NO_FILTERS)}>
            <Text style={s.clear}>Clear all</Text></Pressable>}
          <Pressable accessibilityRole="button" accessibilityLabel="Close" hitSlop={8} onPress={onClose} style={s.close}><X size={18} color={colors.mutedFg} /></Pressable>
        </View>
        <ScrollView style={{ flexGrow: 0, flexShrink: 1 }} contentContainerStyle={{ paddingBottom: 12 }}>
          {GROUPS.map((group) => <View key={group.id}>
            <Text style={s.section}>{group.label.toUpperCase()}</Text>
            {optionsFor(trials, group.id, filters, query).map((option) => {
              const on = filters[group.id].includes(option.value);
              return <Pressable key={option.value} testID={`trial-filter-${group.id}-${option.value}`} accessibilityRole="checkbox"
                accessibilityState={{ checked: on }} accessibilityLabel={`${option.label}, ${option.count}`}
                onPress={() => onChange(toggle(filters, group.id, option.value))} style={s.option}>
                <View style={[s.box, on && s.boxOn]}>{on && <Check size={14} color={colors.primaryFg} strokeWidth={3} />}</View>
                <Text style={[s.optionText, !option.count && !on && { color: colors.mutedFg }]}>{option.label}</Text>
                <Text style={s.count}>{option.count}</Text>
              </Pressable>;
            })}
          </View>)}
        </ScrollView>
        <View style={s.foot}>
          <Pressable testID="trial-filter-show" accessibilityRole="button" onPress={onClose} style={s.show}>
            <Text style={s.showText}>{shown ? `Show ${shown} trial${shown === 1 ? "" : "s"}` : "No matching trials"}</Text></Pressable>
        </View>
      </View>
    </View>
  </Modal>;
}

const s = StyleSheet.create({
  backdrop: { flex: 1, backgroundColor: "rgba(15,27,45,0.5)" },
  sheet: { maxHeight: "88%", backgroundColor: colors.card, borderTopLeftRadius: 24, borderTopRightRadius: 24, paddingHorizontal: 18, paddingTop: 10 },
  handle: { alignSelf: "center", width: 40, height: 4, borderRadius: 2, backgroundColor: colors.border, marginBottom: 12 },
  head: { flexDirection: "row", alignItems: "center", gap: 14 },
  title: { flex: 1, color: colors.foreground, fontFamily: fonts.bold, fontSize: 18 },
  clear: { color: colors.primary, fontFamily: fonts.bold, fontSize: 14 },
  close: { width: 36, height: 36, borderRadius: 18, backgroundColor: colors.background, alignItems: "center", justifyContent: "center" },
  section: { marginTop: 16, marginBottom: 2, color: colors.mutedFg, fontFamily: fonts.bold, fontSize: 12, letterSpacing: 0.8 },
  option: { minHeight: 46, flexDirection: "row", alignItems: "center", gap: 12, paddingVertical: 6 },
  box: { width: 22, height: 22, borderRadius: 6, borderWidth: 2, borderColor: colors.mutedFg, alignItems: "center", justifyContent: "center" },
  boxOn: { backgroundColor: colors.primary, borderColor: colors.primary },
  optionText: { flex: 1, color: colors.foreground, fontFamily: fonts.medium, fontSize: 15 },
  count: { color: colors.mutedFg, fontFamily: fonts.medium, fontSize: 13 },
  foot: { paddingTop: 10, paddingBottom: 24, borderTopWidth: 1, borderTopColor: colors.border },
  show: { minHeight: 50, borderRadius: 14, alignItems: "center", justifyContent: "center", backgroundColor: colors.primary },
  showText: { color: colors.primaryFg, fontFamily: fonts.bold, fontSize: 15 },
});
