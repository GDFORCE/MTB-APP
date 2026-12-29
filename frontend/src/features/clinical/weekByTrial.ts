// "This week" on the Home of a hospital's or SMO's office (owner, 2026-12-29): which trial has how many patients coming,
// instead of a row of days. No React here, so it is tested (tests/week-by-trial.test.ts).
export type NearVisit = { day: string; trial_id: string; protocol_id?: string; title?: string; patient: string };
export type TrialWeek = { trialId: string; code: string; title: string; patients: number; days: string[] };

const DAY = 86400000;
const at = (iso: string) => Date.parse(`${iso}T12:00:00Z`);
const iso = (ms: number) => new Date(ms).toISOString().slice(0, 10);

/** First and last day of the week `today` is in, as the Calendar draws it (0 = Sunday first, 1 = Monday first). */
export function weekOf(today: string, startsOn = 0): [string, string] {
  const back = (new Date(at(today)).getUTCDay() - startsOn + 7) % 7;
  return [iso(at(today) - back * DAY), iso(at(today) + (6 - back) * DAY)];
}

/** Each trial with a visit in that week, the most patients first. A patient with two visits is one patient. */
export function weekByTrial(visits: NearVisit[], [first, last]: [string, string]): { trials: TrialWeek[]; patients: number } {
  const trials = new Map<string, TrialWeek & { who: Set<string> }>();
  for (const v of visits) {
    if (v.day < first || v.day > last) continue;
    const row = trials.get(v.trial_id) ?? { trialId: v.trial_id, code: v.protocol_id || v.title || "Trial", title: v.protocol_id ? v.title || "" : "", patients: 0, days: [], who: new Set<string>() };
    row.who.add(v.patient);
    if (!row.days.includes(v.day)) row.days.push(v.day);
    trials.set(v.trial_id, row);
  }
  const rows = [...trials.values()].map(({ who, ...row }) => ({ ...row, patients: who.size, days: row.days.sort() }))
    .sort((a, b) => b.patients - a.patients || a.days[0].localeCompare(b.days[0]) || a.code.localeCompare(b.code));
  return { trials: rows, patients: rows.reduce((sum, row) => sum + row.patients, 0) };
}

const NAMES = ["Sun", "Mon", "Tue", "Wed", "Thu", "Fri", "Sat"];
/** "Today, Thu 31". */
export const daysLine = (days: string[], today: string) =>
  days.map((day) => (day === today ? "Today" : `${NAMES[new Date(at(day)).getUTCDay()]} ${Number(day.slice(8))}`)).join(", ");
export const patientsText = (n: number) => `${n} patient${n === 1 ? "" : "s"}`;
