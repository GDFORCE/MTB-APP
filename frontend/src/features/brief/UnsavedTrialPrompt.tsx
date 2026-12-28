// "This trial is not saved": shown once per sign-in on the home dashboard when the user read a protocol in
// Add Trial but never pressed Save trial. The server keeps it as their draft (GET /brief/drafts) until the trial
// is saved or they discard it. "Save trial" reopens Add Trial where they left off.
import React, { useEffect, useState } from "react";
import { Pressable, ScrollView, StyleSheet, Text, View } from "react-native";
import { Modal } from "@/src/components/Modal";
import { useRouter } from "expo-router";
import { useAuth } from "@/src/auth/AuthContext";
import { FOCUS as G } from "@/src/features/common/focus";
import { fonts } from "@/src/theme/tokens";
import { discardTrialDraft, listTrialDrafts, type TrialDraft } from "./api";
import { untag } from "./timeline";

// The pop-up comes back after logging in again, not on every visit to the dashboard.
let asked = 0;
const CAN_ADD = new Set(["sponsor", "cro", "pi"]);

export function UnsavedTrialPrompt() {
  const { user, session } = useAuth();
  const router = useRouter();
  const [drafts, setDrafts] = useState<TrialDraft[]>([]);
  const [confirmDiscard, setConfirmDiscard] = useState(false);
  const [busy, setBusy] = useState(false);

  useEffect(() => {
    if (!user || !(CAN_ADD.has(user.role) || user.org_admin) || asked === session) return;
    asked = session;
    listTrialDrafts().then(setDrafts).catch(() => setDrafts([]));
  }, [user, session]);

  const draft = drafts[0];
  if (!draft) return null;
  const name = untag(draft.title) || draft.protocolId || draft.fileName || "A protocol";
  const close = () => { setDrafts([]); setConfirmDiscard(false); };
  const others = drafts.length - 1;

  return <Modal visible transparent animationType="fade" onRequestClose={close}>
    <View style={st.backdrop}>
      <ScrollView style={st.box} contentContainerStyle={st.card} testID="unsaved-trial-prompt">
        <Text style={st.eyebrow}>Not saved</Text>
        <Text style={st.title}>This trial is not saved</Text>
        <Text style={st.text}>
          {`“${name}” ${draft.status === "questions" ? "is waiting for your answers to a few questions" : "was read from the protocol"}, but the trial was never saved. Do you want to save it now?`}
        </Text>
        {others > 0 && <Text style={st.meta}>{`You have ${others} more unsaved trial${others === 1 ? "" : "s"}.`}</Text>}

        <Pressable accessibilityRole="button" testID="unsaved-trial-save" style={st.primary}
          onPress={() => { close(); router.push({ pathname: "/(app)/sponsor/add-trial", params: { draft: draft.fileSha256 } }); }}>
          <Text style={st.primaryText}>Save trial</Text>
        </Pressable>
        <Pressable accessibilityRole="button" testID="unsaved-trial-later" style={st.secondary} onPress={close}>
          <Text style={st.secondaryText}>Not now</Text>
        </Pressable>
        <Pressable accessibilityRole="button" testID="unsaved-trial-discard" disabled={busy} hitSlop={8} style={{ alignSelf: "center", marginTop: 4 }}
          onPress={async () => {
            if (!confirmDiscard) { setConfirmDiscard(true); return; }
            setBusy(true);
            try { await discardTrialDraft(draft.fileSha256); setDrafts((d) => d.slice(1)); setConfirmDiscard(false); }
            catch { close(); }
            finally { setBusy(false); }
          }}>
          <Text style={st.discard}>{confirmDiscard ? "Tap again to discard it" : "Discard this trial"}</Text>
        </Pressable>
      </ScrollView>
    </View>
  </Modal>;
}

const st = StyleSheet.create({
  backdrop: { flex: 1, backgroundColor: "rgba(15, 27, 45, 0.45)", alignItems: "center", justifyContent: "center", padding: 24 },
  box: { flexGrow: 0, width: "100%", maxWidth: 420, backgroundColor: "#FFFFFF", borderRadius: 20 },
  card: { padding: 22, gap: 10 },
  eyebrow: { color: G.amberInk, fontFamily: fonts.semibold, fontSize: 11, letterSpacing: 1.2, textTransform: "uppercase" },
  title: { color: G.ink, fontFamily: fonts.semibold, fontSize: 20 },
  text: { color: G.ink, fontFamily: fonts.regular, fontSize: 15, lineHeight: 21 },
  meta: { color: G.muted, fontFamily: fonts.regular, fontSize: 13 },
  primary: { marginTop: 8, minHeight: 48, borderRadius: 12, backgroundColor: G.accent, alignItems: "center", justifyContent: "center" },
  primaryText: { color: "#FFFFFF", fontFamily: fonts.semibold, fontSize: 16 },
  secondary: { minHeight: 46, borderRadius: 12, borderWidth: 1, borderColor: G.line, alignItems: "center", justifyContent: "center" },
  secondaryText: { color: G.ink, fontFamily: fonts.semibold, fontSize: 15 },
  discard: { color: G.redInk, fontFamily: fonts.semibold, fontSize: 13 },
});
