import { api, tokenStore } from "@/src/api/client";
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
