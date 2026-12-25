// What the app says about a patient who was invited and has not joined yet. No React here, so it is tested on its own.
type Invited = { status: string; created_at?: string; expires_at?: string };

const day = (iso?: string) => {
  const date = iso ? new Date(iso) : null;
  return date && !Number.isNaN(date.getTime()) ? date.toLocaleDateString("en-GB", { day: "numeric", month: "short" }) : "";
};

/** "Waiting to join · code works until 28 Dec", or that the code ran out. */
export function invitedStatus(p: Invited): { words: string; over: boolean } {
  const until = day(p.expires_at);
  if (p.status === "expired") return { over: true, words: until ? `Code ran out on ${until}` : "Code ran out" };
  return { over: false, words: until ? `Waiting to join · code works until ${until}` : "Waiting to join" };
}

/** "2 waiting to join · 1 code ran out" */
export function invitedCounts(rows: Invited[]): string {
  const over = rows.filter((p) => p.status === "expired").length;
  const waiting = rows.length - over;
  return [waiting && `${waiting} waiting to join`, over && `${over} ${over === 1 ? "code" : "codes"} ran out`].filter(Boolean).join(" · ");
}
