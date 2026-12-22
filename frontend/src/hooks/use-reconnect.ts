import { useEffect } from "react";
import { onReconnect } from "@/src/api/cache";

/** Reads a screen again by itself when the internet is back. */
export function useReconnect(load: () => unknown) {
  useEffect(() => onReconnect(() => { void load(); }), [load]);
}
