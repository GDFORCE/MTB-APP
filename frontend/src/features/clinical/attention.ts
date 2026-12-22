import type { ClinicalDashboardTask } from "./dashboard";

// The PI dashboard's "Needs attention" block: one row per patient (their most
// urgent item), most urgent patient first. Unread messages and schedule reviews
// are not listed here.

export type AttentionKind = "window_closes_today" | "overdue_visit" | "brief_decision" | "visit_today" | "trial_access_request" | "trial_access_allowed";
export type AttentionRow = {
  key: string; kind: AttentionKind; patientId: string; brief: boolean;
  subject: string; what: string; when: string;
  /** The brief visit ("V3#2") or question the row is about; for several overdue visits, the oldest. */
  visitKey?: string; input?: string;
  /** Trial access rows are about an organization and a trial, not a patient. */
  trialId?: string;
};

const ORDER: AttentionKind[] = ["window_closes_today", "overdue_visit", "brief_decision", "visit_today"];
const rank = (t: ClinicalDashboardTask) => ORDER.indexOf(t.type as AttentionKind);
const byUrgency = (a: ClinicalDashboardTask, b: ClinicalDashboardTask) =>
  rank(a) - rank(b) || (b.days_overdue ?? 0) - (a.days_overdue ?? 0) || (a.due || "~").localeCompare(b.due || "~");
const plain = (title: string) => title.replace(/^(Overdue|Window closes today|Today|Answer):\s*/, "");
const days = (n: number) => `${n} day${n === 1 ? "" : "s"}`;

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
        subject: t.subtitle || "Participant",
        what: kind === "overdue_visit" && overdue > 1 ? `${overdue} overdue visits` : plain(t.title),
        when: kind === "overdue_visit" ? (overdue > 1 ? `Oldest ${late}` : `${late} late`)
          : kind === "window_closes_today" ? "Last day today"
          : kind === "brief_decision" ? "Answer needed"
          : t.due_label === "Window open" ? "Window open" : "Today",
      };
    });

  // Trial access comes after every patient: it never pushes a visit off the first three rows.
  const access = tasks.filter((t) => t.type === "trial_access_request" || t.type === "trial_access_allowed");
  rows.push(...access.map((t): AttentionRow => ({
    key: t.id, kind: t.type as AttentionKind, patientId: "", brief: false, trialId: t.trial_id || undefined,
    subject: t.subtitle, what: t.title, when: t.type === "trial_access_request" ? "Answer needed" : "New",
  })));
  items.push(...access);

  const count = (kind: AttentionKind) => items.filter((t) => t.type === kind).length;
  const questions = count("brief_decision");
  const summary = ([
    [count("window_closes_today"), "closing today"], [count("overdue_visit"), "overdue"],
    [questions, questions === 1 ? "question" : "questions"], [count("visit_today"), "today"],
    [access.length, "trial access"],
  ] as [number, string][]).filter(([n]) => n).map(([n, label]) => `${n} ${label}`).join("  ·  ");
  return { rows, total: items.length, summary };
}
