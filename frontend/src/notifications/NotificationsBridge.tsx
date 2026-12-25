/**
 * Connects phone notifications to the signed-in session (mounted once in app/_layout.tsx):
 * registers the phone for push after sign-in and opens the right screen when a notification is tapped (also when the tap started the app).
 */
import { useEffect, useRef } from "react";
import { Platform } from "react-native";
import * as Notifications from "expo-notifications";
import { useRouter } from "expo-router";
import { useAuth } from "@/src/auth/AuthContext";
import { api } from "@/src/api/client";
import { showNoticeTrial } from "@/src/features/patient/myTrials";
import { registerForPush, removeMedicineAlarms, targetOf, type NoticeTarget } from "./index";

export function NotificationsBridge() {
  const { user } = useAuth();
  const router = useRouter();
  const handled = useRef<string | null>(null);

  // Register this phone once per signed-in account.
  useEffect(() => {
    if (!user || Platform.OS === "web") return;
    registerForPush();
    void removeMedicineAlarms();
  }, [user?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  // Taps.
  useEffect(() => {
    if (!user || Platform.OS === "web") return;
    const open = (t: NoticeTarget, id: string) => {
      if (handled.current === id) return;
      handled.current = id;
      if (t.notificationId) api.post(`/notifications/${t.notificationId}/read`).catch(() => undefined);
      const route = t.route;
      if (route) void showNoticeTrial(route, t.params).then(() => router.push({ pathname: route as any, params: t.params || {} }));
    };
    Notifications.getLastNotificationResponseAsync().then((r) => {
      if (r) open(targetOf(r), r.notification.request.identifier);
    });
    const sub = Notifications.addNotificationResponseReceivedListener((r) => open(targetOf(r), r.notification.request.identifier));
    return () => sub.remove();
  }, [user?.id]); // eslint-disable-line react-hooks/exhaustive-deps

  return null;
}
