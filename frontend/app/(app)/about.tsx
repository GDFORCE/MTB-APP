// "About and security" (owner, 2026-12-28, no. 297): what the app is for, how data is kept, and the real versions.
import React, { useCallback, useState } from "react";
import { ActivityIndicator, Pressable, ScrollView, StyleSheet, View } from "react-native";
import Constants from "expo-constants";
import { router } from "expo-router";
import { ScreenHeader } from "@/src/components/ScreenHeader";
import { Body, Eyebrow, Small } from "@/src/components/ui";
import { api } from "@/src/api/client";
import { errorText } from "@/src/api/errorText";
import { useLive } from "@/src/hooks/use-live";
import { useReconnect } from "@/src/hooks/use-reconnect";
import { KEPT, KEPT_SHORT, WHAT_FOR } from "@/src/features/account/aboutText";
import { colors, radii } from "@/src/theme/tokens";

type About = { server: string; change: string; ai: { maker: string; models: string[] }; news: { version: string; date?: string; lines: string[] }[] };

export default function AboutAndSecurity() {
  const [about, setAbout] = useState<About | null>(null);
  const [error, setError] = useState("");
  const [kept, setKept] = useState(false);
  const [news, setNews] = useState(false);
  const load = useCallback(async () => {
    try { setAbout((await api.get("/system/about")).data); setError(""); }
    catch (e) { setError(errorText(e, "The version of the server could not be read.")); }
  }, []);
  useLive(load, 0);
  useReconnect(load);
  const back = () => kept ? setKept(false) : news ? setNews(false) : router.canGoBack() ? router.back() : router.replace("/");

  return <View style={{ flex: 1, backgroundColor: colors.background }}>
    <ScreenHeader eyebrow="MyTrialBoard" title={kept ? "How your data is kept" : news ? "What is new" : "About and security"} onBack={back} />
    <ScrollView key={kept ? "kept" : news ? "news" : "about"} contentContainerStyle={s.body}>
      {kept ? KEPT.map((k) => <View key={k.title} style={s.card}><Body weight="700">{k.title}</Body><Small style={s.text}>{k.text}</Small></View>)
        : news ? about?.news.map((n) => <View key={n.version} style={s.card}><Body weight="700">{[n.version, n.date].filter(Boolean).join(" · ")}</Body>
          {n.lines.map((line) => <Small key={line} style={s.text}>• {line}</Small>)}</View>)
        : <>
          <View style={s.card}><Body weight="700">What the app is for</Body><Small style={s.text}>{WHAT_FOR}</Small></View>
          <Pressable testID="about-kept" accessibilityRole="button" onPress={() => setKept(true)} style={({ pressed }) => [s.card, pressed && { opacity: 0.7 }]}>
            <Body weight="700">How your data is kept</Body><Small style={s.text}>{KEPT_SHORT}</Small><Small color={colors.primary} weight="700" style={{ marginTop: 6 }}>Read ›</Small>
          </Pressable>
          <Eyebrow color={colors.mutedFg} style={{ marginTop: 8, marginLeft: 4 }}>Version</Eyebrow>
          <View style={s.card} testID="about-version">
            <Body>App {Constants.expoConfig?.version || "not known"}{about ? ` · Server ${about.server}${about.change ? ` (${about.change})` : ""}` : ""}</Body>
            {about ? <Small style={s.text}>AI that reads protocols: {about.ai.maker} {about.ai.models.join(" and ")}</Small>
              : error ? <Small style={s.text}>{error}</Small> : <ActivityIndicator style={{ alignSelf: "flex-start", marginTop: 8 }} color={colors.primary} />}
            {!!about?.news.length && <Pressable testID="about-news" accessibilityRole="button" hitSlop={8} onPress={() => setNews(true)}><Small color={colors.primary} weight="700" style={{ marginTop: 6 }}>What is new ›</Small></Pressable>}
          </View>
        </>}
    </ScrollView>
  </View>;
}

const s = StyleSheet.create({
  body: { padding: 16, paddingBottom: 40, gap: 10, width: "100%", maxWidth: 720, alignSelf: "center" },
  card: { padding: 16, borderRadius: radii.xl, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card },
  text: { marginTop: 4, lineHeight: 20 },
});
