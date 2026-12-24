import React from "react";
import { StyleSheet, View } from "react-native";
import { colors } from "@/src/theme/tokens";
import { Small } from "@/src/components/ui";

/** Why the last press did not work, above the footer button where it cannot be scrolled away. */
export function RegistrationNotice({ message }: { message: string }) {
  if (!message) return null;
  return (
    <View style={s.box} accessibilityLiveRegion="polite">
      <Small color={colors.destructive} style={{ textAlign: "center", lineHeight: 19 }}>{message}</Small>
    </View>
  );
}

const s = StyleSheet.create({ box: { marginBottom: 12, alignItems: "center" } });
