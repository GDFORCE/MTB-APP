// The rules of the pop-up for a visit of an older trial (OlderVisitSheet), kept apart so they can be tested.
export type OlderResult = "done" | "missed" | "screen_fail" | "withdrawn" | "dropout";
export type OlderVisit = {
  id: string; patientId: string; title: string; subtitle?: string; name: string; pi?: string; toDo: string[];
  date?: string | null; earliest?: string | null; latest?: string | null;
};

type Row = { id?: string; visit_instance_id?: string; patient_id?: string; name?: string; visit_name?: string; pi_name?: string; activities?: string[];
  scheduled_date?: string | null; window_start?: string | null; window_end?: string | null };
/** From a row of a task list or of a calendar. `title`: the patient's name where it is known, else the subject number. */
export const olderVisit = (row: Row, title: string, subtitle = ""): OlderVisit => ({
  id: row.visit_instance_id || row.id || "", patientId: row.patient_id || "", title, subtitle: subtitle === title ? "" : subtitle,
  name: row.visit_name || row.name || "Visit", pi: row.pi_name, toDo: row.activities ?? [],
  date: row.scheduled_date, earliest: row.window_start, latest: row.window_end });

/** What is chosen when the pop-up opens, as for every other visit: "completed, today" only when the visit is due now;
 * for a late one the day has to be picked. */
export const olderStart = (kind: string, today: string): { status: OlderResult | null; day: string } =>
  ({ status: kind === "overdue" || kind === "future" ? null : "done", day: kind === "overdue" ? "" : today });

/** What is sent. Today needs no day: the server writes the time itself. Only a completed visit has a day of its own here. */
export const olderPatch = (status: OlderResult, day: string, today: string): Record<string, string> =>
  ({ status: status === "done" ? "completed" : status, ...(status === "done" && day && day !== today ? { actual_visit_at: day } : {}) });
