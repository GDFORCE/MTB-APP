import React from "react";
import { Platform, StyleSheet, TextInput, type TextInputProps } from "react-native";

/**
 * The real field of a six-box code, lying unseen over the boxes. A tap lands on the field itself,
 * so the phone opens its keyboard every time; opening it from code does nothing on Android when
 * the field still has the focus after the keyboard was closed. Put it last inside the row of boxes.
 */
export function CodeInput({ length, onChangeText, inputRef, ...props }: Omit<TextInputProps, "style" | "onChangeText"> & {
  length: number;
  onChangeText: (code: string) => void;
  inputRef: React.RefObject<TextInput | null>;
}) {
  return (
    <TextInput
      {...props}
      ref={inputRef}
      onChangeText={(text) => onChangeText(text.replace(/\D/g, "").slice(0, length))}
      keyboardType="number-pad"
      maxLength={length}
      autoComplete="one-time-code"
      textContentType="oneTimeCode"
      caretHidden
      selectionColor="transparent"
      underlineColorAndroid="transparent"
      style={s.over}
    />
  );
}

const s = StyleSheet.create({
  // Seen through its colours, not `opacity: 0`: iOS gives no taps to a view with no opacity.
  // The tiny text keeps every tap to the right of it, so the cursor stays at the end.
  over: {
    ...StyleSheet.absoluteFillObject,
    padding: 0,
    borderWidth: 0,
    backgroundColor: "transparent",
    color: "transparent",
    fontSize: 1,
    ...(Platform.OS === "web" ? ({ outlineStyle: "none" } as object) : null),
  },
});
