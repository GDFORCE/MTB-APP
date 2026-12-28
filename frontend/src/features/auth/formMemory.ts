// What the sign-up screens hand to each other, kept in memory only: on the web, route parameters are shown in the
// address bar and stay in the browser history. A reload forgets all of it.

export type HeldInvite = {
  token: string; org?: string; role: string; full_name?: string; designation?: string; phone?: string;
  dob?: string; gender?: string; language?: string; email?: string;
  /** The patient, when the invited person is their parent, guardian or helper. */
  for_name?: string;
  /** The trials this person will work on, and in an SMO the hospitals. */
  trials?: { protocol_id?: string; title?: string }[]; hospitals?: string[];
};
let invite: HeldInvite | null = null;
export const holdInvite = (value: HeldInvite | null) => { invite = value; };
export const heldInvite = () => invite;

// The half-filled form of each kind of organization.
const kept = new Map<string, unknown>();
export const keep = (key: string, value: unknown) => { kept.set(key, value); };
export const keptValue = <T,>(key: string) => kept.get(key) as T | undefined;

/** The account exists now: nothing typed for it is needed any more. */
export function forgetSignUp() { kept.clear(); invite = null; }
