// Terms and Privacy as one readable document each. With no internet: the copy this phone last loaded, else the built-in one.
//   GET /legal/terms | /legal/privacy  (audience=staff: the staff wording until an admin publishes a version)
import React, { useEffect, useState } from "react";
import { ActivityIndicator, AppState, Pressable, ScrollView, StyleSheet, Text, View } from "react-native";
import AsyncStorage from "@react-native-async-storage/async-storage";
import { api } from "@/src/api/client";
import { Body, Small } from "@/src/components/ui";
import { colors, fonts, spacing } from "@/src/theme/tokens";

type Kind = "terms" | "privacy";
type LegalDoc = { version: string; effective_date: string; blocks: { heading: string; body: string }[] };
const TABS: { key: Kind; label: string }[] = [{ key: "terms", label: "Terms" }, { key: "privacy", label: "Privacy" }];

const RETRY_MS = 5000;
const storageKey = (kind: Kind) => `mtb-legal-${kind}`;
// The server's own starting text (STAFF_TERMS_BLOCKS and DEFAULT_LEGAL in backend/server.py).
const BUILT_IN: Record<Kind, LegalDoc> = {
  terms: { version: "2.1", effective_date: "01 Jan 2025", blocks: [
    { heading: "1. Use of Application", body: "This platform helps research teams manage clinical-trial visit schedules, patient records, and communication." },
    { heading: "2. Data Privacy & Compliance", body: "All personal and clinical data is handled per applicable data-protection laws and used solely for clinical-trial management." },
    { heading: "3. Data Security", body: "We use encryption at rest and in transit. You are responsible for keeping your credentials confidential." },
    { heading: "4. Audit & Compliance", body: "All actions are logged for audit and may be shared with authorized regulators upon request." },
  ] },
  privacy: { version: "2.1", effective_date: "01 Jan 2025", blocks: [
    { heading: "Information We Collect", body: "We collect information you provide including contact details, trial-relevant health information, and usage data." },
    { heading: "How We Use Information", body: "To manage your trial participation, send reminders, and facilitate communication with your research team." },
    { heading: "Data Sharing", body: "Shared only with your designated research team and the trial sponsor as required by your protocol." },
    { heading: "Your Rights", body: "You may access, correct, or request deletion of your personal data at any time via your research team." },
  ] },
};
async function savedCopy(kind: Kind): Promise<LegalDoc> {
  try {
    const saved = JSON.parse((await AsyncStorage.getItem(storageKey(kind))) || "null");
    return Array.isArray(saved?.blocks) ? saved : BUILT_IN[kind];
  } catch { return BUILT_IN[kind]; }
}

const day = (value: string) => {
  const date = /^\d{4}-\d{2}-\d{2}/.test(value) ? new Date(`${value.slice(0, 10)}T00:00:00`) : null;
  return date ? date.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : value.replace(/^0/, "");
};
// A document published by the admin is one block named after its version ("ToS v2.2"), already shown above the text.
const heading = (text: string) => /^(ToS|Privacy) v[\d.]+$/.test(text) ? "" : text.replace(/^\d+\.\s*/, "");

export function LegalDocuments() {
  const [kind, setKind] = useState<Kind>("terms");
  const [docs, setDocs] = useState<Partial<Record<Kind, LegalDoc>>>({});
  const [latest, setLatest] = useState<Partial<Record<Kind, boolean>>>({});   // read from the server on this visit
  const doc = docs[kind];

  // The saved copy shows at once. Until the server has answered it is asked again every few seconds and on
  // coming back to the app, so the page updates by itself when the internet returns.
  useEffect(() => {
    if (latest[kind]) return;
    let open = true, asking = false;
    void savedCopy(kind).then((saved) => { if (open) setDocs((now) => now[kind] ? now : { ...now, [kind]: saved }); });
    const ask = async () => {
      if (asking) return;
      asking = true;
      try {
        const data = (await api.get<LegalDoc>(`/legal/${kind}`, { params: { audience: "staff" } })).data;
        AsyncStorage.setItem(storageKey(kind), JSON.stringify(data)).catch(() => undefined);
        if (open) { setDocs((now) => ({ ...now, [kind]: data })); setLatest((now) => ({ ...now, [kind]: true })); }
      } catch { /* still offline: the saved copy stays */ } finally { asking = false; }
    };
    void ask();
    const timer = setInterval(() => void ask(), RETRY_MS);
    const back = AppState.addEventListener("change", (state) => { if (state === "active") void ask(); });
    return () => { open = false; clearInterval(timer); back.remove(); };
  }, [kind, latest]);

  return (
    <ScrollView contentContainerStyle={s.page}>
      <View style={s.tabs}>
        {TABS.map((tab) => (
          <Pressable key={tab.key} testID={`legal-tab-${tab.key}`} accessibilityRole="tab" accessibilityState={{ selected: kind === tab.key }} onPress={() => setKind(tab.key)} style={[s.tab, kind === tab.key && s.tabOn]}>
            <Body weight="600" color={kind === tab.key ? colors.foreground : colors.mutedFg}>{tab.label}</Body>
          </Pressable>
        ))}
      </View>
      {doc ? (
        <View testID={`legal-${kind}`} style={s.card}>
          <Text style={s.title}>{kind === "terms" ? "Terms & Conditions" : "Privacy Policy"}</Text>
          <Small style={s.version}>{`Version ${doc.version} · From ${day(doc.effective_date)}`}</Small>
          {doc.blocks.map((block, index) => (
            <View key={index} style={s.section}>
              {heading(block.heading) ? <Text style={s.heading}>{`${index + 1}. ${heading(block.heading)}`}</Text> : null}
              <Text selectable style={s.text}>{block.body}</Text>
            </View>
          ))}
        </View>
      ) : <ActivityIndicator color={colors.primary} style={{ marginTop: 48 }} />}
    </ScrollView>
  );
}

const s = StyleSheet.create({
  page: { padding: spacing.md, paddingBottom: 48 },
  tabs: { flexDirection: "row", padding: 4, marginBottom: 14, borderRadius: 14, backgroundColor: colors.border },
  tab: { flex: 1, minHeight: 42, alignItems: "center", justifyContent: "center", borderRadius: 11 },
  tabOn: { backgroundColor: colors.card },
  card: { padding: 20, borderRadius: 20, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card },
  title: { fontFamily: fonts.bold, fontSize: 21, lineHeight: 27, color: colors.foreground },
  version: { marginTop: 4 },
  section: { marginTop: 18, paddingTop: 18, borderTopWidth: 1, borderTopColor: colors.border },
  heading: { fontFamily: fonts.semibold, fontSize: 16, lineHeight: 22, color: colors.foreground, marginBottom: 6 },
  text: { fontFamily: fonts.regular, fontSize: 15, lineHeight: 23, color: colors.mutedFg },
});
