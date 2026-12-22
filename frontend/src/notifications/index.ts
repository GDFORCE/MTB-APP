/**
 * Phone notifications (2026-12-21, docs/notifications-plan-2026-12-21.md).
 *
 * - Push: on sign-in the phone asks permission, gets its Expo push token and registers it with the server
 *   (`POST /push/register`, with the phone's time zone so reminders arrive at the right local hour). The server sends
 *   through Expo, so alerts arrive while the app is closed. Sign-out unregisters the phone.
 * - Taps: a notification carries the screen to open (`route` + `params`); tapping it opens that screen and marks the
 *   in-app row read.
 * - Medicine alarms (P12): local notifications the phone schedules itself for the patient's prescribed doses (next 7
 *   days, re-planned whenever the app opens), so they ring with no network. "Later" on a dose rings again in 30 min.
 *
 * Push needs a real build (the APK), not Expo Go, and on Android the Firebase file (google-services.json, see
 * app.config.js). Without it the app still works; only the phone alerts are missing.
 */
import { Platform } from "react-native";
import * as Notifications from "expo-notifications";
import * as Device from "expo-device";
import Constants from "expo-constants";
import { api } from "@/src/api/client";
import { MED_PREFIX, medicineSlots, type Medication } from "./medicineSlots";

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
  await Notifications.setNotificationChannelAsync("medicine", {
    name: "Medicine reminders", importance: Notifications.AndroidImportance.HIGH, sound: "default",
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

/** Sign-out: this phone stops receiving the account's pushes; its local medicine alarms are removed. */
export async function unregisterPush(): Promise<void> {
  if (Platform.OS === "web") return;
  try {
    if (registeredToken) await api.post("/push/unregister", { token: registeredToken });
  } catch { /* signing out goes on */ }
  registeredToken = null;
  await cancelMedicineAlarms();
}

export type NoticeTarget = { route?: string | null; params?: Record<string, string>; notificationId?: string };

export function targetOf(response: Notifications.NotificationResponse): NoticeTarget {
  const data = (response.notification.request.content.data || {}) as any;
  return { route: data.route || null, params: data.params || {}, notificationId: data.notificationId };
}

// ------------------------------------------------------------------------------------------------
// Medicine alarms (local)

const MED_CONTENT = {
  title: "Time for your medicine",
  body: "Open the app to log your dose.",       // never the medicine's name on the lock screen
  data: { route: "/(app)/patient/my-trial", params: { tab: "medications", medTab: "today" }, code: "P12" },
};

async function cancelMedicineAlarms(onlyPlanned = false) {
  if (Platform.OS === "web") return;
  const pending = await Notifications.getAllScheduledNotificationsAsync();
  await Promise.all(pending
    .filter((n) => n.identifier.startsWith(MED_PREFIX) && !(onlyPlanned && n.identifier.includes(":later:")))
    .map((n) => Notifications.cancelScheduledNotificationAsync(n.identifier)));
}

/** Re-plan the patient's medicine alarms from their current prescriptions. */
export async function syncMedicineAlarms(): Promise<number> {
  if (Platform.OS === "web") return 0;
  try {
    if (!(await permitted())) return 0;
    await ensureChannels();
    // Profile -> Notifications -> "Medicine alarms on this phone" (med_push) off: no alarms at all.
    const prefs = (await api.get("/preferences").catch(() => ({ data: {} }))).data || {};
    const meds: Medication[] = prefs.med_push === false ? [] : (await api.get("/medications")).data || [];
    await cancelMedicineAlarms(true);
    const slots = medicineSlots(meds, new Date());
    for (const s of slots) {
      await Notifications.scheduleNotificationAsync({
        identifier: s.id, content: MED_CONTENT,
        trigger: { type: Notifications.SchedulableTriggerInputTypes.DATE, date: s.at, channelId: "medicine" },
      });
    }
    return slots.length;
  } catch (error) {
    console.warn("Medicine alarms could not be planned", error);
    return 0;
  }
}

/** A dose logged today: "Later" rings again in 30 minutes; any other answer stops that dose's alarms for today. */
export async function onDoseLogged(medId: string, date: string, time: string, status: string): Promise<void> {
  if (Platform.OS === "web") return;
  try {
    const later = `${MED_PREFIX}${medId}:later:${date}:${time}`;
    await Notifications.cancelScheduledNotificationAsync(later).catch(() => undefined);
    if (status === "remind_later") {
      await Notifications.scheduleNotificationAsync({
        identifier: later, content: MED_CONTENT,
        trigger: { type: Notifications.SchedulableTriggerInputTypes.TIME_INTERVAL, seconds: 30 * 60, channelId: "medicine" },
      });
    } else {
      await Notifications.cancelScheduledNotificationAsync(`${MED_PREFIX}${medId}:${date}:${time}`).catch(() => undefined);
    }
  } catch { /* the dose is saved; the alarm is a convenience */ }
}
