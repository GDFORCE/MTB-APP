// "Open the app with fingerprint" (owner, 2026-12-28): a choice on Me, off until somebody turns it on. The password alone always
// signs in, and nothing else asks for a finger. Works in a built app only; Expo Go cannot do it.
import { Platform } from "react-native";
import * as SecureStore from "expo-secure-store";
import { tokenStore } from "../api/client";

const CHOICE = "fingerprint";          // "off", or the person who turned it on
const LOCKED = "fingerprint_check";    // a value the phone shows only after the fingerprint
const OPTIONS: SecureStore.SecureStoreOptions = {
  keychainService: "mtb-fingerprint", keychainAccessible: SecureStore.WHEN_UNLOCKED_THIS_DEVICE_ONLY,
  requireAuthentication: true, authenticationPrompt: "Open My Trial Board",
};

export function hasFingerprint(): boolean {
  if (Platform.OS === "web" || __DEV__) return false;
  try { return SecureStore.canUseBiometricAuthentication(); } catch { return false; }
}
export const fingerprintOn = async (userId: string) => hasFingerprint() && (await tokenStore.get(CHOICE)) === userId;

/** Turning it on asks for the finger once, so nobody can turn on something that does not work. False: cancelled. */
export async function setFingerprint(userId: string, on: boolean): Promise<boolean> {
  try {
    if (on) {
      await SecureStore.setItemAsync(LOCKED, "1", OPTIONS);
      if (await SecureStore.getItemAsync(LOCKED, OPTIONS) !== "1") return false;
    } else await SecureStore.deleteItemAsync(LOCKED, OPTIONS);
    await tokenStore.set(CHOICE, on ? userId : "off");
    return true;
  } catch { return false; }
}

/** The switch belongs to the person who turned it on: somebody else who signs in on this phone starts without it. */
export async function keepFingerprintOf(userId: string) {
  if (Platform.OS === "web") return;
  const chosen = await tokenStore.get(CHOICE).catch(() => null);
  if (chosen !== userId) await tokenStore.set(CHOICE, "off").catch(() => undefined);
}

/** Before anything is shown at the start. False: the finger was refused or the kept sign-in cannot be read, so the password is asked. */
export async function mayOpen(): Promise<boolean> {
  if (Platform.OS === "web") return true;
  try {
    const chosen = await tokenStore.get(CHOICE);
    if (chosen === null) {
      // Up to 2026-12-28 the kept sign-in itself was behind the finger. It is moved once: reading may ask, writing does not.
      const kept = await tokenStore.get("refresh_token");
      if (kept) await tokenStore.set("refresh_token", kept);
      else if (await tokenStore.get("access_token")) { await tokenStore.set(CHOICE, "off"); return false; }
      await tokenStore.set(CHOICE, "off");
      return true;
    }
    if (chosen === "off" || !(await tokenStore.get("access_token"))) return true;
    if (await SecureStore.getItemAsync(LOCKED, OPTIONS) === "1") return true;
    await tokenStore.set(CHOICE, "off");      // the fingers on this phone were changed: it can be turned on again on Me
    return false;
  } catch {
    if ((await tokenStore.get(CHOICE).catch(() => null)) === null) await tokenStore.set(CHOICE, "off").catch(() => undefined);
    return false;
  }
}
