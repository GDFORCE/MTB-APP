// What the Home pages say about when a visit is. A date without a time is kept as midnight UTC, which a phone in India
// would show as 5:30 AM: a time nobody entered (profile audit 387).

type Visit = { scheduled_date?: string | null; window_end?: string | null; source?: string };

export function hasTime(v: Visit): boolean {
  const at = v.scheduled_date || "";
  return v.source !== "brief" && at.length > 10 && !/T00:00(:00(\.0+)?)?(Z|[+-]00:?00)?$/.test(at);
}

const day = (iso: string) => new Date(`${iso.slice(0, 10)}T00:00:00Z`).toLocaleDateString("en-GB", { day: "numeric", month: "short", timeZone: "UTC" });

/** The words on a visit in "Today's visits". ``today`` is this phone's day, YYYY-MM-DD. */
export function todayWords(v: Visit, today: string): string {
  const planned = (v.scheduled_date || "").slice(0, 10);
  // Planned earlier and still possible today (357): the last day of its window is said first.
  if (planned && planned < today) return `${(v.window_end || "").slice(0, 10) === today ? "Last day today · planned" : "Planned"} for ${day(planned)}`;
  return hasTime(v) ? new Date(v.scheduled_date as string).toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" }) : "Time to be confirmed";
}
