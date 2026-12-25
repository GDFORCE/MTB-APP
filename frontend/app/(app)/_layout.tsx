import { Redirect, Stack, useSegments } from "expo-router";
import { useAuth } from "@/src/auth/AuthContext";
import { mayOpen } from "@/src/navigation/roleScreens";

export default function AppLayout() {
  const { user } = useAuth();
  const [, group, screen] = useSegments() as string[];
  // Typing an address must not open another role's screens.
  if (user && !mayOpen(user, group, screen)) return <Redirect href="/" />;
  return <Stack screenOptions={{ headerShown: false }} />;
}
