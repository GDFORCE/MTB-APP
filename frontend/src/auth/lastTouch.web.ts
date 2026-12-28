// When the app was last used in this browser: all its tabs count together, and it goes on while the browser is closed.
const KEY = "mtb_last_touch", LEFT = "mtb_left_quietly";
let mine = 0;

const read = () => { try { return Number(window.localStorage.getItem(KEY)) || 0; } catch { return 0; } };

export function touched(at = Date.now()) {
  if (at > mine && at - mine < 1000) return;      // every key and every bit of scrolling comes here
  mine = at;
  try { window.localStorage.setItem(KEY, String(at)); } catch { /* this tab alone counts */ }
}
export function lastTouch(): number {
  const saved = read();
  if (!saved && !mine) touched();
  return saved || mine;
}
/** Tells the other tabs that this one signed out. */
export function sayLeft() { try { window.localStorage.setItem(LEFT, String(Date.now())); } catch { /* they count for themselves */ } }
export function onOtherTab(fn: () => void) {
  const heard = (e: StorageEvent) => { if (e.key === LEFT && e.newValue) fn(); };
  window.addEventListener("storage", heard);
  return () => window.removeEventListener("storage", heard);
}
