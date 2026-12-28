import { View } from "react-native";
import { Redirect, Stack, useSegments } from "expo-router";
import { useAuth } from "@/src/auth/AuthContext";
import { OfflineLayer } from "@/src/components/OfflineSign";
import { MessageLayer } from "@/src/components/MessageLayer";
import { UnreadBridge } from "@/src/hooks/unread";
import { useAdminRights } from "@/src/features/org-admin/useAdminRights";
import { NewTermsPopup } from "@/src/features/terms/NewTermsPopup";
import { insteadOf, mayOpen } from "@/src/navigation/roleScreens";

export default function AppLayout() {
  const { user } = useAuth();
  const [, group, screen] = useSegments() as string[];
  useAdminRights();
  // Typing an address must not open another role's screens.
  if (user && !mayOpen(user, group, screen)) return <Redirect href={insteadOf(user, group, screen) as never} />;
  return <View style={{ flex: 1 }}>
    <Stack screenOptions={{ headerShown: false }} />
    {user ? <UnreadBridge userId={user.id} /> : null}
    <OfflineLayer />
    <MessageLayer />
    {user ? <NewTermsPopup key={user.id} /> : null}
  </View>;
}
