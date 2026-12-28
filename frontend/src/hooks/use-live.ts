import { useCallback } from "react";
import { AppState } from "react-native";
import { useFocusEffect } from "expo-router";
import { bypassApiCache } from "@/src/api/cache";

/** Keeps a screen up to date while someone looks at it: read when it opens (the last answer first, then the server's),
 * when the app comes back to the front, and every `everyMs` (0: not on a timer, for pages with a lot to read). */
export function useLive(load: () => unknown, everyMs = 60_000) {
  useFocusEffect(useCallback(() => {
    const live = () => { bypassApiCache(1000); void load(); };
    const asked = Date.now();
    // Answered at once = from the app's memory (src/api/cache.ts), so the server is asked too.
    void Promise.resolve(load()).then(() => { if (Date.now() - asked < 100) live(); });
    const timer = everyMs ? setInterval(() => { if (AppState.currentState === "active") live(); }, everyMs) : undefined;
    const app = AppState.addEventListener("change", (state) => { if (state === "active") live(); });
    return () => { clearInterval(timer); app.remove(); };
  }, [load, everyMs]));
}
