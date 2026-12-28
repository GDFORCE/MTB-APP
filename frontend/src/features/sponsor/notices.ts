// The groups of a sponsor's or CRO's notices. No React here: tests/sponsor-notices.test.ts.
export type NoticeGroup = "Trials" | "Sites" | "Recruitment" | "System";
type Row = { kind?: string; category?: string; code?: string };

// The same codes as backend/notify_service.py.
const TRIALS = new Set(["S13", "S14", "S15", "S17", "S19", "S20", "S27", "S29", "S30"]);
const RECRUITMENT = new Set(["S1", "S2", "S3", "S4", "S5", "S6", "S7", "S8", "S9", "S10", "S11", "S12", "S21"]);

export function groupOf(item: Row): NoticeGroup {
  if (item.code === "S25" || item.code === "S34") return "Sites";      // a hospital's PI joined, their invitation ends, or it was suspended
  if (TRIALS.has(item.code || "")) return "Trials";
  if (RECRUITMENT.has(item.code || "")) return "Recruitment";
  const words = `${item.category || ""} ${item.kind || ""}`.toLowerCase();
  if (/trial|schedule|protocol/.test(words)) return "Trials";
  if (/\bsite\b|\bpi\b/.test(words)) return "Sites";
  if (/recruit|enrol|visit|overdue/.test(words)) return "Recruitment";
  return "System";
}

/** "All", and only the groups that hold something (and the one being looked at). */
export const groupsShown = (items: Row[], chosen: string): string[] =>
  ["All", ...(["Trials", "Sites", "Recruitment", "System"] as const).filter((group) => group === chosen || items.some((item) => groupOf(item) === group))];
