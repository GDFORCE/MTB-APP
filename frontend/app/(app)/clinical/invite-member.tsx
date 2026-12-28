import { useReconnect } from "@/src/hooks/use-reconnect";
import React, { useCallback, useEffect, useMemo, useState } from "react";
import {
  KeyboardAvoidingView,
  Platform,
  Pressable,
  ScrollView,
  StyleSheet,
  TextInput,
  View,
} from "react-native";
import { useLocalSearchParams, useRouter } from "expo-router";
import { Check, CheckCircle2, Link2, LockKeyhole } from "lucide-react-native";
import { colors, fonts, radii, spacing } from "@/src/theme/tokens";
import { Body, Button, Card, Eyebrow, Small } from "@/src/components/ui";
import { ScreenContainer, ScreenHeader } from "@/src/components/ScreenHeader";
import { api } from "@/src/api/client";
import { useAuth } from "@/src/auth/AuthContext";
import { useOrgContext, type OrgSite } from "@/src/components/org-admin-kit";
import { HospitalPicker } from "@/src/features/org-admin/MembersTab";
import { errorText } from "@/src/api/errorText";
import { cleanEmail, emailProblem } from "@/src/lib/email";
import { say } from "@/src/lib/messages";
import { addToTeam, askAdministrator, inviteOptions, personWithEmail, type InviteOptions } from "@/src/features/trial-team/api";
import { addedText } from "@/src/features/trial-team/words";
import { NAME_MAX, nameProblem, sanitizeDesignation, sanitizeName } from "@/src/lib/validators";

type InviteRole = "pi" | "crc" | "sponsor" | "cro";

const roleNames: Record<InviteRole, string> = {
  pi: "Principal Investigator",
  crc: "Study Coordinator",
  sponsor: "Sponsor",
  cro: "CRO",
};

// Three ways in: the administrator's Organization page or Members, the "Add person" sheet of a trial (trialId), and the
// last page of Add Trial (from=add-trial). A PI or coordinator who is not the administrator asks the administrator here.
export default function InviteMember() {
  const router = useRouter();
  const { user } = useAuth();
  const { trialId, from } = useLocalSearchParams<{ trialId?: string; from?: string }>();
  const back = () => { if (router.canGoBack()) router.back(); else router.replace("/"); };
  const isOrgAdmin = Boolean(user?.org_admin);
  const {
    orgId,
    orgType,
    loading: orgLoading,
    error: orgError,
  } = useOrgContext(isOrgAdmin);
  // A sponsor invites its own people first, a CRO its own; neither invites the other's.
  const kind = orgType || user?.role, own = kind === "sponsor" || kind === "cro" ? kind : null;
  const roles = useMemo<InviteRole[]>(
    () => own ? [own, "pi", "crc"] : ["pi", "crc"],
    [own],
  );
  const [picked, setRole] = useState<InviteRole>(
    own ?? (user?.role === "crc" ? "pi" : "crc"),
  );
  const role = roles.includes(picked) ? picked : roles[0];
  const [name, setName] = useState("");
  const [designation, setDesignation] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  // A hospital's or SMO's people: which trials the new person works on is asked here (owner, 2026-12-28).
  const treats = !["sponsor", "cro"].includes(user?.role || "");
  // A sponsor's member sees only the trials they are given, so the administrator is asked here too (owner, 2026-12-28).
  const asksTrials = treats ? role === "pi" || role === "crc" : user?.role === "sponsor" && role === "sponsor";
  const [options, setOptions] = useState<InviteOptions | null>(null);
  const [optionsError, setOptionsError] = useState("");
  const [trials, setTrials] = useState<string[]>(trialId ? [trialId] : []);
  const loadOptions = useCallback(() => {
    if (!treats && user?.role !== "sponsor") return;
    setOptionsError("");
    inviteOptions().then(setOptions).catch((e) => setOptionsError(errorText(e, "Couldn't load your trials.")));
  }, [treats, user?.role]);
  useEffect(loadOptions, [loadOptions]);
  useReconnect(loadOptions);
  /** Somebody with this email works here or is invited already. */
  const [known, setKnown] = useState<{ id: string | null; invited: boolean; name: string } | null>(null);
  // An SMO's people work at one or more of its hospitals, or in its office; everyone else works at the organization itself.
  const isSmo = isOrgAdmin ? orgType === "smo" : Boolean(options?.smo);
  const [sites, setSites] = useState<string[] | null>(null);
  const [places, setPlaces] = useState<string[]>([]);
  useEffect(() => {
    if (!isSmo) return;
    if (!isOrgAdmin) { setSites(options?.hospitals || []); return; }
    if (!orgId) return;
    api.get<OrgSite[]>(`/org/${orgId}/sites`)
      .then((r) => setSites(r.data.map((x) => x.name)))
      .catch((e) => setError(errorText(e, "Couldn't load your hospitals. Go back and try again.")));
  }, [isSmo, isOrgAdmin, options, orgId]);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const [invite, setInvite] = useState<{
    email?: string;
    phone?: string;
    invite_link?: string;
    expires_at?: string;
  } | null>(null);

  const send = async () => {
    const normalizedEmail = cleanEmail(email);
    const normalizedPhone = phone.trim();
    if (emailProblem(normalizedEmail)) {
      setError(normalizedEmail ? emailProblem(normalizedEmail) : "Enter a valid email address for the organization member.");
      return;
    }
    if (isOrgAdmin && !orgId) {
      setError(orgError || "Your organization is still loading. Please try again.");
      return;
    }
    if (nameProblem(name)) return;
    if (!isOrgAdmin && !name.trim()) {
      setError("Enter the person's name.");
      return;
    }
    if (!isOrgAdmin && !trials.length) {
      setError("Choose at least one trial.");
      return;
    }
    if (isSmo && !places.length) {
      setError("Choose where this person works.");
      return;
    }
    setLoading(true);
    setError("");
    setKnown(null);
    try {
      if (treats) {
        const { works_here, invited } = await personWithEmail(normalizedEmail, trialId);
        const found = works_here || invited;
        if (found) {
          setKnown({ id: found.id, invited: !works_here, name: found.name });
          return;
        }
      }
      if (!isOrgAdmin) {
        await askAdministrator({ role, full_name: name.trim(), designation: designation.trim() || undefined, email: normalizedEmail,
          phone: normalizedPhone || undefined, sites: isSmo ? places : undefined, trials });
        say("Your administrator was asked.");
        back();
        return;
      }
      const payload = {
        full_name: name.trim() || undefined,
        designation: designation.trim() || undefined,
        email: normalizedEmail || undefined,
        phone: normalizedPhone || undefined,
        role,
        sites: isSmo ? places : undefined,
        trials: asksTrials ? trials : undefined,
      };
      const response = await api.post(`/org/${orgId}/members/invite`, payload);
      if (trialId || from === "add-trial") {
        say(`Invitation sent to ${name.trim() || normalizedEmail}.`);
        back();
        return;
      }
      setInvite(response.data);
    } catch (err: any) {
      const detail = err?.response?.data?.detail;
      setError(
        (typeof detail === "string" ? detail : undefined)
        || "Couldn't send the invitation. Please try again.",
      );
    } finally {
      setLoading(false);
    }
  };

  const addKnown = async () => {
    if (!known?.id || !trialId) return;
    setLoading(true);
    setError("");
    try {
      const added = await addToTeam(trialId, known.invited ? { people: [], invitations: [known.id] } : { people: [known.id], invitations: [] });
      say(addedText(added, options?.trials.find((t) => t.id === trialId)?.protocol_id || "the trial"));
      back();
    } catch (e) {
      setError(errorText(e, "Couldn't add this person. Please try again."));
    } finally {
      setLoading(false);
    }
  };

  // Nobody to ask: the organization has no administrator, or this person may not ask.
  if (!isOrgAdmin && (!treats || (options && !options.administrator))) {
    return (
      <ScreenContainer>
        <ScreenHeader eyebrow="Organization access" title="Invite unavailable" />
        <View style={s.deniedContent}>
          <LockKeyhole size={38} color={colors.mutedFg} />
          <Body weight="700">Organization Admin access required</Body>
          <Small style={s.deniedText}>{treats ? "Your organization has no administrator at the moment. Only an administrator can invite people." : "Only an Organization Admin can invite organization members."}</Small>
        </View>
      </ScreenContainer>
    );
  }

  if (invite) {
    return (
      <ScreenContainer>
        <ScreenHeader eyebrow="Organization access" title="Invitation Sent" />
        <ScrollView contentContainerStyle={s.successContent}>
          <View style={s.successIcon}>
            <CheckCircle2 size={36} color={colors.success} />
          </View>
          <Body weight="700" style={s.successTitle}>Your invitation is ready</Body>
          <Small style={s.successText}>
            {name.trim() || email.trim() || phone.trim()} can use the secure link
            to join {user?.organization || "your organization"} as {roleNames[role]}.
          </Small>
          {invite.invite_link ? (
            <Card style={s.linkCard}>
              <View style={s.linkTitle}>
                <Link2 size={16} color={colors.primary} />
                <Eyebrow>Secure invite link</Eyebrow>
              </View>
              <Small
                testID="member-invite-link"
                selectable
                color={colors.primary}
                style={s.linkText}
              >
                {invite.invite_link}
              </Small>
              <Small style={s.linkHelp}>
                Long-press the link to copy it. The link expires after three days.
              </Small>
            </Card>
          ) : null}
          <Button
            testID="invite-another-member"
            variant="secondary"
            style={s.fullButton}
            onPress={() => {
              setInvite(null);
              setName("");
              setDesignation("");
              setEmail("");
              setPhone("");
              setPlaces([]);
              setTrials([]);
            }}
          >
            Invite another member
          </Button>
        </ScrollView>
      </ScreenContainer>
    );
  }

  return (
    <ScreenContainer>
      <ScreenHeader eyebrow="Organization access" title={isOrgAdmin && !trialId && from !== "add-trial" ? "Add Organization Member" : "Invite someone new"} />
      <KeyboardAvoidingView
        behavior={Platform.OS === "ios" ? "padding" : "height"}
        style={s.flex}
      >
        <ScrollView
          contentContainerStyle={s.content}
          keyboardShouldPersistTaps="handled"
          showsVerticalScrollIndicator={false}
        >
          <Card style={s.scopeCard}>
            <View style={s.scopeIcon}>
              <LockKeyhole size={18} color={colors.success} />
            </View>
            <View style={s.scopeText}>
              <Body weight="700">Organization-scoped access</Body>
              <Small style={s.scopeSub}>
                Please send the invitation only to members working in your organization. Don&apos;t send to external members as they may join into your organization and get access to your organizational information.
              </Small>
            </View>
          </Card>

          <Eyebrow style={s.label}>Member role</Eyebrow>
          <ScrollView
            horizontal
            showsHorizontalScrollIndicator={false}
            contentContainerStyle={s.roles}
          >
            {roles.map((item) => (
              <Button
                key={item}
                testID={`invite-role-${item}`}
                variant={role === item ? "primary" : "secondary"}
                style={s.roleButton}
                onPress={() => setRole(item)}
              >
                {roleNames[item]}
              </Button>
            ))}
          </ScrollView>

          <Field
            label="Full name"
            value={name}
            onChangeText={(v) => setName(sanitizeName(v))}
            placeholder="e.g. Dr. Aisha Rao"
            testID="member-invite-name"
            maxLength={NAME_MAX}
            problem={nameProblem(name)}
          />
          <Field
            label="Designation"
            value={designation}
            onChangeText={(v) => setDesignation(sanitizeDesignation(v))}
            placeholder="e.g. Senior Research Coordinator"
            testID="member-invite-designation"
            maxLength={NAME_MAX}
          />
          <Field
            label="Email address"
            value={email}
            onChangeText={(value) => {
              setEmail(value);
              setKnown(null);
              if (error) setError("");
            }}
            placeholder="name@organization.com"
            keyboardType="email-address"
            autoCapitalize="none"
            testID="member-invite-email"
          />
          <Field
            label="Phone number (optional)"
            value={phone}
            onChangeText={(value) => {
              setPhone(value);
              if (error) setError("");
            }}
            placeholder="+91 98765 43210"
            keyboardType="phone-pad"
            testID="member-invite-phone"
          />
          {isSmo && sites ? (
            <View style={s.field}>
              <Small color={colors.foreground} style={s.fieldLabel}>Where does this person work?</Small>
              <Small style={{ marginBottom: 10 }}>Tick one or more hospitals.</Small>
              <HospitalPicker sites={sites} value={places} onChange={(x) => { setPlaces(x); setError(""); }} />
            </View>
          ) : null}
          {asksTrials ? (
            <View style={s.field}>
              <Small color={colors.foreground} style={s.fieldLabel}>Which trials will they work on?</Small>
              {!treats ? <Small testID="invite-trials-only" style={{ marginBottom: 8 }}>They see only the trials you choose. You can change this later on the page of a trial.</Small> : null}
              {optionsError ? <Pressable testID="invite-trials-retry" accessibilityRole="button" onPress={loadOptions}><Small color={colors.destructive}>{optionsError} Tap to try again.</Small></Pressable> : null}
              {options && !options.trials.length ? <Small>There is no running trial yet. You can add them to a trial later.</Small> : null}
              {options?.trials.length ? <View style={s.trials}>
                {options.trials.map((t, i) => {
                  const on = trials.includes(t.id);
                  return (
                    <Pressable key={t.id} testID={`invite-trial-${t.id}`} accessibilityRole="checkbox" accessibilityState={{ checked: on }} aria-checked={on}
                      onPress={() => { setTrials(on ? trials.filter((x) => x !== t.id) : [...trials, t.id]); setError(""); }}
                      style={({ pressed }) => [s.trial, i > 0 && s.trialNext, pressed && { opacity: 0.7 }]}>
                      <View style={[s.box, on && s.boxOn]}>{on ? <Check size={13} color={colors.primaryFg} strokeWidth={3} /> : null}</View>
                      <View style={{ flex: 1, minWidth: 0 }}>
                        <Body weight="600">{t.protocol_id || t.title}</Body>
                        {t.protocol_id && t.title ? <Small numberOfLines={2}>{t.title}</Small> : null}
                      </View>
                    </Pressable>
                  );
                })}
              </View> : null}
            </View>
          ) : null}
          {!isOrgAdmin && options ? (
            <Small testID="invite-who-sends" style={{ marginTop: spacing.md, lineHeight: 19 }}>
              {`${options.administrator}, the administrator of ${options.organization}, checks this and sends the invitation.`}
            </Small>
          ) : null}
          {known ? (
            <Card style={{ marginTop: spacing.md, borderRadius: radii.lg }}>
              <Body weight="700">{known.invited ? `${known.name} is invited already` : `${known.name} already works at ${options?.organization || user?.organization || "your organization"}`}</Body>
              {trialId && known.id ? (
                <Button testID="member-known-add" style={{ marginTop: 12 }} loading={loading} onPress={() => void addKnown()}>Add to the trial</Button>
              ) : <Small style={{ marginTop: 4 }}>{trialId ? "They are on this trial already." : known.invited ? "You can send the invitation again under Members." : "You can add them to a trial on the trial's page."}</Small>}
            </Card>
          ) : null}
          {isOrgAdmin && orgError ? (
            <Small color={colors.destructive} style={s.error}>
              {orgError}
            </Small>
          ) : null}
          {error ? (
            <Small testID="member-invite-error" color={colors.destructive} style={s.error}>
              {error}
            </Small>
          ) : null}
        </ScrollView>
        <View style={s.footer}>
          <Button
            testID="member-invite-send"
            onPress={() => void send()}
            loading={loading || (isOrgAdmin && orgLoading)}
            disabled={!!known || (isOrgAdmin ? !orgLoading && !orgId : !options)}
          >
            {isOrgAdmin ? "Send secure invitation" : "Ask the administrator"}
          </Button>
        </View>
      </KeyboardAvoidingView>
    </ScreenContainer>
  );
}

function Field({ label, problem, ...props }: React.ComponentProps<typeof TextInput> & {
  label: string;
  problem?: string;
}) {
  return (
    <View style={s.field}>
      <Small color={colors.foreground} style={s.fieldLabel}>{label}</Small>
      <TextInput
        {...props}
        placeholderTextColor={colors.mutedFg}
        style={[s.input, !!problem && { borderColor: colors.destructive }]}
      />
      {problem ? <Small testID={`${props.testID}-problem`} color={colors.destructive} style={{ marginTop: 5 }}>{problem}</Small> : null}
    </View>
  );
}

const s = StyleSheet.create({
  flex: { flex: 1 },
  deniedContent: { flex: 1, alignItems: "center", justifyContent: "center", padding: spacing.xl, gap: spacing.md },
  deniedText: { textAlign: "center", maxWidth: 320 },
  content: { padding: spacing.md, paddingBottom: spacing.xl },
  scopeCard: {
    flexDirection: "row",
    gap: 12,
    alignItems: "flex-start",
    borderRadius: radii.lg,
  },
  scopeIcon: {
    width: 38,
    height: 38,
    borderRadius: 19,
    backgroundColor: `${colors.success}18`,
    alignItems: "center",
    justifyContent: "center",
  },
  scopeText: { flex: 1 },
  scopeSub: { marginTop: 3, lineHeight: 18 },
  label: { marginTop: spacing.lg, marginBottom: spacing.sm },
  roles: { gap: 8, paddingBottom: 4 },
  roleButton: { paddingHorizontal: 15, paddingVertical: 10 },
  field: { marginTop: spacing.md },
  fieldLabel: { marginBottom: 6, fontFamily: fonts.semibold },
  input: {
    minHeight: 48,
    paddingHorizontal: 14,
    paddingVertical: 11,
    borderWidth: 1,
    borderColor: colors.border,
    borderRadius: radii.md,
    backgroundColor: colors.card,
    color: colors.foreground,
    fontFamily: fonts.regular,
    fontSize: 14,
  },
  error: { marginTop: 10 },
  trials: { borderWidth: 1, borderColor: colors.border, borderRadius: radii.md, backgroundColor: colors.card, overflow: "hidden" },
  trial: { minHeight: 52, flexDirection: "row", alignItems: "center", gap: 12, paddingHorizontal: 14, paddingVertical: 10 },
  trialNext: { borderTopWidth: 1, borderTopColor: colors.border },
  box: { width: 22, height: 22, borderRadius: 6, borderWidth: 1.5, borderColor: colors.mutedFg, alignItems: "center", justifyContent: "center" },
  boxOn: { borderColor: colors.primary, backgroundColor: colors.primary },
  footer: {
    paddingHorizontal: spacing.md,
    paddingVertical: 12,
    borderTopWidth: 1,
    borderColor: colors.border,
    backgroundColor: colors.background,
  },
  successContent: {
    padding: spacing.lg,
    paddingBottom: spacing.xxl,
    alignItems: "center",
  },
  successIcon: {
    width: 78,
    height: 78,
    borderRadius: 39,
    backgroundColor: `${colors.success}18`,
    alignItems: "center",
    justifyContent: "center",
  },
  successTitle: { marginTop: spacing.md, fontSize: 19 },
  successText: {
    marginTop: 6,
    maxWidth: 330,
    textAlign: "center",
    lineHeight: 19,
  },
  linkCard: { alignSelf: "stretch", marginTop: spacing.lg },
  linkTitle: { flexDirection: "row", alignItems: "center", gap: 8 },
  linkText: { marginTop: 10, lineHeight: 19 },
  linkHelp: { marginTop: 9 },
  fullButton: { alignSelf: "stretch", marginTop: spacing.lg },
});
