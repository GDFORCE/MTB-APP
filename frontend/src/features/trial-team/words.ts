// The trial team: who of one's own organization works on a trial. The words and the rules of the lists.
// No React here, so it is tested on its own (tests/trial-team.test.ts).

/** working: on the team. looking: was given the trial only to look at, before 2026-12-28. invited: has not joined yet.
 * waiting: a PI or coordinator asked the administrator to invite this person. */
export type TeamState = "working" | "looking" | "invited" | "waiting";
export type TeamMember = {
  id: string; name: string; role: string; organization?: string; designation?: string; email?: string; phone?: string;
  state?: TeamState; hospital?: string; can_remove?: boolean;
  invitation_id?: string; request_id?: string;
  /** May send again or cancel the invitation, or take the request back. */
  can_manage?: boolean;
  /** The administrator, who answers the request. */
  can_answer?: boolean;
  /** Why the invitation could not be sent. */
  problem?: string;
};
export type Candidate = { id: string; name: string; role: string; hospitals: string[]; invited: boolean };
export type Candidates = {
  organization: string; smo: boolean; people: Candidate[]; hospitals: string[];
  /** The organization has no PI and no coordinator at all. */
  nobody_works_here: boolean;
  /** send: the caller is the administrator. ask: the administrator is asked. none: there is no administrator. */
  invite: "send" | "ask" | "none"; administrator: string;
};

export const roleWord = (role: string) => ({ pi: "Principal Investigator", crc: "Study Coordinator", cro: "CRO", smo: "Office staff", site: "Office staff" }[role] || "Sponsor");
export const roleShort = (role: string) => ({ pi: "PI", crc: "CRC", cro: "CRO", smo: "SMO", site: "Site" }[role] || "Sponsor");

/** Under a name in the sheet: "Study Coordinator · North Clinic · invited, not joined yet". */
export const underName = (person: Candidate) =>
  [roleWord(person.role), person.hospitals.join(", "), person.invited ? "invited, not joined yet" : ""].filter(Boolean).join(" · ");

export const atHospital = (people: Candidate[], hospital: string) =>
  hospital ? people.filter((person) => person.hospitals.includes(hospital)) : people;

export const addButton = (count: number) => count ? `Add ${count} ${count === 1 ? "person" : "people"}` : "Add";

export function addedText(names: string[], trial: string): string {
  if (!names.length) return "They are on the team already.";
  const all = names.length < 3 ? names.join(" and ") : `${names.length} people`;
  return `${all} ${names.length === 1 ? "was" : "were"} added to ${trial}.`;
}

/** What the server gets: the people who work here, and the invitations of those who have not joined yet. */
export const chosenBody = (people: Candidate[], ids: string[]) => ({
  people: people.filter((p) => !p.invited && ids.includes(p.id)).map((p) => p.id),
  invitations: people.filter((p) => p.invited && ids.includes(p.id)).map((p) => p.id),
});

/** The line under a person who does not work on the trial yet; "" for everybody else. */
export function stateLine(member: TeamMember): string {
  if (member.state === "invited") return `${roleWord(member.role)} · not joined yet`;
  if (member.state === "waiting") return `${roleWord(member.role)} · the administrator was asked`;
  return "";
}
export const PILL: Partial<Record<TeamState, string>> = { looking: "Only looking", invited: "Invited", waiting: "Waiting" };

export const NOBODY = "Nobody at your hospital can open this trial yet.";

const labelOf = (trial: { protocol_id?: string; title?: string }) => trial.protocol_id || trial.title || "a trial";
const joined = (parts: string[]) => parts.length < 2 ? parts.join("") : `${parts.slice(0, -1).join(", ")} and ${parts[parts.length - 1]}`;
type Asked = {
  role: string; site?: string; trials: { protocol_id?: string; title?: string }[]; asked_by_name: string;
  status: string; answered_by_name?: string; reason?: string;
};
/** "Study Coordinator, for SC-101 · North Clinic". */
export const requestUnder = (ask: Asked) =>
  `${roleWord(ask.role)}, for ${joined(ask.trials.map(labelOf))}${ask.site ? ` · ${ask.site}` : ""}`;
/** What became of a request, for whoever cannot answer it (any more). */
export function requestState(ask: Asked): string {
  const by = ask.answered_by_name || "The administrator";
  if (ask.status === "sent") return `${by} sent the invitation.`;
  if (ask.status === "declined") return `${by} said no${ask.reason ? `: ${ask.reason}` : "."}`;
  if (ask.status === "cancelled") return `${ask.asked_by_name} took this request back.`;
  return "Waiting for the administrator's answer.";
}

/** The line on the sign-up form: "You will work on SC-101, Sugar Care Study". */
export const workOn = (trials: { protocol_id?: string; title?: string }[] = []) =>
  trials.length ? `You will work on ${joined(trials.map((t) => [t.protocol_id, t.title].filter(Boolean).join(", ")))}` : "";
export const workAt = (hospitals: string[] = []) => hospitals.length ? `You will work at ${joined(hospitals)}` : "";
