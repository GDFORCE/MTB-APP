import { Stack, usePathname, useRouter, useSegments, type Href } from "expo-router";
import * as SplashScreen from "expo-splash-screen";
import React, { useEffect, useState } from "react";
import { LogBox, StatusBar, StyleSheet, View } from "react-native";
import { useSafeAreaInsets } from "react-native-safe-area-context";
import NetInfo from "@react-native-community/netinfo";
import { CloudOff } from "lucide-react-native";
import { useIconFonts } from "@/src/hooks/use-icon-fonts";
import { useAppFonts } from "@/src/hooks/use-app-fonts";
import { AuthProvider, useAuth } from "@/src/auth/AuthContext";
import { TestBand } from "@/src/components/TestBand";
import { StatusScreen } from "@/src/components/StatusScreen";
import { NotificationsBridge } from "@/src/notifications/NotificationsBridge";
import { StillThere } from "@/src/auth/StillThere";
import { pageLeft, passwordAsked } from "@/src/auth/quiet";
import { sessionJustEnded, signedOutShown } from "@/src/auth/signedOutReason";
import { takeAfterSignIn, wantAfterSignIn } from "@/src/navigation/afterSignIn";
import { isLinkScreen, setOnLinkScreen } from "@/src/navigation/linkScreens";
import { colors } from "@/src/theme/tokens";
import "@/src/navigation/browserBack";
import "@/src/i18n";

LogBox.ignoreAllLogs(true);
SplashScreen.preventAutoHideAsync();

// Screens outside (auth) that must stay reachable while signed out.
const PUBLIC_SCREENS = ["session-timeout", "no-internet", "invite"];

function RouterGuard() {
  const { user, loading } = useAuth();
  const router = useRouter();
  const segments = useSegments();
  const pathname = usePathname();
  useEffect(() => {
    setOnLinkScreen(isLinkScreen(segments as string[]));
    if (loading) return;
    const first = segments[0] as string | undefined;
    const inAuth = first === "(auth)" || first === undefined || first === "index";
    const isPublic = first !== undefined && PUBLIC_SCREENS.includes(first);
    if (first === "session-timeout") signedOutShown();
    if (!user && !inAuth && !isPublic) {
      wantAfterSignIn(pathname);
      router.replace(passwordAsked() ? "/(auth)/sign-in" : sessionJustEnded() ? "/session-timeout" : "/(auth)/welcome");
    }
    else if (user) {
      // route to the role dashboard if currently on auth screens (covers empty segments too)
      // A signed-in person who forgot their current password resets it from Change Password, or opens the emailed link.
      if (inAuth && !["forgot-password", "reset-password"].includes((segments as string[])[1])) {
        const role = user.role;
        const wanted = pageLeft(user.id) || takeAfterSignIn();
        if (wanted) router.replace(wanted as Href);
        else if ((role as string) === "admin") router.replace("/(app)/admin");
        else if (role === "patient") router.replace("/(app)/patient/dashboard");
        else if (role === "site") router.replace("/(app)/site/dashboard");
        else if (role === "smo") router.replace("/(app)/pi/dashboard");
        else if (role === "pi") router.replace("/(app)/pi/dashboard");
        else if (role === "crc") router.replace("/(app)/crc/dashboard");
        else router.replace("/(app)/sponsor/dashboard");
      }
    }
  }, [user, loading, segments, pathname, router]);
  return null;
}

/** Full-screen offline takeover before sign-in. Signed in, the screens show their last answers instead (src/api/cache.ts). */
function OfflineOverlay() {
  const { user, loading } = useAuth();
  const [offline, setOffline] = useState(false);
  useEffect(() => {
    const unsub = NetInfo.addEventListener((state) => {
      setOffline(state.isConnected === false);
    });
    return unsub;
  }, []);
  if (!offline || user || loading) return null;
  return (
    <View style={[StyleSheet.absoluteFill, { backgroundColor: colors.background, zIndex: 100 }]}>
      <StatusScreen
        icon={CloudOff}
        eyebrow="Connection lost"
        title="You're offline"
        message="We can't reach the network right now. Check your connection and try again."
        actionLabel="Try again"
        onAction={() => { NetInfo.refresh(); }}
        testID="offline-overlay-retry"
      />
    </View>
  );
}

/** Held sideways, a phone has its camera at the side: every page stays clear of it (owner, 2026-12-28, no. 318). */
function BesideCamera({ children }: { children: React.ReactNode }) {
  const { left, right } = useSafeAreaInsets();
  return <View style={{ flex: 1, paddingLeft: left, paddingRight: right, backgroundColor: colors.background }}>{children}</View>;
}

export default function RootLayout() {
  const [loaded, error] = useIconFonts();
  const [fontsLoaded, fontsError] = useAppFonts();
  const ready = (loaded || error) && (fontsLoaded || fontsError);
  useEffect(() => { if (ready) SplashScreen.hideAsync(); }, [ready]);
  if (!ready) return null;
  return (
    <AuthProvider>
      <StatusBar barStyle="dark-content" backgroundColor={colors.background} />
      <RouterGuard />
      <NotificationsBridge />
      <StillThere>
        <BesideCamera><TestBand><Stack screenOptions={{ headerShown: false, contentStyle: { backgroundColor: colors.background } }} /></TestBand></BesideCamera>
        <OfflineOverlay />
      </StillThere>
    </AuthProvider>
  );
}
