// Someone leaves, or their patients go to a colleague: who takes over is asked before anything is saved, so no patient
// is left with a PI or coordinator who no longer works here.
import React, { useEffect, useState } from "react";
import { ActivityIndicator, Pressable, StyleSheet, View } from "react-native";
import { api } from "@/src/api/client";
import { errorText } from "@/src/api/errorText";
import { Body, Small } from "@/src/components/ui";
import { PrimaryButton, Sheet } from "@/src/components/org-admin-kit";
import { colors } from "@/src/theme/tokens";
import { looksAfter } from "./model";

type Handover = { role: string; patients: number; waiting: number; colleagues: { id: string; name: string; site?: string }[] };

export function HandoverSheet({ name, path, leaving, onClose, onDone }: {
  name: string;
  /** The person's address on the server: /org/{id}/members/{id} or /team/{id}. */
  path: string;
  /** What happens to the person; without it only their patients move. */
  leaving?: { title: string; message: string; button: string };
  onClose: () => void; onDone: (given: { moved: number; to: string }) => Promise<void> | void;
}) {
  const [found, setFound] = useState<Handover | null>(null);
  const [chosen, setChosen] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let on = true;
    api.get<Handover>(`${path}/handover`).then((r) => {
      if (!on) return;
      setFound(r.data);
      if (r.data.colleagues.length === 1) setChosen(r.data.colleagues[0].id);
    }).catch((e) => { if (on) setError(errorText(e, "Couldn't check this person's patients. Close this and try again.")); });
    return () => { on = false; };
  }, [path]);

  const has = found ? looksAfter(found) : "";
  const people = found?.colleagues ?? [];
  const word = found?.role === "crc" ? "coordinator" : "PI";
  // Without another coordinator the PI looks after the patients alone; without another PI nobody would.
  const stuck = !!has && !people.length && (word === "PI" || !leaving);
  const save = async () => {
    setBusy(true); setError("");
    try {
      const to = has && chosen ? chosen : undefined;
      const r = leaving ? await api.delete(path, { params: { successor_id: to } }) : await api.post(`${path}/handover`, { successor_id: to });
      await onDone({ moved: r.data?.moved ?? 0, to: r.data?.to ?? "" });
    } catch (e) { setError(errorText(e, "Couldn't save this. Please try again.")); setBusy(false); }
  };

  return (
    <Sheet open onClose={onClose} title={leaving?.title ?? `Move the patients of ${name}`}>
      {leaving ? <Small style={s.text}>{leaving.message}</Small> : null}
      {!found && !error ? <ActivityIndicator color={colors.primary} style={{ marginVertical: 20 }} /> : null}
      {has ? (
        <View testID="handover">
          <Body weight="600" style={{ marginTop: leaving ? 16 : 0 }}>{`${name} looks after ${has}.`}</Body>
          <Small style={s.text}>{stuck ? `There is no other ${word} here to take over. Invite another ${word} first.`
            : people.length ? "Choose who takes over. They and the patients are told."
              : "There is no other coordinator here, so the PI looks after them until one joins."}</Small>
          <View style={{ gap: 8, marginTop: 12 }}>
            {people.map((p) => {
              const on = p.id === chosen;
              return (
                <Pressable key={p.id} testID={`successor-${p.id}`} accessibilityRole="radio" accessibilityState={{ checked: on }} aria-checked={on}
                  onPress={() => setChosen(p.id)} style={({ pressed }) => [s.choice, on && s.choiceOn, pressed && { opacity: 0.7 }]}>
                  <View style={[s.radio, on && { borderColor: colors.primary }]}>{on ? <View style={s.dot} /> : null}</View>
                  <View style={{ flex: 1, minWidth: 0 }}><Body weight="600">{p.name}</Body>{p.site ? <Small style={{ marginTop: 2 }}>{p.site}</Small> : null}</View>
                </Pressable>
              );
            })}
          </View>
        </View>
      ) : null}
      {error ? <Small color={colors.destructive} style={{ marginTop: 12 }}>{error}</Small> : null}
      <View testID="handover-save" style={{ marginTop: 18 }}>
        <PrimaryButton label={leaving ? (has && people.length ? `Move patients and ${leaving.button.toLowerCase()}` : leaving.button) : "Move the patients"}
          bg={leaving ? colors.destructive : undefined} gradient={false} loading={busy} onPress={save}
          disabled={!found || stuck || (!!has && !!people.length && !chosen) || (!has && !leaving)} />
      </View>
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
