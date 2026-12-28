import React from "react";
import { View, Pressable, StyleSheet } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { useRouter } from "expo-router";
import { ChevronDown, ChevronLeft } from "lucide-react-native";
import { colors, radii, spacing } from "@/src/theme/tokens";
import { OfflineSign } from "./OfflineSign";
import { MessageAnchor } from "./MessageLayer";
import { Eyebrow, H1 } from "./ui";

interface Props { eyebrow: string; title: string; onBack?: () => void; right?: React.ReactNode;
  /** What tapping the title opens. */
  onTitle?: () => void; }

export function ScreenHeader({ eyebrow, title, onBack, right, onTitle }: Props) {
  const router = useRouter();
  return (
    <>
    <View style={s.wrap}>
      <View style={s.row}>
        <Pressable testID="screen-back" onPress={onBack || (() => router.back())} hitSlop={12} style={s.backBtn}>
          <ChevronLeft size={22} color={colors.primaryFg} />
        </Pressable>
        <View style={{ flex: 1 }}>
          <Eyebrow color="rgba(255,255,255,0.72)">{eyebrow}</Eyebrow>
          {onTitle ? (
            <Pressable testID="screen-title" accessibilityRole="button" accessibilityLabel={`${title}, settings`} hitSlop={8} onPress={onTitle} style={{ flexDirection: "row", alignItems: "center", gap: 6 }}>
              <H1 color={colors.primaryFg} style={{ fontSize: 19, flexShrink: 1 }}>{title}</H1><ChevronDown size={16} color={colors.primaryFg} />
            </Pressable>
          ) : <H1 color={colors.primaryFg} style={{ fontSize: 19 }}>{title}</H1>}
        </View>
        <OfflineSign />
        {right}
      </View>
    </View>
    <MessageAnchor />
    </>
  );
}

export function ScreenContainer({ children }: { children: React.ReactNode }) {
  return <SafeAreaView style={{ flex: 1, backgroundColor: colors.background }} edges={["top"]}>{children}</SafeAreaView>;
}

const s = StyleSheet.create({
  wrap: { backgroundColor: colors.primaryDeep, paddingHorizontal: spacing.md, paddingTop: 12, paddingBottom: 16 },
  row: { flexDirection: "row", alignItems: "center", gap: 12 },
  backBtn: { width: 36, height: 36, borderRadius: radii.md, backgroundColor: "rgba(255,255,255,0.10)", alignItems: "center", justifyContent: "center" },
});
