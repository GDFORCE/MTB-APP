// Every 3 months an administrator goes through the people of the organization: Keep or Remove (owner, 2026-12-28, no. 300).
import React, { useCallback, useState } from "react";
import { ScrollView, StyleSheet, View } from "react-native";
import { useRouter } from "expo-router";
import { api } from "@/src/api/client";
import { bypassApiCache } from "@/src/api/cache";
import { errorText } from "@/src/api/errorText";
import { ErrorCard, Loading, useOrgContext } from "@/src/components/org-admin-kit";
import { RefreshControl } from "@/src/components/RefreshControl";
import { ScreenContainer, ScreenHeader } from "@/src/components/ScreenHeader";
import { Pill } from "@/src/components/list-parts";
import { Body, Button, Card, Small } from "@/src/components/ui";
import { HandoverSheet } from "@/src/features/org-admin/HandoverSheet";
import { movedWords } from "@/src/features/org-admin/handover";
import { plural } from "@/src/features/org-admin/model";
import { lastSeen, longDay } from "@/src/features/org-admin/whyChanged";
import { useLive } from "@/src/hooks/use-live";
import { useReconnect } from "@/src/hooks/use-reconnect";
import { notLoaded, refused, say, solved } from "@/src/lib/messages";
import { colors, spacing } from "@/src/theme/tokens";

type Person = { id: string; name: string; role: string; admin: boolean; you: boolean; answer: "keep" | "removed" | null; by: string; trials: number | null; last_seen: string | null };
type List = { open: boolean; org: string; due?: string; done?: number; all?: number; people?: Person[]; finished?: string | null };
const ROLE: Record<string, string> = { pi: "PI", crc: "CRC", sponsor: "Sponsor", cro: "CRO", smo: "SMO", site: "Site team" };

export default function WhoMayGetIn() {
  const router = useRouter();
  const { orgId, orgType, orgName, loading: finding, error: noOrg, retry } = useOrgContext();
  const [list, setList] = useState<List | null>(null);
  const [error, setError] = useState("");
  const [saving, setSaving] = useState("");
  const [leaving, setLeaving] = useState<Person | null>(null);
  const [refreshing, setRefreshing] = useState(false);
  const path = `/org/${orgId}/access-review`;

  const load = useCallback(async () => {
    if (!orgId) return;
    try { setList((await api.get<List>(`/org/${orgId}/access-review`)).data); setError(""); solved("access-review"); }
    catch (e) {
      const text = errorText(e, "Couldn't load the list. Please try again.");
      setError(text);
      notLoaded(text, { key: "access-review", again: () => void load() });
    }
  }, [orgId]);
  useLive(load, 0);
  useReconnect(load);

  const keep = async (p: Person) => {
    if (saving) return;
    setSaving(p.id);
    try { setList((await api.post<List>(`${path}/${p.id}/keep`)).data); }
    catch (e) { refused(errorText(e, "Couldn't save this. Please try again.")); bypassApiCache(); await load(); }
    finally { setSaving(""); }
  };
  const under = (p: Person) => [ROLE[p.role] ?? p.role, p.admin ? "Administrator" : "", p.trials === null ? "" : plural(p.trials, "trial"), lastSeen(p.last_seen)].filter(Boolean).join(" · ");

  return (
    <ScreenContainer>
      <ScreenHeader eyebrow="Organization admin" title="Who may still get in?" onBack={() => router.canGoBack() ? router.back() : router.replace("/")} />
      <ScrollView testID="access-review" contentContainerStyle={s.page}
        refreshControl={<RefreshControl refreshing={refreshing} tintColor={colors.primary} onRefresh={async () => { setRefreshing(true); bypassApiCache(); await load(); setRefreshing(false); }} />}>
        {!finding && (noOrg || !orgId) ? <ErrorCard message={noOrg || "Your organization was not found."} onRetry={retry} />
          : !list ? error ? <ErrorCard message={error} onRetry={() => void load()} /> : <Loading />
            : !list.open ? <View testID="review-finished"><Card><Body weight="600">{list.finished ? "The list is finished" : "Nothing to do now"}</Body>
              <Small style={{ marginTop: 4 }}>The app asks again every 3 months who may still open {list.org || orgName}.</Small></Card></View>
              : <>
                <Small style={{ marginBottom: 12 }}>{`${list.org} · please finish by ${longDay(list.due || "")}`}</Small>
                {(list.people ?? []).map((p) => (
                  <View key={p.id} testID={`review-${p.id}`} style={{ marginBottom: 10 }}><Card>
                    <View style={s.top}>
                      <View style={{ flex: 1, minWidth: 0 }}>
                        <Body weight="600">{p.name}</Body>
                        <Small style={{ marginTop: 2 }}>{under(p)}</Small>
                        {p.by ? <Small style={{ marginTop: 2 }}>{`Answered by ${p.by}`}</Small> : null}
                      </View>
                      {p.answer ? <Pill>{p.answer === "keep" ? "Keep" : "Removed"}</Pill> : null}
                    </View>
                    {p.answer ? null : p.you ? <Small testID="review-you" style={{ marginTop: 10 }}>This is you. Another administrator answers for you.</Small> : (
                      <View style={s.buttons}>
                        <View style={{ flex: 1 }}><Button testID={`keep-${p.id}`} variant="secondary" loading={saving === p.id} disabled={!!saving} onPress={() => void keep(p)}>Keep</Button></View>
                        <View style={{ flex: 1 }}><Button testID={`remove-${p.id}`} style={{ backgroundColor: colors.destructive }} disabled={!!saving} onPress={() => setLeaving(p)}>Remove</Button></View>
                      </View>
                    )}
                  </Card></View>
                ))}
                <Small testID="review-count">{`${list.done} of ${list.all} done`}</Small>
              </>}
      </ScrollView>
      {leaving ? <HandoverSheet name={leaving.name} path={`/org/${orgId}/members/${leaving.id}`} onClose={() => setLeaving(null)}
        onInvite={() => { setLeaving(null); router.push("/(app)/clinical/invite-member"); }}
        leaving={{ title: `Remove ${leaving.name}?`, button: "Remove", kind: orgType,
          message: `They can no longer open ${list?.org || orgName} or its trials.${leaving.admin ? " They are also an admin here." : ""} Their work stays in the records.` }}
        onDone={async (given) => { say([`${leaving.name} is removed.`, movedWords(given)].filter(Boolean).join(" ")); setLeaving(null); bypassApiCache(); await load(); }} /> : null}
    </ScreenContainer>
  );
}

const s = StyleSheet.create({
  page: { width: "100%", maxWidth: 820, alignSelf: "center", padding: spacing.md, paddingBottom: spacing.xxl },
  top: { flexDirection: "row", alignItems: "center", gap: 10 },
  buttons: { flexDirection: "row", gap: 10, marginTop: 12 },
});
