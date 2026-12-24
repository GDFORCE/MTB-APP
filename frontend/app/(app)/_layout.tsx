import { Redirect, Stack, useSegments } from "expo-router";
import { useAuth } from "@/src/auth/AuthContext";

/** What a patient may open besides the patient screens. */
const PATIENT_ALSO = ["chat", "conversation", "conversations", "notifications", "data-policy", "dashboard"];

export default function AppLayout() {
  const { user } = useAuth();
  const [, group, screen] = useSegments() as string[];
  if (user && group) {
    // Typing an address must not open another role's screens.
    const wrong = user.role === "patient"
      ? group !== "patient" && !PATIENT_ALSO.includes(group) && !(group === "clinical" && screen === "calendar-settings")
      : group === "patient";
    if (wrong) return <Redirect href="/" />;
  }
  return <Stack screenOptions={{ headerShown: false }} />;
}
