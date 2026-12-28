// Leaving a group (owner, 2026-12-27): the admin, or the last study person in a group with patients, first chooses who
// takes their place. That person is added when needed and becomes the group's admin.
import React, { useEffect, useState } from "react";
import { ActivityIndicator, Pressable, StyleSheet, View } from "react-native";
import { api } from "@/src/api/client";
import { errorText } from "@/src/api/errorText";
import { Body, Small } from "@/src/components/ui";
import { PrimaryButton, Sheet } from "@/src/components/org-admin-kit";
import { colors } from "@/src/theme/tokens";
import { roleName } from "./roleNames";

type Leaving = { choose: boolean; last: boolean; stuck: string; people: { id: string; name: string; role: string; org_admin?: boolean; in_group: boolean }[] };

export function LeaveGroupSheet({ conversationId, userId, onClose, onLeft }: {
  conversationId: string; userId: string; onClose: () => void; onLeft: () => void;
}) {
  const [found, setFound] = useState<Leaving | null>(null);
  const [chosen, setChosen] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let on = true;
    api.get<Leaving>(`/conversations/${conversationId}/leaving`).then((r) => {
      if (!on) return;
      setFound(r.data);
      if (r.data.people.length === 1) setChosen(r.data.people[0].id);
    }).catch((e) => { if (on) setError(errorText(e, "Couldn't open this. Close it and try again.")); });
    return () => { on = false; };
  }, [conversationId]);

  const leave = async () => {
    setBusy(true); setError("");
    try {
      await api.delete(`/conversations/${conversationId}/members/${userId}`, { params: { successor_id: found?.choose ? chosen : undefined } });
      onLeft();
    } catch (e) { setError(errorText(e, "Couldn't leave. Please try again.")); setBusy(false); }
  };

  return (
    <Sheet open onClose={onClose} title="Leave group">
      <Small style={s.text}>You will stop getting messages from this group.</Small>
      {!found && !error ? <ActivityIndicator color={colors.primary} style={{ marginVertical: 20 }} /> : null}
      {found?.stuck ? <Body testID="leave-stuck" style={{ marginTop: 14, lineHeight: 21 }}>{found.stuck}</Body> : null}
      {found?.choose && !found.stuck ? (
        <View testID="leave-choose">
          <Body weight="600" style={{ marginTop: 16 }}>Choose who takes your place</Body>
          <Small style={s.text}>{found.last ? "You are the last person of the study team here. This person becomes the group's admin." : "This person becomes the group's admin."}</Small>
          <View accessibilityRole="radiogroup" style={{ gap: 8, marginTop: 12 }}>
            {found.people.map((p) => {
              const on = p.id === chosen;
              return (
                <Pressable key={p.id} testID={`leave-successor-${p.id}`} accessibilityRole="radio" accessibilityState={{ checked: on }} aria-checked={on}
                  onPress={() => setChosen(p.id)} style={({ pressed }) => [s.choice, on && s.choiceOn, pressed && { opacity: 0.7 }]}>
                  <View style={[s.radio, on && { borderColor: colors.primary }]}>{on ? <View style={s.dot} /> : null}</View>
                  <View style={{ flex: 1, minWidth: 0 }}>
                    <Body weight="600">{p.name}</Body>
                    <Small style={{ marginTop: 2 }}>{[roleName(p), p.in_group ? "" : "Will be added to the group"].filter(Boolean).join(" · ")}</Small>
                  </View>
                </Pressable>
              );
            })}
          </View>
        </View>
      ) : null}
      {error ? <Small color={colors.destructive} style={{ marginTop: 12 }}>{error}</Small> : null}
      {found?.stuck ? null : (
        <View testID="leave-save" style={{ marginTop: 18 }}>
          <PrimaryButton label={found?.choose ? "Make admin and leave" : "Leave group"} bg={colors.destructive} gradient={false} loading={busy}
            onPress={leave} disabled={!found || (found.choose && !chosen)} />
        </View>
      )}
    </Sheet>
  );
}

const s = StyleSheet.create({
  text: { marginTop: 4, lineHeight: 19 },
  choice: { flexDirection: "row", alignItems: "center", gap: 12, minHeight: 52, paddingHorizontal: 14, paddingVertical: 10, borderRadius: 12, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card },
  choiceOn: { borderColor: colors.primary },
  radio: { width: 20, height: 20, borderRadius: 10, borderWidth: 1.5, borderColor: colors.mutedFg, alignItems: "center", justifyContent: "center" },
  dot: { width: 10, height: 10, borderRadius: 5, backgroundColor: colors.primary },
});
