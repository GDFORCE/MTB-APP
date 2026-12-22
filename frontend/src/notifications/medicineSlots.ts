/** Which medicine doses the phone rings for (pure, tested in tests/medicine-alarms.test.ts). */

export const MED_PREFIX = "med:";
export const DAYS_AHEAD = 7;
export const MAX_ALARMS = 60;                // iOS keeps at most 64 pending local notifications

export type Medication = { id: string; name: string; active?: boolean; start_date?: string; end_date?: string | null;
  schedule?: { time: string; label?: string }[] };

export function ymd(d: Date): string {
  return `${d.getFullYear()}-${String(d.getMonth() + 1).padStart(2, "0")}-${String(d.getDate()).padStart(2, "0")}`;
}

/** The dose times to ring for, in the phone's own time: every active medicine's slots over the next week. */
export function medicineSlots(meds: Medication[], from: Date, days = DAYS_AHEAD): { id: string; at: Date }[] {
  const out: { id: string; at: Date }[] = [];
  for (let i = 0; i < days; i++) {
    const day = new Date(from.getFullYear(), from.getMonth(), from.getDate() + i);
    const key = ymd(day);
    for (const m of meds) {
      if (m.active === false) continue;
      if (m.start_date && key < m.start_date) continue;
      if (m.end_date && key > m.end_date) continue;
      for (const slot of m.schedule || []) {
        const [h, min] = String(slot.time || "").split(":").map(Number);
        if (!Number.isFinite(h) || !Number.isFinite(min)) continue;
        const at = new Date(day.getFullYear(), day.getMonth(), day.getDate(), h, min);
        if (at > from) out.push({ id: `${MED_PREFIX}${m.id}:${key}:${slot.time}`, at });
      }
    }
  }
  return out.sort((a, b) => a.at.getTime() - b.at.getTime()).slice(0, MAX_ALARMS);
}
