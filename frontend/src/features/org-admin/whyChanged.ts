// Why somebody is deactivated, removed or made an administrator (owner, 2026-12-28, no. 301). No screen code, so it can be tested.
const LEFT: Record<string, string> = { sponsor: "Left the company", cro: "Left the CRO", smo: "Left the SMO" };
export const OTHER = "Other";
/** The list for this kind of organization; "Other" asks for words. */
export const whyChoices = (kind?: string | null) => [LEFT[kind || ""] ?? "Left the hospital", "Moved to another department", "Long leave", "Account not safe", OTHER];

const enough = (text: string) => (text.match(/\p{L}/gu) ?? []).length >= 3;      // as the server counts them
/** What is saved: the choice, or the words typed; "" while it is not complete. */
export const whyText = (choice: string, typed: string) => choice && choice !== OTHER ? choice : enough(typed) ? typed.trim() : "";
