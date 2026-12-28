// The words of the team calendar: whose visits it shows, the week's title, and what a red visit means.
const long = (d: Date) => d.toLocaleDateString("en-GB", { day: "numeric", month: "long" });
const short = (d: Date) => d.toLocaleDateString("en-GB", { day: "numeric", month: "short" });
const visits = (n: number) => `${n} visit${n === 1 ? "" : "s"}`;

/** A PI's and CRC's calendar holds their own patients; a hospital's and SMO's holds everyone's. */
export const whose = (role: string) => role === "pi" ? "PI · My patients" : role === "crc" ? "CRC · My patients"
  : role === "site" ? "Hospital · All patients" : "SMO · All patients";

/** "7–13 December 2026", or "27 December – 2 January 2027" when the week is in two months. */
export function weekTitle(from: Date, to: Date): string {
  return `${from.getMonth() === to.getMonth() ? `${from.getDate()}–${long(to)}` : `${long(from)} – ${long(to)}`} ${to.getFullYear()}`;
}

/** The line under the week: "This week" only for the week with today in it. */
export function weekLine(from: Date, to: Date, today: Date, list: { status?: string }[]): string {
  const count = (status: string) => list.filter((visit) => visit.status === status).length;
  const missed = count("missed"), overdue = count("overdue");
  return [`${today >= from && today <= to ? "This week" : `${short(from)} – ${short(to)}`}: ${visits(list.length)}`,
    missed ? `${missed} missed` : "", overdue ? `${overdue} overdue` : ""].filter(Boolean).join(" · ");
}

/** Visits that will not take place any more; the calendar shows them in grey with these words, never as "Scheduled". */
const OFF: Record<string, string> = { withdrawn: "Withdrawn", dropout: "Dropout", screen_fail: "Screen failure", cancelled: "Cancelled" };
export const offWord = (status?: string) => OFF[status || ""] || "";

/** The status that colours a day: what needs attention first, then what is planned, then what was done. */
export function dayStatus(list: { status?: string }[]): string | null {
  const has = (...any: string[]) => list.some((visit) => any.includes(visit.status || ""));
  if (!list.length) return null;
  if (has("missed", "overdue")) return "missed";
  if (has("upcoming")) return "upcoming";
  if (list.some((visit) => visit.status !== "completed" && !offWord(visit.status))) return "scheduled";
  return has("completed") ? "completed" : list[0].status || null;
}

/** What a missed or late visit says; "" for every other one. `day` = its date, "YYYY-MM-DD…". */
export function missedLine(status: string | undefined, day?: string): string {
  if (status === "overdue") return "Overdue · Follow up with the patient";
  if (status !== "missed") return "";
  const [y, m, d] = (day || "").slice(0, 10).split("-").map(Number);
  return y && m && d ? `Recorded as missed on ${short(new Date(y, m - 1, d))}` : "Recorded as missed";
}
