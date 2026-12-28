import React from "react";
import { StyleSheet, Text, View } from "react-native";
import { Building2, Home, Phone, Video } from "lucide-react-native";
import { colors, fonts } from "@/src/theme/tokens";
import { visitPlace, type Place } from "../visitPlace";

export const PLACE_ICON: Record<Place["kind"], typeof Home> = { site: Building2, home: Home, phone: Phone, online: Video };

/** "Home visit" with a small house, in grey; nothing when the protocol does not say where. */
export function PlaceLine({ visit, size = 12, top = 0 }: { visit: Parameters<typeof visitPlace>[0]; size?: number; top?: number }) {
  const place = visitPlace(visit);
  if (!place) return null;
  const Icon = PLACE_ICON[place.kind];
  return <View testID={`place-${place.kind}`} style={[s.row, { marginTop: top }]}><Icon size={size} color={colors.mutedFg} />
    <Text style={[s.text, { fontSize: size }]} numberOfLines={1}>{place.label}</Text></View>;
}

const s = StyleSheet.create({
  row: { flexDirection: "row", alignItems: "center", gap: 6, flexShrink: 1 },
  text: { flexShrink: 1, color: colors.mutedFg, fontFamily: fonts.regular },
});
