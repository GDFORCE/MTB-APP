// Asked before somebody is deactivated, removed or made an administrator (owner, 2026-12-28, no. 301). Only administrators and
// MTB read the answer, in the audit trail; the person is not told it.
import React, { useState } from "react";
import { Pressable, StyleSheet, View } from "react-native";
import { errorText } from "@/src/api/errorText";
import { Body, Button, Small } from "@/src/components/ui";
import { KitInput, PrimaryButton, Sheet } from "@/src/components/org-admin-kit";
import { colors } from "@/src/theme/tokens";
import { OTHER, whyChoices, whyText } from "./whyChanged";

export function WhySheet({ title, message, kind, typed = false, button = "Next", destructive = true, onClose, onNext }: {
  title: string; message?: string;
  /** The organization's type, for "Left the hospital". */
  kind?: string | null;
  /** No list: the reason is typed. */
  typed?: boolean;
  button?: string; destructive?: boolean; onClose: () => void; onNext: (reason: string) => Promise<void> | void;
}) {
  const [choice, setChoice] = useState(typed ? OTHER : "");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const reason = whyText(choice, text);
  const next = async () => {
    if (!reason || busy) return;
    setBusy(true); setError("");
    try { await onNext(reason); }
    catch (e) { setError(errorText(e, "Couldn't save this. Please try again.")); }
    setBusy(false);
  };
  return (
    <Sheet open onClose={busy ? () => undefined : onClose} title={title}>
      {message ? <Small style={{ marginBottom: 14, lineHeight: 19 }}>{message}</Small> : null}
      {typed ? null : <View accessibilityRole="radiogroup" style={{ gap: 8 }}>
        {whyChoices(kind).map((x) => {
          const on = x === choice;
          return (
            <Pressable key={x} testID={`why-${x}`} accessibilityRole="radio" accessibilityState={{ checked: on }} aria-checked={on} onPress={() => { setChoice(x); setError(""); }} style={[s.row, on && s.rowOn]}>
              <Body weight="600" style={{ flex: 1 }}>{x}</Body>
              <View style={[s.dot, on && s.dotOn]}>{on ? <View style={s.inner} /> : null}</View>
            </Pressable>
          );
        })}
      </View>}
      {choice === OTHER ? <View style={{ marginTop: typed ? 0 : 10, gap: 6 }}>
        {typed ? <Small color={colors.foreground}>Why?</Small> : null}
        <KitInput testID="why-text" value={text} onChangeText={(v) => { setText(v); setError(""); }} maxLength={1000} multiline autoFocus={!typed} placeholder="A few words" />
      </View> : null}
      <Small style={{ marginTop: 10 }}>The reason is kept in the audit trail, for the administrators and MyTrialBoard.</Small>
      {error ? <Small testID="why-error" color={colors.destructive} style={{ marginTop: 10 }}>{error}</Small> : null}
      <View style={s.buttons}>
        <View style={{ flex: 1 }}><Button testID="why-cancel" variant="secondary" disabled={busy} onPress={onClose}>Cancel</Button></View>
        <View testID="why-next" style={{ flex: 1 }}><PrimaryButton label={button} gradient={false} bg={destructive ? colors.destructive : undefined} loading={busy} disabled={!reason} onPress={() => void next()} /></View>
      </View>
    </Sheet>
  );
}

const s = StyleSheet.create({
  row: { minHeight: 50, flexDirection: "row", alignItems: "center", gap: 10, borderWidth: 1, borderColor: colors.border, borderRadius: 14, paddingHorizontal: 14, backgroundColor: colors.card },
  rowOn: { borderColor: colors.primary, backgroundColor: "rgba(27,95,193,0.07)" },
  dot: { width: 20, height: 20, borderRadius: 10, borderWidth: 1.5, borderColor: colors.border, alignItems: "center", justifyContent: "center" },
  dotOn: { borderColor: colors.primary },
  inner: { width: 10, height: 10, borderRadius: 5, backgroundColor: colors.primary },
  buttons: { flexDirection: "row", gap: 10, marginTop: 16, alignItems: "center" },
});
