import { useCallback } from "react";
import { useFocusEffect, useRouter } from "expo-router";
import { registrationDone } from "@/src/features/auth/newSession";

/** For the steps after the form: opened without a registration they start sign-up again, and once the account is
 *  made, coming back to them leads to "Registration Successful" instead of a dead step. */
export function useSignUpStep(registrationId: string | undefined, restartRoute: "/(auth)/join-invite" | "/(auth)/entity-type") {
  const router = useRouter();
  useFocusEffect(useCallback(() => {
    if (registrationDone(registrationId)) router.replace("/(auth)/register-success");
    else if (!registrationId) router.replace(restartRoute);
  }, [registrationId, restartRoute, router]));
  return () => {
    if (router.canGoBack()) router.back();
    else router.replace(restartRoute);
  };
}
