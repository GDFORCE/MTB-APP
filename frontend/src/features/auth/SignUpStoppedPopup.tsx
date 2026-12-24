import React, { useState } from "react";
import { useRouter } from "expo-router";
import { Building2, CircleCheck, TicketX, TriangleAlert, type LucideIcon } from "lucide-react-native";
import { api } from "@/src/api/client";
import { errorText } from "@/src/api/errorText";
import { BlurCard, type CardAction } from "@/src/components/BlurCard";
import { colors } from "@/src/theme/tokens";
import { restartRegistration, restartRouteFor, type SignUpStop } from "@/src/features/auth/restartRegistration";

const TITLE: Record<SignUpStop["kind"], string> = {
  organization: "Organization already registered", invitation: "Invitation no longer works",
  details: "Already registered", ended: "Registration session ended",
};
const ICON: Record<SignUpStop["kind"], LucideIcon> = { organization: Building2, invitation: TicketX, details: TriangleAlert, ended: TriangleAlert };

/** A sign-up that cannot finish, and what the person can do now. */
export function SignUpStoppedPopup({ stop, registrationId, invited, screensToForm }: { stop: SignUpStop; registrationId: string; invited?: string; screensToForm: number }) {
  const router = useRouter();
  const [asking, setAsking] = useState(false);
  const [asked, setAsked] = useState("");
  const [error, setError] = useState("");
  const { kind } = stop;

  const toForm = () => restartRegistration(router, screensToForm, restartRouteFor(invited));
  const toStart = () => { if (router.canDismiss()) router.dismissAll(); router.replace("/(auth)/welcome"); };
  const toSignIn = () => { if (router.canDismiss()) router.dismissAll(); router.push("/(auth)/sign-in"); };

  const ask = async () => {
    setAsking(true); setError("");
    try {
      const { data } = await api.post("/auth/register/ask-administrator", { registration_id: registrationId });
      setAsked(data?.organization || "your organization");
    } catch (e: any) {
      setError(errorText(e, "The request could not be sent. Please try again."));
    } finally { setAsking(false); }
  };

  const close = { label: "Close", go: toStart };
  const change = { label: "Go back and change my details", go: toForm };
  const askFor = { label: asking ? "Sending…" : kind === "organization" ? "Contact the administrator" : "Request a new code", go: ask };
  const actions: CardAction[] = asked ? [{ label: "OK", go: toStart }]
    : kind === "organization" ? [askFor, change]
    : kind === "invitation" ? [askFor, close]
    : kind === "details" ? [{ label: "Go to Sign In", go: toSignIn }, change]
    : [{ label: "Restart registration", go: toForm }];

  return (
    <BlurCard
      testID="sign-up-stopped"
      icon={asked ? CircleCheck : ICON[kind]}
      tone={asked ? colors.success : colors.primary}
      title={asked ? "Request sent" : TITLE[kind]}
      message={asked
        ? `We told ${kind === "organization" ? `the administrator of ${asked}` : "the person who invited you"}. If they invite you, you will get a code. Then open the app and tap \u201CJoin with an invite\u201D.`
        : kind === "organization"
          ? "Someone registered this organization while you were signing up. Its administrator can invite you."
          : stop.message}
      error={error}
      actions={actions}
      busy={asking}
      onBack={toForm}
    />
  );
}
