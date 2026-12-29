import { useReconnect } from "@/src/hooks/use-reconnect";
import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  ActivityIndicator,
  Pressable,
  ScrollView,
  StyleSheet,
  View,
} from "react-native";
import { useFocusEffect, useRouter } from "expo-router";
import { ChevronRight, MessageCircle, ShieldCheck, TicketX, UserPlus } from "lucide-react-native";
import { colors, radii, spacing } from "@/src/theme/tokens";
import { Body, Button, Card, Small } from "@/src/components/ui";
import { BlurCard } from "@/src/components/BlurCard";
import { ActionRow, Chips, SearchBox, TextAction } from "@/src/components/list-parts";
import { memberState, roleMany, roleOne } from "@/src/features/org-admin/model";
import { ScreenContainer, ScreenHeader } from "@/src/components/ScreenHeader";
import { api } from "@/src/api/client";
import { errorText } from "@/src/api/errorText";
import { useAuth } from "@/src/auth/AuthContext";
import { consoleRouteForType, OwnershipTransferCard, useOrgContext, type OrgMember } from "@/src/components/org-admin-kit";

type TeamRole = "pi" | "crc" | "sponsor" | "cro" | "smo" | "site";

type TeamMember = {
  id: string;
  full_name?: string;
  email?: string;
  phone?: string;
  role: TeamRole;
  organization?: string;
  /** The hospitals, for people of an SMO. */
  works_at?: string;
  designation?: string;
  profile?: { designation?: string };
  avatar_initials?: string;
  org_admin?: boolean;
  is_online?: boolean;
  status?: string;
  trials?: { id: string; label: string }[];
  capabilities?: {
    can_edit?: boolean;
    can_remove?: boolean;
  };
};

type TeamResponse = TeamMember[] | {
  members?: TeamMember[];
  capabilities?: {
    can_invite?: boolean;
    can_edit_members?: boolean;
    can_remove_members?: boolean;
  };
};

const roleOrder: TeamRole[] = ["pi", "crc", "sponsor", "cro", "smo", "site"];
function initials(member: Pick<TeamMember, "full_name" | "avatar_initials">) {
  if (member.avatar_initials) return member.avatar_initials;
  return (member.full_name || "?")
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0])
    .join("")
    .toUpperCase();
}

export default function Team() {
  const router = useRouter();
  const { user } = useAuth();
  const [members, setMembers] = useState<TeamMember[]>([]);
  const [loading, setLoading] = useState(true);
  const [error, setError] = useState<string | null>(null);
  const [query, setQuery] = useState("");
  const [role, setRole] = useState<TeamRole | "all">("all");

  const load = useCallback(async () => {
    setLoading(true);
    try {
      const response = await api.get<TeamResponse>("/team");
      const payload = response.data;
      const rows = Array.isArray(payload) ? payload : payload.members || [];
      setMembers(rows.map((member) => ({
        ...member,
        designation: member.designation || member.profile?.designation,
      })));
      setError(null);
    } catch (e) {
      setError(errorText(e, "Couldn't load organization members. Please try again."));
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);
  useReconnect(load);

  const canInvite = Boolean(user?.org_admin);

  // People invited and not joined yet: only the organization's administrator sees them.
  const { orgId, orgType } = useOrgContext(canInvite);
  const [invited, setInvited] = useState<OrgMember[]>([]);
  const [busyInvite, setBusyInvite] = useState("");
  const [inviteNote, setInviteNote] = useState("");
  const [cancelling, setCancelling] = useState<OrgMember | null>(null);
  const [cancelError, setCancelError] = useState("");
  const loadInvited = useCallback(async () => {
    if (!orgId) return;
    try {
      const rows = (await api.get<OrgMember[]>(`/org/${orgId}/members`)).data;
      setInvited((Array.isArray(rows) ? rows : []).filter((row) => row.invitation_id));
    } catch { /* the member list above still shows */ }
  }, [orgId]);
  useFocusEffect(useCallback(() => { void loadInvited(); }, [loadInvited]));

  const onInvite = async (row: OrgMember, action: "resend" | "cancel") => {
    setBusyInvite(row.id);
    setInviteNote("");
    setCancelError("");
    try {
      await api.post(`/invitations/${row.invitation_id}/${action}`);
      setInviteNote(action === "resend" ? `Invitation sent again to ${row.email}.` : `Invitation for ${row.email} cancelled.`);
      setCancelling(null);
      await loadInvited();
    } catch (e) {
      if (action === "cancel") setCancelError(errorText(e, "Couldn't cancel the invitation."));
      else setInviteNote(errorText(e, "Couldn't send the invitation again."));
    } finally {
      setBusyInvite("");
    }
  };

  const allMembers = useMemo<TeamMember[]>(() => {
    if (!user) return members;
    return [{
      id: user.id,
      full_name: user.full_name,
      email: user.email,
      phone: user.phone,
      role: user.role as TeamRole,
      organization: user.organization,
      avatar_initials: user.avatar_initials,
      org_admin: user.org_admin,
      status: "Active",
    }, ...members.filter((member) => member.id !== user.id)];
  }, [members, user]);

  const roles = useMemo(
    () => roleOrder.filter((item) => allMembers.some((member) => member.role === item)),
    [allMembers],
  );

  const visible = useMemo(() => {
    const needle = query.trim().toLocaleLowerCase();
    return allMembers.filter((member) => {
      if (role !== "all" && member.role !== role) return false;
      if (!needle) return true;
      return [
        member.full_name,
        member.email,
        member.phone,
        member.organization,
        member.designation,
        member.role,
      ].some((value) => value?.toLocaleLowerCase().includes(needle));
    });
  }, [allMembers, query, role]);

  // Colleagues first; people from other organizations are here only because they share a trial with you.
  const ownOrganization = (user?.organization || "").trim();
  const sameOrganization = (member: TeamMember) => member.id === user?.id || (member.organization || "").trim() === ownOrganization;
  const groups = [
    { key: "own", title: ownOrganization || "Your organization", people: visible.filter(sameOrganization) },
    { key: "trials", title: "Other people on your trials", people: visible.filter((member) => !sameOrganization(member)) },
  ].filter((group) => group.people.length > 0);

  const openMember = (member: TeamMember) => {
    if (member.id === user?.id) return;
    router.push({
      pathname: "/(app)/clinical/team-member",
      params: { id: member.id },
    });
  };

  return (
    <ScreenContainer>
      <ScreenHeader
        eyebrow="Trial management"
        title="Organization Members"
        right={canInvite ? (
          <Pressable
            accessibilityLabel="Invite organization member"
            testID="invite-fab"
            onPress={() => router.push("/(app)/clinical/invite-member")}
            style={s.fab}
          >
            <UserPlus size={18} color={colors.primaryFg} />
          </Pressable>
        ) : undefined}
      />

      <ScrollView
        contentContainerStyle={s.content}
        keyboardShouldPersistTaps="handled"
        showsVerticalScrollIndicator={false}
      >
        <OwnershipTransferCard
          adminLabel={user?.role === "smo" ? "SMO Admin" : user?.role === "site" ? "Site Admin" : "Org Admin"}
        />

        <SearchBox testID="team-search" value={query} onChange={setQuery} placeholder="Search by name" />
        <Chips value={role} onChange={setRole} items={[{ key: "all", label: loading || error ? "All" : `All ${allMembers.length}` }, ...roles.map((item) => ({ key: item, label: loading || error ? roleMany(item) : `${roleMany(item)} ${allMembers.filter((member) => member.role === item).length}` }))]} />

        {loading ? (
          <View style={s.loading}>
            <ActivityIndicator color={colors.primary} />
            <Small>Loading organization members…</Small>
          </View>
        ) : error ? (
          <Card style={s.stateCard}>
            <Small color={colors.destructive}>{error}</Small>
            <Button variant="ghost" style={s.retry} onPress={() => void load()}>
              Try again
            </Button>
          </Card>
        ) : visible.length === 0 ? (
          <Card style={s.stateCard}>
            <Body weight="700">No matching members</Body>
            <Small style={s.stateText}>Try another search or role filter.</Small>
          </Card>
        ) : (
          groups.map((group) => (
            <View key={group.key} testID={`team-group-${group.key}`} style={s.group}>
              <Body weight="600" style={s.groupTitle}>{group.title}</Body>
              <View style={s.list}>
                {group.people.map((member, index) => {
                  const isYou = member.id === user?.id;
                  const name = member.full_name || member.email || "Unnamed member";
                  const detail = group.key === "trials" ? member.organization : [member.designation !== roleOne(member.role) && member.designation, member.works_at].filter(Boolean).join(" · ");
                  return (
                    <View key={member.id} style={[s.member, index > 0 && s.memberLine]}>
                      <Pressable
                        testID={`team-${member.id}`}
                        accessibilityRole={isYou ? undefined : "button"}
                        disabled={isYou}
                        onPress={() => openMember(member)}
                        style={({ pressed }) => [s.memberOverview, pressed && { opacity: 0.7 }]}
                      >
                        <View>
                          <View style={s.avatar}><Body weight="700" color={colors.primary}>{initials(member)}</Body></View>
                          {member.is_online ? <View accessibilityLabel="Online" style={s.online} /> : null}
                        </View>
                        <View style={s.memberBody}>
                          <View style={s.nameRow}>
                            <Body weight="600" numberOfLines={1} style={s.memberName}>{name}</Body>
                            {isYou ? <View style={s.youPill}><Small weight="700" color={colors.primary}>You</Small></View> : null}
                            {member.org_admin && sameOrganization(member) ? <View testID={`team-admin-${member.id}`} style={s.youPill}><Small weight="700" color={colors.primary}>Admin</Small></View> : null}
                          </View>
                          <Small numberOfLines={1} style={s.meta}>{roleOne(member.role)}</Small>
                          {detail && detail !== roleOne(member.role) ? <Small numberOfLines={1}>{detail}</Small> : null}
                        </View>
                      </Pressable>
                      {!isYou ? (
                        <>
                          <Pressable
                            testID={`team-message-${member.id}`}
                            accessibilityRole="button"
                            accessibilityLabel={`Message ${name}`}
                            hitSlop={4}
                            onPress={() => router.push({ pathname: "/(app)/chat", params: { participantId: member.id } })}
                            style={s.messageButton}
                          >
                            <MessageCircle size={19} color={colors.primary} />
                          </Pressable>
                          <ChevronRight size={18} color={colors.mutedFg} />
                        </>
                      ) : null}
                    </View>
                  );
                })}
              </View>
            </View>
          ))
        )}

        {invited.length || inviteNote ? (
          <View testID="team-group-invited" style={s.group}>
            <Body weight="600" style={s.groupTitle}>Invited, not joined yet</Body>
            {inviteNote ? <Small testID="invite-note" style={s.inviteNote}>{inviteNote}</Small> : null}
            {invited.length ? (
              <View style={s.list}>
                {invited.map((row, index) => (
                  <View key={row.id} style={[s.invitedRow, index > 0 && s.memberLine]}>
                    <Body weight="600" numberOfLines={1}>{row.name || row.email}</Body>
                    <Small numberOfLines={1}>
                      {[roleOne(row.role), row.name ? row.email : "", row.site].filter(Boolean).join(" · ")}
                    </Small>
                    <ActionRow status={memberState(row)} tone={row.status === "invite_expired" ? colors.destructive : colors.warning}>
                      <TextAction label={busyInvite === row.id && !cancelling ? "Sending…" : "Send again"} disabled={!!busyInvite} testID={`team-resend-${row.invitation_id}`} onPress={() => void onInvite(row, "resend")} />
                      <TextAction label="Cancel invitation" destructive disabled={!!busyInvite} testID={`team-cancel-${row.invitation_id}`} onPress={() => { setCancelError(""); setCancelling(row); }} />
                    </ActionRow>
                  </View>
                ))}
              </View>
            ) : null}
          </View>
        ) : null}

        {canInvite ? (
          <Button
            testID="invite-member"
            variant="secondary"
            style={s.inviteButton}
            onPress={() => router.push("/(app)/clinical/invite-member")}
          >
            Invite a member
          </Button>
        ) : null}
        {canInvite && orgType ? (
          <Pressable
            testID="open-org-admin"
            accessibilityRole="button"
            onPress={() => router.push(consoleRouteForType(orgType) as never)}
            style={({ pressed }) => [s.adminLink, pressed && { opacity: 0.7 }]}
          >
            <ShieldCheck size={17} color={colors.primary} />
            <Body weight="600" color={colors.primary}>Open organization admin</Body>
          </Pressable>
        ) : null}
      </ScrollView>
      {cancelling ? (
        <BlurCard
          testID="cancel-invitation"
          icon={TicketX}
          tone={colors.destructive}
          title="Cancel this invitation?"
          message={`The code sent to ${cancelling.email || cancelling.name} stops working. You can invite this person again later.`}
          error={cancelError}
          busy={!!busyInvite}
          actions={[
            { label: busyInvite ? "Cancelling…" : "Yes, cancel it", go: () => void onInvite(cancelling, "cancel") },
            { label: "Keep the invitation", go: () => setCancelling(null) },
          ]}
          onBack={() => { if (!busyInvite) setCancelling(null); }}
        />
      ) : null}
    </ScreenContainer>
  );
}

const s = StyleSheet.create({
  content: { padding: spacing.md, paddingBottom: spacing.xxl },
  fab: {
    width: 38,
    height: 38,
    borderRadius: 19,
    backgroundColor: colors.overlay20,
    alignItems: "center",
    justifyContent: "center",
  },
  group: { marginTop: spacing.sm, marginBottom: spacing.md },
  groupTitle: { marginBottom: 10 },
  list: { backgroundColor: colors.card, borderWidth: 1, borderColor: colors.border, borderRadius: 18, paddingHorizontal: 14 },
  member: { flexDirection: "row", alignItems: "center", gap: 8 },
  memberLine: { borderTopWidth: 1, borderTopColor: colors.border },
  loading: { alignItems: "center", gap: 8, paddingVertical: spacing.xl },
  stateCard: { alignItems: "center", marginTop: 4 },
  stateText: { marginTop: 4, textAlign: "center" },
  retry: { marginTop: 8, alignSelf: "stretch" },
  memberOverview: { flex: 1, minWidth: 0, minHeight: 72, paddingVertical: 12, flexDirection: "row", alignItems: "center", gap: 12 },
  avatar: { width: 46, height: 46, borderRadius: 15, backgroundColor: colors.secondary, alignItems: "center", justifyContent: "center" },
  online: {
    position: "absolute",
    right: -1,
    bottom: -1,
    width: 12,
    height: 12,
    borderRadius: 6,
    borderWidth: 2,
    borderColor: colors.card,
    backgroundColor: colors.success,
  },
  memberBody: { flex: 1, minWidth: 0 },
  nameRow: { flexDirection: "row", alignItems: "center", gap: 6 },
  memberName: { flexShrink: 1 },
  youPill: { paddingHorizontal: 8, paddingVertical: 2, borderRadius: radii.pill, backgroundColor: colors.secondary },
  meta: { marginTop: 2 },
  messageButton: { width: 40, height: 40, borderRadius: 20, alignItems: "center", justifyContent: "center", backgroundColor: colors.secondary },
  inviteButton: { marginTop: spacing.md },
  inviteNote: { marginBottom: 8 },
  invitedRow: { paddingVertical: 12, gap: 2 },
  adminLink: { minHeight: 48, marginTop: spacing.sm, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 8 },
});
