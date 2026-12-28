// Signing out must reach the server: it ends the session there and stops the phone's notices. Without internet the sign-out
// is kept on the phone and sent when the server answers again. No React Native here: tests/sign-outs.test.ts.
export type SignOut = { refresh_token: string; push_token?: string };
type Store = { get: (key: string) => Promise<string | null>; set: (key: string, value: string) => Promise<unknown>; del: (key: string) => Promise<unknown> };

const KEY = "waiting_sign_outs";
const KEEP = 5;      // the phone's secure storage holds about 2 KB under one name

/** `send` rejects when the server could not be reached; `lost` tells such an error from a refusal, which is final. */
export function signOuts(store: Store, send: (body: SignOut) => Promise<unknown>, lost: (error: unknown) => boolean) {
  const read = async (): Promise<SignOut[]> => {
    try { const rows = JSON.parse((await store.get(KEY)) || "[]"); return Array.isArray(rows) ? rows : []; } catch { return []; }
  };
  const write = (rows: SignOut[]) => rows.length ? store.set(KEY, JSON.stringify(rows.slice(-KEEP))) : store.del(KEY);
  let turn: Promise<unknown> = Promise.resolve();
  const inTurn = (work: () => Promise<void>): Promise<void> => {
    const next = turn.then(work, work).catch(() => undefined);
    turn = next;
    return next;
  };
  const sendWaiting = async () => {
    const rows = await read();
    if (!rows.length) return;
    const left: SignOut[] = [];
    for (const row of rows) {
      try { if (left.length) left.push(row); else await send(row); }
      catch (error) { if (lost(error)) left.push(row); }
    }
    if (left.length !== rows.length) await write(left);
  };
  return {
    /** Ends this session on the server, now or as soon as it answers. Never throws. */
    end: (row: SignOut) => inTurn(async () => { await write([...await read(), row]); await sendWaiting(); }),
    /** Sends the sign-outs that are still waiting. Never throws. */
    flush: () => inTurn(sendWaiting),
  };
}
