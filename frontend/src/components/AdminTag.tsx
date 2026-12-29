// A PI or coordinator who also runs their organization's account (owner, 2026-12-29): their job stays their title, and this
// small tag stands beside it, on their own Home and Me only. Nobody else is told; it goes away with the rights.
import React from "react";
import { StyleSheet, Text, View } from "react-native";
import { colors, fonts } from "@/src/theme/tokens";

export const isAlsoAdmin = (user?: { role?: string; org_admin?: boolean } | null) => Boolean(user?.org_admin && (user.role === "pi" || user.role === "crc"));

export const AdminTag = ({ onDark = false }: { /** On the blue head of Home. */ onDark?: boolean }) => (
  <View testID="admin-tag" style={[s.tag, onDark && { backgroundColor: colors.white }]}>
    <Text maxFontSizeMultiplier={1.15} style={[s.text, onDark && s.dark]}>Admin</Text>
  </View>
);

const s = StyleSheet.create({
  tag: { flexShrink: 0, paddingHorizontal: 12, paddingVertical: 5, borderRadius: 999, backgroundColor: colors.primary },
  text: { color: colors.primaryFg, fontFamily: fonts.semibold, fontSize: 10 },
  dark: { marginHorizontal: -4, marginVertical: -4, color: colors.primaryDeep, fontSize: 10.5, lineHeight: 14 },
});
