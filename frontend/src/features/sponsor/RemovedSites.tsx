// The hospitals a sponsor or CRO took out of a trial, under the running ones: when, how many patients go on there, and for
// the administrator "Add again" (owner, 2026-12-28).
import React, { useState } from "react";
import { ActivityIndicator, Pressable, StyleSheet, Text, View } from "react-native";
import { api } from "@/src/api/client";
import { errorText } from "@/src/api/errorText";
import { refused, say } from "@/src/lib/messages";
import { colors, fonts } from "@/src/theme/tokens";
import { removedLine } from "./removeSite";

export type RemovedSite = { id: string; name: string; removed_at: string; patients: number; can_add_again: boolean };

export function RemovedSites({ trialId, sites, onChanged }: { trialId: string; sites: RemovedSite[]; onChanged: () => void }) {
  const [busy, setBusy] = useState("");
  const again = async (site: RemovedSite) => {
    if (busy) return;
    setBusy(site.id);
    try {
      await api.post(`/sponsor/trials/${trialId}/sites/${site.id}/again`);
      say(`${site.name} is in the trial again`);
      onChanged();
    } catch (e) { refused(errorText(e, "Couldn't add the hospital again. Try again.")); }
    finally { setBusy(""); }
  };
  return (
    <View testID="removed-sites" style={s.box}>
      <Text style={s.label}>Removed</Text>
      {sites.map((site) => (
        <View key={site.id} style={s.row}>
          <Text style={s.text}>{`${site.name}, ${removedLine(site.removed_at, site.patients)}`}</Text>
          {site.can_add_again && (
            <Pressable testID={`add-again-${site.id}`} accessibilityRole="button" disabled={!!busy} onPress={() => void again(site)} hitSlop={10}>
              {busy === site.id ? <ActivityIndicator size="small" color={colors.primary} /> : <Text style={s.again}>Add again</Text>}
            </Pressable>
          )}
        </View>
      ))}
    </View>
  );
}

const s = StyleSheet.create({
  box: { marginTop: 4, gap: 8 },
  label: { fontFamily: fonts.semibold, fontSize: 12, color: colors.mutedFg },
  row: { flexDirection: "row", alignItems: "center", gap: 12, padding: 12, borderRadius: 14, backgroundColor: colors.surface },
  text: { flex: 1, fontFamily: fonts.regular, fontSize: 12.5, lineHeight: 18, color: colors.mutedFg },
  again: { fontFamily: fonts.semibold, fontSize: 13, color: colors.primary },
});
