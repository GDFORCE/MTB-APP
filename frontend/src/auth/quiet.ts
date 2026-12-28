// "Are you still there?" (owner, 2026-12-28): staff are signed out after 15 minutes without a touch, a key or a scroll.
// Only the counting is here, without React Native: tests/quiet.test.ts. The question itself is StillThere.tsx.
export const QUIET_MS = 15 * 60_000;
export const ANSWER_MS = 20_000;

export type Quiet = { state: "working" } | { state: "asking"; seconds: number } | { state: "over" };

export function quiet(last: number, now: number): Quiet {
  const left = last + QUIET_MS + ANSWER_MS - now;
  if (left <= 0) return { state: "over" };
  return left <= ANSWER_MS ? { state: "asking", seconds: Math.ceil(left / 1000) } : { state: "working" };
}

/** On a phone the time runs only while the app is on the screen: the time away is added to the last touch. */
export const afterAway = (last: number, away: number, back: number) => last + Math.max(0, back - Math.max(away, last));

// What must not be cut off: a file being sent, a protocol being read on the open page, a voice message being recorded.
let busy = 0;
export const isBusy = () => busy > 0;
/** Returns the way to end it; ending it twice counts once. */
export function hold(): () => void {
  let open = true;
  busy += 1;
  return () => { if (open) { open = false; busy -= 1; } };
}

// After the sign-out: why, and the page to come back to, for the same person only.
let left: { userId: string; page: string } | null = null;
let note = false;
export function leftQuietly(userId: string, page: string) { left = { userId, page }; note = true; }
export const signedOutQuietly = () => note;
/** The fingerprint was not given at the start: straight to the sign-in page. */
let password = false;
export const askForPassword = () => { password = true; };
/** The person pressed Sign out: the sign-in page comes next, and after it Home, not the page they left. */
let chosen = false;
export const leftByChoice = () => { chosen = true; };
export const passwordAsked = () => password || note || chosen;
export function pageLeft(userId: string): string {
  const page = left?.userId === userId ? left.page : "";
  left = null; note = false; password = false; chosen = false;
  return page;
}
