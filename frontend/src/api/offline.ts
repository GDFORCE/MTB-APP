// The last answers of the server, kept for opening the app without internet (used by ./cache.ts).
//
// They name patients, so they are kept only in the phone's secure storage, which encrypts them with a key that never
// leaves the phone. They are written when the app goes to the background, read at the next start, dropped after a week,
// and deleted on sign-in, sign-out and an ended session. Browsers keep nothing.
import { AppState, Platform } from 'react-native';
import * as SecureStore from 'expo-secure-store';
import { clearApiCache, restoreEntries, savedEntries, type SavedEntry } from './cache';

type Person = { id: string };
type Saved = { at: number; user: Person; entries: SavedEntry[] };
const KEEP_MS = 7 * 24 * 3600_000;
const on = Platform.OS !== 'web';
// One secure value may be long on Android; the iPhone's are kept near 2 KB, so there is room for less.
const [PIECE, ROOM] = Platform.OS === 'ios' ? [2_000, 200_000] : [50_000, 800_000];
const PIECES = Math.ceil((ROOM * 1.5) / PIECE);           // JSON adds escapes to the answers' own length
const HEAD = 'offline_screens';
const OPTIONS: SecureStore.SecureStoreOptions = { keychainService: 'mtb-offline', keychainAccessible: SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY };

let owner: Person | null = null;
let reading: Promise<Saved | null> | null = null;
let turn = 0;                                             // goes up when the answers are forgotten: a save under way stops
let work: Promise<void> = Promise.resolve();              // saves and deletes, one after another

function read(): Promise<Saved | null> {
  reading ??= (async () => {
    if (!on) return null;
    try {
      const count = Number(await SecureStore.getItemAsync(HEAD, OPTIONS)) || 0;
      if (!count) return null;
      const pieces = await Promise.all(Array.from({ length: count }, (_, i) => SecureStore.getItemAsync(`${HEAD}_${i}`, OPTIONS)));
      const saved: Saved = JSON.parse(pieces.join(''));
      return Date.now() - saved.at < KEEP_MS ? saved : null;
    } catch { return null; }                               // unreadable: as if nothing was kept
  })();
  return reading;
}

/** The person signed in on this phone at the last use, with their last answers ready; null when there is none. */
export async function savedUser(): Promise<any | null> {
  const at = turn, saved = await read();
  if (!saved || at !== turn) return null;
  restoreEntries(saved.entries);
  owner = saved.user;
  return saved.user;
}

/** From now on this person's answers are kept; the earlier ones are read in, for screens not opened today. */
export function keepOffline(user: Person) {
  owner = user;
  const at = turn;
  void read().then((saved) => { if (saved?.user.id === user.id && at === turn) restoreEntries(saved.entries); });
}

async function save(at: number) {
  if (!owner || at !== turn) return;
  try {
    const entries = savedEntries(ROOM / 2, ROOM);
    if (!entries.length) return;
    const text = JSON.stringify({ at: Date.now(), user: owner, entries } satisfies Saved);
    const count = Math.ceil(text.length / PIECE);
    if (count > PIECES) return;
    // The count goes first and comes back last, so a save cut short leaves nothing instead of a mix.
    await SecureStore.deleteItemAsync(HEAD, OPTIONS);
    for (let i = 0; i < count; i += 1) {
      if (at !== turn) return;
      await SecureStore.setItemAsync(`${HEAD}_${i}`, text.slice(i * PIECE, (i + 1) * PIECE), OPTIONS);
    }
    if (at === turn) await SecureStore.setItemAsync(HEAD, String(count), OPTIONS);
  } catch { /* nothing is kept until the next time */ }
}

/** Forget every kept answer, in memory and on the phone. */
export async function forgetOffline() {
  turn += 1;
  owner = null;
  reading = Promise.resolve(null);
  clearApiCache();
  if (!on) return;
  work = work.then(async () => {
    await SecureStore.deleteItemAsync(HEAD, OPTIONS).catch(() => undefined);
    await Promise.all(Array.from({ length: PIECES }, (_, i) => SecureStore.deleteItemAsync(`${HEAD}_${i}`, OPTIONS).catch(() => undefined)));
  });
  await work;
}

if (on) AppState.addEventListener('change', (state) => { if (state === 'background') { const at = turn; work = work.then(() => save(at)); } });
