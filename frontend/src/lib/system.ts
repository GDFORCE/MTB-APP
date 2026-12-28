// Whether the server this app talks to is a test system, and the day a tester set there (owner, 2026-12-28, no. 296).
import { useSyncExternalStore } from "react";
import { api } from "@/src/api/client";
import { moveDay, setHospitalZone } from "./today";

type System = { test: boolean; day: string };
let system: System = { test: false, day: "" };
const listeners = new Set<() => void>();
function keep(data: { test?: boolean; day?: string | null; zone?: string }) {
  system = { test: !!data.test, day: (data.test && data.day) || "" };
  moveDay(system.day);
  if (data.zone !== undefined) setHospitalZone(data.zone);      // "today" at this person's hospital (no. 275)
  listeners.forEach((fn) => fn());
}
/** Asked at the start and after a sign-in, before the first page works out "today". Without an answer nothing changes. */
export async function askSystem(): Promise<void> {
  try { keep((await api.get("/system", { timeout: 6000 })).data); } catch { /* as it was */ }
}
export async function setDay(day: string): Promise<void> { keep((await api.put("/system/day", { day: day || null })).data); }
export const isTestSystem = () => system.test;
export const useSystem = () => useSyncExternalStore((fn) => { listeners.add(fn); return () => { listeners.delete(fn); }; }, () => system, () => system);
