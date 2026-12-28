// What a calendar has loaded so far, month by month ("YYYY-MM"): a load that fails takes nothing away, and a month that
// was never loaded is not the same as a month without visits.
export type Months<V> = Record<string, V[]>;

export const NOT_LOADED = "This month is not loaded yet. Connect to the internet to see it.";
export const OLD_CALENDAR = "Couldn't load the newest calendar. You see the one from before.";

/** The months from the first day to the last, both "YYYY-MM-DD". */
export function monthsBetween(from: string, to: string): string[] {
  const out: string[] = [];
  let [y, m] = from.split("-").map(Number);
  for (let key = from.slice(0, 7); key <= to.slice(0, 7); key = `${y}-${String(m).padStart(2, "0")}`) {
    out.push(key);
    m += 1;
    if (m > 12) { m = 1; y += 1; }
  }
  return out;
}

/** The months of this answer are new; every other month stays as it was. */
export function withMonths<V>(kept: Months<V>, from: string, to: string, visits: V[], day: (visit: V) => string): Months<V> {
  const fresh: Months<V> = {};
  for (const key of monthsBetween(from, to)) fresh[key] = [];
  for (const visit of visits) fresh[day(visit).slice(0, 7)]?.push(visit);
  return { ...kept, ...fresh };
}

export const loadedDays = (kept: Months<unknown>, days: string[]) => days.every((day) => !!kept[day.slice(0, 7)]);
