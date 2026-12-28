import { useCallback } from "react";
import { useFocusEffect } from "expo-router";
import { refreshUnread, useUnread } from "./unread";

/** How many notifications are unread, for the bells; null until it is known. Changes by itself (./unread.tsx). */
export function useUnreadCount(): number | null {
  useFocusEffect(useCallback(() => { void refreshUnread(); }, []));
  return useUnread("notices");
}
