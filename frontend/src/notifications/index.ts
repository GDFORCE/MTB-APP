/**
 * Phone notifications (2026-12-21, docs/notifications-plan-2026-12-21.md).
 *
 * - Push: on sign-in the phone asks permission, gets its Expo push token and registers it with the server
 *   (`POST /push/register`, with the phone's time zone so reminders arrive at the right local hour). The server sends
 *   through Expo, so alerts arrive while the app is closed. Sign-out unregisters the phone.
 * - Taps: a notification carries the screen to open (`route` + `params`); tapping it opens that screen and marks the
 *   in-app row read.
 *
 * Push needs a real build (the APK), not Expo Go, and on Android the Firebase file (google-services.json, see
 * app.config.js). Without it the app still works; only the phone alerts are missing.
 */
import { Platform } from "react-native";
import * as Notifications from "expo-notifications";
import * as Device from "expo-device";
import Constants from "expo-constants";
import { api } from "@/src/api/client";

const CHAT_CODES = new Set(["P13", "S16"]);
let registeredToken: string | null = null;

// In the foreground: show the banner, except chat messages (the open chat already shows them live).
if (Platform.OS !== "web") {
  Notifications.setNotificationHandler({
    handleNotification: async (n) => {
      const code = String((n.request.content.data as any)?.code || "");
      const show = !CHAT_CODES.has(code);
      return { shouldShowBanner: show, shouldShowList: show, shouldPlaySound: show, shouldSetBadge: false };
    },
  });
}

async function ensureChannels() {
  if (Platform.OS !== "android") return;
  await Notifications.setNotificationChannelAsync("default", {
    name: "Reminders and updates", importance: Notifications.AndroidImportance.HIGH, sound: "default",
  });
  await Notifications.setNotificationChannelAsync("urgent", {
    name: "Urgent safety alerts", importance: Notifications.AndroidImportance.MAX, sound: "default",
    vibrationPattern: [0, 400, 200, 400],
  });
}

async function permitted(): Promise<boolean> {
  const current = await Notifications.getPermissionsAsync();
  if (current.granted) return true;
  if (!current.canAskAgain) return false;
  return (await Notifications.requestPermissionsAsync()).granted;
}

function timeZone(): string {
  try { return Intl.DateTimeFormat().resolvedOptions().timeZone || ""; } catch { return ""; }
}

/** Register this phone for the signed-in person's pushes. Never throws: without push the app still works. */
export async function registerForPush(): Promise<string | null> {
  if (Platform.OS === "web" || !Device.isDevice) return null;
  try {
    await ensureChannels();
    if (!(await permitted())) return null;
    const projectId = (Constants.expoConfig?.extra as any)?.eas?.projectId ?? (Constants as any).easConfig?.projectId;
    const token = (await Notifications.getExpoPushTokenAsync(projectId ? { projectId } : undefined)).data;
    await api.post("/push/register", { token, platform: Platform.OS, timezone: timeZone() });
    registeredToken = token;
    return token;
  } catch (error) {
    console.warn("Push registration failed", error);
    return null;
  }
}

/** Sign-out: this phone stops receiving the account's pushes. */
export async function unregisterPush(): Promise<void> {
  if (Platform.OS === "web") return;
  try {
    if (registeredToken) await api.post("/push/unregister", { token: registeredToken });
  } catch { /* signing out goes on */ }
  registeredToken = null;
}

export type NoticeTarget = { route?: string | null; params?: Record<string, string>; notificationId?: string };

export function targetOf(response: Notifications.NotificationResponse): NoticeTarget {
  const data = (response.notification.request.content.data || {}) as any;
  return { route: data.route?.replace(/\/patient\/my-visits$/, "/patient/my-trial") || null, params: data.params || {}, notificationId: data.notificationId };
}

/** The app no longer has medicine alarms (2026-12-24): remove the ones an older version left on this phone. */
export async function removeMedicineAlarms(): Promise<void> {
  if (Platform.OS === "web") return;
  try {
    const pending = await Notifications.getAllScheduledNotificationsAsync();
    await Promise.all(pending
      .filter((n) => n.identifier.startsWith("med:"))
      .map((n) => Notifications.cancelScheduledNotificationAsync(n.identifier)));
    if (Platform.OS === "android") await Notifications.deleteNotificationChannelAsync("medicine");
  } catch (error) {
    console.warn("Old medicine alarms could not be removed", error);
  }
}
