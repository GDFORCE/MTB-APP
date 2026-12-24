import React, { useState } from "react";
import { useRouter } from "expo-router";
import { Lock } from "lucide-react-native";
import { StatusScreen } from "@/src/components/StatusScreen";
import { signedOutReason } from "@/src/auth/signedOutReason";

/** Session expired — a gentle dusk moment; one clear way back in. */
export default function SessionTimeout() {
  const router = useRouter();
  const [reason] = useState(signedOutReason);
  return (
    <StatusScreen
      icon={Lock}
      eyebrow="Signed out"
      title={reason ? "You were signed out" : "Session expired"}
      message={reason || "You were signed out because you were away for a while, your password changed, or an administrator ended your session. Sign in again to pick up where you left off."}
      actionLabel="Sign in again"
      onAction={() => router.replace("/(auth)/sign-in")}
      testID="session-timeout-signin"
    />
  );
}
