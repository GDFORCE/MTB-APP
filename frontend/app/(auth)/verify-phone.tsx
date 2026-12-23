import React from "react";
import { useRouter, useLocalSearchParams } from "expo-router";
import { restartRouteFor } from "@/src/features/auth/restartRegistration";
import { OtpVerifyScreen, codeExpiry, maskPhone } from "@/src/features/auth/otp-verify";

export default function VerifyPhone() {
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
  }>();
  const channels: string[] = (() => { try { return JSON.parse(params.channels || "[]"); } catch { return []; } })();
  const totalSteps = channels.length + 4; // entity-type, register, [verify screen(s)], security-questions, set-password

  return (
    <OtpVerifyScreen
      channel="phone"
      destination={maskPhone(params.phone || "")}
      registrationId={params.registration_id}
      cooldownSeconds={60}
      codeExpiresAt={Number(params.code_expires_at) || 0}
      resendsUsed={Number(params.resends_used) || 0}
      screensToForm={1}
      step={3}
      totalSteps={totalSteps}
      restartRoute={restartRouteFor(params.invited)}
      onVerified={(data) => {
        const nextParams = {
          registration_id: params.registration_id,
          channels: params.channels,
          role: params.role,
          invited: params.invited || "",
          email: params.email || "",
          phone: params.phone || "",
          // As it is now, not as it was at the start: the email screen may have been used already.
          undelivered: data.verified || data.code_expires_in?.email != null ? "" : "email",
          code_expires_at: codeExpiry(data.code_expires_in?.email),
          resends_used: String(data.resend_counts?.email || 0),
          resend_wait_until: codeExpiry(data.resend_wait?.email || undefined),
        };
        if (data.verified) {
          router.push({ pathname: "/(auth)/security-questions", params: nextParams });
        } else {
          // Phone alone isn't enough for this registration — email is also required.
          router.push({ pathname: "/(auth)/verify-email", params: nextParams });
        }
      }}
    />
  );
}
