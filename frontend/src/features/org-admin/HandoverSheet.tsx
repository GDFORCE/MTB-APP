// Someone leaves, or their patients go to colleagues: who takes over is asked for each hospital before anything is saved,
// so no patient is left with a PI or coordinator who no longer works here.
import React, { useEffect, useState } from "react";
import { ActivityIndicator, View } from "react-native";
import { api } from "@/src/api/client";
import { errorText } from "@/src/api/errorText";
import { Small } from "@/src/components/ui";
import { PrimaryButton, Sheet } from "@/src/components/org-admin-kit";
import { colors } from "@/src/theme/tokens";
import { SMO_OFFICE } from "./model";
import { choicesOf, firstPick, leavingQuery, moveCount, settled, type Elsewhere, type Given, type HandoverGroup, type HandoverPick, type HandoverPlan } from "./handover";
import { HandoverChoices } from "./HandoverChoices";
import { WhySheet } from "./WhySheet";

export function HandoverSheet({ name, path, leaving, places, onInvite, onClose, onDone }: {
  /** Whose patients they are; "" for the patients without a coordinator. */
  name: string;
  /** The person's address on the server: /org/{id}/members/{id}, /team/{id} or /org/{id}/no-coordinator. */
  path: string;
  /** What happens to the person; without it only the ticked patients move. Why is asked first (301): `kind` is the organization's type. */
  leaving?: { title: string; message: string; button: string; kind?: string | null };
  /** The hospitals where the person works from now on (they stay): only the patients of the others are asked about, and both
   * are saved together. */
  places?: string[];
  onInvite?: () => void;
  onClose: () => void; onDone: (given: Given[]) => Promise<void> | void;
}) {
  const [plan, setPlan] = useState<HandoverPlan | null>(null);
  const [pick, setPick] = useState<HandoverPick>({ to: {}, off: [] });
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [again, setAgain] = useState(0);
  const [why, setWhy] = useState("");
  const leaves = !!leaving || !!places;
  const asked = `${path}/handover${places ? leavingQuery(places) : leaves ? "?leaving=true" : ""}`;

  useEffect(() => {
    let on = true;
    api.get<HandoverPlan>(asked).then((r) => {
      if (!on) return;
      setPlan(r.data); setPick(firstPick(r.data));
    }).catch((e) => { if (on) setError(errorText(e, "Couldn't check this person's patients. Close this and try again.")); });
    return () => { on = false; };
  }, [asked, again]);

  const save = async () => {
    if (!plan) return;
    setBusy(true); setError("");
    try {
      const body = { choices: choicesOf(plan, pick, leaves) };
      const r = places ? await api.post(`${path}/assign-site`, { sites: places, ...body }) : leaves ? await api.delete(path, { data: { ...body, reason: why } }) : await api.post(`${path}/handover`, body);
      await onDone(r.data?.given ?? []);
    } catch (e: any) {
      setError(errorText(e, "Couldn't save this. Please try again.")); setBusy(false);
      // Something changed meanwhile: show how it is now, under the sentence that says so.
      if (e?.response?.status === 409) setAgain((n) => n + 1);
    }
  };

  // A colleague of another hospital of the SMO is given this one too, and can then be chosen here.
  const org = /^\/org\/[^/]+(?=\/members\/|\/no-coordinator)/.exec(path)?.[0];
  const give = async (person: Elsewhere, group: HandoverGroup) => {
    if (busy) return;
    setBusy(true); setError("");
    try {
      await api.post(`${org}/members/${person.id}/assign-site`, { sites: [...person.sites.filter((x) => x !== SMO_OFFICE), group.key] });
      const fresh = (await api.get<HandoverPlan>(asked)).data;
      setPlan(fresh); setPick((p) => ({ off: p.off, to: { ...firstPick(fresh).to, ...p.to, [group.key]: person.id } }));
    } catch (e) { setError(errorText(e, `Couldn't add ${group.hospital} to ${person.name}.`)); }
    finally { setBusy(false); }
  };

  if (leaving && !why) return <WhySheet title={leaving.title} kind={leaving.kind} onClose={onClose} onNext={setWhy} />;
  const count = plan ? moveCount(plan, pick) : "";
  const any = !!plan?.groups.length;
  return (
    <Sheet open onClose={busy ? () => undefined : onClose} title={leaving?.title ?? (places ? `Who looks after the patients of ${name}?` : name ? `Move patients of ${name}` : "Choose a coordinator")}>
      {leaving ? <Small style={{ marginTop: 4, marginBottom: any ? 16 : 0, lineHeight: 19 }}>{leaving.message}</Small> : null}
      {!plan && !error ? <ActivityIndicator color={colors.primary} style={{ marginVertical: 20 }} /> : null}
      {plan && any ? <HandoverChoices name={name} plan={plan} pick={pick} leaving={leaves} onChange={(p) => { setPick(p); setError(""); }} onGive={org ? give : undefined} onInvite={onInvite} /> : null}
      {plan && !any && !leaves ? <Small testID="handover-none" style={{ marginTop: 8, lineHeight: 19 }}>{name ? `Nothing is left to do: ${name} looks after no patients any more.` : "Nothing is left to do: every patient has a coordinator."}</Small> : null}
      {error ? <Small testID="handover-error" color={colors.destructive} style={{ marginTop: 12 }}>{error}</Small> : null}
      {plan && !any && !leaves ? null : <View testID="handover-save" style={{ marginTop: 18 }}>
        <PrimaryButton label={places ? `Move ${count || "patients"} and save` : leaving ? (any ? `Hand over and ${leaving.button.toLowerCase()}` : leaving.button) : count ? `Move ${count}` : "Move patients"}
          bg={leaving ? colors.destructive : undefined} gradient={false} loading={busy} onPress={save}
          disabled={!plan || !settled(plan, pick, leaves)} />
      </View>}
    </Sheet>
  );
}
