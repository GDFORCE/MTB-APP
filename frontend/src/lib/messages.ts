// The app's short messages ("Settings saved.", "Couldn't load the newest list."): one at a time, drawn at the top by
// src/components/MessageLayer.tsx. Any code may call `say`; no screen draws a message of its own.

/** done: it worked. later: something was not loaded. refused: what was asked for did not happen. */
export type Tone = "done" | "later" | "refused";
export type Message = { id: number; text: string; detail?: string; tone: Tone; key?: string; again?: () => void; at: number };
export type SayOptions = {
  tone?: Tone;
  /** A second, smaller line. */
  detail?: string;
  /** Shows "Try again". Only where it does something. */
  again?: () => void;
  /** The problem it is about, so that `solved(key)` takes the message away. */
  key?: string;
};

export const DONE_MS = 3000;
/** A message said together with going to another page is still shown there. */
const JUST_SAID_MS = 1200;

let message: Message | null = null, count = 0;
let timer: ReturnType<typeof setTimeout> | undefined;
const listeners = new Set<() => void>();
const show = (next: Message | null) => {
  if (timer) { clearTimeout(timer); timer = undefined; }
  message = next;
  listeners.forEach((fn) => fn());
};

/** Where the message starts: just under the page's header, or at the very top once the header is scrolled away. */
export const placeOf = (headerEnd: number | null, safeTop: number) => Math.max(safeTop + 8, headerEnd === null ? 0 : headerEnd + 10);

export const currentMessage = () => message;
export const onMessage = (fn: () => void) => { listeners.add(fn); return () => { listeners.delete(fn); }; };

export function say(text: string, { tone = "done", detail, again, key }: SayOptions = {}): void {
  if (!text) return;
  const id = count += 1;
  show({ id, text, detail, tone, key, again, at: Date.now() });
  // A success leaves by itself. A failure stays until it is closed, solved or tried again.
  if (tone === "done") timer = setTimeout(() => { if (message?.id === id) show(null); }, DONE_MS + (detail ? 1000 : 0));
}
export const refused = (text: string, options: Omit<SayOptions, "tone"> = {}) => say(text, { ...options, tone: "refused" });
export const notLoaded = (text: string, options: Omit<SayOptions, "tone"> = {}) => say(text, { ...options, tone: "later" });

export const closeMessage = () => { if (message) show(null); };
/** What the message was about works again. */
export const solved = (key: string) => { if (message?.key === key) show(null); };
export const tryAgain = () => { const again = message?.again; closeMessage(); again?.(); };
/** Another page is open: a failure of the page before it says nothing there. */
export const pageChanged = () => { if (message && message.tone !== "done" && Date.now() - message.at > JUST_SAID_MS) show(null); };
