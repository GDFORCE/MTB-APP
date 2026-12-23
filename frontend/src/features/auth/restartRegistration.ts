import type { useRouter } from "expo-router";

type RestartRoute = "/(auth)/join-invite" | "/(auth)/entity-type";

/**
 * "Restart registration": back to the filled-in form, `screens` below this one, so nothing
 * has to be typed again. After a reload there is no form to go back to and it starts afresh.
 */
export function restartRegistration(router: ReturnType<typeof useRouter>, screens: number, fallback: RestartRoute) {
  if (router.canDismiss()) router.dismiss(screens);
  else router.replace(fallback);
}

export function restartRouteFor(invited?: string): RestartRoute {
  return invited === "1" ? "/(auth)/join-invite" : "/(auth)/entity-type";
}

/** The registration is gone on the server; only starting again helps. */
export function registrationEnded(error: any): boolean {
  const detail = String(error?.response?.data?.detail || "").toLowerCase();
  return error?.response?.status === 404 || detail.includes("restart registration");
}
