export type Device = { id: string; name: string; place: string; first_at: string | null; last_at: string; here: boolean; signed_in: boolean; notices: boolean; new: boolean };

const day = (d: Date) => new Date(d.getFullYear(), d.getMonth(), d.getDate()).getTime();
function when(iso: string, now: Date): string {
  const at = new Date(iso);
  const time = at.toLocaleTimeString("en-US", { hour: "numeric", minute: "2-digit" }).replace(/\s/g, " ").toLowerCase();
  const days = Math.round((day(now) - day(at)) / 86_400_000);
  return days <= 0 ? `today, ${time}` : days === 1 ? `yesterday, ${time}` : at.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" });
}

/** "Hyderabad · today, 9:12 am". The place is there only when the server knows it. */
export function deviceLine(d: Device, now = new Date()): string {
  const used = d.here ? "now" : !d.signed_in ? "signed out, still gets your notices" : d.new && d.first_at ? `first used ${when(d.first_at, now)}` : `last used ${when(d.last_at, now)}`;
  return [d.here ? d.name : "", d.place, used].filter(Boolean).join(" · ");
}
