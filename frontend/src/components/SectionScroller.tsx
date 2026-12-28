// A long list inside a page: a box that scrolls by itself, with a shade at its end. CRC Home and the sponsor's Home.
import React from "react";
import { ScrollView, StyleSheet, View } from "react-native";
import { LinearGradient } from "expo-linear-gradient";
import { colors } from "@/src/theme/tokens";

export function SectionScroller({ children, count, threshold, maxHeight, testID }: {
  children: React.ReactNode; count: number;
  /** This many rows are shown whole; more scroll in a box of `maxHeight`. */
  threshold: number; maxHeight: number; testID?: string;
}) {
  // The same boxes for a short and a long list, so a row that leaves is still seen to go when the list gets short.
  const long = count > threshold;
  return (
    <View testID={testID} style={long && [s.frame, { maxHeight }]}>
      <ScrollView
        nestedScrollEnabled
        scrollEnabled={long}
        showsVerticalScrollIndicator={long}
        persistentScrollbar={long}
        keyboardShouldPersistTaps="handled"
        contentContainerStyle={long && s.content}
      >
        {children}
      </ScrollView>
      {long && <LinearGradient pointerEvents="none" colors={["rgba(251,242,232,0)", colors.background] as any} style={s.fade} />}
    </View>
  );
}

const s = StyleSheet.create({
  frame: { position: "relative", overflow: "hidden", borderRadius: 18 },
  content: { gap: 8, paddingRight: 5, paddingBottom: 18 },
  fade: { position: "absolute", left: 0, right: 5, bottom: 0, height: 24 },
});
