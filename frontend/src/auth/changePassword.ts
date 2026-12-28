import { useCallback, useEffect } from "react";
import { useRouter } from "expo-router";
import { api, tokenStore } from "@/src/api/client";
import { useAuth } from "@/src/auth/AuthContext";
import { registerForPush } from "@/src/notifications";

/**
 * Change the signed-in person's password and sign out their other devices.
 *
 * The server keeps only the session this phone names by its refresh token and returns a new access token for it.
 * It also forgets every phone registered for push, so this one registers again.
 */
export async function changePassword(current: string, next: string): Promise<void> {
  const refreshToken = await tokenStore.get("refresh_token");
  const { data } = await api.post("/auth/change-password", {
    current_password: current, new_password: next, sign_out_others: true, refresh_token: refreshToken,
  });
  if (data?.access_token) await tokenStore.set("access_token", data.access_token);
  registerForPush().catch(() => undefined);
}

/** The server's answer after five wrong current passwords: from then on only Forgot password helps. */
export const passwordLocked = (error: any) => error?.response?.status === 423;

/** Opens the Forgot password screens for the signed-in person, saying why. `replace` leaves nothing to come back to. */
export function useForgotPassword() {
  const router = useRouter();
  const { user } = useAuth();
  const contact = user?.email || user?.phone || "";
  return useCallback((replace = false) => {
    const to = { pathname: "/(auth)/forgot-password", params: { contact, locked: "1" } } as const;
    if (replace) router.replace(to); else router.push(to);
  }, [router, contact]);
}

/** Asks once, when the Change password page opens, whether the current password may still be typed. */
export function useWhenLocked(open: boolean, then: () => void) {
  const { user } = useAuth();
  const ready = open && !!user;          // the Forgot password screen is filled in with the person's email
  useEffect(() => {
    if (!ready) return;
    let here = true;
    api.get("/auth/change-password").then(({ data }) => { if (here && data?.locked) then(); }).catch(() => undefined);
    return () => { here = false; };
  }, [ready, then]);
}
