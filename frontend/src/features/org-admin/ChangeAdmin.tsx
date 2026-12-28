// MTB admin, Organizations: who administers an organization, and giving that work to another of its members. MTB's own
// account is never part of it (backend/org_routes.py, ownership transfer).
import React, { useCallback, useEffect, useState } from "react";
import { ActivityIndicator, Pressable, StyleSheet, View } from "react-native";
import { ArrowRightLeft, Check, ShieldCheck } from "lucide-react-native";
import { api } from "@/src/api/client";
import { errorText } from "@/src/api/errorText";
import { Body, Button, Small } from "@/src/components/ui";
import { Avatar, SearchBox } from "@/src/components/list-parts";
import { Field, KitInput, PrimaryButton, Sheet, type OrgMember } from "@/src/components/org-admin-kit";
import { colors, radii } from "@/src/theme/tokens";
import { findMembers, initials, roleOne } from "./model";
import { choicesOf, firstPick, noPeople, settled, stuckWords, type HandoverPick, type HandoverPlan } from "./handover";
import { HandoverChoices } from "./HandoverChoices";
import { fetchWaitingTransfer, WaitingTransfer, type Transfer } from "./WaitingTransfer";

const SHOWN = 6;   // a hospital may have hundreds of people: the rest are found by name
const nameOf = (m: OrgMember) => m.name || m.email || "Unnamed member";
// Somebody MTB added who has not signed in yet is the administrator already; an invited one becomes it on joining.
const joining = (m: OrgMember) => m.status === "invited" || (m.status as string) === "pending verification";
const isAdmin = (m: OrgMember) => m.admin && (m.status === "active" || joining(m));
const comes = (m: OrgMember) => !m.admin && !!m.will_be_admin && m.status === "invited";
const invitedOn = (m: OrgMember) => {
  const at = m.invited_at ? new Date(m.invited_at) : null;
  return `Invited${at && !Number.isNaN(at.getTime()) ? ` ${at.toLocaleDateString("en-GB", { day: "numeric", month: "short" })}` : ""}, has not joined yet`;
};

function Choice({ on, title, note, mark, onPress, testID }: { on: boolean; title: string; note?: string; mark?: string; onPress: () => void; testID?: string }) {
  return (
    <Pressable testID={testID} accessibilityRole="radio" accessibilityState={{ checked: on }} onPress={onPress} style={[s.choice, on && s.choiceOn]}>
      {mark ? <Avatar initials={mark} /> : null}
      <View style={{ flex: 1, minWidth: 0 }}>
        <Body weight="600">{title}</Body>
        {note ? <Small>{note}</Small> : null}
      </View>
      <View style={[s.dot, on && s.dotOn]}>{on ? <Check size={12} color={colors.primaryFg} /> : null}</View>
    </Pressable>
  );
}

/** In the organization's details: its admins, a request still waiting, or the button that starts one. */
export function OrgAdmins({ orgId, active, onChange }: { orgId: string; active: boolean; onChange: (members: OrgMember[]) => void }) {
  const [members, setMembers] = useState<OrgMember[] | null>(null);
  const [waiting, setWaiting] = useState<Transfer | null>(null);
  const [error, setError] = useState("");
  const load = useCallback(async () => {
    setError("");
    try {
      const [m, w] = await Promise.all([api.get<OrgMember[]>(`/org/${orgId}/members`), fetchWaitingTransfer(orgId)]);
      setMembers(m.data); setWaiting(w);
    } catch (e) { setError(errorText(e, "Couldn't load the admins.")); }
  }, [orgId]);
  useEffect(() => { void load(); }, [load]);
  const admins = (members || []).filter((m) => isAdmin(m) || comes(m));
  return (
    <View testID="org-admins" style={s.block}>
      <View style={s.head}><ShieldCheck size={17} color={colors.primary} /><Body weight="600">{admins.length > 1 ? "Organization admins" : "Organization admin"}</Body></View>
      {error ? <><Small color={colors.destructive}>{error}</Small><Button variant="ghost" onPress={() => void load()}>Try again</Button></>
        : !members ? <ActivityIndicator color={colors.primary} />
        : <>
          {admins.map((m) => (
            <View key={m.id} style={s.person}>
              <Avatar initials={initials(nameOf(m))} />
              <View style={{ flex: 1, minWidth: 0 }}><Body weight="600">{nameOf(m)}</Body><Small>{[roleOne(m.role), m.email].filter(Boolean).join(" · ")}</Small>
                {joining(m) ? <View testID="admin-invited" style={s.chip}><Small color={colors.warning} weight="600" style={{ fontSize: 11.5 }}>{invitedOn(m)}</Small></View> : null}
              </View>
            </View>
          ))}
          {!admins.length ? <Small color={colors.warning}>Nobody administers this organization now.</Small> : null}
          {waiting ? <WaitingTransfer transfer={waiting} onCancelled={load} />
            : active ? <Button testID="change-admin" variant="ghost" onPress={() => onChange(members)}>{admins.length ? "Change admin" : "Choose an admin"}</Button> : null}
        </>}
    </View>
  );
}

export function ChangeAdminSheet({ org, members, onClose, onAsked }: {
  org: { id: string; name?: string }; members: OrgMember[]; onClose: () => void; onAsked: (words: string) => void;
}) {
  const admins = members.filter(isAdmin);
  const invited = members.filter(comes);          // nobody to hand over yet: whoever is chosen now is the administrator first
  const people = members.filter((m) => !m.admin && m.status === "active");
  const [from, setFrom] = useState<OrgMember | null>(admins.length === 1 ? admins[0] : null);
  const [to, setTo] = useState<OrgMember | null>(null);
  const [text, setText] = useState("");
  const [handover, setHandover] = useState<"keep" | "deactivate">("keep");
  const [plan, setPlan] = useState<HandoverPlan | null>(null);
  const [given, setGiven] = useState<HandoverPick>({ to: {}, off: [] });
  const [reason, setReason] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const closes = handover === "deactivate" && !!from;
  // Whoever leaves hands over their patients: read what they look after now.
  useEffect(() => {
    setPlan(null);
    if (!closes || !from) return;
    let on = true;
    api.get<HandoverPlan>(`/org/${org.id}/members/${from.id}/handover`, { params: { leaving: true } })
      .then((r) => { if (on) { setPlan(r.data); setGiven(firstPick(r.data)); } })
      .catch((e) => { if (on) setError(errorText(e, "Couldn't check this person's patients.")); });
    return () => { on = false; };
  }, [closes, from, org.id]);
  const stuck = closes && from && plan ? stuckWords(nameOf(from), plan) : "";
  const found = findMembers(people, { text, role: "all", site: "all" });
  const listed = to && !found.slice(0, SHOWN).includes(to) ? [to, ...found.filter((m) => m !== to)] : found;
  const ready = !!to && (!!from || !admins.length) && reason.trim().length >= 10 && (!closes || (!!plan && settled(plan, given, true)));
  const send = async () => {
    if (!to) return;
    setBusy(true); setError("");
    try {
      await api.post(`/org/${org.id}/ownership-transfer`, { successor_id: to.id, from_id: from?.id, handover, reason: reason.trim(),
        choices: closes && plan ? choicesOf(plan, given, true) : undefined });
      onAsked(`${nameOf(to)} was asked to take over`);
    } catch (e) { setError(errorText(e, "Couldn't send the request.")); setBusy(false); }
  };
  return (
    <Sheet open onClose={busy ? () => undefined : onClose} title={admins.length || invited.length ? "Change admin" : "Choose an admin"}>
      <View style={{ gap: 16 }}>
        <Small>{org.name}</Small>
        {admins.length === 1 && from ? (
          <View style={s.person}>
            <Avatar initials={initials(nameOf(from))} />
            <View style={{ flex: 1 }}><Body weight="600">{nameOf(from)}</Body><Small>{joining(from) ? invitedOn(from) : "Admin now"}</Small></View>
            <ArrowRightLeft size={16} color={colors.mutedFg} />
          </View>
        ) : admins.length ? (
          <Field label="Who hands over"><View style={{ gap: 8 }}>
            {admins.map((m) => <Choice key={m.id} testID={`from-${m.id}`} on={from === m} title={nameOf(m)} note={roleOne(m.role)} mark={initials(nameOf(m))} onPress={() => setFrom(m)} />)}
          </View></Field>
        ) : null}

        <Field label="Who takes over">
          {people.length > SHOWN ? <SearchBox testID="change-admin-search" value={text} onChange={setText} placeholder="Search by name or email" /> : null}
          <View style={{ gap: 8 }}>
            {listed.slice(0, SHOWN).map((m) => (
              <Choice key={m.id} testID={`to-${m.id}`} on={to === m} title={nameOf(m)} note={[roleOne(m.role), m.site].filter(Boolean).join(" · ")} mark={initials(nameOf(m))} onPress={() => { setTo(m); setError(""); }} />
            ))}
          </View>
          {!people.length ? <Small>{invited.length ? `Nobody works here yet. To give it to somebody else, cancel the invitation of ${nameOf(invited[0])} under Invitations and invite the other person.`
            : "Nobody else works here yet. Invite a person to this organization first."}</Small>
            : !listed.length ? <Small>No matching person.</Small>
            : listed.length > SHOWN ? <Small>{listed.length - SHOWN} more. Search to find them.</Small> : null}
        </Field>

        {from ? (
          <Field label={`What happens to ${nameOf(from)}`}><View style={{ gap: 8 }}>
            <Choice testID="handover-keep" on={handover === "keep"} title="Stays in the team" note="Keeps their account, without admin rights" onPress={() => setHandover("keep")} />
            <Choice testID="handover-close" on={handover === "deactivate"} title="Has left: close the account" note="They can no longer sign in. Their work stays in the records." onPress={() => setHandover("deactivate")} />
          </View></Field>
        ) : null}
        {closes && !plan && !error ? <ActivityIndicator color={colors.primary} /> : null}
        {stuck ? <View testID="handover-stuck" style={s.stuck}><Small color={colors.destructive} style={{ lineHeight: 19 }}>{stuck}</Small></View> : null}
        {closes && from && plan?.groups.some((g) => !stuck || !noPeople(plan, g, true)) ? <HandoverChoices name={nameOf(from)} plan={plan} pick={given} leaving onChange={setGiven} /> : null}

        <Field label="Reason">
          <KitInput testID="change-admin-reason" value={reason} onChangeText={(v) => { setReason(v); setError(""); }} multiline maxLength={1000} placeholder="At least 10 letters. Both of them can read it." />
        </Field>
        <Small>Nothing changes until {to ? nameOf(to) : "the new admin"} accepts.</Small>
        {error ? <Small color={colors.destructive}>{error}</Small> : null}
        <PrimaryButton label={to ? `Ask ${nameOf(to)} to take over` : "Ask them to take over"} disabled={!ready} loading={busy} onPress={() => void send()} gradient={false} />
      </View>
    </Sheet>
  );
}

const s = StyleSheet.create({
  block: { gap: 12, padding: 14, borderRadius: radii.lg, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card },
  head: { flexDirection: "row", alignItems: "center", gap: 8 },
  chip: { alignSelf: "flex-start", marginTop: 6, paddingHorizontal: 10, paddingVertical: 4, borderRadius: 999, backgroundColor: colors.warning + "1F" },
  stuck: { padding: 12, borderRadius: radii.lg, backgroundColor: colors.destructive + "14" },
  person: { flexDirection: "row", alignItems: "center", gap: 12 },
  choice: { flexDirection: "row", alignItems: "center", gap: 12, padding: 12, borderRadius: radii.lg, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card },
  choiceOn: { borderColor: colors.primary, backgroundColor: colors.primary + "0D" },
  dot: { width: 20, height: 20, borderRadius: 10, borderWidth: 1, borderColor: colors.border, alignItems: "center", justifyContent: "center" },
  dotOn: { borderColor: colors.primary, backgroundColor: colors.primary },
});
