// The people of one's own organization to tick for a trial's team: in the sheet "Add people" and on the last page of Add Trial.
import React, { useState } from "react";
import { Pressable, ScrollView, StyleSheet, View } from "react-native";
import { Check, ChevronRight, UserPlus } from "lucide-react-native";
import { Body, Small } from "@/src/components/ui";
import { colors, fonts, radii } from "@/src/theme/tokens";
import { atHospital, underName, type Candidates } from "./words";

const initials = (name: string) => name.replace(/^Dr\.?\s+/i, "").split(/\s+/).filter(Boolean).slice(0, 2).map((x) => x[0].toUpperCase()).join("");

export function PeopleList({ from, picked, onPicked, onInvite, busy = false }: {
  from: Candidates; picked: string[]; onPicked: (ids: string[]) => void;
  /** "Invite someone new"; left out when nobody could send the invitation. */
  onInvite?: () => void; busy?: boolean;
}) {
  const [hospital, setHospital] = useState("");
  const shown = atHospital(from.people, hospital);
  const toggle = (id: string) => onPicked(picked.includes(id) ? picked.filter((x) => x !== id) : [...picked, id]);
  return (
    <View>
      {from.smo && from.hospitals.length > 1 ? (
        <ScrollView horizontal showsHorizontalScrollIndicator={false} style={s.filters} contentContainerStyle={{ gap: 8 }}>
          {["", ...from.hospitals].map((name) => (
            <Pressable key={name || "all"} testID={`team-hospital-${name || "all"}`} accessibilityRole="button" accessibilityState={{ selected: hospital === name }}
              onPress={() => setHospital(name)} style={[s.filter, hospital === name && s.filterOn]}>
              <Small weight="700" color={hospital === name ? colors.primaryFg : colors.mutedFg}>{name || "All hospitals"}</Small>
            </Pressable>
          ))}
        </ScrollView>
      ) : null}
      {shown.map((person) => {
        const on = picked.includes(person.id);
        return (
          <Pressable key={person.id} testID={`team-person-${person.id}`} accessibilityRole="checkbox" accessibilityState={{ checked: on }} aria-checked={on}
            disabled={busy} onPress={() => toggle(person.id)} style={({ pressed }) => [s.row, on && s.rowOn, pressed && { opacity: 0.75 }]}>
            <View style={s.avatar}><Small weight="700" color={colors.primary}>{initials(person.name)}</Small></View>
            <View style={{ flex: 1, minWidth: 0 }}>
              <Body weight="600">{person.name}</Body>
              <Small style={{ marginTop: 1 }}>{underName(person)}</Small>
            </View>
            <View style={[s.tick, on && s.tickOn]}>{on ? <Check size={15} color={colors.white} strokeWidth={3} /> : null}</View>
          </Pressable>
        );
      })}
      {!from.people.length && !from.nobody_works_here ? <Small testID="team-everybody" style={s.none}>Everybody of {from.organization} is on this trial already.</Small> : null}
      {onInvite ? (
        <Pressable testID="team-invite-new" accessibilityRole="button" disabled={busy} onPress={onInvite} style={({ pressed }) => [s.row, s.invite, pressed && { opacity: 0.75 }]}>
          <View style={[s.avatar, { backgroundColor: colors.card }]}><UserPlus size={18} color={colors.primary} /></View>
          <View style={{ flex: 1, minWidth: 0 }}>
            <Body weight="600" color={colors.primary}>Invite someone new</Body>
            <Small style={{ marginTop: 1 }}>{from.invite === "ask" ? "Your administrator sends the invitation" : "Send an invitation by email"}</Small>
          </View>
          <ChevronRight size={18} color={colors.primary} />
        </Pressable>
      ) : null}
    </View>
  );
}

const s = StyleSheet.create({
  filters: { flexGrow: 0, marginBottom: 12 },
  filter: { minHeight: 38, justifyContent: "center", paddingHorizontal: 14, borderWidth: 1, borderColor: colors.border, borderRadius: radii.pill, backgroundColor: colors.card },
  filterOn: { backgroundColor: colors.primary, borderColor: colors.primary },
  row: { flexDirection: "row", alignItems: "center", gap: 12, minHeight: 64, paddingHorizontal: 12, paddingVertical: 9, marginBottom: 8, borderRadius: 14, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card },
  rowOn: { borderColor: colors.primary },
  invite: { borderStyle: "dashed", borderColor: colors.primary + "80", backgroundColor: colors.secondary },
  avatar: { width: 42, height: 42, borderRadius: 21, alignItems: "center", justifyContent: "center", backgroundColor: colors.secondary },
  tick: { width: 24, height: 24, borderRadius: 7, borderWidth: 1.5, borderColor: colors.input, alignItems: "center", justifyContent: "center", backgroundColor: colors.card },
  tickOn: { backgroundColor: colors.primary, borderColor: colors.primary },
  none: { paddingVertical: 16, textAlign: "center", fontFamily: fonts.medium },
});
