import { useReconnect } from "@/src/hooks/use-reconnect";
import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  ActivityIndicator,
  Linking,
  Pressable,
  ScrollView,
  StyleSheet,
  TextInput,
  View,
} from "react-native";
import { useLocalSearchParams, useRouter } from "expo-router";
import {
  Building2,
  FlaskConical,
  Mail,
  MessageCircle,
  Pencil,
  Phone,
  ShieldCheck,
  Trash2,
  UserRound,
  X,
} from "lucide-react-native";
import { colors, fonts, radii, spacing } from "@/src/theme/tokens";
import { Body, Button, Card, Small } from "@/src/components/ui";
import { ScreenContainer, ScreenHeader } from "@/src/components/ScreenHeader";
import { api } from "@/src/api/client";
import { HandoverSheet } from "@/src/features/org-admin/HandoverSheet";
import { useOrgContext } from "@/src/components/org-admin-kit";
import { NAME_MAX, nameProblem, sanitizeDesignation, sanitizeName } from "@/src/lib/validators";

type Member = {
  id: string;
  full_name?: string;
  email?: string;
  phone?: string;
  role?: string;
  designation?: string;
  profile?: { designation?: string };
  organization?: string;
  /** The hospitals, for people of an SMO. */
  works_at?: string;
  avatar_initials?: string;
  is_online?: boolean;
  status?: string;
  trials?: { id: string; label: string }[];
  capabilities?: {
    can_edit?: boolean;
    can_remove?: boolean;
  };
};

type TeamPayload = Member[] | {
  members?: Member[];
  capabilities?: {
    can_edit_members?: boolean;
    can_remove_members?: boolean;
  };
};

const ROLE: Record<string, string> = {
  pi: "Principal Investigator", crc: "Study Coordinator", sponsor: "Sponsor", cro: "CRO", smo: "Office staff", site: "Office staff",
};

/** Digits, with a leading + kept: cutting a saved +91 number to 10 digits would change it. */
const phoneText = (value: string) => (value.trim().startsWith("+") ? "+" : "") + value.replace(/\D/g, "").slice(0, 15);

const formOf = (member: Member) => ({
  full_name: member.full_name || "", designation: member.designation || "", phone: member.phone || "", role: member.role || "",
});

function getInitials(member: Member) {
  return member.avatar_initials || (member.full_name || "?")
    .split(/\s+/)
    .filter(Boolean)
    .slice(0, 2)
    .map((part) => part[0])
    .join("")
    .toUpperCase();
}

export default function TeamMemberDetail() {
  const router = useRouter();
  const params = useLocalSearchParams<{ id?: string | string[] }>();
  const id = Array.isArray(params.id) ? params.id[0] : params.id;
  const [member, setMember] = useState<Member | null>(null);
  const [teamCaps, setTeamCaps] = useState<{
    can_edit_members?: boolean;
    can_remove_members?: boolean;
  }>({});
  const [mode, setMode] = useState<"view" | "edit">("view");
  const [form, setForm] = useState({
    full_name: "",
    designation: "",
    phone: "",
    role: "",
  });
  const [loading, setLoading] = useState(true);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const [removing, setRemoving] = useState(false);
  const { orgType } = useOrgContext();

  const [failed, setFailed] = useState(false);
  const [attempt, setAttempt] = useState(0);
  useEffect(() => {
    let alive = true;
    setLoading(true);
    (async () => {
      try {
        const response = await api.get<TeamPayload>("/team");
        const payload = response.data;
        const rows = Array.isArray(payload) ? payload : payload.members || [];
        const raw = rows.find((row) => row.id === id) || null;
        const selected = raw ? {
          ...raw,
          designation: raw.designation || raw.profile?.designation,
        } : null;
        if (!alive) return;
        setFailed(false);
        setMember(selected);
        setTeamCaps(Array.isArray(payload) ? {} : payload.capabilities || {});
        if (selected) {
          setForm(formOf(selected));
        }
      } catch {
        if (alive) setFailed(true);
      } finally {
        if (alive) setLoading(false);
      }
    })();
    return () => {
      alive = false;
    };
  }, [attempt, id]);
  useReconnect(useCallback(() => { if (failed) setAttempt((n) => n + 1); }, [failed]));

  const canEdit = Boolean(
    member?.capabilities?.can_edit ?? teamCaps.can_edit_members,
  );
  const canRemove = Boolean(
    member?.capabilities?.can_remove ?? teamCaps.can_remove_members,
  );

  const save = async () => {
    if (!member || !canEdit) return;
    setSaving(true);
    setError("");
    try {
      const response = await api.patch(`/team/${member.id}`, {
        full_name: form.full_name.trim(),
        designation: form.designation.trim(),
        phone: form.phone.trim(),
        role: form.role,
      });
      setMember({ ...member, ...response.data });
      setMode("view");
    } catch (err: any) {
      setError(
        err?.response?.data?.detail
        || "Couldn't save this member. Please try again.",
      );
    } finally {
      setSaving(false);
    }
  };

  const headerAction = useMemo(() => {
    if (!member || !canEdit) return undefined;
    if (mode === "edit") {
      return (
        <Pressable
          testID="member-cancel-edit"
          accessibilityLabel="Cancel editing"
          onPress={() => { setForm(formOf(member)); setError(""); setMode("view"); }}
          style={s.headerButton}
        >
          <X size={18} color={colors.primaryFg} />
        </Pressable>
      );
    }
    return (
      <Pressable
        testID="member-edit"
        accessibilityLabel="Edit member"
        onPress={() => setMode("edit")}
        style={s.headerButton}
      >
        <Pencil size={17} color={colors.primaryFg} />
      </Pressable>
    );
  }, [canEdit, member, mode]);

  return (
    <ScreenContainer>
      <ScreenHeader
        eyebrow="Organization members"
        title={mode === "edit" ? "Edit Member" : "Member Details"}
        right={headerAction}
      />
      {loading ? (
        <View style={s.loading}>
          <ActivityIndicator color={colors.primary} />
        </View>
      ) : failed ? (
        <View testID="member-not-loaded" style={s.loading}>
          <Body weight="700">Couldn’t load this person</Body>
          <Small style={s.notFoundText}>Check your internet and try again.</Small>
          <Button testID="member-try-again" onPress={() => setAttempt((n) => n + 1)} style={s.tryAgain}>Try again</Button>
        </View>
      ) : !member ? (
        <View style={s.loading}>
          <Body weight="700">Member not found</Body>
          <Small style={s.notFoundText}>
            This person is no longer in your organization member scope.
          </Small>
        </View>
      ) : (
        <ScrollView contentContainerStyle={s.content} showsVerticalScrollIndicator={false}>
          <View style={s.identity}>
            <View style={s.avatar}>
              <Body weight="700" color={colors.primary} style={s.avatarText}>
                {getInitials(member)}
              </Body>
            </View>
            <Body weight="700" style={s.name}>
              {member.full_name || member.email || "Unnamed member"}
            </Body>
            <Small style={s.status}>{ROLE[member.role || ""] || "Member"}</Small>
            {member.is_online ? <Small weight="700" color={colors.success} style={s.status}>Online now</Small> : null}
            {mode === "view" ? (
              <View style={s.quick}>
                <Pressable testID="member-message" accessibilityRole="button" onPress={() => router.push({ pathname: "/(app)/chat", params: { participantId: member.id } })} style={[s.quickButton, s.quickMain]}>
                  <MessageCircle size={18} color={colors.primaryFg} /><Body weight="600" color={colors.primaryFg}>Message</Body>
                </Pressable>
                {member.phone ? (
                  <Pressable testID="member-call" accessibilityRole="button" onPress={() => void Linking.openURL(`tel:${member.phone}`)} style={s.quickButton}>
                    <Phone size={18} color={colors.primary} /><Body weight="600" color={colors.primary}>Call</Body>
                  </Pressable>
                ) : null}
              </View>
            ) : null}
          </View>

          {error ? (
            <Card style={s.errorCard}>
              <Small color={colors.destructive}>{error}</Small>
            </Card>
          ) : null}

          <Body weight="600" style={s.sectionLabel}>Details</Body>
          <Card style={s.detailsCard}>
            {mode === "edit" ? (
              <>
                <EditableRow
                  icon={UserRound}
                  label="Full name"
                  value={form.full_name}
                  testID="member-name"
                  maxLength={NAME_MAX}
                  problem={nameProblem(form.full_name)}
                  onChangeText={(value) => setForm((current) => ({ ...current, full_name: sanitizeName(value) }))}
                />
                <EditableRow
                  icon={ShieldCheck}
                  label="Designation"
                  value={form.designation}
                  maxLength={NAME_MAX}
                  onChangeText={(value) => setForm((current) => ({ ...current, designation: sanitizeDesignation(value) }))}
                />
                <EditableRow
                  icon={Phone}
                  label="Phone"
                  value={form.phone}
                  keyboardType="phone-pad"
                  onChangeText={(value) => setForm((current) => ({ ...current, phone: phoneText(value) }))}
                />
                <DetailRow icon={Mail} label="Email (cannot be changed here)" value={member.email} />
                <DetailRow icon={Building2} label="Organization" value={member.organization} last />
              </>
            ) : (
              <>
                {member.designation ? <DetailRow icon={ShieldCheck} label="Designation" value={member.designation} /> : null}
                <DetailRow icon={Mail} label="Email" value={member.email} />
                <DetailRow icon={Phone} label="Phone" value={member.phone} />
                <DetailRow icon={Building2} label="Organization" value={member.organization} last={!member.works_at} />
                {member.works_at ? <DetailRow icon={Building2} label="Works at" value={member.works_at} last /> : null}
              </>
            )}
          </Card>

          {mode === "view" ? (
            <>
              <Body weight="600" style={s.trialsLabel}>Trials</Body>
              <Card style={s.detailsCard}>
                {member.trials?.length ? member.trials.map((trial, index, all) => (
                  <View key={trial.id} style={[s.detailRow, index === all.length - 1 && s.lastRow]}>
                    <View style={s.detailIcon}><FlaskConical size={16} color={colors.primary} /></View>
                    <Body style={s.detailBody}>{trial.label}</Body>
                  </View>
                )) : <Small style={s.noTrials}>Not on any trial yet</Small>}
              </Card>
            </>
          ) : (
            <Button
              testID="member-save"
              onPress={() => void save()}
              loading={saving}
              disabled={form.full_name.trim().length < 2}
              style={s.saveButton}
            >
              Save
            </Button>
          )}

          {canRemove && mode === "view" ? (
            <Pressable testID="member-remove" onPress={() => setRemoving(true)} style={s.remove}>
              <Trash2 size={16} color={colors.destructive} />
              <Small color={colors.destructive}>Remove from organization</Small>
            </Pressable>
          ) : null}
        </ScrollView>
      )}
      {removing && member ? (
        <HandoverSheet
          name={member.full_name || member.email || "This member"} path={`/team/${member.id}`} onClose={() => setRemoving(false)}
          leaving={{ title: `Remove ${member.full_name || member.email || "this member"}?`, button: "Remove", kind: orgType,
            message: "They are signed out and can no longer use the app. Their work stays in the records." }}
          onDone={() => router.back()}
        />
      ) : null}
    </ScreenContainer>
  );
}

function DetailRow({ icon: Icon, label, value, last }: {
  icon: React.ComponentType<{ size?: number; color?: string }>;
  label: string;
  value?: string;
  last?: boolean;
}) {
  return (
    <View style={[s.detailRow, last && s.lastRow]}>
      <View style={s.detailIcon}><Icon size={16} color={colors.primary} /></View>
      <View style={s.detailBody}>
        <Small>{label}</Small>
        <Body style={s.detailValue}>{value || "Not provided"}</Body>
      </View>
    </View>
  );
}

function EditableRow({ icon: Icon, label, problem, ...props }: {
  icon: React.ComponentType<{ size?: number; color?: string }>;
  label: string;
  problem?: string;
} & React.ComponentProps<typeof TextInput>) {
  return (
    <View style={s.editRow}>
      <View style={s.detailIcon}><Icon size={16} color={colors.primary} /></View>
      <View style={s.detailBody}>
        <Small>{label}</Small>
        <TextInput
          {...props}
          placeholderTextColor={colors.mutedFg}
          style={[s.input, !!problem && { borderColor: colors.destructive }]}
        />
        {problem ? <Small testID={`${props.testID}-problem`} color={colors.destructive} style={{ marginTop: 4 }}>{problem}</Small> : null}
      </View>
    </View>
  );
}

const s = StyleSheet.create({
  loading: { flex: 1, alignItems: "center", justifyContent: "center", padding: spacing.xl },
  notFoundText: { textAlign: "center", marginTop: 5 },
  tryAgain: { alignSelf: "stretch", marginTop: spacing.md },
  content: { padding: spacing.md, paddingBottom: spacing.xxl },
  headerButton: {
    width: 38,
    height: 38,
    borderRadius: 19,
    backgroundColor: colors.overlay20,
    alignItems: "center",
    justifyContent: "center",
  },
  identity: { alignItems: "center", paddingVertical: spacing.md },
  avatar: {
    width: 78,
    height: 78,
    borderRadius: 26,
    alignItems: "center",
    justifyContent: "center",
    backgroundColor: colors.secondary,
  },
  avatarText: { fontSize: 23 },
  name: { marginTop: 12, fontSize: 19, textAlign: "center" },
  quick: { flexDirection: "row", gap: 10, marginTop: spacing.md, alignSelf: "stretch" },
  quickButton: { flex: 1, minHeight: 48, borderRadius: 14, flexDirection: "row", gap: 8, alignItems: "center", justifyContent: "center", borderWidth: 1, borderColor: colors.input, backgroundColor: colors.card },
  quickMain: { backgroundColor: colors.primaryDeep, borderColor: colors.primaryDeep },
  status: { marginTop: 6 },
  errorCard: { marginBottom: spacing.md },
  sectionLabel: { marginTop: 4, marginBottom: spacing.sm },
  trialsLabel: { marginTop: spacing.lg, marginBottom: spacing.sm },
  noTrials: { paddingVertical: 14 },
  detailsCard: { paddingVertical: 4, borderRadius: 18 },
  detailRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 11,
    paddingVertical: 12,
    borderBottomWidth: 1,
    borderColor: colors.border,
  },
  lastRow: { borderBottomWidth: 0 },
  detailIcon: {
    width: 34,
    height: 34,
    borderRadius: 12,
    backgroundColor: `${colors.primary}10`,
    alignItems: "center",
    justifyContent: "center",
  },
  detailBody: { flex: 1, minWidth: 0 },
  detailValue: { marginTop: 2 },
  editRow: {
    flexDirection: "row",
    alignItems: "center",
    gap: 11,
    paddingVertical: 8,
  },
  input: {
    marginTop: 4,
    minHeight: 42,
    paddingHorizontal: 11,
    paddingVertical: 8,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: radii.md,
    backgroundColor: colors.background,
    color: colors.foreground,
    fontFamily: fonts.regular,
    fontSize: 14,
  },
  saveButton: { marginTop: spacing.md },
  remove: {
    flexDirection: "row",
    alignItems: "center",
    justifyContent: "center",
    gap: 7,
    marginTop: spacing.lg,
    padding: 12,
  },
});
