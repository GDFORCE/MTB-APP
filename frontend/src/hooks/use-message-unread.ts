import { useCallback } from "react";
import { useFocusEffect } from "expo-router";
import { refreshUnread, useUnread } from "./unread";

/** How many messages are unread, for the Messages tab; null until it is known. Changes by itself (./unread.tsx). */
export function useMessageUnread(): number | null {
  useFocusEffect(useCallback(() => { void refreshUnread(); }, []));
  return useUnread("messages");
}
