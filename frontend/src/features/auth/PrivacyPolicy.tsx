import React, { useState } from "react";
import { ActivityIndicator, Pressable, View } from "react-native";
import { api } from "@/src/api/client";
import { errorText } from "@/src/api/errorText";
import { Small } from "@/src/components/ui";
import { colors } from "@/src/theme/tokens";

type Block = { heading: string; body: string };

/** The Privacy Policy the declaration names, opened in place. */
export function PrivacyPolicy() {
  const [open, setOpen] = useState(false);
  const [blocks, setBlocks] = useState<Block[] | null>(null);
  const [error, setError] = useState("");

  const toggle = async () => {
    setOpen(!open);
    if (open || blocks) return;
    setError("");
    try {
      setBlocks((await api.get("/legal/privacy")).data?.blocks ?? []);
    } catch (e) {
      setError(errorText(e, "Couldn't open the Privacy Policy. Please try again."));
    }
  };

  return (
    <View style={{ marginTop: 6 }}>
      <Pressable testID="open-privacy-policy" accessibilityRole="button" accessibilityState={{ expanded: open }} onPress={() => void toggle()} style={{ minHeight: 40, justifyContent: "center" }}>
        <Small weight="700" color={colors.primary}>{open ? "Hide the Privacy Policy" : "Read the Privacy Policy"}</Small>
      </Pressable>
      {open && (error ? <Small color={colors.destructive}>{error}</Small>
        : !blocks ? <ActivityIndicator color={colors.primary} />
        : blocks.map((block) => (
          <View key={block.heading} style={{ marginBottom: 10 }}>
            <Small weight="700" color={colors.foreground}>{block.heading}</Small>
            <Small style={{ lineHeight: 20 }}>{block.body}</Small>
          </View>
        )))}
    </View>
  );
}
