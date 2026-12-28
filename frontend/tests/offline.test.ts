import assert from 'node:assert/strict';
import { registerHooks } from 'node:module';
import { after, beforeEach, mock, test } from 'node:test';

const g: any = globalThis;
g.box = new Map<string, string>(); g.app = [];
const fake: Record<string, string> = {
  'react-native': "export const Platform={OS:'android'};export const AppState={addEventListener:(_,f)=>{globalThis.app.push(f)}}",
  'expo-secure-store': "const b=globalThis.box;export const WHEN_UNLOCKED_THIS_DEVICE_ONLY=1;export const getItemAsync=async k=>b.get(k)??null;export const setItemAsync=async(k,v)=>{b.set(k,v)};export const deleteItemAsync=async k=>{b.delete(k)}",
};
registerHooks({ resolve: (spec, ctx, next) => fake[spec] ? { url: `data:text/javascript,${encodeURIComponent(fake[spec])}`, shortCircuit: true } : next(spec === './cache' ? './cache.ts' : spec, ctx) });
const cache = await import('../src/api/cache.ts');
const { forgetOffline, keepOffline, savedUser } = await import('../src/api/offline.ts');

let up = true, calls = 0, refuse = 0, text = '';
const server = async (config: any) => {
  if (!up) throw Object.assign(new Error('Network Error'), { isAxiosError: true });
  if (refuse) throw Object.assign(new Error('no'), { isAxiosError: true, response: { status: refuse } });
  calls += 1;
  return { data: text || JSON.stringify({ n: calls }), status: 200, statusText: 'OK', headers: {}, config, request: {} } as any;
};
const adapter = cache.withApiCache(server as any);
const send = (method: string, url: string) => adapter({ method, baseURL: 'https://x/api', url, headers: {} } as any);
const get = async (url: string) => JSON.parse((await send('get', url)).data as string).n;
const wait = (ms = 20) => new Promise((r) => setTimeout(r, ms));
const background = async () => { g.app.forEach((f: any) => f('background')); await wait(); };
after(async () => { up = true; refuse = 0; await get('/reset'); await wait(5); });      // stops asking the server
beforeEach(async () => { up = true; refuse = 0; calls = 0; text = ''; await get('/reset'); await wait(5); await forgetOffline(); calls = 0; });

test('without internet a screen shows its last answer, also after a change and after pulling down', async () => {
  assert.equal(await get('/trials'), 1);
  await send('post', '/x');
  up = false;
  assert.equal(await get('/trials'), 1);
  cache.bypassApiCache(50);
  assert.equal(await get('/trials'), 1);
  await assert.rejects(send('post', '/x'));
  assert.equal(await get('/trials'), 1);
  await assert.rejects(get('/never-opened'));
  await wait(60);
});

test('a page that was never loaded says so, and it still counts as no connection', async () => {
  up = false; cache.setInternet(false);
  const said = (e: any) => e.response.data.detail;
  await assert.rejects(get('/first'), (e) => said(e) === 'This page is not loaded yet. Connect to the internet to see it.' && cache.unreachable(e));
  cache.setInternet(true);
  await assert.rejects(get('/first'), (e) => /MyTrialBoard cannot be reached/.test(said(e)));
  await assert.rejects(send('post', '/x'), (e: any) => !e.response);      // a save has its own words
});

test('a save our server refused in its own words is not "no internet"', () => {
  const failed = (method: string, data: unknown) => cache.unreachable({ isAxiosError: true, config: { method }, response: { status: 502, data } });
  assert.equal(failed('post', { detail: 'The patient invitation email could not be delivered.' }), false);
  assert.equal(failed('post', '<html>Bad Gateway</html>'), true);        // the host's own page: the server is down
  assert.equal(failed('get', { detail: 'x' }), true);                    // a page then shows its last answer
});

test('a refusal by the server is never hidden behind an old answer', async () => {
  await get('/trials'); await send('post', '/x'); refuse = 403;
  await assert.rejects(get('/trials'));
  refuse = 503;
  assert.equal(await get('/trials'), 1);
});

test('when the internet is back the screens are told once and read new answers', async () => {
  let told = 0; const stop = cache.onReconnect(() => { told += 1; });
  await get('/trials'); await send('post', '/x'); up = false; await get('/trials'); up = true;
  await get('/other'); await wait();
  assert.equal(told, 1);
  assert.ok(await get('/trials') > 1);
  stop();
});

test('the server is asked by itself until it answers', async () => {
  mock.timers.enable({ apis: ['setInterval'] });
  let told = 0; const stop = cache.onReconnect(() => { told += 1; });
  cache.setProbe(async () => up);
  up = false; await assert.rejects(get('/a'));
  mock.timers.tick(5000); await wait(); assert.equal(told, 0);
  up = true; mock.timers.tick(5000); await wait(); assert.equal(told, 1);
  mock.timers.tick(20000); await wait(); assert.equal(told, 1);
  stop(); mock.timers.reset();
});

test('a new start of the app without internet opens the last screens; sign-out deletes them', async () => {
  keepOffline({ id: 'u1' }); text = JSON.stringify({ n: 7, name: 'x'.repeat(120_000) });
  await get('/patients'); await background();
  assert.ok(g.box.size > 3);
  // A new start: the same storage, new modules.
  const again: any = await import('../src/api/offline.ts?again' as string);
  cache.clearApiCache(); up = false;
  await assert.rejects(get('/patients'));
  assert.deepEqual(await again.savedUser(), { id: 'u1' });
  assert.equal(await get('/patients'), 7);
  await again.forgetOffline();
  assert.equal(g.box.size, 0);
  await assert.rejects(get('/patients'));
  assert.equal(await savedUser(), null);
});

test('another person never gets them, and nothing is saved after sign-out', async () => {
  keepOffline({ id: 'u1' }); await get('/patients');
  const saving = background(); const out = forgetOffline(); await saving; await out;
  assert.equal(g.box.size, 0);
  await background();
  assert.equal(g.box.size, 0);
});

test('chat and unread numbers are always live, and show the last answer without internet', async () => {
  for (const url of ['/conversations', '/conversations/c1/messages', '/notifications/unread-count', '/auth/me']) {
    const a = await get(url), b = await get(url);
    assert.equal(b, a + 1, url);
    up = false; assert.equal(await get(url), b, url);
    await assert.rejects(adapter({ method: 'get', baseURL: 'https://x/api', url, headers: {}, lastKept: false } as any), url);
    up = true;
  }
  await get('/conversations/c1/invite-link'); await get('/admin/emergency/requests/1'); up = false;
  await assert.rejects(get('/conversations/c1/invite-link'));                       // a secret link is not kept
  await assert.rejects(get('/admin/emergency/requests/1'));
});

test('the next day without internet a schedule still opens, the newest of that patient only', async () => {
  const day = (p: string, asOf: string) => adapter({ method: 'get', baseURL: 'https://x/api', url: `/patients/${p}/brief`, params: { asOf }, headers: {} } as any).then((r) => JSON.parse(r.data as string).n);
  await day('p1', '2026-12-21'); await wait(3); const newest = await day('p1', '2026-12-22');
  up = false;
  assert.equal(await day('p1', '2026-12-23'), newest);
  await assert.rejects(day('p2', '2026-12-23'));
});
