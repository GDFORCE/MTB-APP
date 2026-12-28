// A patient's private chat with a doctor or coordinator who no longer looks after them: everything stays readable, and
// instead of the message box it says who to write to now.
import React from "react";
import { Linking, StyleSheet, View } from "react-native";
import { UserX } from "lucide-react-native";
import { Body, Button, Small } from "@/src/components/ui";
import { TextAction } from "@/src/components/list-parts";
import { colors } from "@/src/theme/tokens";
import { closedWords, type ClosedFor } from "./closed";

export type { ClosedFor } from "./closed";

export function ClosedChat({ closed, typed, busy, error, onWrite }: {
  closed: ClosedFor; /** Typed but not sent; it goes along to the new chat. */ typed: string;
  busy: boolean; error: string; onWrite: (next: NonNullable<ClosedFor["next"]>) => void;
}) {
  const words = closedWords(closed);
  return (
    <View testID="chat-closed" style={s.card}>
      <View style={{ flexDirection: "row", gap: 12, alignItems: "flex-start" }}>
        <View style={s.icon}><UserX size={18} color={colors.mutedFg} /></View>
        <View style={{ flex: 1 }}>
          <Body weight="600">{words.title}</Body>
          <Small style={{ marginTop: 3, lineHeight: 19 }}>{words.text}</Small>
          {typed ? <Small testID="chat-closed-typed" numberOfLines={3} style={{ marginTop: 6, lineHeight: 19 }}>{closed.next ? "Your message is kept: " : "Not sent: "}{typed}</Small> : null}
        </View>
      </View>
      {error ? <Small color={colors.destructive} style={{ marginTop: 8 }}>{error}</Small> : null}
      {closed.next ? <Button testID="chat-closed-write" style={{ marginTop: 12 }} disabled={busy} onPress={() => onWrite(closed.next!)}>{words.button}</Button> : null}
      {!closed.next && closed.phone ? <View style={{ marginTop: 8, alignItems: "center" }}>
        <TextAction testID="chat-closed-call" label={`Call ${closed.phone}`} onPress={() => void Linking.openURL(`tel:${closed.phone.replace(/[^+\d]/g, "")}`)} />
      </View> : null}
    </View>
  );
}

const s = StyleSheet.create({
  card: { padding: 14, borderTopWidth: 1, borderTopColor: colors.border, backgroundColor: colors.card },
  icon: { width: 36, height: 36, borderRadius: 18, alignItems: "center", justifyContent: "center", backgroundColor: colors.surface },
});
