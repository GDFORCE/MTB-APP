import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  ActivityIndicator,
  Pressable,
  ScrollView,
  StyleSheet,
  TextInput,
  View,
} from "react-native";
import { useRouter } from "expo-router";
import { ChevronRight, MessageCircle, Search, UserPlus } from "lucide-react-native";
import { colors, fonts, radii, spacing } from "@/src/theme/tokens";
import { Body, Button, Card, Small } from "@/src/components/ui";
import { ScreenContainer, ScreenHeader } from "@/src/components/ScreenHeader";
import { api } from "@/src/api/client";
import { useAuth } from "@/src/auth/AuthContext";
import { OwnershipTransferCard } from "@/src/components/org-admin-kit";

type TeamRole = "pi" | "crc" | "sponsor" | "cro" | "smo" | "site";

type TeamMember = {
  id: string;
  full_name?: string;
  email?: string;
  phone?: string;
  role: TeamRole;
  organization?: string;
  designation?: string;
  profile?: { designation?: string };
  avatar_initials?: string;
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
/** The role as one person's title, and as a filter for many. */
const roleLabel: Record<TeamRole, string> = {
  pi: "Principal Investigator", crc: "Study Coordinator", sponsor: "Sponsor", cro: "CRO", smo: "SMO", site: "Site team",
};
const roleFilter: Record<TeamRole, string> = {
  pi: "PIs", crc: "Coordinators", sponsor: "Sponsors", cro: "CRO", smo: "SMO", site: "Site team",
};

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
    setError(null);
    try {
      const response = await api.get<TeamResponse>("/team");
      const payload = response.data;
      const rows = Array.isArray(payload) ? payload : payload.members || [];
      setMembers(rows.map((member) => ({
        ...member,
        designation: member.designation || member.profile?.designation,
      })));
    } catch {
      setError("Couldn't load organization members. Please try again.");
    } finally {
      setLoading(false);
    }
  }, []);

  useEffect(() => {
    void load();
  }, [load]);

  const canInvite = Boolean(user?.org_admin);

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

        <View style={s.search}>
          <Search size={17} color={colors.mutedFg} />
          <TextInput
            testID="team-search"
            value={query}
            onChangeText={setQuery}
            placeholder="Search by name"
            placeholderTextColor={colors.mutedFg}
            autoCapitalize="none"
            style={s.searchInput}
          />
        </View>

        <ScrollView
          horizontal
          showsHorizontalScrollIndicator={false}
          contentContainerStyle={s.filters}
        >
          <FilterChip label={`All ${allMembers.length}`} active={role === "all"} onPress={() => setRole("all")} />
          {roles.map((item) => (
            <FilterChip
              key={item}
              label={`${roleFilter[item]} ${allMembers.filter((member) => member.role === item).length}`}
              active={role === item}
              onPress={() => setRole(item)}
            />
          ))}
        </ScrollView>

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
                  const detail = group.key === "trials" ? member.organization : member.designation;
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
                          </View>
                          <Small numberOfLines={1} style={s.meta}>{roleLabel[member.role] || member.role.toUpperCase()}</Small>
                          {detail && detail !== roleLabel[member.role] ? <Small numberOfLines={1}>{detail}</Small> : null}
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
      </ScrollView>
    </ScreenContainer>
  );
}

function FilterChip({ label, active, onPress }: {
  label: string;
  active: boolean;
  onPress: () => void;
}) {
  return (
    <Pressable
      onPress={onPress}
      style={[s.filter, active && s.filterActive]}
    >
      <Small color={active ? colors.primaryFg : colors.mutedFg}>{label}</Small>
    </Pressable>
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
  search: {
    flexDirection: "row",
    alignItems: "center",
    gap: 8,
    paddingHorizontal: 13,
    minHeight: 46,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: radii.lg,
    backgroundColor: colors.card,
  },
  searchInput: {
    flex: 1,
    color: colors.foreground,
    fontFamily: fonts.regular,
    fontSize: 14,
    paddingVertical: 10,
  },
  filters: { gap: 8, paddingVertical: 12 },
  filter: {
    paddingHorizontal: 13,
    paddingVertical: 8,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: radii.pill,
    backgroundColor: colors.card,
  },
  filterActive: { backgroundColor: colors.primary, borderColor: colors.primary },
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
});
