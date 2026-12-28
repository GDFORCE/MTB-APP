// "Signed-in devices" (owner, 2026-12-28, no. 289): one row for each phone or computer, with a way to sign it out.
import React, { useCallback, useState } from "react";
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, View } from "react-native";
import { router } from "expo-router";
import { LogOut } from "lucide-react-native";
import { BlurCard } from "@/src/components/BlurCard";
import { ScreenHeader } from "@/src/components/ScreenHeader";
import { Body, Button, Small } from "@/src/components/ui";
import { bypassApiCache } from "@/src/api/cache";
import { api } from "@/src/api/client";
import { errorText } from "@/src/api/errorText";
import { useAuth } from "@/src/auth/AuthContext";
import { deviceLine, type Device } from "@/src/features/account/deviceWords";
import { useLive } from "@/src/hooks/use-live";
import { useReconnect } from "@/src/hooks/use-reconnect";
import { say } from "@/src/lib/messages";
import { registerForPush } from "@/src/notifications";
import { colors, radii } from "@/src/theme/tokens";

export default function Devices() {
  const { user } = useAuth();
  const [rows, setRows] = useState<Device[] | null>(null);
  const [error, setError] = useState("");
  const [asked, setAsked] = useState<Device | "others" | null>(null);
  const [busy, setBusy] = useState(false);
  const [failed, setFailed] = useState("");
  const load = useCallback(async () => {
    try { setRows((await api.get("/account/devices")).data); setError(""); }
    catch (e) { setError(errorText(e, "Couldn't load the list. Check your internet and try again.")); }
  }, []);
  useLive(load, 0);
  useReconnect(load);

  const signOut = async () => {
    if (!asked) return;
    setBusy(true); setFailed("");
    try {
      const { data } = await api.post(asked === "others" ? "/account/devices/others/sign-out" : `/account/devices/${encodeURIComponent(asked.id)}/sign-out`);
      bypassApiCache(); setRows(data); setAsked(null);
      say(asked === "others" ? "Signed out everywhere else" : "Signed out");
      if (asked === "others") void registerForPush();
    } catch (e) { setFailed(errorText(e, "Not signed out. Please try again.")); }
    finally { setBusy(false); }
  };

  return <View style={{ flex: 1, backgroundColor: colors.background }}>
    <ScreenHeader eyebrow={user?.full_name || "Account"} title="Signed-in devices" onBack={() => router.canGoBack() ? router.back() : router.replace("/")} />
    {!rows ? <View style={s.middle}>{error ? <><Small style={{ textAlign: "center" }}>{error}</Small><Button onPress={() => void load()}>Try again</Button></> : <ActivityIndicator color={colors.primary} />}</View>
      : <ScrollView contentContainerStyle={s.body}>
        {rows.map((d) => <View key={d.id} testID="device-row" style={s.card}>
          <View style={{ flex: 1 }}>
            <Body weight="700">{d.here ? "This one" : d.name}</Body>
            <Small style={{ marginTop: 2 }}>{deviceLine(d)}</Small>
            {d.new && <View style={s.new}><Small color={colors.warning} weight="700">New device</Small></View>}
          </View>
          {d.here ? <View style={s.here}><Small color={colors.success} weight="700">In use</Small></View>
            : <Pressable testID="device-sign-out" accessibilityRole="button" hitSlop={10} onPress={() => { setFailed(""); setAsked(d); }}><Small color={colors.destructive} weight="700">Sign out</Small></Pressable>}
        </View>)}
        {rows.some((d) => !d.here) && <Button testID="devices-others" variant="secondary" onPress={() => { setFailed(""); setAsked("others"); }}>Sign out everywhere else</Button>}
        <Small style={{ marginTop: 4 }}>If you do not know a device, sign it out and change your password.</Small>
      </ScrollView>}
    {!!asked && <BlurCard icon={LogOut} tone={colors.destructive} testID="device-ask" busy={busy} error={failed}
      title={asked === "others" ? "Sign out everywhere else?" : `Sign out ${asked.name}?`}
      message={asked === "others" ? "You stay signed in here. The other phones and computers are signed out and get no more notices." : "It is signed out at once and gets no more notices."}
      actions={[{ label: "Sign out", go: () => void signOut(), tone: colors.destructive }, { label: "Cancel", go: () => setAsked(null) }]} onBack={() => { if (!busy) setAsked(null); }} />}
  </View>;
}

const s = StyleSheet.create({
  middle: { flex: 1, alignItems: "center", justifyContent: "center", padding: 28, gap: 14 },
  body: { padding: 16, paddingBottom: 40, gap: 10, width: "100%", maxWidth: 720, alignSelf: "center" },
  card: { padding: 16, borderRadius: radii.xl, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card, flexDirection: "row", alignItems: "center", gap: 12 },
  new: { alignSelf: "flex-start", marginTop: 8, paddingHorizontal: 10, paddingVertical: 4, borderRadius: 999, backgroundColor: colors.warning + "1F" },
  here: { paddingHorizontal: 10, paddingVertical: 4, borderRadius: 999, backgroundColor: colors.success + "1F" },
});
