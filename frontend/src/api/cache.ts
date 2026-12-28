// App-wide memory of server answers ("stale-while-revalidate").
//
// Every GET made through `api` goes through here, so all screens benefit
// without changing them:
//   - the same request again within FRESH_MS is answered from memory, with no
//     network call (moving between screens no longer reloads everything);
//   - within STALE_MS the saved answer is shown at once and a fresh copy is
//     fetched in the background for the next time;
//   - older than that, or never fetched, it goes to the server as before.
// After any change sent to the server (POST/PUT/PATCH/DELETE) every screen is
// read again. Pull-to-refresh skips the memory (see bypassApiCache). Without
// internet a screen shows its last answer, up to a week old, with a small sign
// in the header (OfflineSign.tsx), and is read again when the internet is back
// (onReconnect). offline.ts keeps those answers,
// encrypted, for the next start of the app; sign-in and sign-out clear them.
import axios from 'axios';
import type { AxiosAdapter, AxiosResponse, InternalAxiosRequestConfig } from 'axios';

const FRESH_MS = 15_000;
const STALE_MS = 10 * 60_000;
const MAX_ENTRIES = 300;
const OFFLINE_MS = 7 * 24 * 3600_000;
const EXPIRED = -1;

// Always live: sign-in routes, things polled on a timer, and chat.
const ALWAYS_LIVE = [
  /\/pages\/\d+$/,        // pictures of protocol pages: too large to keep
  /\/auth\//,
  /\/admin\/emergency\//,
  /\/remote-audit\/documents\//,
  /\/conversations/,
  /\/messaging\//,
  /\/notifications\/unread-count/,
  /\/ws(\?|$)/,
  /\/trials\/[^/]+\/groups/,   // the treatment groups of a blinded trial never stay on a phone
];

// Read from the server every time, like the ones above, but their last answer is kept for when there is no internet.
const LIVE_KEPT = [/\/auth\/me$/, /\/conversations(\/[^/]+(\/(messages|files))?)?$/, /\/messaging\//, /\/notifications\/unread-count/];

type Snapshot = Pick<AxiosResponse, 'data' | 'status' | 'statusText' | 'headers'>;
/** `at`: when it stops being fresh is counted from here (EXPIRED = only for use without internet); `seen`: when it was read. */
type Entry = { at: number; seen: number; snap: Snapshot };
export type SavedEntry = [key: string, seen: number, snap: Pick<Snapshot, 'data' | 'status'>];

const store = new Map<string, Entry>();
const inflight = new Map<string, Promise<Snapshot>>();
let generation = 0;
let cleared = 0;                                          // goes up at sign-in and sign-out only
let bypassUntil = 0;

/** Forget every saved answer (sign-in, sign-out, after a change). */
export function clearApiCache() {
  store.clear();
  cleared += 1;
  inflight.clear();
  generation += 1;
}

/** Read everything from the server again; the old answers stay only for when there is no internet. */
export function expireApiCache() {
  store.forEach((entry) => { entry.at = EXPIRED; });
  inflight.clear();
  generation += 1;
}

/** The answers worth keeping for the next start: the newest first, within a size the phone writes quickly. */
export function savedEntries(maxEach = 400_000, maxAll = 2_000_000): SavedEntry[] {
  let room = maxAll;
  return [...store.entries()].sort((a, b) => b[1].seen - a[1].seen).flatMap(([key, { seen, snap }]) => {
    const size = typeof snap.data === 'string' ? snap.data.length : Infinity;
    if (size > maxEach || size > room) return [];
    room -= size;
    return [[key, seen, { data: snap.data, status: snap.status }] as SavedEntry];
  });
}

/** Answers from an earlier start: only for use without internet, and never over a newer one. */
export function restoreEntries(entries: SavedEntry[]) {
  for (const [key, seen, snap] of entries) {
    if (!store.has(key) && store.size < MAX_ENTRIES) store.set(key, { at: EXPIRED, seen, snap: { ...snap, statusText: '', headers: {} } });
  }
}

// ── Is the server reachable? ────────────────────────────────────────────────
let offline = false;
let probe: (() => Promise<boolean>) | null = null;
let timer: ReturnType<typeof setInterval> | null = null;
const listeners = new Set<() => void>();

/** Called when the server answers again after requests failed. Returns the way to stop. */
export function onReconnect(fn: () => void) {
  listeners.add(fn);
  return () => { listeners.delete(fn); };
}
/** Whether to show the "no internet" sign: a request got no answer, and neither did a question to the server after it. */
let shown = false;
const watchers = new Set<() => void>();
export const isOffline = () => shown;
export function onOfflineChange(fn: () => void) {
  watchers.add(fn);
  return () => { watchers.delete(fn); };
}
function show(next: boolean) {
  if (shown === next) return;
  shown = next;
  [...watchers].forEach((fn) => fn());
}
/** Whether the phone itself has internet (NetInfo): without it the words are about the internet, else about MyTrialBoard. */
let internet = true;
export const hasInternet = () => internet;
export function setInternet(next: boolean) {
  if (internet === next) return;
  internet = next;
  [...watchers].forEach((fn) => fn());
}
/** What a page says that was never loaded on this phone, so there is nothing old to show. */
export const notLoadedYet = () => internet ? 'This page is not loaded yet. MyTrialBoard cannot be reached right now.'
  : 'This page is not loaded yet. Connect to the internet to see it.';

/** Asks now, for "Try again" and when the phone says that its connection changed. */
export async function askServer(): Promise<boolean> {
  const ok = await (probe ? probe().catch(() => false) : Promise.resolve(!offline));
  if (ok) reached(); else { lost(); show(true); }
  return ok;
}

/** Called after a change was sent to the server, with its address. */
const writers = new Set<(url: string) => void>();
export function onWrite(fn: (url: string) => void) {
  writers.add(fn);
  return () => { writers.delete(fn); };
}

/** How to ask whether the server answers; asked every 5 seconds while it does not. */
export function setProbe(fn: () => Promise<boolean>) { probe = fn; }

/** No answer at all, or the host saying the server is down: not a refusal of this request. */
export function unreachable(error: any): boolean {
  if (axios.isCancel(error)) return false;
  // Our own server said in words why a save failed (502 "The email could not be delivered"): it was reached.
  if (typeof error?.response?.data?.detail === "string" && !/^get$/i.test(error.config?.method || "get")) return false;
  return !error?.response?.status ? !!(error?.isAxiosError || error?.request || error?.code) : [502, 503, 504].includes(error.response.status);
}
function reached() {
  if (!offline) return;
  offline = false;
  show(false);
  if (timer) clearInterval(timer);
  timer = null;
  expireApiCache();
  [...listeners].forEach((fn) => fn());
}
/** What the person may see has changed: every open screen reads again from the server. */
export function readAgain() {
  expireApiCache();
  [...listeners].forEach((fn) => fn());
}
function lost() {
  offline = true;
  if (timer || !probe) return;
  const noAnswer = () => { if (offline) show(true); };
  // One request without an answer can be that request's own trouble, so the sign waits for the server's own answer.
  void probe().then((ok) => { if (!ok) noAnswer(); }).catch(noAnswer);
  timer = setInterval(() => { void probe?.().then((ok) => { if (ok) reached(); else noAnswer(); }).catch(noAnswer); }, 5000);
}

/** Make the next requests go to the server (used by pull-to-refresh). */
export function bypassApiCache(ms = 4000) {
  bypassUntil = Date.now() + ms;
}

function cacheable(config: InternalAxiosRequestConfig) {
  if ((config.method || 'get').toLowerCase() !== 'get') return false;
  if (config.responseType && config.responseType !== 'json') return false;
  const url = config.url || '';
  return !ALWAYS_LIVE.some((re) => re.test(url));
}
const keptLive = (config: InternalAxiosRequestConfig) => (config.method || 'get').toLowerCase() === 'get'
  && (!config.responseType || config.responseType === 'json') && LIVE_KEPT.some((re) => re.test(config.url || ''));

/** The same request on another day: a schedule is asked for as of today, so tomorrow without internet its address differs. */
const anyDay = (key: string) => key.replace(/([?&])asOf=[^&]*/, '$1').replace(/(\/doses\?).*$/, '$1');
function lastAnswer(key: string): Entry | undefined {
  const exact = store.get(key), same = anyDay(key);
  if (exact || same === key) return exact;
  let best: Entry | undefined;
  store.forEach((entry, other) => { if (anyDay(other) === same && (!best || entry.seen > best.seen)) best = entry; });
  return best;
}

function snapshot(res: AxiosResponse): Snapshot {
  return { data: res.data, status: res.status, statusText: res.statusText, headers: res.headers };
}

// Each caller gets its own response object; the data is copied when it is not
// still the raw text, so one screen changing its copy never changes another's.
function replay(snap: Snapshot, config: InternalAxiosRequestConfig): AxiosResponse {
  const data = typeof snap.data === 'string' || snap.data == null ? snap.data : JSON.parse(JSON.stringify(snap.data));
  return { ...snap, data, config, request: {} } as AxiosResponse;
}

function remember(key: string, snap: Snapshot) {
  store.delete(key);
  store.set(key, { at: Date.now(), seen: Date.now(), snap });
  while (store.size > MAX_ENTRIES) {
    const oldest = store.keys().next().value;
    if (oldest === undefined) break;
    store.delete(oldest);
  }
}

function fetchAndRemember(key: string, config: InternalAxiosRequestConfig, base: AxiosAdapter): Promise<Snapshot> {
  const existing = inflight.get(key);
  if (existing) return existing;
  const gen = generation;
  const p = base(config)
    .then((res) => {
      const snap = snapshot(res);
      // A change sent meanwhile makes this answer possibly out of date: don't keep it.
      if (gen === generation && res.status >= 200 && res.status < 300) remember(key, snap);
      return snap;
    })
    .finally(() => { if (inflight.get(key) === p) inflight.delete(key); });
  inflight.set(key, p);
  return p;
}

export function withApiCache(server: AxiosAdapter): AxiosAdapter {
  const base: AxiosAdapter = async (config) => {
    try {
      const res = await server(config);
      // After this answer is kept, so it is the one thing not read twice.
      if (offline) setTimeout(reached, 0);
      return res;
    } catch (error) {
      if (unreachable(error)) lost(); else if ((error as any)?.response && offline) setTimeout(reached, 0);
      throw error;
    }
  };
  return async (config) => {
    const method = (config.method || 'get').toLowerCase();
    if (method !== 'get') {
      try {
        const res = await base(config);
        setTimeout(() => writers.forEach((fn) => fn(config.url || '')), 0);
        return res;
      } finally {
        expireApiCache();
      }
    }
    // `lastKept: false`: the screen already shows something newer than the last answer kept here.
    const orLast = (key: string, error: unknown) => {
      const old = (config as any).lastKept === false ? undefined : lastAnswer(key);
      if (old && unreachable(error) && Date.now() - old.seen < OFFLINE_MS) return replay(old.snap, config);
      // Screens show what the server said, else words of their own: this is what they show for a page never loaded.
      if (!old && !/lookup|check-/.test(key) && unreachable(error) && !(error as any).response) {
        (error as any).response = { status: 0, data: { detail: notLoadedYet() }, headers: {} };
      }
      throw error;
    };
    const key = axios.getUri(config);
    if (!cacheable(config)) {
      if (!keptLive(config)) return base(config);
      const gen = cleared;
      try {
        const res = await base(config);
        if (gen === cleared && res.status >= 200 && res.status < 300) { remember(key, snapshot(res)); store.get(key)!.at = EXPIRED; }
        return res;
      } catch (error) { return orLast(key, error); }
    }
    const now = Date.now();
    const hit = store.get(key);
    if (hit && hit.at !== EXPIRED && now >= bypassUntil && (config as any).cache !== false) {
      const age = now - hit.at;
      if (age < FRESH_MS) return replay(hit.snap, config);
      if (age < STALE_MS) {
        fetchAndRemember(key, config, base).catch(() => { /* keep the saved answer */ });
        return replay(hit.snap, config);
      }
    }
    try {
      return replay(await fetchAndRemember(key, config, base), config);
    } catch (error) { return orLast(key, error); }
  };
}
