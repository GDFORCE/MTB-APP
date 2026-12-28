import axios, { AxiosError, InternalAxiosRequestConfig } from 'axios';
import { Platform } from 'react-native';
import { router } from 'expo-router';
import * as SecureStore from 'expo-secure-store';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { setProbe, withApiCache } from './cache';
import { forgetOffline } from './offline';
import { forgetFiles } from '../lib/fileCache';
import { plainDetail } from './errorText';
import { setSignedOutReason } from '../auth/signedOutReason';
import { hold } from '../auth/quiet';
import { onLinkScreen } from '../navigation/linkScreens';

const BASE = process.env.EXPO_PUBLIC_BACKEND_URL || '';
if (!__DEV__ && BASE && !BASE.startsWith('https://')) {
  throw new Error('EXPO_PUBLIC_BACKEND_URL must use HTTPS in production builds.');
}
export const API_BASE = `${BASE}/api`;

const isWeb = Platform.OS === 'web';
// The sign-in is kept in the phone's secure storage and never asks for a finger; that is a choice on Me (src/auth/fingerprint.ts).
const SECURE: SecureStore.SecureStoreOptions = {
  keychainService: 'mtb-auth-session',
  keychainAccessible: SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY,
  requireAuthentication: false,
  authenticationPrompt: 'Unlock My Trial Board',
};

const persistentStore = {
  get: async (k: string) => isWeb
    ? AsyncStorage.getItem(k)
    : SecureStore.getItemAsync(k, SECURE),
  set: async (k: string, v: string) => isWeb
    ? AsyncStorage.setItem(k, v)
    : SecureStore.setItemAsync(k, v, SECURE),
  del: async (k: string) => isWeb
    ? AsyncStorage.removeItem(k)
    : SecureStore.deleteItemAsync(k, SECURE),
};

export const tokenStore = {
  async get(k: string) {
    return persistentStore.get(k);
  },
  async set(k: string, v: string) {
    await persistentStore.set(k, v);
  },
  async del(k: string) {
    await persistentStore.del(k);
  },
};

// Which phone this is, for the Audit Trail. Browsers say it themselves.
function deviceName(): string {
  if (isWeb) return '';
  const c = Platform.constants as any;
  const name = Platform.OS === 'ios' ? `${c?.systemName || 'iOS'} ${c?.osVersion || ''}, ${c?.interfaceIdiom === 'pad' ? 'iPad' : 'iPhone'}`
    : `Android ${c?.Release || ''}, ${c?.Manufacturer || c?.Brand || ''} ${c?.Model || ''}`;
  return name.replace(/[^\x20-\x7E]/g, '').replace(/ +/g, ' ').replace(/[ ,]+$/, '').slice(0, 80);
}
const DEVICE = deviceName();

// A random number kept on this device, also after a sign-out: how the server knows which device it is ("Signed-in devices").
let deviceId: Promise<string> | null = null;
const thisDevice = () => (deviceId ??= (async () => {
  const kept = await tokenStore.get('device_id').catch(() => null);
  if (kept) return kept;
  const made = Array.from({ length: 4 }, () => Math.random().toString(36).slice(2, 12).padEnd(10, '0')).join('');
  await tokenStore.set('device_id', made).catch(() => undefined);
  return made;
})());

// Where the phone is, so the server knows which day it is here (its own clock is hours behind India). Read again only
// when the clock's offset changes.
let zone = { offset: NaN, name: '' };
function timeZone(): string {
  const offset = new Date().getTimezoneOffset();
  if (offset !== zone.offset) {
    let name = '';
    try { name = Intl.DateTimeFormat().resolvedOptions().timeZone || ''; } catch { /* the server falls back */ }
    zone = { offset, name };
  }
  return zone.name;
}

// Axios's default export is the documented factory object; the similarly named
// type-level export makes the generic lint rule flag this valid usage.
// eslint-disable-next-line import/no-named-as-default-member
export const api = axios.create({ baseURL: API_BASE });
// Saved answers for GET requests, shared by every screen (see ./cache.ts).
const answers = withApiCache(axios.getAdapter(axios.defaults.adapter));
// Nobody is signed out for being quiet while a file is on its way.
api.defaults.adapter = async (config) => {
  if (!(config.data instanceof FormData)) return answers(config);
  const done = hold();
  try { return await answers(config); } finally { done(); }
};
// Any answer but the host's "server is down" means the internet is back.
setProbe(async () => (await fetch(`${API_BASE}/health`, { method: 'HEAD', cache: 'no-store' })).status < 502);
/** What every request says about itself; also used where a file is fetched without this client (src/lib/downloadFile.ts). */
export async function requestHeaders(): Promise<Record<string, string>> {
  const [t, id] = await Promise.all([tokenStore.get('access_token'), thisDevice()]), tz = timeZone();
  return { 'X-MTB-Device-Id': id, ...(t ? { Authorization: `Bearer ${t}` } : {}), ...(DEVICE ? { 'X-MTB-Device': DEVICE } : {}), ...(tz ? { 'X-MTB-Timezone': tz } : {}) };
}
api.interceptors.request.use(async (config) => {
  Object.assign(config.headers, await requestHeaders());
  return config;
});

// ── 401 → refresh-once, then retry (single-flight across concurrent requests) ─
// AuthContext registers a handler so React state (user) is cleared on hard expiry.
let onSessionExpired: (() => void) | null = null;
export function setSessionExpiredHandler(fn: (() => void) | null) { onSessionExpired = fn; }
// The server refused something this person may not do (any more): AuthContext asks who they are now.
let onRefused: (() => void) | null = null;
export function setRefusedHandler(fn: (() => void) | null) { onRefused = fn; }

// A stopped or removed account: the server says so with this header, and why in words.
function closedReason(error: any): string {
  return error?.response?.headers?.['x-account-closed'] ? String(error.response.data?.detail || '') : '';
}
let closed = '';

/** `of`: the sign-in the server ended. When the phone holds another one or none (the person has just signed out, or signed in
    again), a late answer to the old one says nothing: no "Session expired" over the sign-in page. */
async function endSession(reason: string, of?: string | null) {
  if (of && await tokenStore.get('refresh_token') !== of) return;
  await Promise.all([forgetOffline(), forgetFiles()]);
  await Promise.all([tokenStore.del('access_token'), tokenStore.del('refresh_token')]);
  if (onLinkScreen()) { onSessionExpired?.(); return; }      // a password or invitation link: it stays on the screen
  setSignedOutReason(reason);
  onSessionExpired?.();
  router.replace('/session-timeout');
}

let refreshPromise: Promise<string | null> | null = null;
function refreshAccessToken(providedRefreshToken?: string | null): Promise<string | null> {
  if (!refreshPromise) {
    refreshPromise = (async () => {
      try {
        const rt = providedRefreshToken === undefined
          ? await tokenStore.get('refresh_token')
          : providedRefreshToken;
        if (!rt) return null;
        // Bare axios (not `api`) so this call bypasses both interceptors.
        const r = await axios.post(`${API_BASE}/auth/refresh`, { refresh_token: rt }, { headers: { ...(await requestHeaders()), Authorization: undefined } });
        const t: string | undefined = r.data?.access_token;
        if (!t) return null;
        if (await tokenStore.get('refresh_token') !== rt) return null;      // signed out meanwhile: it must not come back
        await tokenStore.set('access_token', t);
        if (r.data?.refresh_token) await tokenStore.set('refresh_token', r.data.refresh_token);
        return t;
      } catch (error: any) {
        const status = error?.response?.status;
        closed = closedReason(error);
        if (status === 400 || status === 401 || status === 403) return null;
        throw error;
      }
    })().finally(() => { refreshPromise = null; });
  }
  return refreshPromise;
}

type RetriableConfig = InternalAxiosRequestConfig & { _retry?: boolean };

api.interceptors.response.use(
  (res) => res,
  async (error: AxiosError) => {
    const original = error.config as RetriableConfig | undefined;
    const url = original?.url || '';
    plainDetail(error.response?.data);
    // Never refresh-retry auth endpoints themselves (login/register/refresh/otp…);
    // these are the auth routes that run on an access token, which can be over after 15 quiet minutes.
    const isAuthRoute = url.includes('/auth/') && !/\/auth\/(me|change-password|change-contact|new-terms)\b/.test(url);
    if (!isAuthRoute && closedReason(error)) {
      if (await tokenStore.get('access_token')) await endSession(closedReason(error));
      throw error;
    }
    if (error.response?.status === 403 && !url.includes('/auth/')) onRefused?.();
    if (error.response?.status !== 401 || !original || original._retry || isAuthRoute) throw error;

    original._retry = true;
    const refreshToken = await tokenStore.get('refresh_token');
    const hadSession = !!refreshToken;
    const token = await refreshAccessToken(refreshToken);
    if (token) {
      original.headers.Authorization = `Bearer ${token}`;
      return api(original);
    }
    // Refresh failed → hard sign-out; only route to session-timeout if a session existed.
    if (hadSession) await endSession(closed, refreshToken);
    else {
      await Promise.all([forgetOffline(), forgetFiles()]);
      await tokenStore.del('access_token');
    }
    throw error;
  },
);

export function wsUrl(token: string) {
  const u = BASE.replace(/^http/, 'ws');
  return `${u}/api/ws?token=${token}`;
}
