import axios, { AxiosError, InternalAxiosRequestConfig } from 'axios';
import { Platform } from 'react-native';
import { router } from 'expo-router';
import * as SecureStore from 'expo-secure-store';
import AsyncStorage from '@react-native-async-storage/async-storage';
import { setProbe, withApiCache } from './cache';
import { forgetOffline } from './offline';
import { plainDetail } from './errorText';
import { setSignedOutReason } from '../auth/signedOutReason';
import { onLinkScreen } from '../navigation/linkScreens';

const BASE = process.env.EXPO_PUBLIC_BACKEND_URL || '';
if (!__DEV__ && BASE && !BASE.startsWith('https://')) {
  throw new Error('EXPO_PUBLIC_BACKEND_URL must use HTTPS in production builds.');
}
export const API_BASE = `${BASE}/api`;

const isWeb = Platform.OS === 'web';
let biometricSupport: boolean | null = null;

function nativeSecureOptions(key: string): SecureStore.SecureStoreOptions {
  if (biometricSupport === null) {
    biometricSupport = SecureStore.canUseBiometricAuthentication();
  }
  const canGateWithBiometrics = biometricSupport === true;
  return {
    keychainService: 'mtb-auth-session',
    keychainAccessible: SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY,
    // Expo Go cannot create biometric-gated keys reliably. Release builds use
    // biometric gating for the long-lived credential; access tokens remain
    // available while the unlocked app is making ordinary API requests.
    requireAuthentication: key === 'refresh_token' && !__DEV__ && canGateWithBiometrics,
    authenticationPrompt: 'Unlock My Trial Board',
  };
}

const persistentStore = {
  get: async (k: string) => isWeb
    ? AsyncStorage.getItem(k)
    : SecureStore.getItemAsync(k, nativeSecureOptions(k)),
  set: async (k: string, v: string) => isWeb
    ? AsyncStorage.setItem(k, v)
    : SecureStore.setItemAsync(k, v, nativeSecureOptions(k)),
  del: async (k: string) => isWeb
    ? AsyncStorage.removeItem(k)
    : SecureStore.deleteItemAsync(k, nativeSecureOptions(k)),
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
api.defaults.adapter = withApiCache(axios.getAdapter(axios.defaults.adapter));
// Any answer but the host's "server is down" means the internet is back.
setProbe(async () => (await fetch(`${API_BASE}/health`, { method: 'HEAD', cache: 'no-store' })).status < 502);
api.interceptors.request.use(async (config) => {
  const t = await tokenStore.get('access_token');
  if (t) config.headers.Authorization = `Bearer ${t}`;
  if (DEVICE) config.headers['X-MTB-Device'] = DEVICE;
  const tz = timeZone();
  if (tz) config.headers['X-MTB-Timezone'] = tz;
  return config;
});

// ── 401 → refresh-once, then retry (single-flight across concurrent requests) ─
// AuthContext registers a handler so React state (user) is cleared on hard expiry.
let onSessionExpired: (() => void) | null = null;
export function setSessionExpiredHandler(fn: (() => void) | null) { onSessionExpired = fn; }

// A stopped or removed account: the server says so with this header, and why in words.
function closedReason(error: any): string {
  return error?.response?.headers?.['x-account-closed'] ? String(error.response.data?.detail || '') : '';
}
let closed = '';

async function endSession(reason: string) {
  await forgetOffline();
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
        const r = await axios.post(`${API_BASE}/auth/refresh`, { refresh_token: rt });
        const t: string | undefined = r.data?.access_token;
        if (!t) return null;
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
    // /auth/me is the one auth route that legitimately runs on an access token.
    const isAuthRoute = url.includes('/auth/') && !url.includes('/auth/me');
    if (!isAuthRoute && closedReason(error)) {
      if (await tokenStore.get('access_token')) await endSession(closedReason(error));
      throw error;
    }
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
    if (hadSession) await endSession(closed);
    else {
      await forgetOffline();
      await tokenStore.del('access_token');
    }
    throw error;
  },
);

export function wsUrl(token: string) {
  const u = BASE.replace(/^http/, 'ws');
  return `${u}/api/ws?token=${token}`;
}
