// The questions of a handover: for each hospital which patients, and who takes over. Used by the handover sheet, by
// Transfer ownership and by MTB's Change admin.
import React from "react";
import { Pressable, StyleSheet, View } from "react-native";
import { Check } from "lucide-react-native";
import { Body, Button, Small } from "@/src/components/ui";
import { colors } from "@/src/theme/tokens";
import { groupTitle, helpFrom, noPeople, planTitle, trialLine, type Elsewhere, type HandoverGroup, type HandoverPick, type HandoverPlan } from "./handover";

export function HandoverChoices({ name, plan, pick, leaving, onChange, onGive, onInvite }: {
  /** Whose patients they are; "" for patients without a coordinator. */
  name: string; plan: HandoverPlan; pick: HandoverPick;
  /** Everything must go to somebody, so there is nothing to tick. */
  leaving: boolean; onChange: (pick: HandoverPick) => void;
  /** With nobody at the hospital: give it to a colleague of another one, or invite somebody. Left out where that cannot be done. */
  onGive?: (person: Elsewhere, group: HandoverGroup) => void; onInvite?: () => void;
}) {
  const many = plan.groups.length > 1;
  const toggle = (id: string) => onChange({ ...pick, off: pick.off.includes(id) ? pick.off.filter((x) => x !== id) : [...pick.off, id] });
  const title = planTitle(name, plan);
  return (
    <View testID="handover">
      {title ? <Body weight="600">{title}</Body> : null}
      {plan.groups.some((g) => g.people.length) ? <Small style={s.text}>{`Choose who takes over${many ? " at each hospital" : ""}. ${plan.patients ? "They and the patients are told." : "They are told."}`}</Small> : null}
      {plan.groups.map((g) => {
        const trials = trialLine(g), nobody = noPeople(plan, g, leaving, !!name), help = onGive ? helpFrom(plan, g, leaving, !!name) : "";
        return (
          <View key={g.key} testID={`handover-group-${g.key}`} style={{ marginTop: 16 }}>
            {many ? <Body weight="600">{groupTitle(g)}</Body> : null}
            {trials ? <Small testID="handover-trials" color={colors.foreground} style={s.text}>{trials}</Small> : null}
            {!leaving && g.people.length ? (
              <View style={s.ticks}>
                {[...g.patients.map((p) => ({ ...p, invited: false })), ...g.waiting.map((p) => ({ ...p, invited: true }))].map((p) => {
                  const on = !pick.off.includes(p.id);
                  return (
                    <Pressable key={p.id} testID={`tick-${p.id}`} accessibilityRole="checkbox" accessibilityState={{ checked: on }} aria-checked={on}
                      onPress={() => toggle(p.id)} style={({ pressed }) => [s.tick, on && s.on, pressed && { opacity: 0.7 }]}>
                      <View style={[s.box, on && s.boxOn]}>{on ? <Check size={11} color={colors.primaryFg} strokeWidth={3} /> : null}</View>
                      <Small color={colors.foreground}>{p.invited ? `${p.number} invited`.trim() : p.number}</Small>
                    </Pressable>
                  );
                })}
              </View>
            ) : null}
            {help ? (
              <View testID={`help-${g.key}`} style={s.help}>
                <Small color={colors.foreground} style={{ lineHeight: 19 }}>{help}{plan.role === "crc" && leaving ? " Until then the PI looks after the patients." : ""}</Small>
                {(g.elsewhere ?? []).map((p) => (
                  <Button key={p.id} testID={`give-${p.id}`} variant="secondary" style={{ marginTop: 10 }} onPress={() => onGive?.(p, g)}>{`Add ${g.hospital} to ${p.name}`}</Button>
                ))}
                {onInvite ? <Button testID="handover-invite" variant="secondary" style={{ marginTop: 10 }} onPress={onInvite}>{`Invite a ${plan.role === "pi" ? "PI" : "coordinator"}`}</Button> : null}
              </View>
            ) : nobody ? <Small style={s.text}>{nobody}</Small> : null}
            <View style={{ gap: 8, marginTop: g.people.length ? 10 : 0 }}>
              {g.people.map((p) => {
                const on = pick.to[g.key] === p.id;
                return (
                  <Pressable key={p.id} testID={`successor-${p.id}`} accessibilityRole="radio" accessibilityState={{ checked: on }} aria-checked={on}
                    onPress={() => onChange({ ...pick, to: { ...pick.to, [g.key]: p.id } })} style={({ pressed }) => [s.choice, on && s.on, pressed && { opacity: 0.7 }]}>
                    <View style={[s.radio, on && { borderColor: colors.primary }]}>{on ? <View style={s.dot} /> : null}</View>
                    <View style={{ flex: 1, minWidth: 0 }}><Body weight="600">{p.name}</Body>{p.site ? <Small style={{ marginTop: 2 }}>{p.site}</Small> : null}</View>
                  </Pressable>
                );
              })}
            </View>
          </View>
        );
      })}
    </View>
  );
}

const s = StyleSheet.create({
  text: { marginTop: 4, lineHeight: 19 },
  help: { marginTop: 10, padding: 12, borderRadius: 12, borderWidth: 1, borderColor: colors.warning + "4D", backgroundColor: colors.warning + "1A" },
  ticks: { flexDirection: "row", flexWrap: "wrap", gap: 8, marginTop: 10 },
  tick: { flexDirection: "row", alignItems: "center", gap: 7, minHeight: 44, paddingHorizontal: 12, borderRadius: 12, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card },
  on: { borderColor: colors.primary, backgroundColor: colors.primary + "0D" },
  box: { width: 16, height: 16, borderRadius: 4, borderWidth: 1.5, borderColor: colors.mutedFg, alignItems: "center", justifyContent: "center" },
  boxOn: { borderColor: colors.primary, backgroundColor: colors.primary },
  choice: { flexDirection: "row", alignItems: "center", gap: 12, minHeight: 52, paddingHorizontal: 14, paddingVertical: 10, borderRadius: 12, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card },
  radio: { width: 20, height: 20, borderRadius: 10, borderWidth: 1.5, borderColor: colors.mutedFg, alignItems: "center", justifyContent: "center" },
  dot: { width: 10, height: 10, borderRadius: 5, backgroundColor: colors.primary },
});
