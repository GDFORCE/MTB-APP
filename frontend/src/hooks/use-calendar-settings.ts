import { useCallback, useRef, useState } from "react";
import { useFocusEffect } from "expo-router";
import { api } from "@/src/api/client";

export type CalendarView = "day" | "week" | "month";
type Settings = { calendar_default_view?: string; week_start?: string };

/** Changes still on their way to the server, so Back from the settings page shows them at once. */
const saving: Settings = {};
export const settingSaving = (key: string, value: unknown) => { if (key in { calendar_default_view: 1, week_start: 1 }) saving[key as keyof Settings] = String(value); };
export const settingSaved = (key: string, value: unknown) => { if (saving[key as keyof Settings] === String(value)) delete saving[key as keyof Settings]; };

/** The calendar settings (Calendar -> Settings), read every time the calendar opens or is returned to. The view a person
 * switched to on the calendar stays, unless the setting itself changed. `asked` = the view a link asked for. */
export function useCalendarSettings(asked?: CalendarView) {
  const [view, setView] = useState<CalendarView>(asked || "month");
  const [weekStartsOn, setWeekStartsOn] = useState(0);
  const applied = useRef<CalendarView | null>(null);
  useFocusEffect(useCallback(() => {
    let left = false;
    const unsaved = { ...saving };
    api.get("/preferences").then(({ data }) => {
      if (left) return;
      const now: Settings = { ...data, ...unsaved, ...saving };
      const pref = now.calendar_default_view === "day" || now.calendar_default_view === "week" ? now.calendar_default_view : "month";
      if (applied.current === null ? !asked : applied.current !== pref) setView(pref);
      applied.current = pref;
      setWeekStartsOn(now.week_start === "monday" ? 1 : 0);
    }).catch(() => undefined);
    return () => { left = true; };
  }, [asked]));
  return { view, setView, weekStartsOn };
}
