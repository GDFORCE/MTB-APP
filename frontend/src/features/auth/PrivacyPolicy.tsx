import React, { useState } from "react";
import { ActivityIndicator, Pressable, View } from "react-native";
import { Small } from "@/src/components/ui";
import { colors } from "@/src/theme/tokens";
import { legalDay, type LegalDoc } from "./useLegal";

const own = (heading: string) => !/^(ToS|Privacy) v[\d.]+$/.test(heading);      // the name of a published version is shown above it

export function LegalText({ doc }: { doc: LegalDoc }) {
  return (
    <>
      <Small style={{ marginBottom: 10 }}>Version {doc.version} · Effective {legalDay(doc.effective_date)}</Small>
      {doc.blocks.map((block, i) => (
        <View key={i} style={{ marginBottom: 10 }}>
          {own(block.heading) && <Small weight="700" color={colors.foreground}>{block.heading}</Small>}
          <Small style={{ lineHeight: 20 }}>{block.body}</Small>
        </View>
      ))}
    </>
  );
}

/** The Privacy Policy the declaration names, opened in place. */
export function PrivacyPolicy({ doc }: { doc?: LegalDoc }) {
  const [open, setOpen] = useState(false);
  return (
    <View style={{ marginTop: 6 }}>
      <Pressable testID="open-privacy-policy" accessibilityRole="button" accessibilityState={{ expanded: open }} onPress={() => setOpen(!open)} style={{ minHeight: 40, justifyContent: "center" }}>
        <Small weight="700" color={colors.primary}>{open ? "Hide the Privacy Policy" : "Read the Privacy Policy"}</Small>
      </Pressable>
      {open && (doc ? <LegalText doc={doc} /> : <ActivityIndicator color={colors.primary} />)}
    </View>
  );
}

/** Instead of the accept button while the newest texts could not be read. */
export function LegalNotLoaded({ error, busy, onRetry }: { error: string; busy: boolean; onRetry: () => void }) {
  return (
    <View testID="legal-not-loaded" style={{ alignItems: "center", gap: 6, marginBottom: 10 }}>
      <Small color={colors.destructive} style={{ textAlign: "center" }}>{error}</Small>
      <Pressable testID="legal-retry" accessibilityRole="button" disabled={busy} onPress={onRetry} hitSlop={8} style={{ minHeight: 36, justifyContent: "center" }}>
        {busy ? <ActivityIndicator color={colors.primary} /> : <Small weight="700" color={colors.primary}>Try again</Small>}
      </Pressable>
    </View>
  );
}
