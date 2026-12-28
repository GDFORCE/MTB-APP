import React, { createContext, useContext, useEffect, useRef, useState, useCallback } from 'react';
import { AppState } from 'react-native';
import { takePushToken } from '@/src/notifications';
import { api, tokenStore, setRefusedHandler, setSessionExpiredHandler } from '../api/client';
import { signOuts } from '../api/signOuts';
import { onReconnect, readAgain, unreachable } from '../api/cache';
import { forgetOffline, keepOffline, savedUser } from '../api/offline';
import { forgetFiles } from '../lib/fileCache';
import { keepFingerprintOf, mayOpen } from './fingerprint';
import { touched } from './lastTouch';
import { askForPassword, leftByChoice } from './quiet';
import { askSystem } from '../lib/system';
import { setHospitalZone } from '../lib/today';
import { commitAutofillContext } from '../../modules/mtb-autofill';

export type Role = 'sponsor' | 'cro' | 'smo' | 'site' | 'pi' | 'crc' | 'patient';
export type User = { id: string; email: string; full_name: string; role: Role; phone?: string; organization?: string; avatar_initials?: string; avatar_file_id?: string; org_admin?: boolean; email_verified?: boolean; phone_verified?: boolean; site?: string; sites?: string[] };

const ending = signOuts(tokenStore, (body) => api.post('/auth/logout', body, { timeout: 8000 }), unreachable);

type Session = { access_token: string; refresh_token: string; user: User };
interface Ctx {
  user: User | null;
  loading: boolean;
  /** Goes up at each sign-in, not when the account's details are read again. */
  session: number;
  signIn: (email: string, password: string) => Promise<User>;
  applySession: (data: Session) => Promise<User>;
  signOut: () => Promise<void>;
  /** Nobody used the app for 15 minutes: signed out here and on the server, but this phone goes on getting the notices. */
  signOutQuietly: () => Promise<void>;
  /** The server already ended every session (a new password was set): only this phone forgets the account. */
  signOutHere: () => Promise<void>;
  refresh: () => Promise<void>;
}
const DENIED = [400, 401, 403];
const AuthCtx = createContext<Ctx>(null as any);
export const useAuth = () => useContext(AuthCtx);

export function AuthProvider({ children }: { children: React.ReactNode }) {
  const [user, setUser] = useState<User | null>(null);
  const [loading, setLoading] = useState(true);
  const [session, setSession] = useState(1);
  const shown = useRef<User | null>(null);
  shown.current = user;
  const askedAt = useRef(0);

  const refresh = useCallback(async () => {
    try {
      const t = await tokenStore.get('access_token');
      if (!t) { setUser(null); return; }
      const r = await api.get('/auth/me');
      const before = shown.current;
      // The same person as before stays the same object, so that nothing on the screens starts again.
      if (JSON.stringify(before) !== JSON.stringify(r.data)) setUser(r.data);
      keepOffline(r.data);
      // Somebody became administrator, or is no longer: their lists and buttons are read again.
      if (before?.id === r.data.id && !!before?.org_admin !== !!r.data.org_admin) readAgain();
    } catch (error: any) {
      if (unreachable(error)) {      // no internet: stay signed in, with the last answers of this phone
        const saved = await savedUser();
        setUser((now) => now ?? saved);
        return;
      }
      // Only a refusal ends the session; a server in trouble says nothing about the person.
      if (DENIED.includes(error?.response?.status)) {
        setUser(null);
        await Promise.all([
          tokenStore.del('access_token'),
          tokenStore.del('refresh_token'),
        ]);
      }
    }
  }, []);


  useEffect(() => onReconnect(() => { void ending.flush(); void refresh(); }), [refresh]);

  // Administrator rights can end or begin while the app is open: ask again when it comes back to the front, and when the
  // server refuses something to an administrator.
  useEffect(() => {
    const again = (everyMs: number) => {
      if (!shown.current || Date.now() - askedAt.current < everyMs) return;
      askedAt.current = Date.now();
      void refresh();
    };
    const app = AppState.addEventListener('change', (state) => { if (state === 'active') again(5000); });
    setRefusedHandler(() => { if (shown.current?.org_admin) again(3000); });
    return () => { app.remove(); setRefusedHandler(null); };
  }, [refresh]);

  // Let the API client clear React auth state when a token refresh hard-fails.
  useEffect(() => {
    setSessionExpiredHandler(() => setUser(null));
    return () => setSessionExpiredHandler(null);
  }, []);

  const signIn = async (email: string, password: string) => {
    const r = await api.post('/auth/login', { email, password });
    await ending.flush();      // before this phone is registered again, for the same person or another
    await Promise.all([forgetOffline(), forgetFiles()]);
    // Expo Router swaps screens inside one Android Activity, so Android cannot
    // infer that the login form was submitted. Explicitly finish the OS
    // autofill context while the hinted fields are still mounted. No
    // credential value crosses this bridge or enters app storage.
    commitAutofillContext();
    touched();
    await tokenStore.set('access_token', r.data.access_token);
    await tokenStore.set('refresh_token', r.data.refresh_token);
    await keepFingerprintOf(r.data.user.id);
    setHospitalZone('');
    await askSystem();
    setUser(r.data.user); setSession((n) => n + 1);
    keepOffline(r.data.user);
    return r.data.user;
  };
  // Persist tokens + user from a server session payload (used by OTP-verified registration).
  const applySession = async (data: Session) => {
    touched();
    await ending.flush();
    await Promise.all([forgetOffline(), forgetFiles()]);
    await tokenStore.set('access_token', data.access_token);
    await tokenStore.set('refresh_token', data.refresh_token);
    await keepFingerprintOf(data.user.id);
    setHospitalZone('');
    await askSystem();
    setUser(data.user); setSession((n) => n + 1);
    keepOffline(data.user);
    return data.user;
  };
  const forgetHere = useCallback(async () => {
    await Promise.all([forgetOffline(), forgetFiles()]);
    await Promise.all([tokenStore.del('access_token'), tokenStore.del('refresh_token')]);
    setHospitalZone('');
    setUser(null);
  }, []);
  const signOut = async () => {
    const refreshToken = await tokenStore.get('refresh_token').catch(() => null);
    const pushToken = await takePushToken();
    // First this phone, then the server: a page that still asks something would else be told "Session expired" (2026-12-28).
    leftByChoice();
    await forgetHere();
    if (refreshToken) void ending.end({ refresh_token: refreshToken, push_token: pushToken });
  };
  const signOutQuietly = useCallback(async () => {
    const refreshToken = await tokenStore.get('refresh_token').catch(() => null);
    await forgetHere();      // first what can be read on the screen
    if (refreshToken) void ending.end({ refresh_token: refreshToken });
  }, [forgetHere]);
  // The start of the app. With the fingerprint switched on, whoever does not give it gets the sign-in page.
  useEffect(() => { (async () => {
    void ending.flush();
    if (await mayOpen()) await Promise.all([refresh(), askSystem()]);
    else { askForPassword(); await signOutQuietly(); }
    setLoading(false);
  })(); }, [refresh, signOutQuietly]);
  const signOutHere = async () => {
    await takePushToken();
    await forgetHere();
  };

  return <AuthCtx.Provider value={{ user, loading, session, signIn, applySession, signOut, signOutQuietly, signOutHere, refresh }}>{children}</AuthCtx.Provider>;
}
