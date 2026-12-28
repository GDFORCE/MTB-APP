// Only on a test system: the tester's own "today" (owner, 2026-12-28, no. 296).
import React, { useState } from "react";
import { ScrollView, StyleSheet, View } from "react-native";
import { Redirect, router } from "expo-router";
import { ScreenHeader } from "@/src/components/ScreenHeader";
import { Body, Button, Small } from "@/src/components/ui";
import { readAgain } from "@/src/api/cache";
import { errorText } from "@/src/api/errorText";
import { DayPicker } from "@/src/features/brief/VisitSheet";
import { deviceToday } from "@/src/features/brief/recordApi";
import { refused } from "@/src/lib/messages";
import { setDay, useSystem } from "@/src/lib/system";
import { colors, radii } from "@/src/theme/tokens";

export default function TestDay() {
  const { test, day } = useSystem();
  const [picked, setPicked] = useState(day || deviceToday());
  const [busy, setBusy] = useState(false);
  if (!test) return <Redirect href="/" />;
  const save = async (next: string) => {
    setBusy(true);
    try { await setDay(next); readAgain(); router.replace("/"); }
    catch (e) { refused(errorText(e, "The day was not changed. Please try again.")); }
    finally { setBusy(false); }
  };
  return <View style={{ flex: 1, backgroundColor: colors.background }}>
    <ScreenHeader eyebrow="Test system" title="Today" onBack={() => router.canGoBack() ? router.back() : router.replace("/")} />
    <ScrollView contentContainerStyle={s.body}>
      <View style={s.card}>
        <Body>Choose the day the app should work with. It changes “today” and “late” for you only, not for other testers.</Body>
        <Small style={{ marginTop: 8 }}>Reminders, codes, invitations and the audit trail keep the real day.</Small>
        <View style={{ marginTop: 14 }}><DayPicker testID="test-day" value={picked} onChange={setPicked} /></View>
        <View style={{ marginTop: 16, gap: 10 }}>
          <Button testID="test-day-save" loading={busy} onPress={() => void save(picked)}>Use this day</Button>
          {!!day && <Button testID="test-day-real" variant="secondary" disabled={busy} onPress={() => void save("")}>Back to the real day</Button>}
        </View>
      </View>
    </ScrollView>
  </View>;
}

const s = StyleSheet.create({
  body: { padding: 16, width: "100%", maxWidth: 560, alignSelf: "center" },
  card: { padding: 16, borderRadius: radii.xl, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card },
});
