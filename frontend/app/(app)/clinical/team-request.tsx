// The page a notice "Dr. X wants to invite Y" opens. The administrator answers here; whoever asked sees what became of it.
import React, { useCallback, useState } from "react";
import { ScrollView, View } from "react-native";
import { useLocalSearchParams, useRouter } from "expo-router";
import { errorText } from "@/src/api/errorText";
import { ErrorCard, Loading } from "@/src/components/org-admin-kit";
import { ScreenContainer, ScreenHeader } from "@/src/components/ScreenHeader";
import { Body, Button, Card, Small } from "@/src/components/ui";
import { teamRequest, type TeamRequest } from "@/src/features/trial-team/api";
import { TeamRequestCard } from "@/src/features/trial-team/TeamRequestCard";
import { requestState, requestUnder } from "@/src/features/trial-team/words";
import { useLive } from "@/src/hooks/use-live";
import { useReconnect } from "@/src/hooks/use-reconnect";
import { spacing } from "@/src/theme/tokens";

export default function TeamRequestPage() {
  const router = useRouter();
  const { id } = useLocalSearchParams<{ id?: string }>();
  const [ask, setAsk] = useState<TeamRequest | null>(null);
  const [error, setError] = useState("");
  const load = useCallback(async () => {
    try { setAsk(await teamRequest(String(id || ""))); setError(""); }
    catch (e) { setError(errorText(e, "Couldn't load this request. Check your internet and try again.")); }
  }, [id]);
  useLive(load, 0);
  useReconnect(load);

  const title = ask ? `${ask.asked_by_name} wants to invite ${ask.full_name}` : "";
  return (
    <ScreenContainer>
      <ScreenHeader eyebrow="Trial team" title="New person" />
      <ScrollView contentContainerStyle={{ padding: spacing.md, gap: 12 }}>
        {!ask ? (error ? <ErrorCard message={error} onRetry={() => void load()} /> : <Loading />) : (
          <Card style={{ padding: 0, overflow: "hidden" }}>
            {ask.can_answer ? (
              <TeamRequestCard id={ask.id} title={title} under={requestUnder(ask)} email={ask.email} problem={ask.problem} name={ask.full_name}
                asker={ask.asked_by_name} onAnswered={load} />
            ) : (
              <View testID="team-request-state" style={{ padding: 14, gap: 4 }}>
                <Body weight="700">{title}</Body>
                <Small>{requestUnder(ask)}</Small>
                <Small>{ask.email}</Small>
                <Body weight="600" style={{ marginTop: 10 }}>{requestState(ask)}</Body>
                {ask.trials[0] ? <Button variant="secondary" style={{ marginTop: 14 }} testID="team-request-trial"
                  onPress={() => router.push({ pathname: "/(app)/clinical/trial-summary", params: { id: ask.trials[0].id } })}>Open the trial</Button> : null}
              </View>
            )}
          </Card>
        )}
      </ScrollView>
    </ScreenContainer>
  );
}
