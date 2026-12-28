// "Add people to SC-101": the PIs and coordinators of one's own organization who are not on the trial yet.
import React, { useCallback, useEffect, useState } from "react";
import { ActivityIndicator, View } from "react-native";
import { useRouter } from "expo-router";
import { errorText } from "@/src/api/errorText";
import { useAuth } from "@/src/auth/AuthContext";
import { PrimaryButton, Sheet } from "@/src/components/org-admin-kit";
import { Small } from "@/src/components/ui";
import { say } from "@/src/lib/messages";
import { colors } from "@/src/theme/tokens";
import { addToTeam, candidates } from "./api";
import { PeopleList } from "./PeopleList";
import { addButton, addedText, chosenBody, type Candidates } from "./words";

export function AddPeopleSheet({ trialId, trialName, onClose, onDone }: {
  trialId: string; trialName: string; onClose: () => void; onDone: () => Promise<void> | void;
}) {
  const router = useRouter();
  const sponsor = useAuth().user?.role === "sponsor";      // its members, not PIs and coordinators
  const [from, setFrom] = useState<Candidates | null>(null);
  const [picked, setPicked] = useState<string[]>([]);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      const got = await candidates(trialId);
      setFrom(got); setPicked((now) => now.filter((id) => got.people.some((p) => p.id === id))); setError("");
    } catch (e) { setError(errorText(e, "Couldn't load your colleagues. Check your internet and try again.")); }
  }, [trialId]);
  useEffect(() => { void load(); }, [load]);

  const add = async () => {
    if (!from || !picked.length || busy) return;
    setBusy(true); setError("");
    try {
      const added = await addToTeam(trialId, chosenBody(from.people, picked));
      await onDone();
      onClose();
      say(addedText(added, trialName));
    } catch (e: any) {
      const why = errorText(e, "Couldn't add them. Check your internet and try again.");
      if (e?.response?.status === 409 || e?.response?.status === 403) await load();   // somebody joined, left or was added meanwhile
      setError(why); setBusy(false);
    }
  };
  const invite = () => { onClose(); router.push({ pathname: "/(app)/clinical/invite-member", params: { trialId } }); };

  return (
    <Sheet open onClose={busy ? () => undefined : onClose} title={`Add people to ${trialName}`}>
      {from ? <>
        <Small style={{ marginBottom: 14, lineHeight: 19 }}>
          {from.nobody_works_here ? `${from.organization} has no ${sponsor ? "members besides its administrators" : "PI or coordinator"} yet. Invite one first.`
            : sponsor ? `Members of ${from.organization} who do not have this trial yet. They see it at once, with its hospitals and patient numbers.`
            : `People of ${from.organization} who are not on this trial yet. They can work on it at once.`}
        </Small>
        <PeopleList from={from} picked={picked} onPicked={setPicked} busy={busy} onInvite={from.invite === "none" ? undefined : invite} />
      </> : error ? null : <ActivityIndicator color={colors.primary} style={{ marginVertical: 28 }} />}
      {error ? <Small testID="team-add-error" color={colors.destructive} style={{ marginTop: 8, lineHeight: 19 }}>{error}</Small> : null}
      <View testID="team-add" style={{ marginTop: 14 }}>
        {from ? <PrimaryButton label={addButton(picked.length)} disabled={!picked.length} loading={busy} gradient={false} onPress={() => void add()} />
          : error ? <PrimaryButton label="Try again" gradient={false} onPress={() => { setError(""); void load(); }} /> : null}
      </View>
    </Sheet>
  );
}
