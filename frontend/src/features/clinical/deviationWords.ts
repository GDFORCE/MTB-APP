// The page "Deviations" of a trial: its words. No React here, so it is tested. It only shows the visits; nobody decides
// how serious one is (owner, 2026-12-28).
export type Deviation = {
  patient_id: string; key: string; patient: string; visit: string; what: string; reason: string; reason_by: string;
  /** The patient's own PI or CRC: they write the reason. */ can_add?: boolean;
  /** Not in an answer kept from before 2026-12-28: then ``what`` says it all. */
  state?: "missed" | "late" | "early"; allowed?: string; done_on?: string; off?: string;
};

/** "2 days late", "1 day early", "Missed". */
export const howFar = (x: Deviation) => x.state === "missed" ? "Missed" : x.off || "";
export const howMany = (items: Deviation[]) => `${items.length} deviation${items.length === 1 ? "" : "s"}`;
/** What the pop-up asks. */
export const question = (x: Deviation) => x.state === "missed" ? "Why was it missed?" : x.state ? "Why was it done on this day?" : "What was the reason?";
