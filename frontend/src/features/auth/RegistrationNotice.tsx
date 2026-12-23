import React from "react";
import { Pressable, StyleSheet, View } from "react-native";
import { colors, radii } from "@/src/theme/tokens";
import { Small } from "@/src/components/ui";

/** Why the last press did not work, above the footer button where it cannot be scrolled away. */
export function RegistrationNotice({ message, onRestart }: { message: string; onRestart?: () => void }) {
  if (!message) return null;
  return (
    <View style={s.box} accessibilityLiveRegion="polite">
      <Small color={colors.destructive} style={{ textAlign: "center", lineHeight: 19 }}>{message}</Small>
      {onRestart && (
        <Pressable onPress={onRestart} accessibilityRole="button" style={({ pressed }) => [s.button, pressed && { opacity: 0.8 }]}>
          <Small color={colors.primaryFg} weight="700">Restart registration</Small>
        </Pressable>
      )}
    </View>
  );
}

const s = StyleSheet.create({
  box: { marginBottom: 12, alignItems: "center", gap: 10 },
  button: { minHeight: 42, paddingHorizontal: 20, borderRadius: radii.pill, backgroundColor: colors.primary, alignItems: "center", justifyContent: "center" },
});
