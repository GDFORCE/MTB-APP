import React, { useState } from "react";
import { Pressable, StyleSheet, TextInput, View } from "react-native";
import { Eye, EyeOff } from "lucide-react-native";
import { colors, fonts, radii } from "@/src/theme/tokens";

/** The password asked for before an email or phone number changes. */
export function CurrentPasswordInput({ value, onChange, onSubmit, disabled }: {
  value: string; onChange: (value: string) => void; onSubmit?: () => void; disabled?: boolean;
}) {
  const [shown, setShown] = useState(false);
  const Icon = shown ? EyeOff : Eye;
  return (
    <View style={s.box}>
      <TextInput testID="contact-current-password" accessibilityLabel="Current password" value={value} onChangeText={onChange}
        onSubmitEditing={onSubmit} editable={!disabled} secureTextEntry={!shown} autoCapitalize="none" autoCorrect={false}
        autoComplete="current-password" maxLength={200} placeholder="Current password" placeholderTextColor={colors.mutedFg + "99"} style={s.input} />
      <Pressable accessibilityRole="button" accessibilityLabel={shown ? "Hide password" : "Show password"} hitSlop={10} onPress={() => setShown(!shown)}>
        <Icon size={18} color={colors.mutedFg} />
      </Pressable>
    </View>
  );
}

const s = StyleSheet.create({
  box: { minHeight: 48, marginBottom: 10, paddingHorizontal: 14, flexDirection: "row", alignItems: "center", gap: 10, borderWidth: 1, borderColor: colors.border, borderRadius: radii.md, backgroundColor: colors.background },
  input: { flex: 1, minWidth: 0, paddingVertical: 10, fontFamily: fonts.regular, fontSize: 15, color: colors.foreground },
});
