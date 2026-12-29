import type { ClinicalDashboardTask } from "./dashboard";

// The PI dashboard's "Needs attention" block: one row per patient (their most
// urgent item), most urgent patient first. Unread messages and schedule reviews
// are not listed here.

export type AttentionKind = "window_closes_today" | "overdue_visit" | "brief_decision" | "visit_today" | "team_request" | "schedule_confirm";
export type AttentionRow = {
  key: string; kind: AttentionKind; patientId: string; brief: boolean;
  subject: string; what: string; when: string;
  /** The brief visit ("V3#2") or question the row is about; for several overdue visits, the oldest. */
  visitKey?: string; input?: string;
  /** For a hospital's or SMO's office: the trial and the PI who looks after the patient ("" = nobody yet). */
  trial?: string; pi?: string;
  /** Somebody asks to invite a colleague: not about a patient. */
  requestId?: string;
  /** A new version of this trial's schedule to look at. */
  trialId?: string;
};

const ORDER: AttentionKind[] = ["window_closes_today", "overdue_visit", "brief_decision", "visit_today"];
const rank = (t: ClinicalDashboardTask) => ORDER.indexOf(t.type as AttentionKind);
const byUrgency = (a: ClinicalDashboardTask, b: ClinicalDashboardTask) =>
  rank(a) - rank(b) || (b.days_overdue ?? 0) - (a.days_overdue ?? 0) || (a.due || "~").localeCompare(b.due || "~");
const plain = (title: string) => title.replace(/^(Overdue|Window closes today|Today|Answer):\s*/, "");
const days = (n: number) => `${n} day${n === 1 ? "" : "s"}`;

/** "ABC-101 · Hemorrhoid study". */
export const trialLine = (t: { trial_code?: string; trial_name?: string }) => [...new Set([t.trial_code, t.trial_name])].filter(Boolean).join(" · ");

export function attentionRows(tasks: ClinicalDashboardTask[]) {
  const items = tasks.filter((t) => t.patient_id && rank(t) >= 0);
  const patients = new Map<string, ClinicalDashboardTask[]>();
  for (const t of items) patients.set(t.patient_id!, [...(patients.get(t.patient_id!) || []), t]);

  const rows = [...patients.values()]
    .map((list) => list.sort(byUrgency))
    .sort((a, b) => byUrgency(a[0], b[0]))
    .map((list): AttentionRow => {
      const t = list[0];
      const kind = t.type as AttentionKind;
      const overdue = list.filter((x) => x.type === "overdue_visit").length;
      const late = days(Math.max(1, t.days_overdue ?? 1));
      return {
        key: t.id, kind, patientId: t.patient_id!, brief: t.source === "brief", visitKey: t.visit_key, input: t.input,
        // Only the hospital's own list names the trial: a PI's rows are all their own patients.
        ...(t.trial_name === undefined ? { subject: t.subtitle || "Participant" }
          : { subject: t.subtitle ? `Patient ${t.subtitle}` : "Participant", trial: t.trial_code || t.trial_name, pi: t.pi_name || "" }),
        what: kind === "overdue_visit" && overdue > 1 ? `${overdue} overdue visits` : plain(t.title),
        when: kind === "overdue_visit" ? (overdue > 1 ? `Oldest ${late}` : `${late} late`)
          : kind === "window_closes_today" ? "Last day today"
          : kind === "brief_decision" ? "Answer needed"
          : t.due_label === "Window open" ? "Window open" : "Today",
      };
    });

  // Requests come after every patient: they never push a visit off the first three rows.
  const asked = tasks.filter((t) => t.type === "team_request");
  rows.push(...asked.map((t): AttentionRow => ({
    key: t.id, kind: "team_request", patientId: "", brief: false, requestId: t.request_id,
    subject: t.title, what: t.subtitle, when: "Answer needed",
  })));
  items.push(...asked);
  const replaced = tasks.filter((t) => t.type === "schedule_confirm");
  rows.push(...replaced.map((t): AttentionRow => ({
    key: t.id, kind: "schedule_confirm", patientId: "", brief: false, trialId: t.trial_id, subject: t.title, what: t.subtitle, when: "Open",
  })));
  items.push(...replaced);

  const count = (kind: AttentionKind) => items.filter((t) => t.type === kind).length;
  const questions = count("brief_decision");
  // Planned for another day, but may already (or still) take place today: said apart, so "today" is today's.
  const open = items.filter((t) => t.type === "visit_today" && t.due_label === "Window open").length;
  const summary = ([
    [count("window_closes_today"), "closing today"], [count("overdue_visit"), "overdue"],
    [questions, questions === 1 ? "question" : "questions"], [count("visit_today") - open, "today"], [open, "window open"],
    [asked.length, asked.length === 1 ? "request" : "requests"],
    [replaced.length, replaced.length === 1 ? "new schedule" : "new schedules"],
  ] as [number, string][]).filter(([n]) => n).map(([n, label]) => `${n} ${label}`).join("  ·  ");
  return { rows, total: items.length, summary };
}
