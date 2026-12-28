// An organization that has nothing here yet: what to do first, instead of "try a different search" (owner, 2026-12-28, no. 136).
import React from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";
import { colors, fonts } from "@/src/theme/tokens";

export function NothingYet({ title, text, button, onPress, testID = "nothing-yet" }: {
  title: string; text: string; button?: string; onPress?: () => void; testID?: string;
}) {
  return (
    <View testID={testID} style={s.box}>
      <Text style={s.title}>{title}</Text>
      <Text style={s.text}>{text}</Text>
      {!!button && (
        <Pressable testID={`${testID}-go`} accessibilityRole="button" onPress={onPress} style={({ pressed }) => [s.button, pressed && { opacity: 0.8 }]}>
          <Text style={s.buttonText}>{button}</Text>
        </Pressable>
      )}
    </View>
  );
}

const s = StyleSheet.create({
  box: { paddingVertical: 56, paddingHorizontal: 24, alignItems: "center" },
  title: { fontFamily: fonts.semibold, fontSize: 17, color: colors.foreground, textAlign: "center" },
  text: { marginTop: 8, fontFamily: fonts.regular, fontSize: 14, lineHeight: 20, color: colors.mutedFg, textAlign: "center" },
  button: { marginTop: 18, minHeight: 48, minWidth: 220, paddingHorizontal: 24, borderRadius: 14, alignItems: "center", justifyContent: "center", backgroundColor: colors.primary },
  buttonText: { fontFamily: fonts.semibold, fontSize: 15, color: colors.white },
});
