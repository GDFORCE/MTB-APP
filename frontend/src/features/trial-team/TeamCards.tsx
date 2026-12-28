// The Trial team on the trial page: who works on the trial, who may only look at it, who is invited and who was asked for.
import React, { useState } from "react";
import { Linking, Pressable, StyleSheet, Text, View } from "react-native";
import { useRouter } from "expo-router";
import { Mail, Phone } from "lucide-react-native";
import { api } from "@/src/api/client";
import { errorText } from "@/src/api/errorText";
import { PrimaryButton, Sheet, useOrgContext } from "@/src/components/org-admin-kit";
import { Small } from "@/src/components/ui";
import { HandoverSheet } from "@/src/features/org-admin/HandoverSheet";
import { refused, say } from "@/src/lib/messages";
import { colors, fonts } from "@/src/theme/tokens";
import { addToTeam, takeBackRequest, takeOffTeam } from "./api";
import { addedText, PILL, roleShort, stateLine, type TeamMember } from "./words";

const initials = (value?: string) => (value || "").replace(/^Dr\.?\s+/i, "").split(/\s+/).filter(Boolean).slice(0, 2).map((x) => x[0].toUpperCase()).join("") || "—";
const PILL_COLOR = { looking: colors.mutedFg, invited: colors.info, waiting: colors.warning } as const;

type Question = { title: string; text: string; yes: string; run: () => Promise<unknown>; done: string; member: TeamMember; patients?: boolean };

export function TeamCards({ team, trialId, trialName, orgAdmin, onChanged, look = SMALL, grouped = false }: {
  team: TeamMember[]; trialId: string; trialName: string; orgAdmin: boolean; onChanged: () => Promise<void> | void;
  /** The sponsor's new trial page draws the same people in its own style (COMPACT). */
  look?: typeof SMALL;
  /** They stand under the name of their hospital already: it is not repeated. */
  grouped?: boolean;
}) {
  const s = look;
  const router = useRouter();
  const [question, setQuestion] = useState<Question | null>(null);
  const [moving, setMoving] = useState<TeamMember | null>(null);
  const [busy, setBusy] = useState("");

  const now = async (member: TeamMember, run: () => Promise<string>) => {
    if (busy) return;
    setBusy(member.id);
    try { const text = await run(); await onChanged(); say(text); }
    catch (e) { refused(errorText(e, "This did not work. Check your internet and try again.")); }
    finally { setBusy(""); }
  };
  const openContact = async (url: string) => {
    try { if (!await Linking.canOpenURL(url)) throw new Error(); await Linking.openURL(url); }
    catch { refused("This contact action isn't available."); }
  };

  const actions = (m: TeamMember): { id: string; label: string; red?: boolean; go: () => void }[] => {
    const list = [];
    if (m.state === "looking" && m.can_remove) list.push({ id: "add", label: "Add to the team", go: () => void now(m, async () =>
      addedText(await addToTeam(trialId, { people: [m.id], invitations: [] }), trialName)) });
    if (m.can_remove) list.push({ id: "remove", label: "Remove", red: true, go: () => setQuestion({
      member: m, patients: m.state !== "looking", title: `Take ${m.name} off ${trialName}?`,
      text: m.state === "looking" ? "They can no longer open this trial." : "They can no longer open this trial. Their account and their other trials stay as they are.",
      yes: "Yes, remove", run: () => takeOffTeam(trialId, m.id), done: `${m.name} is no longer on ${trialName}.` }) });
    if (m.invitation_id && m.can_manage) {
      list.push({ id: "again", label: "Send again", go: () => void now(m, async () => {
        await api.post(`/invitations/${m.invitation_id}/resend`);
        return `Invitation sent again to ${m.name}.`;
      }) });
      list.push({ id: "cancel", label: "Cancel invitation", red: true, go: () => setQuestion({
        member: m, title: `Cancel the invitation of ${m.name}?`, text: "The link in the email stops working.", yes: "Yes, cancel it",
        run: () => api.post(`/invitations/${m.invitation_id}/cancel`), done: `The invitation of ${m.name} is cancelled.` }) });
    }
    if (m.request_id && m.can_answer) list.push({ id: "answer", label: "Answer", go: () =>
      router.push({ pathname: "/(app)/clinical/team-request" as never, params: { id: m.request_id! } } as never) });
    if (m.request_id && m.can_manage) list.push({ id: "take-back", label: "Cancel", red: true, go: () => setQuestion({
      member: m, title: `Take back your request for ${m.name}?`, text: "The administrator no longer has to answer it.", yes: "Yes, take it back",
      run: () => takeBackRequest(m.request_id!), done: "Your request was taken back." }) });
    return list;
  };

  return (
    <>
      {team.map((m) => {
        const waiting = stateLine(m), pill = m.state && m.state !== "working" ? PILL[m.state] : "", list = actions(m);
        const color = m.state && m.state !== "working" ? PILL_COLOR[m.state] : colors.primary;
        return (
          <View key={m.id} testID={`team-member-${m.id}`} style={s.card}>
            <View style={[s.avatar, !!waiting && { backgroundColor: colors.mutedFg }]}><Text style={s.avatarText}>{initials(m.name)}</Text></View>
            <View style={{ flex: 1, minWidth: 0 }}>
              <View style={s.top}>
                <Text style={s.name}>{m.name || "Unnamed member"}</Text>
                <View style={[s.pill, { backgroundColor: pill ? color + "1F" : colors.secondary }]}>
                  <Text style={[s.pillText, { color }]}>{pill || roleShort(m.role)}</Text>
                </View>
              </View>
              {waiting || !grouped || m.designation ? <Text style={s.meta}>{waiting || [m.designation, grouped ? "" : m.hospital || m.organization].filter(Boolean).join(" · ") || "Trial team"}</Text> : null}
              {waiting && m.hospital && !grouped ? <Text style={s.meta}>{m.hospital}</Text> : null}
              {m.problem ? <Text style={[s.meta, { color: colors.destructive }]}>{m.problem}</Text> : null}
              {m.email || m.phone || list.length ? (
                <View style={s.under}>
                  {m.email ? <Pressable disabled={!!waiting} onPress={() => void openContact(`mailto:${m.email}`)} style={s.contact}>
                    <Mail size={12} color={colors.mutedFg} /><Text numberOfLines={1} style={s.contactText}>{m.email}</Text></Pressable> : null}
                  {m.phone ? <Pressable onPress={() => void openContact(`tel:${m.phone}`)} style={s.contact}>
                    <Phone size={12} color={colors.mutedFg} /><Text style={s.contactText}>{m.phone}</Text></Pressable> : null}
                  {list.length ? <View style={s.actions}>{list.map((a) => (
                    <Pressable key={a.id} testID={`team-${a.id}-${m.id}`} accessibilityRole="button" accessibilityLabel={`${a.label}: ${m.name}`}
                      disabled={!!busy} onPress={a.go} hitSlop={8}>
                      <Text style={[s.action, a.red && { color: colors.destructive }, !!busy && { opacity: 0.5 }]}>{a.label}</Text>
                    </Pressable>))}</View> : null}
                </View>
              ) : null}
            </View>
          </View>
        );
      })}
      {question ? <Confirm q={question} onClose={() => setQuestion(null)}
        onDone={async () => { const q = question; await onChanged(); setQuestion(null); say(q.done); }}
        onMove={orgAdmin && question.patients ? () => { setMoving(question.member); setQuestion(null); } : undefined} /> : null}
      {moving ? <Move member={moving} onClose={() => setMoving(null)} onDone={async () => { setMoving(null); await onChanged(); say("Patients moved. You can take them off the trial now."); }} /> : null}
    </>
  );
}

function Confirm({ q, onClose, onDone, onMove }: { q: Question; onClose: () => void; onDone: () => Promise<void>; onMove?: () => void }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [held, setHeld] = useState(false);       // refused because of patients: offer to move them
  const go = async () => {
    setBusy(true); setError("");
    try { await q.run(); await onDone(); }
    catch (e: any) { setError(errorText(e, "This did not work. Check your internet and try again.")); setHeld(/Move them/.test(errorText(e, ""))); setBusy(false); }
  };
  return (
    <Sheet open title={q.title} onClose={busy ? () => undefined : onClose}>
      <Small style={{ lineHeight: 20 }}>{q.text}</Small>
      {error ? <Small testID="team-question-error" color={colors.destructive} style={{ marginTop: 12, lineHeight: 19 }}>{error}</Small> : null}
      <View testID="team-question-yes" style={{ marginTop: 18 }}>
        {held && onMove ? <PrimaryButton label="Move their patients" gradient={false} onPress={onMove} />
          : <PrimaryButton label={q.yes} bg={colors.destructive} gradient={false} loading={busy} onPress={() => void go()} />}
      </View>
    </Sheet>
  );
}

function Move({ member, onClose, onDone }: { member: TeamMember; onClose: () => void; onDone: () => Promise<void> }) {
  const { orgId } = useOrgContext();
  return orgId ? <HandoverSheet name={member.name} path={`/org/${orgId}/members/${member.id}`} onClose={onClose} onDone={onDone} /> : null;
}

const SMALL = StyleSheet.create({
  card: { padding: 12, flexDirection: "row", alignItems: "flex-start", gap: 9, borderRadius: 16, borderWidth: 1, borderColor: "#DDE3EA", backgroundColor: "#E8EDF4" },
  avatar: { width: 34, height: 34, alignItems: "center", justifyContent: "center", borderRadius: 17, backgroundColor: "#1B5FC1" },
  avatarText: { fontFamily: fonts.bold, fontSize: 10.5, color: colors.white },
  top: { flexDirection: "row", alignItems: "center", gap: 8 },
  name: { flex: 1, fontFamily: fonts.semibold, fontSize: 11.5, color: colors.foreground },
  pill: { paddingHorizontal: 7, paddingVertical: 3, borderRadius: 999 },
  pillText: { fontFamily: fonts.semibold, fontSize: 9 },
  meta: { marginTop: 2, fontFamily: fonts.regular, fontSize: 9.5, color: colors.mutedFg },
  under: { marginTop: 8, paddingTop: 8, gap: 5, borderTopWidth: 1, borderTopColor: colors.border },
  contact: { flexDirection: "row", alignItems: "center", gap: 6 },
  contactText: { flex: 1, fontFamily: fonts.regular, fontSize: 9.5, color: colors.mutedFg },
  actions: { marginTop: 4, flexDirection: "row", flexWrap: "wrap", justifyContent: "flex-end", columnGap: 18, rowGap: 6 },
  action: { fontFamily: fonts.semibold, fontSize: 11.5, color: colors.info },
});
/** One thin row under the other inside a panel (features/sponsor/compact.tsx). */
export const COMPACT: typeof SMALL = StyleSheet.create({
  ...SMALL,
  card: { paddingVertical: 9, flexDirection: "row", alignItems: "flex-start", gap: 10, borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: colors.input } as any,
  avatar: { width: 28, height: 28, alignItems: "center", justifyContent: "center", borderRadius: 14, backgroundColor: colors.secondaryFg },
  avatarText: { fontFamily: fonts.semibold, fontSize: 10.5, color: colors.white },
  name: { flex: 1, fontFamily: fonts.semibold, fontSize: 13, color: colors.foreground },
  pill: { paddingHorizontal: 6, paddingVertical: 2, borderRadius: 4 },
  pillText: { fontFamily: fonts.semibold, fontSize: 10.5 },
  meta: { marginTop: 1, fontFamily: fonts.regular, fontSize: 11.5, lineHeight: 16, color: colors.mutedFg },
  under: { marginTop: 1, flexDirection: "row", flexWrap: "wrap", columnGap: 12 } as any,
  contact: { minHeight: 20, maxWidth: "100%", flexDirection: "row", alignItems: "center", gap: 5 } as any,
  contactText: { flexShrink: 1, fontFamily: fonts.regular, fontSize: 11.5, color: colors.primary } as any,
  actions: { width: "100%", marginTop: 2, flexDirection: "row", flexWrap: "wrap", justifyContent: "flex-end", columnGap: 18, rowGap: 6 } as any,
  action: { fontFamily: fonts.semibold, fontSize: 12, color: colors.info },
});
