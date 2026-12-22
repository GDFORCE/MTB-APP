/**
 * Connects phone notifications to the signed-in session (mounted once in app/_layout.tsx):
 * registers the phone for push after sign-in, re-plans a patient's medicine alarms whenever the app opens, and opens
 * the right screen when a notification is tapped (also when the tap started the app).
 */
import { useEffect, useRef } from "react";
import { AppState, Platform } from "react-native";
import * as Notifications from "expo-notifications";
import { useRouter } from "expo-router";
import { useAuth } from "@/src/auth/AuthContext";
import { api } from "@/src/api/client";
import { registerForPush, syncMedicineAlarms, targetOf, type NoticeTarget } from "./index";

export function NotificationsBridge() {
  const { user } = useAuth();
  const router = useRouter();
  const handled = useRef<string | null>(null);

  // Register this phone once per signed-in account.
  useEffect(() => {
    if (!user || Platform.OS === "web") return;
    registerForPush();
    if (user.role === "patient") syncMedicineAlarms();
  }, [user?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  // A patient's medicine alarms follow their prescriptions: re-planned each time the app comes to the front.
  useEffect(() => {
    if (!user || user.role !== "patient" || Platform.OS === "web") return;
    const sub = AppState.addEventListener("change", (state) => { if (state === "active") syncMedicineAlarms(); });
    return () => sub.remove();
  }, [user?.id, user?.role]); // eslint-disable-line react-hooks/exhaustive-deps

  // Taps.
  useEffect(() => {
    if (!user || Platform.OS === "web") return;
    const open = (t: NoticeTarget, id: string) => {
      if (handled.current === id) return;
      handled.current = id;
      if (t.notificationId) api.post(`/notifications/${t.notificationId}/read`).catch(() => undefined);
      if (t.route) router.push({ pathname: t.route as any, params: t.params || {} });
    };
    Notifications.getLastNotificationResponseAsync().then((r) => {
      if (r) open(targetOf(r), r.notification.request.identifier);
    });
    const sub = Notifications.addNotificationResponseReceivedListener((r) => open(targetOf(r), r.notification.request.identifier));
    return () => sub.remove();
  }, [user?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  return null;
}
