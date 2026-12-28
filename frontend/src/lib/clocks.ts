// One moment on two clocks: a hospital's and this phone's (owner, 2026-12-28, no. 275).
const FIELDS = { year: "numeric", month: "numeric", day: "numeric", hour: "numeric", minute: "numeric", second: "numeric", hourCycle: "h23" } as const;

/** What the clock of a time zone shows at that moment, as a Date with those numbers. The moment itself when the phone does not know the zone. */
export function clockIn(zone: string, at = new Date()): Date {
  if (!zone) return at;
  try {
    const parts = new Intl.DateTimeFormat("en-US", { ...FIELDS, timeZone: zone }).formatToParts(at);
    const n = (type: string) => Number(parts.find((p) => p.type === type)?.value);
    const out = new Date(n("year"), n("month") - 1, n("day"), n("hour") % 24, n("minute"), n("second"));
    return Number.isNaN(out.getTime()) ? at : out;
  } catch { return at; }
}

/** The moment at which the clock of a zone shows this. */
export function momentAt(zone: string, day: string, time: string): Date {
  const asked = Date.parse(`${day}T${time}:00Z`);
  const shown = (at: number) => { const c = clockIn(zone, new Date(at)); return Date.UTC(c.getFullYear(), c.getMonth(), c.getDate(), c.getHours(), c.getMinutes()); };
  const first = asked - (shown(asked) - asked);
  return new Date(first - (shown(first) - asked));      // once more, for the days the clocks change
}

export const phoneZone = () => { try { return Intl.DateTimeFormat().resolvedOptions().timeZone || ""; } catch { return ""; } };
export const cityOf = (zone: string) => (zone.split("/").pop() || "").replace(/_/g, " ").replace("Calcutta", "Kolkata");

const pad = (n: number) => String(n).padStart(2, "0");
const words = (d: Date) => `${pad(d.getHours())}:${pad(d.getMinutes())}`;
const days = (d: Date) => Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()) / 86_400_000;

/** A visit's time at the hospital, and the same moment where the phone is; `here` is "" when both clocks show the same. */
export function twoClocks(at: Date, hospital: string, phone = phoneZone()): { there: string; here: string } {
  const a = clockIn(hospital, at), b = clockIn(phone, at);
  if (!hospital || !phone || a.getTime() === b.getTime()) return { there: words(b), here: "" };
  const off = days(b) - days(a);
  return { there: words(a), here: `${words(b)}${off ? (off > 0 ? " the next day" : " the day before") : ""} where you are now (${cityOf(phone)})` };
}
