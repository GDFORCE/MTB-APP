// The words of "a protocol the app has already read" (backend/brief_reuse.py): the version, its date and what to ask.
import type { BriefConfirm, BriefJob, BriefMatch } from "./api";

const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];

/** 2020-06-11 as "11 June 2020": a month in words cannot be read two ways. */
export function longDay(iso?: string | null, year = true): string {
  const [y, m, d] = (iso || "").split("-").map(Number);
  return y && MONTHS[m - 1] && d ? `${d} ${MONTHS[m - 1]}${year ? ` ${y}` : ""}` : "";
}

export const versionText = (m: Pick<BriefMatch, "version" | "versionDate">) => [m.version, longDay(m.versionDate)].filter(Boolean).join(", ");

/** The trial has a newer version than the one this patient was enrolled on: what that means for this patient. */
export const newerVersion = (mine: number, latest: { version: number; status: string }) => ({
  title: `This patient follows version ${mine}.`,
  text: latest.status === "ready"
    ? `New patients follow version ${latest.version}. Nothing changes for this patient.`
    : `Version ${latest.version} is saved, but its visit schedule is not ready yet. Nothing changes for this patient.`,
});

/** What stands under a field the file did not settle. */
export function whyAsked(c: BriefConfirm, field: "protocolId" | "sponsor" | "version" | "versionDate"): string {
  if (!c.ask.includes(field)) return "";
  if (field !== "versionDate" || !c.dateSays) return "Not found in the file. Type it here.";
  const [a, b] = c.dateOptions;
  if (c.dateOptions.length !== 2) return `The file says ${c.dateSays}. Type the full date here.`;
  const same = a.slice(0, 4) === b.slice(0, 4);
  return `The file says ${c.dateSays}. Is it ${longDay(a, !same)} or ${longDay(b, !same)}?`;
}

/** The job waits for the person, or is done. The answer to an upload has no status yet: it is not a stop. */
export const briefJobStopped = (job: Pick<BriefJob, "status" | "result">) =>
  ["confirm", "match", "different", "questions"].includes(job.status) || (job.status === "done" && !!job.result);
