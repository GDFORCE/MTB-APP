import React, { useState } from "react";
import { ActivityIndicator, View } from "react-native";
import { Redirect, useLocalSearchParams, useRouter, type Href } from "expo-router";
import { Ticket } from "lucide-react-native";
import { useAuth } from "@/src/auth/AuthContext";
import { StatusScreen } from "@/src/components/StatusScreen";
import { colors } from "@/src/theme/tokens";

/** The link in an invitation. Opens the code screen with the code filled in and checked. */
export default function InviteLink() {
  const router = useRouter();
  const { token } = useLocalSearchParams<{ token: string }>();
  const { user, loading, signOut } = useAuth();
  const [busy, setBusy] = useState(false);
  const join = { pathname: "/(auth)/join-invite", params: { code: String(token || "") } } as const;

  if (loading || busy) return <View style={{ flex: 1, alignItems: "center", justifyContent: "center", backgroundColor: colors.background }}><ActivityIndicator color={colors.primary} /></View>;
  if (!user) return <Redirect href={join} />;
  // A patient who has an account accepts the new study inside the app.
  const patient = user.role === "patient";
  return (
    <StatusScreen
      icon={Ticket}
      eyebrow="Invitation"
      title={patient ? "Study invitation" : "You are signed in"}
      message={patient
        ? `You are signed in as ${user.full_name}. If this invitation is for you, open your dashboard to accept it.`
        : `This phone is signed in as ${user.full_name}. To join with this invitation, sign out first.`}
      actionLabel={patient ? "Open my dashboard" : "Sign out and continue"}
      onAction={async () => {
        if (patient) { router.replace("/(app)/patient/dashboard"); return; }
        setBusy(true);
        await signOut().catch(() => undefined);
        router.replace(join);
      }}
      secondLabel={patient ? undefined : "Stay signed in"}
      onSecond={() => router.replace("/" as Href)}
      testID="invite-link-action"
    />
  );
}
