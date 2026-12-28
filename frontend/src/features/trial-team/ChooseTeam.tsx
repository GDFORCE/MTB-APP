// The last page of Add Trial for an administrator who is not a PI or coordinator: "Who works on this trial?"
import React, { useCallback, useState } from "react";
import { ActivityIndicator, Pressable, Text, View } from "react-native";
import { useFocusEffect } from "expo-router";
import { errorText } from "@/src/api/errorText";
import { FOCUS as G } from "@/src/features/common/focus";
import { flowStyles as f } from "@/src/features/common/FlowScreen";
import { candidates } from "./api";
import { PeopleList } from "./PeopleList";
import type { Candidates } from "./words";

export function ChooseTeam({ from, onLoaded, picked, onPicked, onInvite, busy }: {
  from: Candidates | null; onLoaded: (list: Candidates) => void; picked: string[]; onPicked: (ids: string[]) => void; onInvite: () => void; busy: boolean;
}) {
  const [error, setError] = useState("");
  const load = useCallback(async () => {
    try { onLoaded(await candidates()); setError(""); }
    catch (e) { setError(errorText(e, "Couldn't load your colleagues. Check your internet and try again.")); }
  }, [onLoaded]);
  // Again when coming back from "Invite someone new": the invited person can be chosen then.
  useFocusEffect(useCallback(() => { void load(); }, [load]));
  return (
    <View style={{ marginTop: 24 }}>
      {error ? <Pressable testID="team-retry" accessibilityRole="button" onPress={() => void load()}><Text style={f.error}>{error} Tap to try again.</Text></Pressable> : null}
      {!from && !error ? <ActivityIndicator color={G.accent} /> : null}
      {from?.nobody_works_here ? <Text testID="team-nobody" style={[f.hint, { fontSize: 15, lineHeight: 22, marginBottom: 14 }]}>
        {from.smo ? "Your hospitals have no PI or coordinator yet. Invite one first." : "Your hospital has no PI or coordinator yet. Invite one first."}</Text> : null}
      {from ? <PeopleList from={from} picked={picked} onPicked={onPicked} onInvite={onInvite} busy={busy} /> : null}
    </View>
  );
}
