// Why somebody is deactivated, removed or made an administrator (owner, 2026-12-28, no. 301). No screen code, so it can be tested.
const LEFT: Record<string, string> = { sponsor: "Left the company", cro: "Left the CRO", smo: "Left the SMO" };
export const OTHER = "Other";
/** The list for this kind of organization; "Other" asks for words. */
export const whyChoices = (kind?: string | null) => [LEFT[kind || ""] ?? "Left the hospital", "Moved to another department", "Long leave", "Account not safe", OTHER];

const enough = (text: string) => (text.match(/\p{L}/gu) ?? []).length >= 3;      // as the server counts them
/** What is saved: the choice, or the words typed; "" while it is not complete. */
export const whyText = (choice: string, typed: string) => choice && choice !== OTHER ? choice : enough(typed) ? typed.trim() : "";

/** "last seen 4 months ago", in days of this phone's calendar. */
export function lastSeen(iso: string | null | undefined, now = new Date()): string {
  const at = iso ? new Date(iso) : null;
  if (!at || Number.isNaN(at.getTime())) return "last seen: not known";
  const day = (d: Date) => Date.UTC(d.getFullYear(), d.getMonth(), d.getDate()) / 86_400_000;
  const days = day(now) - day(at);
  if (days <= 0) return "last seen today";
  if (days === 1) return "last seen yesterday";
  if (days < 60) return `last seen ${days} days ago`;
  const months = Math.floor(days / 30.44);
  return months < 24 ? `last seen ${months} month${months === 1 ? "" : "s"} ago` : `last seen ${Math.floor(months / 12)} years ago`;
}
/** "10 Jan 2027" from YYYY-MM-DD. */
export const longDay = (iso: string) => new Date(`${iso}T00:00:00Z`).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric", timeZone: "UTC" });
