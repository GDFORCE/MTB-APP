// The pieces of a list screen: search, filter chips, a titled white list, and text actions under a row. The team page
// and the Organization admin page are built from them, so the two stay the same.
import React from "react";
import { Pressable, ScrollView, StyleSheet, TextInput, View } from "react-native";
import { Search, X } from "lucide-react-native";
import { Body, Small } from "@/src/components/ui";
import { colors, fonts, radii, spacing } from "@/src/theme/tokens";

export function SearchBox({ value, onChange, placeholder, testID }: { value: string; onChange: (v: string) => void; placeholder: string; testID?: string }) {
  return (
    <View style={p.search}>
      <Search size={17} color={colors.mutedFg} />
      <TextInput testID={testID} value={value} onChangeText={onChange} placeholder={placeholder} placeholderTextColor={colors.mutedFg} autoCapitalize="none" style={p.searchInput} />
      {value ? <Pressable accessibilityRole="button" accessibilityLabel="Clear search" hitSlop={10} onPress={() => onChange("")}><X size={16} color={colors.mutedFg} /></Pressable> : null}
    </View>
  );
}

/** One row of filters; the chosen one is filled. */
export function Chips<K extends string>({ items, value, onChange, testID }: { items: { key: K; label: string }[]; value: K; onChange: (key: K) => void; testID?: string }) {
  return (
    <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={p.chips} keyboardShouldPersistTaps="handled">
      {items.map((item) => (
        <Pressable key={item.key} testID={testID ? `${testID}-${item.key}` : undefined} accessibilityRole="button" accessibilityState={{ selected: value === item.key }}
          onPress={() => onChange(item.key)} style={[p.chip, value === item.key && p.chipOn]}>
          <Small color={value === item.key ? colors.primaryFg : colors.mutedFg}>{item.label}</Small>
        </Pressable>
      ))}
    </ScrollView>
  );
}

/** A title, words beside or under it, and the rows in one white card with a line between them. */
export function ListGroup({ title, side, note, children, testID }: { title: string; side?: string; note?: string; children?: React.ReactNode; testID?: string }) {
  const rows = React.Children.toArray(children);
  return (
    <View testID={testID} style={p.group}>
      <View style={p.groupHead}><Body weight="600" style={{ flexShrink: 1 }}>{title}</Body>{side ? <Small>{side}</Small> : null}</View>
      {note ? <Small testID={testID ? `${testID}-note` : undefined} style={p.groupNote}>{note}</Small> : null}
      {rows.length ? <View style={p.list}>{rows.map((row, i) => <View key={i} style={i > 0 && p.line}>{row}</View>)}</View> : null}
    </View>
  );
}

/** What a row can do, in words. */
export function TextAction({ label, onPress, destructive, disabled, testID }: { label: string; onPress: () => void; destructive?: boolean; disabled?: boolean; testID?: string }) {
  return (
    <Pressable testID={testID} accessibilityRole="button" disabled={disabled} onPress={onPress} hitSlop={6}
      style={({ pressed }) => [p.action, (pressed || disabled) && { opacity: 0.5 }]}>
      <Small color={destructive ? colors.destructive : colors.primary}>{label}</Small>
    </Pressable>
  );
}

/** The state of a row on the left, its actions on the right. */
export function ActionRow({ status, tone = colors.mutedFg, children }: { status?: string; tone?: string; children?: React.ReactNode }) {
  return <View style={p.actions}><Small color={tone} style={p.status}>{status || ""}</Small>{children}</View>;
}

export function Avatar({ initials, muted }: { initials: string; muted?: boolean }) {
  return <View style={[p.avatar, muted && { backgroundColor: colors.surface }]}><Body weight="700" color={muted ? colors.mutedFg : colors.primary}>{initials}</Body></View>;
}
export const Pill = ({ children }: { children: string }) => <View style={p.pill}><Small color={colors.primary}>{children}</Small></View>;

const p = StyleSheet.create({
  search: { flexDirection: "row", alignItems: "center", gap: 8, paddingHorizontal: 13, minHeight: 46, borderWidth: 1, borderColor: colors.border, borderRadius: radii.lg, backgroundColor: colors.card },
  searchInput: { flex: 1, minWidth: 0, color: colors.foreground, fontFamily: fonts.regular, fontSize: 14, paddingVertical: 10 },
  chips: { gap: 8, paddingVertical: 12 },
  chip: { paddingHorizontal: 13, paddingVertical: 8, borderWidth: 1, borderColor: colors.border, borderRadius: radii.pill, backgroundColor: colors.card },
  chipOn: { backgroundColor: colors.primary, borderColor: colors.primary },
  group: { marginTop: spacing.sm, marginBottom: spacing.md },
  groupHead: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 12, marginBottom: 10 },
  groupNote: { marginTop: -4, marginBottom: 10, lineHeight: 18 },
  list: { backgroundColor: colors.card, borderWidth: 1, borderColor: colors.border, borderRadius: 18, paddingHorizontal: 14 },
  line: { borderTopWidth: 1, borderTopColor: colors.border },
  actions: { flexDirection: "row", flexWrap: "wrap", alignItems: "center", columnGap: 16, marginTop: 2 },
  status: { marginRight: "auto" },
  action: { minHeight: 36, justifyContent: "center" },
  avatar: { width: 46, height: 46, borderRadius: 15, backgroundColor: colors.secondary, alignItems: "center", justifyContent: "center" },
  pill: { paddingHorizontal: 8, paddingVertical: 2, borderRadius: radii.pill, backgroundColor: colors.secondary },
});
