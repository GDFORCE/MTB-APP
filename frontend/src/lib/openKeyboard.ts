import { Keyboard, type TextInput } from "react-native";

/** Opens the keyboard for a code box. Closing the keyboard with Android's back button leaves the
 *  field focused, and focusing it again then does nothing: let go of it first. */
export function openKeyboard(input: TextInput | null) {
  if (!input) return;
  if (!input.isFocused()) return input.focus();
  if (Keyboard.isVisible()) return;
  input.blur();
  setTimeout(() => input.focus(), 60);
}
