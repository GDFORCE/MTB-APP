// "Sign out?": one pop-up for the staff profiles and the sponsor's.
import React, { useState } from "react";
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from "react-native";
import { Modal } from "@/src/components/Modal";
import { useRouter } from "expo-router";
import { LogOut } from "lucide-react-native";
import { useAuth } from "@/src/auth/AuthContext";
import { colors, fonts } from "@/src/theme/tokens";

export function SignOutPopup({ visible, onClose }: { visible: boolean; onClose: () => void }) {
  const router = useRouter();
  const { signOut } = useAuth();
  const [busy, setBusy] = useState(false);
  const close = () => { if (!busy) onClose(); };
  const go = async () => {
    if (busy) return;
    setBusy(true);
    try { await signOut(); onClose(); router.replace("/(auth)/welcome" as never); }
    finally { setBusy(false); }
  };
  return (
    <Modal visible={visible} transparent animationType="fade" onRequestClose={close}>
      <View style={s.dialogOverlay}>
        <Pressable accessibilityLabel="Close" style={StyleSheet.absoluteFill} onPress={close} />
        <View style={s.dialog} accessibilityViewIsModal>
          <View style={s.dialogIcon}><LogOut size={21} color={colors.destructive} /></View>
          <Text style={s.dialogTitle}>Sign out?</Text>
          <Text style={s.dialogText}>Are you sure? You will need to sign in again to use the app.</Text>
          <View style={s.dialogActions}>
            <Pressable testID="sign-out-cancel" accessibilityRole="button" onPress={close} disabled={busy} style={({ pressed }) => [s.dialogButton, s.dialogCancel, pressed && s.pressed]}><Text style={s.dialogCancelText}>Cancel</Text></Pressable>
            <Pressable testID="sign-out-confirm" accessibilityRole="button" onPress={go} disabled={busy} style={({ pressed }) => [s.dialogButton, s.dialogConfirm, pressed && s.pressed]}>{busy ? <ActivityIndicator size="small" color={colors.white} /> : <Text style={s.dialogConfirmText}>Sign Out</Text>}</Pressable>
          </View>
        </View>
      </View>
    </Modal>
  );
}

const s = StyleSheet.create({
  dialogOverlay: { flex: 1, alignItems: "center", justifyContent: "center", padding: 24, backgroundColor: "rgba(13,27,42,0.55)" }, dialog: { width: "100%", maxWidth: 360, padding: 22, borderRadius: 22, backgroundColor: colors.card },
  dialogIcon: { width: 46, height: 46, borderRadius: 23, alignItems: "center", justifyContent: "center", backgroundColor: colors.destructive + "14", marginBottom: 12 },
  dialogTitle: { color: colors.foreground, fontFamily: fonts.heading, fontSize: 18 }, dialogText: { marginTop: 6, color: colors.mutedFg, fontFamily: fonts.regular, fontSize: 13, lineHeight: 19 },
  dialogActions: { marginTop: 20, flexDirection: "row", gap: 10 }, dialogButton: { flex: 1, minHeight: 46, borderRadius: 14, alignItems: "center", justifyContent: "center" }, dialogCancel: { borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card }, dialogConfirm: { backgroundColor: colors.destructive },
  dialogCancelText: { color: colors.foreground, fontFamily: fonts.semibold, fontSize: 14 }, dialogConfirmText: { color: colors.white, fontFamily: fonts.bold, fontSize: 14 },
  pressed: { opacity: 0.82 },
});
