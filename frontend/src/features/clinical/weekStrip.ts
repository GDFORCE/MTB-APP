// Home's week strip: the two days before today, today and the 18 after it. The server counts every one of them.
import { today } from "../../lib/today.ts";

const BEFORE = 2;
const AFTER = 18;

export type StripDay = { key: string; date: Date; count: number; today: boolean };

const two = (value: number) => String(value).padStart(2, "0");

export function weekStrip(counts: Record<string, number>, now = today()): StripDay[] {
  return Array.from({ length: BEFORE + 1 + AFTER }, (_, index) => {
    const date = new Date(now.getFullYear(), now.getMonth(), now.getDate() + index - BEFORE);
    const key = `${date.getFullYear()}-${two(date.getMonth() + 1)}-${two(date.getDate())}`;
    return { key, date, count: counts[key] || 0, today: index === BEFORE };
  });
}

/** The seven days from today: how many visits they have, and the day with the most (the first one when several do). */
export function weekSummary(days: StripDay[]) {
  const week = days.slice(BEFORE, BEFORE + 7);
  const total = week.reduce((sum, day) => sum + day.count, 0);
  const busiest = week.reduce((best, day) => (day.count > best.count ? day : best), week[0]);
  return { total, busiest: total ? busiest.date.toLocaleDateString("en-GB", { weekday: "long" }) : "" };
}

/** "Today", else "31 Dec". */
export function shortDay(iso: string | undefined, today: string) {
  const day = (iso || "").slice(0, 10);
  if (!day) return "";
  if (day === today) return "Today";
  const [year, month, date] = day.split("-").map(Number);
  return new Date(year, month - 1, date).toLocaleDateString("en-GB", { day: "numeric", month: "short" });
}
