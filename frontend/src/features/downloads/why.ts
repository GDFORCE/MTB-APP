// What a file with patients in it is for (2026-12-28, owner, no. 312). The server asks it too (backend downloads.py).
export type Reason = "monitor" | "ethics" | "hospital" | "other";
export type Why = { reason: Reason; words?: string };
export const REASONS: { key: Reason; label: string }[] = [
  { key: "monitor", label: "Visit of the monitor" }, { key: "ethics", label: "Ethics committee" },
  { key: "hospital", label: "Hospital file" }, { key: "other", label: "Other" },
];

/** Something is chosen, and "Other" has at least a few letters. */
export const said = (why: Why | null): why is Why => !!why && (why.reason !== "other" || (why.words ?? "").replace(/[^\p{L}]/gu, "").length >= 3);

/** What is sent: words only with "Other". */
export const sent = (why: Why): Why => why.reason === "other" ? { reason: "other", words: (why.words ?? "").trim() } : { reason: why.reason };

/** "01-1001, 01-1002 and 4 more" */
export function numbersText(numbers: string[], most = 6): string {
  if (!numbers.length) return "No patients in it";
  if (numbers.length <= most) return numbers.join(", ");
  return `${numbers.slice(0, most).join(", ")} and ${numbers.length - most} more`;
}
