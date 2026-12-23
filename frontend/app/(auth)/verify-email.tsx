import React from "react";
import { useRouter, useLocalSearchParams } from "expo-router";
import { restartRouteFor } from "@/src/features/auth/restartRegistration";
import { OtpVerifyScreen, maskEmail } from "@/src/features/auth/otp-verify";

export default function VerifyEmail() {
  const router = useRouter();
  const params = useLocalSearchParams<{
    registration_id: string;
    channels: string;
    email: string;
    phone: string;
    role: string;
    invited?: string;
    undelivered?: string;
    code_expires_at?: string;
    resends_used?: string;
    resend_wait_until?: string;
  }>();
  const channels: string[] = (() => { try { return JSON.parse(params.channels || "[]"); } catch { return []; } })();
  const totalSteps = channels.length + 4;

  return (
    <OtpVerifyScreen
      channel="email"
      destination={maskEmail(params.email || "")}
      registrationId={params.registration_id}
      cooldownSeconds={120}
      codeExpiresAt={Number(params.code_expires_at) || 0}
      undelivered={params.undelivered === "email"}
      resendsUsed={Number(params.resends_used) || 0}
      resendWaitUntil={Number(params.resend_wait_until) || 0}
      screensToForm={channels.length || 1}
      step={channels.length + 2}
      totalSteps={totalSteps}
      restartRoute={restartRouteFor(params.invited)}
      onVerified={() => {
        router.push({
          pathname: "/(auth)/security-questions",
          params: {
            registration_id: params.registration_id,
            channels: params.channels,
            role: params.role,
            invited: params.invited || "",
            email: params.email || "",
            phone: params.phone || "",
          },
        });
      }}
    />
  );
}
