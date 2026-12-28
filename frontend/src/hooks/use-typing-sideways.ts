import { useEffect, useState } from "react";
import { Keyboard, useWindowDimensions } from "react-native";

/** Typing on a phone held sideways: the keyboard leaves about 200 points, so the bottom bar gives its place to the page. */
export function useTypingSideways(): boolean {
  const { width, height } = useWindowDimensions();
  const [open, setOpen] = useState(false);
  useEffect(() => {
    const shown = Keyboard.addListener("keyboardDidShow", () => setOpen(true));
    const gone = Keyboard.addListener("keyboardDidHide", () => setOpen(false));
    return () => { shown.remove(); gone.remove(); };
  }, []);
  return width > height && (open || height < 260);
}
