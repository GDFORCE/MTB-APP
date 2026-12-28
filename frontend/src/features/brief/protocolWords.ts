// The protocol's own words behind a visit or event (owner, 2026-12-28; nos. 239, 240, 242). The words come from the server
// as they stand in the protocol; here only the visit's day in them is marked.
import type { BriefDifference, BriefView } from "./api";

export type Source = { id: string; name: string; pages: number[]; visit?: BriefView["visits"][number] };

/** The text in pieces, the visit's own day, week and window marked. Nothing is marked for an event. */
export function marked(text: string, visit?: Source["visit"]): { text: string; on: boolean }[] {
  if (!visit) return [{ text, on: false }];
  const n = (x: number) => `${x < 0 ? "[-−–]\\s*" : "(?<![-−\\d])"}${Math.abs(x)}(?![\\d.])`;
  const parts: string[] = [];
  if (visit.day_from != null && visit.day_to != null && visit.day_from !== visit.day_to) {
    parts.push(`\\bDays?\\s*${n(visit.day_from)}\\s*(?:to|through|[-−–/])\\s*(?:Day\\s*)?[-−–]?\\s*${Math.abs(visit.day_to)}(?![\\d.])`);
  }
  if (visit.day != null) parts.push(`\\bDays?\\s*${n(visit.day)}`);
  if (visit.week && /^-?\d+$/.test(visit.week)) parts.push(`\\b(?:Weeks?|W)\\s*${n(Number(visit.week))}`);
  if (visit.window_before && visit.window_before === visit.window_after) parts.push(`(?:±|\\+\\s*/\\s*[-−–])\\s*${visit.window_before}(?!\\d)\\s*(?:days?|D\\b)?`);
  if (!parts.length) return [{ text, on: false }];
  const out: { text: string; on: boolean }[] = [];
  let from = 0;
  for (const m of text.matchAll(new RegExp(parts.join("|"), "gi"))) {
    if (m.index > from) out.push({ text: text.slice(from, m.index), on: false });
    out.push({ text: m[0], on: true });
    from = m.index + m[0].length;
  }
  if (from < text.length) out.push({ text: text.slice(from), on: false });
  return out;
}

/** "Summary of the study, page 3: Day 30" */
export function sideText(side: BriefDifference["sides"][number]): string {
  const pages = side.pages.length ? `${side.pages.length === 1 ? "Page" : "Pages"} ${side.pages.join(", ")}: ` : "";
  return pages + side.text;
}

export const CHANGE_WORD: Record<string, string> = { changed: "Changed", added: "Added", removed: "Removed" };
