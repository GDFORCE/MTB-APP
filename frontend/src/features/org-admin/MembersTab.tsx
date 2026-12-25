// Organization admin, Members: who works here, who is invited, who was deactivated.
import React, { useState } from "react";
import { Pressable, StyleSheet, View } from "react-native";
import { Check, ShieldCheck, TicketX } from "lucide-react-native";
import { api } from "@/src/api/client";
import { errorText } from "@/src/api/errorText";
import { Body, Button, Small } from "@/src/components/ui";
import { ActionRow, Avatar, Chips, ListGroup, Pill, SearchBox, TextAction } from "@/src/components/list-parts";
import { EmptyCard, PrimaryButton, Sheet, type OrgMember } from "@/src/components/org-admin-kit";
import { colors } from "@/src/theme/tokens";
import { findMembers, initials, memberGroups, memberState, plural, ROLE_ORDER, roleMany, roleOne, sitesOf, SMO_OFFICE, toggleSite } from "./model";
import { HandoverSheet } from "./HandoverSheet";
import type { Ask } from "./OrgConsole";

export function MembersTab({ orgId, orgName, members, sites, ask, say, reload, onInvite }: {
  orgId: string; orgName: string; members: OrgMember[];
  /** The SMO's hospitals; without it the page has nothing about hospitals. */
  sites?: string[];
  ask: (q: Ask) => void; say: (words: string) => void; reload: () => Promise<void>; onInvite: () => void;
}) {
  const [text, setText] = useState("");
  const [role, setRole] = useState("all");
  const [site, setSite] = useState("all");
  const [sending, setSending] = useState("");
  const [moving, setMoving] = useState<OrgMember | null>(null);
  const [handing, setHanding] = useState<{ member: OrgMember; leaves: boolean } | null>(null);

  const everyone = memberGroups(members);
  const listed = [...everyone.working, ...everyone.invited, ...everyone.stopped];
  const places = sites && [...sites, ...(listed.some((m) => sitesOf(m).includes(SMO_OFFICE)) ? [SMO_OFFICE] : [])];
  const roles = [...new Set(listed.map((m) => m.role))].sort((a, b) => ROLE_ORDER.indexOf(a) - ROLE_ORDER.indexOf(b));
  const shown = memberGroups(findMembers(listed, { text, role: roles.includes(role) ? role : "all", site: places?.includes(site) ? site : "all" }));
  const nobody = !shown.working.length && !shown.invited.length && !shown.stopped.length;
  const name = (m: OrgMember) => m.name || m.email || "Unnamed member";

  const again = async (m: OrgMember) => {
    setSending(m.id);
    try { await api.post(`/invitations/${m.invitation_id}/resend`); say(`Invitation sent again to ${m.email}.`); await reload(); }
    catch (e) { say(errorText(e, "Couldn't send the invitation again.")); }
    finally { setSending(""); }
  };
  const cancel = (m: OrgMember) => ask({
    icon: TicketX, tone: colors.destructive, title: "Cancel this invitation?", testID: "cancel-invitation",
    message: `The code sent to ${m.email || m.name} stops working. You can invite this person again later.`,
    yes: "Yes, cancel it", no: "Keep the invitation", failed: "Couldn't cancel the invitation.",
    run: async () => { await api.post(`/invitations/${m.invitation_id}/cancel`); say(`Invitation for ${m.email} cancelled.`); },
  });
  const makeAdmin = (m: OrgMember) => ask({
    icon: ShieldCheck, title: `Make ${name(m)} an admin?`, testID: "make-admin",
    message: `They will be able to invite and deactivate people and manage the trials of ${orgName}, like you.`,
    yes: "Yes, make admin", no: "Not now", failed: "Couldn't make this person an admin.",
    run: async () => { await api.post(`/org/${orgId}/members/${m.id}/make-admin`); say(`${name(m)} is now an admin.`); },
  });
  const about = (m: OrgMember) => [m.designation, m.department, m.site].filter((v, i, all) => v && all.indexOf(v) === i).join(" · ");
  const person = (m: OrgMember, muted = false) => (
    <View style={s.person}>
      <Avatar initials={initials(m.name || m.email || "")} muted={muted} />
      <View style={s.words}>
        <View style={s.name}><Body weight="600" style={{ flexShrink: 1 }}>{name(m)}</Body>{m.you ? <Pill>You</Pill> : null}{m.admin && !muted ? <Pill>Admin</Pill> : null}</View>
        <Small style={{ marginTop: 3 }}>{roleOne(m.role)}</Small>
        {about(m) ? <Small style={{ marginTop: 3 }}>{about(m)}</Small> : null}
        {muted ? <Small style={{ marginTop: 4 }}>{memberState(m)}</Small> : null}
      </View>
    </View>
  );

  return (
    <View>
      <SearchBox testID="member-search" value={text} onChange={setText} placeholder="Search by name" />
      <Chips testID="member-role" value={roles.includes(role) ? role : "all"} onChange={setRole}
        items={[{ key: "all", label: `All ${listed.length}` }, ...roles.map((r) => ({ key: r, label: `${roleMany(r)} ${listed.filter((m) => m.role === r).length}` }))]} />
      {places?.length ? <View style={{ marginTop: -12 }}><Chips testID="member-site" value={places.includes(site) ? site : "all"} onChange={setSite}
        items={[{ key: "all", label: "All hospitals" }, ...places.map((x) => ({ key: x, label: x }))]} /></View> : null}

      {nobody ? <EmptyCard title="No matching members" subtitle="Try another search or filter." /> : null}
      {shown.working.length ? (
        <ListGroup testID="members-working" title={orgName} side={plural(shown.working.length, "member")}>
          {shown.working.map((m) => (
            <View key={m.id} testID={`member-${m.id}`}>
              {person(m)}
              {!m.you ? (
                <View style={s.under}>
                  {m.patients ? <TextAction testID={`member-patients-${m.id}`} label={`Move ${plural(m.patients, "patient")}`} onPress={() => setHanding({ member: m, leaves: false })} /> : null}
                  {sites && !m.admin ? <TextAction testID={`member-site-of-${m.id}`} label={m.site ? "Change workplace" : "Choose workplace"} onPress={() => setMoving(m)} /> : null}
                  {!m.admin ? <TextAction testID={`member-admin-${m.id}`} label="Make admin" onPress={() => makeAdmin(m)} /> : null}
                  <TextAction testID={`member-deactivate-${m.id}`} label="Deactivate" destructive onPress={() => setHanding({ member: m, leaves: true })} />
                </View>
              ) : null}
            </View>
          ))}
        </ListGroup>
      ) : null}
      {shown.invited.length ? (
        <ListGroup testID="members-invited" title="Invited, not joined yet">
          {shown.invited.map((m) => (
            <View key={m.id} style={s.invited}>
              <Body weight="600">{m.name || m.email}</Body>
              <Small>{[roleOne(m.role), m.name ? m.email : "", m.site].filter(Boolean).join(" · ")}</Small>
              <ActionRow status={memberState(m)} tone={m.status === "invite_expired" ? colors.destructive : colors.warning}>
                <TextAction testID={`resend-invite-${m.invitation_id}`} label={sending === m.id ? "Sending…" : "Send again"} disabled={!!sending} onPress={() => void again(m)} />
                <TextAction testID={`cancel-invite-${m.invitation_id}`} label="Cancel invitation" destructive disabled={!!sending} onPress={() => cancel(m)} />
              </ActionRow>
            </View>
          ))}
        </ListGroup>
      ) : null}
      {shown.stopped.length ? (
        <ListGroup testID="members-stopped" title="Not active any more">{shown.stopped.map((m) => (
          <View key={m.id}>
            {person(m, true)}
            {m.patients ? <View style={s.under}><TextAction testID={`member-patients-${m.id}`} label={`Move ${plural(m.patients, "patient")}`} onPress={() => setHanding({ member: m, leaves: false })} /></View> : null}
          </View>
        ))}</ListGroup>
      ) : null}
      <Button testID="invite-member" variant="secondary" onPress={onInvite}>Invite a member</Button>

      {moving && sites ? <HospitalSheet member={moving} sites={sites} orgId={orgId} onClose={() => setMoving(null)}
        onDone={async (to) => { say(`${name(moving)} now works at ${to}.`); setMoving(null); await reload(); }} /> : null}
      {handing ? <HandoverSheet name={name(handing.member)} path={`/org/${orgId}/members/${handing.member.id}`} onClose={() => setHanding(null)}
        leaving={handing.leaves ? { title: `Deactivate ${name(handing.member)}?`, button: "Deactivate",
          message: `They can no longer open ${orgName} or its trials.${handing.member.admin ? " They are also an admin here." : ""} Their work stays in the records.` } : undefined}
        onDone={async ({ moved, to }) => {
          say(handing.leaves ? `${name(handing.member)} is deactivated.${to ? ` ${to} now looks after ${plural(moved, "patient")}.` : ""}` : `${to} now looks after ${plural(moved, "patient")}.`);
          setHanding(null); await reload();
        }} /> : null}
    </View>
  );
}

function HospitalSheet({ member, sites, orgId, onClose, onDone }: { member: OrgMember; sites: string[]; orgId: string; onClose: () => void; onDone: (site: string) => Promise<void> }) {
  const now = sitesOf(member);
  // A hospital that left the network cannot be kept.
  const [chosen, setChosen] = useState(now.filter((x) => x === SMO_OFFICE || sites.includes(x)));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const save = async () => {
    setBusy(true); setError("");
    try { await api.post(`/org/${orgId}/members/${member.id}/assign-site`, { sites: chosen }); await onDone(chosen.join(", ")); }
    catch (e) { setError(errorText(e, "Couldn't change where this person works.")); setBusy(false); }
  };
  return (
    <Sheet open onClose={onClose} title={`Where does ${member.name || member.email} work?`}>
      <HospitalPicker sites={sites} value={chosen} onChange={setChosen} />
      {error ? <Small color={colors.destructive} style={{ marginTop: 12 }}>{error}</Small> : null}
      <View style={{ marginTop: 16 }}><PrimaryButton label="Save" disabled={!chosen.length || [...chosen].sort().join() === [...now].sort().join()} loading={busy} onPress={save} gradient={false} /></View>
    </Sheet>
  );
}

/** Where a person works for the SMO: one or more of its hospitals, or its own office. */
export function HospitalPicker({ sites, value, onChange }: { sites: string[]; value: string[]; onChange: (sites: string[]) => void }) {
  const row = (site: string, label: string, note?: string) => {
    const on = value.includes(site);
    return (
      <Pressable key={site} testID={`hospital-${site}`} accessibilityRole="checkbox" accessibilityState={{ checked: on }} aria-checked={on}
        onPress={() => onChange(toggleSite(value, site))} style={({ pressed }) => [s.choice, on && s.choiceOn, pressed && { opacity: 0.7 }]}>
        <View style={[s.box, on && s.boxOn]}>{on ? <Check size={15} color={colors.primaryFg} strokeWidth={3} /> : null}</View>
        <View style={{ flex: 1, minWidth: 0 }}><Body weight="600">{label}</Body>{note ? <Small style={{ marginTop: 2 }}>{note}</Small> : null}</View>
      </Pressable>
    );
  };
  return (
    <View style={{ gap: 8 }}>
      {sites.map((x) => row(x, x))}
      {row(SMO_OFFICE, SMO_OFFICE, "No fixed hospital")}
      {!sites.length ? <Small testID="no-hospitals">Your network has no hospitals yet. Add them in Organization admin, under Hospitals.</Small> : null}
    </View>
  );
}

const s = StyleSheet.create({
  person: { flexDirection: "row", alignItems: "center", gap: 12, minHeight: 72, paddingVertical: 12 },
  words: { flex: 1, minWidth: 0 },
  name: { flexDirection: "row", flexWrap: "wrap", alignItems: "center", gap: 6 },
  under: { flexDirection: "row", flexWrap: "wrap", justifyContent: "flex-end", columnGap: 16, marginTop: -8, paddingBottom: 6 },
  invited: { paddingVertical: 12, gap: 2 },
  choice: { flexDirection: "row", alignItems: "center", gap: 12, minHeight: 52, paddingHorizontal: 14, paddingVertical: 10, borderRadius: 12, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card },
  choiceOn: { borderColor: colors.primary },
  box: { width: 22, height: 22, borderRadius: 6, borderWidth: 1.5, borderColor: colors.mutedFg, alignItems: "center", justifyContent: "center" },
  boxOn: { borderColor: colors.primary, backgroundColor: colors.primary },
});
