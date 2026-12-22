import { test, beforeEach } from 'node:test';
import assert from 'node:assert/strict';
import { withApiCache, clearApiCache, bypassApiCache } from '../src/api/cache.ts';

// A fake server: counts calls per URL and answers with the call number.
let calls: Record<string, number> = {};
const server = async (config: any) => {
  const key = `${config.method}:${config.url}`;
  calls[key] = (calls[key] || 0) + 1;
  return { data: JSON.stringify({ n: calls[key] }), status: 200, statusText: 'OK', headers: {}, config, request: {} } as any;
};
const adapter = withApiCache(server as any);
const get = (url: string, extra: any = {}) => adapter({ method: 'get', baseURL: 'https://x/api', url, headers: {}, ...extra } as any);
const n = (res: any) => JSON.parse(res.data).n;

beforeEach(() => { calls = {}; clearApiCache(); });

test('the same request again is answered from memory', async () => {
  assert.equal(n(await get('/trials')), 1);
  assert.equal(n(await get('/trials')), 1);
  assert.equal(calls['get:/trials'], 1);
});

test('different query parameters are kept apart', async () => {
  await get('/trials', { params: { page: 1 } });
  await get('/trials', { params: { page: 2 } });
  assert.equal(calls['get:/trials'], 2);
});

test('a change sent to the server forgets saved answers', async () => {
  await get('/trials');
  await adapter({ method: 'post', baseURL: 'https://x/api', url: '/trials', headers: {} } as any);
  assert.equal(n(await get('/trials')), 2);
});

test('pull-to-refresh reads from the server', async () => {
  await get('/trials');
  bypassApiCache();
  assert.equal(n(await get('/trials')), 2);
});

test('chat, polling and sign-in routes are always live', async () => {
  for (const url of ['/conversations', '/notifications/unread-count', '/auth/me', '/admin/emergency/requests/1']) {
    await get(url); await get(url);
    assert.equal(calls[`get:${url}`], 2, url);
  }
});

test('file downloads are not kept', async () => {
  await get('/reports/1/download', { responseType: 'blob' });
  await get('/reports/1/download', { responseType: 'blob' });
  assert.equal(calls['get:/reports/1/download'], 2);
});

test('two requests at once share one server call', async () => {
  const [a, b] = await Promise.all([get('/patients'), get('/patients')]);
  assert.equal(calls['get:/patients'], 1);
  assert.equal(n(a), 1); assert.equal(n(b), 1);
  assert.notEqual(a, b);
});
