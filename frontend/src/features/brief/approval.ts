// Who approved a schedule, in words (owner, 2026-12-28, no. 232). One from before approvals only says who saved it.
type Named = { name: string; at: string };

export const dayWords = (iso: string) => new Date(iso).toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
export const timeWords = (iso: string) => new Date(iso).toLocaleTimeString("en-IN", { hour: "numeric", minute: "2-digit", hour12: true }).toLowerCase();

/** "Dr. Meera Iyer, 28 Dec 2026, 6:15 pm" */
export const approvedBy = (a: Named) => `${a.name}, ${dayWords(a.at)}, ${timeWords(a.at)}`;

/** "Approved by Dr. Meera Iyer on 28 Dec 2026" */
export function approvalLine(s: { approved?: Named; saved?: Named }): string {
  const who = s.approved ?? s.saved;
  return who?.at ? `${s.approved ? "Approved" : "Saved"}${who.name ? ` by ${who.name}` : ""} on ${dayWords(who.at)}` : "";
}
