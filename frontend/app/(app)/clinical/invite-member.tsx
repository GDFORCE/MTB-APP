// Invite staff, in small steps: role, person, (an SMO's hospitals), trials, check (owner, 2026-12-29). No back arrow at the
// top: Back and Continue stand at the bottom, above the app's own bar.
//
// Three ways in: the administrator's Home, Organization page or Members, the "Add person" sheet of a trial (trialId), and
// the last page of Add Trial (from=add-trial). A PI or coordinator who is not the administrator asks the administrator here.
import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ActivityIndicator, BackHandler, KeyboardAvoidingView, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from "react-native";
import { useFocusEffect, useLocalSearchParams, useRouter } from "expo-router";
import * as Clipboard from "expo-clipboard";
import { Check, Copy, LockKeyhole, MailCheck, UserX } from "lucide-react-native";
import { api } from "@/src/api/client";
import { errorText } from "@/src/api/errorText";
import { useAuth } from "@/src/auth/AuthContext";
import { BlurCard } from "@/src/components/BlurCard";
import { ScreenContainer } from "@/src/components/ScreenHeader";
import { useOrgContext, type OrgSite } from "@/src/components/org-admin-kit";
import { PiBottomNav } from "@/src/features/clinical/components/PiBottomNav";
import { TabHeader } from "@/src/features/clinical/components/TabHeader";
import { HEADING, isOffice, ROLE_DOES, ROLE_NAME, stepProblem, stepsOf, type InviteRole, type InviteStep } from "@/src/features/invite/steps";
import { HospitalPicker } from "@/src/features/org-admin/MembersTab";
import { SponsorBottomNav } from "@/src/features/sponsor/components/SponsorBottomNav";
import { addToTeam, askAdministrator, inviteOptions, personWithEmail, type InviteOptions } from "@/src/features/trial-team/api";
import { addedText } from "@/src/features/trial-team/words";
import { useReconnect } from "@/src/hooks/use-reconnect";
import { cleanEmail, emailProblem } from "@/src/lib/email";
import { say } from "@/src/lib/messages";
import { NAME_MAX, nameProblem, sanitizeDesignation, sanitizeName } from "@/src/lib/validators";
import { colors, fonts } from "@/src/theme/tokens";

type Known = { id: string | null; invited: boolean; name: string };

export default function InviteMember() {
  const router = useRouter();
  const { user } = useAuth();
  // `role` and `place`: "Invite a PI" on the page "Needs your action" has said already who is missing, and where.
  const { trialId, from, role: wanted, place } = useLocalSearchParams<{ trialId?: string; from?: string; role?: string; place?: string }>();
  const leave = () => { if (router.canGoBack()) router.back(); else router.replace("/"); };
  const isOrgAdmin = Boolean(user?.org_admin);
  const { orgId, orgType, loading: orgLoading, error: orgError } = useOrgContext(isOrgAdmin);
  // A sponsor invites its own people first, a CRO its own; neither invites the other's.
  const kind = orgType || user?.role, own = kind === "sponsor" || kind === "cro" ? kind : null;
  // A second person for the office (owner, 2026-12-29), only from the administrator and never onto one trial.
  const office = isOrgAdmin && !trialId && from !== "add-trial" && (orgType === "site" || orgType === "smo") ? orgType : null;
  const roles = useMemo<InviteRole[]>(() => (own ? [own, "pi", "crc"] : office ? ["pi", "crc", office] : ["pi", "crc"]), [office, own]);
  const [picked, setPicked] = useState<InviteRole | null>(wanted === "pi" || wanted === "crc" ? wanted : null);
  const role = picked && roles.includes(picked) ? picked : null;
  const [name, setName] = useState("");
  const [designation, setDesignation] = useState("");
  const [email, setEmail] = useState("");
  const [phone, setPhone] = useState("");
  // A hospital's or SMO's people: which trials the new person works on is asked here (owner, 2026-12-28).
  const treats = !["sponsor", "cro"].includes(user?.role || "");
  // A sponsor's member sees only the trials they are given, so the administrator is asked here too.
  const asksTrials = treats && !isOffice(role) || (user?.role === "sponsor" && (role === null || role === "sponsor"));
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
  // An SMO's people work at one or more of its hospitals, or in its office; everyone else at the organization itself.
  const isSmo = isOrgAdmin ? orgType === "smo" : Boolean(options?.smo);
  const [sites, setSites] = useState<string[] | null>(null);
  const [places, setPlaces] = useState<string[]>(place ? [place] : []);
  const [sitesError, setSitesError] = useState("");
  const loadSites = useCallback(() => {
    if (!isSmo) return;
    if (!isOrgAdmin) { setSites(options?.hospitals || []); return; }
    if (!orgId) return;
    setSitesError("");
    api.get<OrgSite[]>(`/org/${orgId}/sites`).then((r) => setSites(r.data.map((x) => x.name)))
      .catch((e) => setSitesError(errorText(e, "Couldn't load your hospitals.")));
  }, [isSmo, isOrgAdmin, options, orgId]);
  useEffect(loadSites, [loadSites]);

  const [step, setStep] = useState<InviteStep>("role");
  const asksPlace = isSmo && !isOffice(role);
  const steps = stepsOf({ smo: asksPlace, asksTrials, trials: options ? options.trials.length : null, admin: isOrgAdmin });
  const at = Math.max(0, steps.indexOf(step));
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  /** Somebody with this email works here or is invited already. */
  const [known, setKnown] = useState<Known | null>(null);
  const [leaving, setLeaving] = useState(false);
  const [sent, setSent] = useState<{ invite_link?: string } | null>(null);
  const scroll = useRef<ScrollView>(null);
  const show = (next: InviteStep) => { setError(""); setStep(next); scroll.current?.scrollTo({ y: 0, animated: false }); };
  const typed = Boolean(name.trim() || email.trim() || phone.trim() || designation.trim());
  const goBack = () => {
    if (busy) return;
    if (sent || (at === 0 && !typed)) leave();
    else if (at === 0) setLeaving(true);
    else show(steps[at - 1]);
  };
  const back = useRef(goBack);
  back.current = goBack;
  useFocusEffect(useCallback(() => {
    const listener = BackHandler.addEventListener("hardwareBackPress", () => { back.current(); return true; });
    return () => listener.remove();
  }, []));

  const mail = cleanEmail(email);
  const next = async () => {
    const problem = stepProblem(step, { role, name, nameProblem: nameProblem(name), emailProblem: mail ? emailProblem(mail) : "Write the person's email.", phone, places, trials }, isOrgAdmin);
    if (problem) { setError(problem); return; }
    if (step === "check") { await send(); return; }
    if (step === "person" && treats) {      // somebody who is here already is not invited again
      setBusy(true); setError("");
      try {
        const { works_here, invited } = await personWithEmail(mail, trialId);
        const found = works_here || invited;
        if (found) { setKnown({ id: found.id, invited: !works_here, name: found.name }); return; }
      } catch (e) { setError(errorText(e, "This could not be checked. Look at your internet and try again.")); return; }
      finally { setBusy(false); }
    }
    show(steps[at + 1]);
  };

  const send = async () => {
    if (!role || busy) return;
    if (isOrgAdmin && !orgId) { setError(orgError || "Your organization is still loading. Try again in a moment."); return; }
    setBusy(true); setError("");
    const details = { full_name: name.trim(), designation: designation.trim() || undefined, email: mail, phone: phone.trim() || undefined, sites: asksPlace ? places : undefined };
    try {
      if (!isOrgAdmin) {
        await askAdministrator({ ...details, role, trials });
        say("Your administrator was asked."); leave(); return;
      }
      const response = await api.post(`/org/${orgId}/members/invite`, { ...details, role, trials: asksTrials ? trials : undefined });
      if (trialId || from === "add-trial") { say(`Invitation sent to ${name.trim()}.`); leave(); return; }
      setSent(response.data);
    } catch (e) { setError(errorText(e, "The invitation was not sent. Try again.")); }
    finally { setBusy(false); }
  };

  const addKnown = async () => {
    if (!known?.id || !trialId) return;
    setBusy(true); setError("");
    try {
      const added = await addToTeam(trialId, known.invited ? { people: [], invitations: [known.id] } : { people: [known.id], invitations: [] });
      say(addedText(added, options?.trials.find((t) => t.id === trialId)?.protocol_id || "the trial"));
      leave();
    } catch (e) { setError(errorText(e, "Couldn't add this person. Try again.")); setBusy(false); }
  };

  const again = () => {
    setSent(null); setPicked(null); setName(""); setDesignation(""); setEmail(""); setPhone(""); setPlaces([]); setTrials([]); show("role");
  };
  const link = sent?.invite_link || "";
  const nav = user?.role === "sponsor" || user?.role === "cro" ? <SponsorBottomNav active="me" />
    : <PiBottomNav active="profile" calendarRole={(user?.role || "pi") as never} role={(user?.role || "pi") as never} />;
  const title = isOrgAdmin ? "Invite staff" : "Ask for a new person";

  // Nobody to ask: the organization has no administrator, or this person may not ask.
  if (!isOrgAdmin && (!treats || (options && !options.administrator))) return (
    <ScreenContainer>
      <TabHeader title={title} />
      <View style={s.middle}>
        <LockKeyhole size={26} color={colors.mutedFg} />
        <Text style={s.doneTitle}>Only an administrator can invite people</Text>
        <Text style={s.doneText}>{treats ? "Your organization has no administrator at the moment." : "Ask the administrator of your organization."}</Text>
        <View style={{ alignSelf: "stretch", marginTop: 16 }}><Go label="Go back" onPress={leave} testID="invite-leave" /></View>
      </View>
      {nav}
    </ScreenContainer>
  );

  if (sent) return (
    <ScreenContainer>
      <TabHeader title={title} />
      <ScrollView contentContainerStyle={s.done}>
        <View style={s.doneIcon}><MailCheck size={24} color={colors.success} /></View>
        <Text style={s.doneTitle}>Invitation sent</Text>
        <Text style={s.doneText}>{`${name.trim()} gets an email at ${mail} and joins ${user?.organization || "your organization"} as ${role ? isOffice(role) ? "office staff" : ROLE_NAME[role] : ""}. The invitation works for 3 days.`}</Text>
        {link ? <Pressable testID="member-invite-link" accessibilityRole="button" accessibilityLabel="Copy the invitation link" style={({ pressed }) => [s.link, pressed && s.pressed]}
          onPress={() => void Clipboard.setStringAsync(link).then(() => say("Link copied."))}>
          <Text numberOfLines={1} style={s.linkText}>{link}</Text><Copy size={15} color={colors.primary} /></Pressable> : null}
        <Text style={s.hint}>Under Members you see when they joined, and you can send it again.</Text>
        <View style={{ alignSelf: "stretch", gap: 10, marginTop: 18 }}>
          <Go label="Done" onPress={leave} testID="invite-done" />
          <Go label="Invite another person" plain onPress={again} testID="invite-another-member" />
        </View>
      </ScrollView>
      {nav}
    </ScreenContainer>
  );

  const trialNames = trials.map((id) => { const t = options?.trials.find((x) => x.id === id); return t?.protocol_id || t?.title || "This trial"; }).join(", ");
  const rows: [string, string, InviteStep][] = [
    ["Role", role ? ROLE_NAME[role] : "", "role"], ["Name", name.trim(), "person"], ["Email", mail, "person"],
    ...(designation.trim() ? [["Job title", designation.trim(), "person"] as [string, string, InviteStep]] : []),
    ...(phone.trim() ? [["Phone", phone.trim(), "person"] as [string, string, InviteStep]] : []),
    ...(asksPlace ? [["Works at", places.join(", "), "place"] as [string, string, InviteStep]] : []),
    ...(steps.includes("trials") ? [["Trials", trialNames || "None yet", "trials"] as [string, string, InviteStep]] : []),
  ];
  const retry = (text: string, go: () => void, testID: string) =>
    <Pressable testID={testID} accessibilityRole="button" onPress={go} style={s.retry}><Text style={s.error}>{text}</Text><Text style={s.retryText}>Try again</Text></Pressable>;

  return (
    <ScreenContainer>
      <TabHeader title={title} />
      <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : "height"} style={{ flex: 1 }}>
        <ScrollView ref={scroll} contentContainerStyle={s.page} keyboardShouldPersistTaps="handled" showsVerticalScrollIndicator={false}>
          <View style={s.progress}>{steps.map((one, i) => <View key={one} style={[s.bar, i <= at && { backgroundColor: colors.primary }]} />)}</View>
          <Text testID="invite-step" style={s.count}>{`Step ${at + 1} of ${steps.length}`}</Text>
          <Text accessibilityRole="header" style={s.heading}>{HEADING[step]}</Text>

          {step === "role" ? <View style={s.list}>{roles.map((one, i) => (
            <Choice key={one} first={!i} round testID={`invite-role-${one}`} on={role === one} title={ROLE_NAME[one]} text={ROLE_DOES[one]} onPress={() => { setPicked(one); setError(""); }} />))}</View> : null}

          {step === "person" ? <View style={{ gap: 12 }}>
            <Field label="Full name" value={name} onChangeText={(v) => { setName(sanitizeName(v)); setError(""); }} placeholder="Dr. Aisha Rao" testID="member-invite-name" maxLength={NAME_MAX} autoCapitalize="words" />
            <Field label="Email" value={email} onChangeText={(v) => { setEmail(v); setError(""); }} placeholder="name@hospital.com" keyboardType="email-address" autoCapitalize="none" autoCorrect={false} testID="member-invite-email" />
            <Field label="Job title" optional value={designation} onChangeText={(v) => setDesignation(sanitizeDesignation(v))} placeholder="Senior coordinator" testID="member-invite-designation" maxLength={NAME_MAX} />
            <Field label="Phone" optional value={phone} onChangeText={(v) => { setPhone(v); setError(""); }} placeholder="+91 98765 43210" keyboardType="phone-pad" testID="member-invite-phone" />
          </View> : null}

          {step === "place" ? (sitesError ? retry(sitesError, loadSites, "invite-sites-retry") : sites
            ? <><Text style={s.sub}>Tick one or more hospitals.</Text><HospitalPicker sites={sites} value={places} onChange={(x) => { setPlaces(x); setError(""); }} /></>
            : <ActivityIndicator color={colors.primary} style={{ marginTop: 24 }} />) : null}

          {step === "trials" ? <>
            <Text testID="invite-trials-only" style={s.sub}>{!treats ? "They see only the trials you choose. You can change this later on the page of a trial."
              : isOrgAdmin ? "You can also leave this empty and add them to a trial later." : "Choose at least one."}</Text>
            {optionsError ? retry(optionsError, loadOptions, "invite-trials-retry") : !options ? <ActivityIndicator color={colors.primary} style={{ marginTop: 24 }} />
              : options.trials.length ? <View style={s.list}>{options.trials.map((t, i) => {
                const on = trials.includes(t.id);
                return <Choice key={t.id} first={!i} testID={`invite-trial-${t.id}`} on={on} title={t.protocol_id || t.title} text={t.protocol_id ? t.title : ""}
                  onPress={() => { setTrials(on ? trials.filter((x) => x !== t.id) : [...trials, t.id]); setError(""); }} />;
              })}</View> : <Text style={s.sub}>There is no running trial yet.</Text>}
          </> : null}

          {step === "check" ? <>
            <View style={s.list}>{rows.map(([label, value, where], i) => (
              <Pressable key={label} testID={`invite-change-${label.toLowerCase().replace(" ", "-")}`} accessibilityRole="button" accessibilityLabel={`${label}: ${value}. Change`} disabled={busy} onPress={() => show(where)}
                style={({ pressed }) => [s.row, i > 0 && s.line, pressed && s.pressed]}>
                <Text style={s.rowLabel}>{label}</Text><Text style={s.rowValue}>{value}</Text><Text style={s.change}>Change</Text></Pressable>))}</View>
            <Text style={s.hint}>{isOrgAdmin ? `Invite only people who work at ${user?.organization || "your organization"}. They can open its data once they joined.`
              : `${options?.administrator || "Your administrator"} checks this and sends the invitation.`}</Text>
          </> : null}

          {error ? <Text testID="member-invite-error" accessibilityLiveRegion="polite" style={[s.error, { marginTop: 14 }]}>{error}</Text> : null}
        </ScrollView>
        <View style={s.footer}>
          <View style={{ flex: 1 }}><Go plain label={at ? "Back" : "Cancel"} disabled={busy} onPress={goBack} testID="invite-back" /></View>
          <View style={{ flex: 2 }}><Go label={step !== "check" ? "Continue" : isOrgAdmin ? "Send invitation" : "Ask the administrator"} loading={busy || (step === "check" && isOrgAdmin && orgLoading)}
            onPress={() => void next()} testID="member-invite-send" /></View>
        </View>
      </KeyboardAvoidingView>
      {nav}
      {leaving ? <BlurCard testID="invite-leaving" icon={UserX} tone={colors.warning} title="Leave without inviting?" message="What you typed is not kept." onBack={() => setLeaving(false)}
        actions={[{ label: "Stay here", go: () => setLeaving(false) }, { label: "Leave", go: leave }]} /> : null}
      {known ? <BlurCard testID="invite-known" icon={UserX} tone={colors.primary} busy={busy} error={error} onBack={() => { setKnown(null); setError(""); }}
        title={known.invited ? `${known.name} is invited already` : `${known.name} works here already`}
        message={trialId ? (known.id ? "You do not have to invite them. Add them to this trial." : "They are on this trial already.")
          : known.invited ? "You can send the invitation again under Members." : "You can add them to a trial on the page of that trial."}
        actions={[...(trialId && known.id ? [{ label: "Add to the trial", go: () => void addKnown() }] : []), { label: "Change the email", go: () => { setKnown(null); setError(""); } }]} /> : null}
    </ScreenContainer>
  );
}

function Go({ label, onPress, plain = false, loading = false, disabled = false, testID }: { label: string; onPress: () => void; plain?: boolean; loading?: boolean; disabled?: boolean; testID: string }) {
  return <Pressable testID={testID} accessibilityRole="button" accessibilityState={{ busy: loading, disabled: disabled || loading }} disabled={disabled || loading} onPress={onPress}
    style={({ pressed }) => [s.go, plain && s.goPlain, (pressed || disabled || loading) && { opacity: 0.6 }]}>
    {loading ? <ActivityIndicator size="small" color={plain ? colors.primary : colors.primaryFg} /> : <Text style={[s.goText, plain && { color: colors.foreground }]}>{label}</Text>}</Pressable>;
}

function Choice({ title, text, on, onPress, first, round = false, testID }: { title: string; text?: string; on: boolean; onPress: () => void; first: boolean; /** One of them, not several. */ round?: boolean; testID: string }) {
  return <Pressable testID={testID} accessibilityRole={round ? "radio" : "checkbox"} accessibilityState={{ checked: on }} aria-checked={on} onPress={onPress} style={({ pressed }) => [s.choice, !first && s.line, on && { backgroundColor: colors.secondary }, pressed && s.pressed]}>
    <View style={{ flex: 1, minWidth: 0 }}><Text style={s.choiceTitle}>{title}</Text>{text ? <Text style={s.choiceText}>{text}</Text> : null}</View>
    <View style={[s.box, round && { borderRadius: 10 }, on && s.boxOn]}>{on ? <Check size={12} color={colors.primaryFg} strokeWidth={3.2} /> : null}</View></Pressable>;
}

function Field({ label, optional, ...props }: React.ComponentProps<typeof TextInput> & { label: string; optional?: boolean }) {
  return <View><Text style={s.label}>{label}{optional ? <Text style={s.optional}>  optional</Text> : null}</Text>
    <TextInput {...props} accessibilityLabel={label} placeholderTextColor={colors.mutedFg + "99"} style={s.input} /></View>;
}

const s = StyleSheet.create({
  page: { padding: 16, paddingBottom: 28 },
  progress: { flexDirection: "row", gap: 5 }, bar: { flex: 1, height: 3, borderRadius: 2, backgroundColor: colors.border },
  count: { marginTop: 10, color: colors.mutedFg, fontFamily: fonts.medium, fontSize: 12 },
  heading: { marginTop: 3, marginBottom: 14, color: colors.foreground, fontFamily: fonts.semibold, fontSize: 18, lineHeight: 24 },
  sub: { marginTop: -8, marginBottom: 12, color: colors.mutedFg, fontFamily: fonts.regular, fontSize: 13, lineHeight: 18 },
  list: { borderWidth: 1, borderColor: colors.border, borderRadius: 12, backgroundColor: colors.card, overflow: "hidden" },
  line: { borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: colors.input }, pressed: { opacity: 0.7 },
  choice: { minHeight: 56, flexDirection: "row", alignItems: "center", gap: 12, paddingHorizontal: 14, paddingVertical: 10 },
  choiceTitle: { color: colors.foreground, fontFamily: fonts.semibold, fontSize: 14 }, choiceText: { marginTop: 2, color: colors.mutedFg, fontFamily: fonts.regular, fontSize: 12, lineHeight: 17 },
  box: { width: 20, height: 20, borderRadius: 6, borderWidth: 1.5, borderColor: colors.input, alignItems: "center", justifyContent: "center", backgroundColor: colors.card }, boxOn: { borderColor: colors.primary, backgroundColor: colors.primary },
  label: { marginBottom: 5, color: colors.foreground, fontFamily: fonts.medium, fontSize: 12.5 }, optional: { color: colors.mutedFg, fontFamily: fonts.regular, fontSize: 11.5 },
  input: { minHeight: 46, paddingHorizontal: 12, paddingVertical: 10, borderWidth: 1, borderColor: colors.border, borderRadius: 10, backgroundColor: colors.card, color: colors.foreground, fontFamily: fonts.regular, fontSize: 14 },
  row: { minHeight: 46, flexDirection: "row", alignItems: "center", gap: 10, paddingHorizontal: 14, paddingVertical: 9 },
  rowLabel: { width: 66, color: colors.mutedFg, fontFamily: fonts.regular, fontSize: 12.5 }, rowValue: { flex: 1, minWidth: 0, color: colors.foreground, fontFamily: fonts.medium, fontSize: 13.5 },
  change: { color: colors.primary, fontFamily: fonts.medium, fontSize: 12 },
  hint: { marginTop: 10, color: colors.mutedFg, fontFamily: fonts.regular, fontSize: 12, lineHeight: 17 },
  error: { color: colors.destructive, fontFamily: fonts.medium, fontSize: 13, lineHeight: 18 },
  retry: { gap: 6, paddingVertical: 10 }, retryText: { color: colors.primary, fontFamily: fonts.semibold, fontSize: 13 },
  footer: { flexDirection: "row", gap: 10, paddingHorizontal: 16, paddingVertical: 10, borderTopWidth: StyleSheet.hairlineWidth, borderTopColor: colors.input, backgroundColor: colors.card },
  go: { minHeight: 46, borderRadius: 10, alignItems: "center", justifyContent: "center", paddingHorizontal: 14, backgroundColor: colors.primary }, goPlain: { borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card },
  goText: { color: colors.primaryFg, fontFamily: fonts.semibold, fontSize: 14 },
  middle: { flex: 1, alignItems: "center", justifyContent: "center", padding: 28, gap: 6 },
  done: { flexGrow: 1, alignItems: "center", padding: 24, paddingTop: 44 }, doneIcon: { width: 52, height: 52, borderRadius: 26, alignItems: "center", justifyContent: "center", backgroundColor: colors.success + "1A" },
  doneTitle: { marginTop: 14, color: colors.foreground, fontFamily: fonts.semibold, fontSize: 18, textAlign: "center" }, doneText: { marginTop: 6, color: colors.mutedFg, fontFamily: fonts.regular, fontSize: 13.5, lineHeight: 20, textAlign: "center" },
  link: { alignSelf: "stretch", minHeight: 44, marginTop: 18, flexDirection: "row", alignItems: "center", gap: 10, paddingHorizontal: 12, borderWidth: 1, borderColor: colors.border, borderRadius: 10, backgroundColor: colors.card },
  linkText: { flex: 1, minWidth: 0, color: colors.primary, fontFamily: fonts.regular, fontSize: 12.5 },
});
