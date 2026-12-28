// "p. 12" opened (no. 239): the protocol's words for that visit or event, then the whole page as a picture. Where no words
// were kept, the page opens at once.
import React, { useCallback, useEffect, useRef, useState } from "react";
import { ActivityIndicator, Image, Pressable, ScrollView, StyleSheet, Text, View } from "react-native";
import { api } from "@/src/api/client";
import { fonts } from "@/src/theme/tokens";
import { FlowButton, FlowSheet, flowStyles as f } from "@/src/features/common/FlowScreen";
import { FOCUS as G } from "@/src/features/common/focus";
import type { BriefView } from "./api";
import { marked, type Source } from "./protocolWords";
import { errorText } from "./recordApi";

/** Where the page comes from: a saved trial, or a reading that is not saved yet. */
export type PagesOf = { trial: string } | { job: string };
type Shot = { page: number; pages: number; width: number; height: number; image: string };

export function ProtocolPage({ of, view, source, onClose }: { of: PagesOf; view: BriefView; source: Source | null; onClose: () => void }) {
  const words = source ? view.words?.[source.id] ?? [] : [];
  const first = words[0]?.page ?? source?.pages[0] ?? 1;
  const [page, setPage] = useState<number | null>(null);      // the whole page shown; null = the words
  const [shot, setShot] = useState<Shot | null>(null);
  const [error, setError] = useState("");
  const [large, setLarge] = useState(false);
  const [wide, setWide] = useState(0);
  const asked = useRef(0);
  const base = "trial" in of ? `/trials/${of.trial}/brief/pages` : `/brief/jobs/${of.job}/pages`;

  const open = useCallback(async (number: number) => {
    const mine = ++asked.current;
    setPage(number); setError(""); setShot(null);
    try {
      const got = (await api.get(`${base}/${number}`)).data as Shot;
      if (mine === asked.current) setShot(got);
    } catch (e: any) { if (mine === asked.current) setError(errorText(e, "This page could not be opened. Try again.")); }
  }, [base]);

  const id = source?.id;
  const none = !words.length;
  useEffect(() => {
    asked.current += 1;
    setPage(null); setShot(null); setError(""); setLarge(false);
    if (id && none) void open(first);
  }, [id, none, first, open]);

  const width = large ? wide * 2 : wide;
  return <FlowSheet visible={!!source} title={`Protocol, page ${page ?? first}`} onClose={onClose}>
    {!!source && <View testID="protocol-page" style={{ gap: 14 }}>
      <Text style={f.hint}>{source.name}</Text>
      {page == null ? <>
        {words.map((w, i) => <View key={i} style={s.quote}>
          {(words.length > 1 || w.page !== first) && <Text style={s.where}>{`Page ${w.page}${w.table ? " · visit table" : ""}`}</Text>}
          <Text style={s.words} testID={`protocol-words-${i}`}>
            {marked(w.text, source.visit).map((p, k) => <Text key={k} style={p.on ? s.mark : undefined}>{p.text}</Text>)}
          </Text>
        </View>)}
        {[...new Set(words.map((w) => w.page))].map((n, _, all) => <FlowButton key={n} testID={`protocol-open-${n}`} variant="secondary"
          label={all.length > 1 ? `Open page ${n}` : "Open the whole page"} onPress={() => void open(n)} />)}
      </> : <>
        <View onLayout={(e) => setWide(e.nativeEvent.layout.width)}>
          {!shot && !error && <ActivityIndicator color={G.accent} style={{ marginVertical: 60 }} />}
          {!!error && <View style={{ gap: 12 }}><Text style={f.error}>{error}</Text>
            <FlowButton label="Try again" variant="secondary" onPress={() => void open(page)} /></View>}
          {!!shot && wide > 0 && <ScrollView horizontal scrollEnabled={large} showsHorizontalScrollIndicator={large}>
            <Image source={{ uri: shot.image }} accessibilityLabel={`Page ${shot.page} of the protocol`} testID="protocol-picture"
              style={{ width, height: width * shot.height / shot.width, backgroundColor: "#FFFFFF" }} resizeMode="contain" />
          </ScrollView>}
        </View>
        {!!shot && <View style={s.bar}>
          <Step label="‹ Page before" off={page <= 1} onPress={() => void open(page - 1)} />
          <Step label={large ? "Smaller" : "Larger"} onPress={() => setLarge(!large)} />
          <Step label="Next page ›" off={page >= shot.pages} onPress={() => void open(page + 1)} />
        </View>}
        {words.length > 0 && <FlowButton label="Back to the words" variant="secondary" onPress={() => { asked.current += 1; setPage(null); }} />}
      </>}
    </View>}
  </FlowSheet>;
}

function Step({ label, onPress, off }: { label: string; onPress: () => void; off?: boolean }) {
  return <Pressable accessibilityRole="button" disabled={off} onPress={onPress} hitSlop={8} style={{ minHeight: 40, justifyContent: "center", opacity: off ? 0.35 : 1 }}>
    <Text style={{ color: G.accent, fontFamily: fonts.semibold, fontSize: 14 }}>{label}</Text>
  </Pressable>;
}

const s = StyleSheet.create({
  quote: { gap: 6, padding: 16, borderRadius: 12, borderWidth: 1, borderColor: G.line },
  where: { color: G.muted, fontFamily: fonts.medium, fontSize: 12 },
  words: { color: G.ink, fontFamily: "serif", fontSize: 16, lineHeight: 25 },
  mark: { backgroundColor: "#FCE38A" },
  bar: { flexDirection: "row", justifyContent: "space-between", alignItems: "center" },
});
