import React, { useEffect, useState } from "react";
import { View, ActivityIndicator, Pressable, StyleSheet } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { useLocalSearchParams, useRouter } from "expo-router";
import { AlertTriangle, Lock, Users } from "lucide-react-native";
import { colors, spacing } from "@/src/theme/tokens";
import { H1, Body, Small, Card } from "@/src/components/ui";
import { api } from "@/src/api/client";
import { unreachable } from "@/src/api/cache";
import { errorText } from "@/src/api/errorText";
import { useAuth } from "@/src/auth/AuthContext";
import { BlurCard } from "@/src/components/BlurCard";
import { SoftBackground } from "@/src/components/SoftBackground";

export default function JoinConversation() {
  const router = useRouter();
  const { token } = useLocalSearchParams<{ token: string }>();
  const [error, setError] = useState("");
  const [joining, setJoining] = useState(true);
  const [group, setGroup] = useState<{ title: string; people: number; organization: string; invited_by: string } | null>(null);
  const [joinError, setJoinError] = useState("");
  // Only staff put a patient in a group; a link opens it for patients who are already in it.
  const [refused, setRefused] = useState(false);
  const { user } = useAuth();   // may arrive after the answer: the link can be what starts the app
  const closed = refused && user?.role === "patient";

  const openChat = (id: string) => router.replace({ pathname: "/(app)/chat", params: { conversationId: id } });
  const join = async () => {
    setJoining(true); setJoinError("");
    try { openChat((await api.post(`/conversations/join/${token}`)).data.id); }
    catch (e) { setJoinError(errorText(e, "You did not join. Please try again.")); setJoining(false); }
  };
  /** Only asks which group it is: a link sent by mistake puts nobody into it. */
  const attempt = async () => {
    setJoining(true); setError(""); setRefused(false);
    try {
      const { data } = await api.get(`/conversations/join/${token}`);
      if (data.member) openChat(data.id); else setGroup(data);
    } catch (e: any) {
      setRefused(e?.response?.status === 403);
      const status = e?.response?.status;
      setError(e?.response?.data?.detail || (unreachable(e) ? "The app could not reach the server. Check your internet and try again."
        : status >= 500 ? "Something went wrong on our side. Try again in a moment." : "This invite link is invalid or has expired."));
    } finally {
      setJoining(false);
    }
  };

  useEffect(() => { attempt(); }, [token]);

  if (closed) return (
    <View style={{ flex: 1, backgroundColor: colors.background }}>
      <SoftBackground />
      <BlurCard testID="group-private" icon={Lock} tone={colors.violet} title="This group is private"
        message="Only the study team can add people to a group. To ask something, write to your doctor or coordinator."
        onBack={() => router.replace("/(app)/chat")}
        actions={[
          { label: "Message my team", go: () => router.replace({ pathname: "/(app)/chat", params: { compose: "1" } }) },
          { label: "Close", go: () => router.replace("/(app)/chat") },
        ]} />
    </View>
  );

  if (group) return (
    <View style={{ flex: 1, backgroundColor: colors.background }}>
      <SoftBackground />
      <BlurCard testID="group-join" icon={Users} title="Join this group?" busy={joining} error={joinError}
        message={[group.title, [`${group.people} ${group.people === 1 ? "person" : "people"}`, group.organization].filter(Boolean).join(" · "),
          group.invited_by ? `Invited by ${group.invited_by}` : ""].filter(Boolean).join("\n")}
        onBack={() => router.replace("/(app)/chat")}
        actions={[{ label: "Join", go: () => void join() }, { label: "No", go: () => router.replace("/(app)/chat") }]} />
    </View>
  );

  return (
    <SafeAreaView style={{ flex: 1, backgroundColor: colors.background, alignItems: "center", justifyContent: "center", padding: spacing.md }}>
      {joining ? (
        <View style={{ alignItems: "center", gap: 10 }}>
          <ActivityIndicator color={colors.primary} />
          <Small color={colors.mutedFg}>Opening the link…</Small>
        </View>
      ) : error ? (
        <Card style={{ width: "100%", alignItems: "center" }}>
          <AlertTriangle size={22} color={colors.destructive} style={{ marginBottom: 8 }} />
          <H1 style={{ textAlign: "center", fontSize: 20 }}>Couldn&apos;t open this group</H1>
          <Body style={{ textAlign: "center", marginTop: 6 }}>{error}</Body>
          <Pressable testID="join-retry" onPress={attempt} style={s.retryBtn}>
            <Small weight="700" color={colors.primary}>Try again</Small>
          </Pressable>
          <Pressable testID="join-back-to-messages" onPress={() => router.replace("/(app)/chat")} style={{ marginTop: 12 }}>
            <Small color={colors.mutedFg}>Back to Messages</Small>
          </Pressable>
        </Card>
      ) : null}
    </SafeAreaView>
  );
}

const s = StyleSheet.create({
  retryBtn: { marginTop: 14, paddingVertical: 10, paddingHorizontal: 18, borderRadius: 999, borderWidth: 1, borderColor: colors.primary + "44", backgroundColor: colors.primary + "0D" },
});
