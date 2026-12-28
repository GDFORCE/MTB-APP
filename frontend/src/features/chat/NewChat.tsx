// New chat: a person, a group, or one private message to many patients. A page of its own, not a Modal, so the pop-ups
// can blur it (see BlurCard). Patients only pick a person: groups are made by the study team.
import { useReconnect } from "@/src/hooks/use-reconnect";
import React, { useCallback, useEffect, useRef, useState } from "react";
import { ActivityIndicator, BackHandler, KeyboardAvoidingView, Platform, Pressable, ScrollView, StatusBar, StyleSheet, TextInput, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { Check, CheckCheck, ChevronLeft, ChevronRight, Megaphone, Search, Users } from "lucide-react-native";
import { api } from "@/src/api/client";
import { BlurCard } from "@/src/components/BlurCard";
import { Body, Small } from "@/src/components/ui";
import { colors, fonts, radii, spacing } from "@/src/theme/tokens";
import { NAME_MOST, roleLine, roleName, tooLong } from "./roleNames";
import { MessageAnchor } from "@/src/components/MessageLayer";
import { notReached, patientCount, PATIENTS_TOGETHER, patientsWillSeeEachOther } from "./groups";

type Person = { id: string; full_name: string; role: string; org_admin?: boolean; organization?: string; avatar_initials?: string; is_online?: boolean };
type Trial = { trial_id: string; protocol_id: string; name: string; patients: number; no_app: number; left: number };
const said = (e: any, otherwise: string): string => typeof e?.response?.data?.detail === "string" ? e.response.data.detail : otherwise;

function Header({ title, line, onBack, children }: { title: string; line: string; onBack: () => void; children?: React.ReactNode }) {
  return (
    <View style={s.header}>
      <Pressable testID="compose-close" accessibilityRole="button" accessibilityLabel="Back" onPress={onBack} hitSlop={12}><ChevronLeft size={24} color={colors.primaryFg} /></Pressable>
      <View style={{ flex: 1, marginLeft: 16 }}>
        <Body weight="600" color={colors.primaryFg}>{title}</Body>
        <Small color={colors.primaryFg + "B3"} style={{ fontSize: 12 }}>{line}</Small>
      </View>
      {children}
    </View>
  );
}

export function NewChat({ role, onClose, onPerson, onGroup }: {
  role?: string; onClose: () => void;
  /** Open the private chat with this person. */
  onPerson: (id: string) => void;
  /** A group was made. */
  onGroup: (conversation: any) => Promise<void> | void;
}) {
  const [people, setPeople] = useState<Person[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [query, setQuery] = useState("");
  const [groupMode, setGroupMode] = useState(false);
  const [picked, setPicked] = useState<string[]>([]);
  const [title, setTitle] = useState("");
  const [confirm, setConfirm] = useState(false);
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  // Writing to many patients: all of a trial, or the ones ticked for a group.
  const [writeTo, setWriteTo] = useState<"trial" | string[] | null>(null);

  const load = useCallback(() => {
    setFailed(false);
    api.get("/messaging/recipients").then(({ data }) => setPeople(data)).catch(() => setFailed(true));
  }, []);
  useEffect(load, [load]);
  useReconnect(load);

  const back = useRef(onClose);
  back.current = onClose;
  useEffect(() => {
    if (writeTo) return;
    const listener = BackHandler.addEventListener("hardwareBackPress", () => { back.current(); return true; });
    return () => listener.remove();
  }, [writeTo]);

  if (writeTo) return <WriteToPatients patientIds={writeTo === "trial" ? undefined : writeTo} onBack={() => setWriteTo(null)} onDone={onClose} />;

  const chosen = (people || []).filter((person) => picked.includes(person.id));
  const create = async (patientsOk: boolean) => {
    setBusy(true);
    setError("");
    try {
      const { data } = await api.post("/conversations", { participant_ids: picked, is_group: true, title: title.trim(), patients_ok: patientsOk });
      await onGroup(data);
    } catch (e: any) {
      setError(said(e, "Couldn't create this group. Check your connection and try again."));
      setBusy(false);
    }
  };
  const nameLong = tooLong("name", title);
  const q = query.trim().toLowerCase();
  const shown = (people || []).filter((person) => !q || [person.full_name, roleName(person), person.organization].some((v) => String(v || "").toLowerCase().includes(q)));

  return (
    <SafeAreaView style={s.page} edges={["top", "bottom"]}>
      <StatusBar barStyle="light-content" backgroundColor={colors.primaryDeep} />
      <Header title={groupMode ? "New group" : "New chat"} onBack={onClose}
        line={groupMode ? `${picked.length} selected` : people ? `${people.length} available` : failed ? "Not loaded" : "Loading…"}>
        {role !== "patient" && (
          <Pressable testID="compose-group-toggle" accessibilityRole="button" accessibilityState={{ selected: groupMode }}
            onPress={() => { setGroupMode((v) => !v); setPicked([]); setTitle(""); setError(""); }} style={[s.groupToggle, groupMode && s.groupToggleOn]}>
            <Users size={14} color={groupMode ? colors.primary : colors.primaryFg} />
            <Small color={groupMode ? colors.primary : colors.primaryFg} style={{ fontFamily: fonts.bold }}>Group</Small>
          </Pressable>
        )}
      </Header>
      <MessageAnchor />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === "ios" ? "padding" : "height"}>
        <View style={{ paddingHorizontal: spacing.md, paddingTop: spacing.sm }}>
          <View style={s.search}>
            <Search size={15} color={colors.mutedFg} />
            <TextInput testID="compose-search" value={query} onChangeText={setQuery} placeholder="Search your care team & contacts"
              placeholderTextColor={colors.mutedFg + "99"} style={{ flex: 1, paddingVertical: 8, color: colors.foreground, fontSize: 14 }} />
          </View>
        </View>
        <ScrollView style={{ flex: 1, marginTop: spacing.sm }} contentContainerStyle={{ paddingHorizontal: spacing.md, paddingBottom: spacing.md }} keyboardShouldPersistTaps="handled">
          {(role === "pi" || role === "crc") && !groupMode && !q && (
            <Pressable testID="compose-all-patients" accessibilityRole="button" onPress={() => setWriteTo("trial")} style={({ pressed }) => [s.all, pressed && { opacity: 0.75 }]}>
              <View style={s.allIcon}><Megaphone size={20} color={colors.white} /></View>
              <View style={{ flex: 1, minWidth: 0 }}>
                <Body weight="700">Message all patients in a trial</Body>
                <Small>Each patient gets it in a private chat</Small>
              </View>
              <ChevronRight size={18} color={colors.primary} />
            </Pressable>
          )}
          {shown.map((person) => {
            const ticked = picked.includes(person.id);
            return (
              <Pressable key={person.id} testID={`compose-user-${person.id}`} disabled={busy}
                accessibilityRole={groupMode ? "checkbox" : "button"} accessibilityState={groupMode ? { checked: ticked } : undefined}
                onPress={() => groupMode ? setPicked((prev) => ticked ? prev.filter((id) => id !== person.id) : [...prev, person.id]) : onPerson(person.id)}
                style={s.person}>
                <View style={s.avatar}><Small weight="700" color={colors.primary}>{person.avatar_initials}</Small></View>
                <View style={{ flex: 1, minWidth: 0 }}>
                  <Body weight="600" numberOfLines={1}>{person.full_name}</Body>
                  <Small numberOfLines={1}>{roleLine(person)}</Small>
                </View>
                {groupMode
                  ? <View style={[s.checkbox, ticked && s.checkboxOn]}>{ticked && <Check size={13} color={colors.primaryFg} />}</View>
                  : person.is_online && <View style={s.online} />}
              </Pressable>
            );
          })}
          {!people && !failed && <ActivityIndicator color={colors.primary} style={{ marginTop: spacing.lg }} />}
          {failed && !people && (
            <Pressable testID="compose-retry" onPress={load} style={{ paddingVertical: spacing.md }}>
              <Small color={colors.destructive} style={{ textAlign: "center" }}>Couldn&apos;t load your contacts. Tap to try again.</Small>
            </Pressable>
          )}
          {people && !shown.length && <Small style={{ paddingVertical: spacing.md, textAlign: "center" }}>{q ? "Nobody found with that name." : "There is nobody you can write to yet."}</Small>}
        </ScrollView>
        {groupMode && picked.length > 0 && (
          <View style={s.foot}>
            {!!error && !confirm && <Small color={colors.destructive} style={{ marginBottom: 8 }}>{error}</Small>}
            <TextInput testID="compose-group-title" value={title} onChangeText={setTitle} placeholder="Group name (e.g. Apollo Mumbai, site team)" maxLength={NAME_MOST * 5}
              placeholderTextColor={colors.mutedFg + "99"} style={[s.search, s.titleInput, !!nameLong && { borderColor: colors.destructive }]} />
            {!!nameLong && <Small testID="compose-name-long" color={colors.destructive} style={{ marginTop: -4, marginBottom: 8 }}>{nameLong}</Small>}
            <Pressable testID="compose-create-group" accessibilityRole="button" disabled={busy || !title.trim() || !!nameLong}
              onPress={() => patientsWillSeeEachOther(chosen) ? (setError(""), setConfirm(true)) : void create(false)}
              style={[s.create, (busy || !title.trim() || !!nameLong) && { opacity: 0.5 }]}>
              {busy && !confirm ? <ActivityIndicator size="small" color={colors.primary} />
                : <Small weight="700" color={colors.primary}>Create group ({picked.length} member{picked.length === 1 ? "" : "s"})</Small>}
            </Pressable>
          </View>
        )}
      </KeyboardAvoidingView>
      {confirm && (
        <BlurCard testID="patients-together" icon={Users} tone={colors.violet} title={PATIENTS_TOGETHER.title} message={PATIENTS_TOGETHER.message} error={error} busy={busy}
          onBack={() => { if (!busy) setConfirm(false); }}
          actions={[
            { label: busy ? "Creating…" : "Create group", go: () => void create(true) },
            { label: "Message them privately instead", go: () => { setConfirm(false); setError(""); setWriteTo(chosen.filter((person) => person.role === "patient").map((person) => person.id)); } },
            { label: "Cancel", go: () => { setConfirm(false); setError(""); } },
          ]} />
      )}
    </SafeAreaView>
  );
}

function WriteToPatients({ patientIds, onBack, onDone }: { patientIds?: string[]; onBack: () => void; onDone: () => void }) {
  const [trials, setTrials] = useState<Trial[] | null>(null);
  const [failed, setFailed] = useState(false);
  const [trialId, setTrialId] = useState("");
  const [text, setText] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const [result, setResult] = useState<{ sent: number; failed: number } | null>(null);
  // The same text to the same people keeps its key, so trying again never sends it twice to anyone.
  const attempt = useRef({ of: "", key: "" });

  const load = useCallback(() => {
    if (patientIds) return;
    setFailed(false);
    api.get("/messaging/patient-trials").then(({ data }) => {
      setTrials(data);
      const open = (data as Trial[]).filter((t) => t.patients);
      if (open.length === 1) setTrialId(open[0].trial_id);
    }).catch(() => setFailed(true));
  }, [patientIds]);
  useEffect(load, [load]);
  useReconnect(load);

  const leave = useRef(onBack);
  leave.current = busy ? () => {} : result ? onDone : onBack;
  useEffect(() => {
    const listener = BackHandler.addEventListener("hardwareBackPress", () => { leave.current(); return true; });
    return () => listener.remove();
  }, []);

  const trial = trials?.find((t) => t.trial_id === trialId);
  const count = patientIds ? patientIds.length : trial?.patients || 0;
  const missing = trial ? notReached(trial) : "";
  const send = async () => {
    const content = text.trim();
    const of = JSON.stringify([patientIds || trialId, content]);
    if (attempt.current.of !== of) attempt.current = { of, key: `${Date.now()}-${Math.random().toString(36).slice(2)}` };
    setBusy(true);
    setError("");
    try {
      const { data } = await api.post("/messaging/patients", { content, client_id: attempt.current.key, ...(patientIds ? { patient_user_ids: patientIds } : { trial_id: trialId }) });
      setResult(data);
    } catch (e: any) {
      setResult(null);
      setError(said(e, "Not sent to everyone. Check your connection and try again: nobody gets it twice."));
    } finally { setBusy(false); }
  };

  return (
    <SafeAreaView style={s.page} edges={["top", "bottom"]}>
      <StatusBar barStyle="light-content" backgroundColor={colors.primaryDeep} />
      <Header title={patientIds ? `Message ${patientCount(count)}` : "Message all patients"} line="Each one gets it privately" onBack={() => leave.current()} />
      <KeyboardAvoidingView style={{ flex: 1 }} behavior={Platform.OS === "ios" ? "padding" : "height"}>
        <ScrollView style={{ flex: 1 }} contentContainerStyle={{ padding: spacing.md, gap: 10 }} keyboardShouldPersistTaps="handled">
          {!patientIds && (
            <>
              <Small weight="700">Trial</Small>
              {!trials && !failed && <ActivityIndicator color={colors.primary} style={{ marginVertical: spacing.md }} />}
              {failed && <Pressable testID="message-all-retry" onPress={load}><Small color={colors.destructive}>Couldn&apos;t load your trials. Tap to try again.</Small></Pressable>}
              {trials?.length === 0 && <Small>You have no patients in a trial yet.</Small>}
              {trials?.map((t) => {
                const on = t.trial_id === trialId;
                return (
                  <Pressable key={t.trial_id} testID={`message-trial-${t.trial_id}`} accessibilityRole="radio" accessibilityState={{ checked: on, disabled: !t.patients }}
                    disabled={!t.patients || busy} onPress={() => setTrialId(t.trial_id)} style={[s.trial, on && s.trialOn, !t.patients && { opacity: 0.55 }]}>
                    <View style={{ flex: 1, minWidth: 0 }}>
                      <Body weight="700" numberOfLines={1}>{t.protocol_id || t.name}</Body>
                      {!!t.protocol_id && !!t.name && <Small numberOfLines={1}>{t.name}</Small>}
                    </View>
                    <View style={s.count}><Small weight="700" color={colors.primary}>{t.patients ? patientCount(t.patients) : "None in the app"}</Small></View>
                  </Pressable>
                );
              })}
              {!!missing && <Small>Not sent to: {missing}.</Small>}
            </>
          )}
          <Small weight="700" style={{ marginTop: 8 }}>Message</Small>
          <TextInput testID="message-all-text" value={text} onChangeText={setText} editable={!busy} multiline maxLength={5000} accessibilityLabel="Message"
            placeholder="Write your message" placeholderTextColor={colors.mutedFg + "99"} style={s.message} />
          <View style={s.note}><Small color={colors.violet} style={{ lineHeight: 20 }}>Patients do not see each other. When one replies, only you see it.</Small></View>
        </ScrollView>
        <View style={s.foot}>
          {!!error && <Small color={colors.destructive} style={{ marginBottom: 8 }}>{error}</Small>}
          <Pressable testID="message-all-send" accessibilityRole="button" disabled={busy || !count || !text.trim()} onPress={() => void send()}
            style={({ pressed }) => [s.send, (pressed || busy || !count || !text.trim()) && { opacity: 0.5 }]}>
            {busy ? <ActivityIndicator color={colors.primaryFg} /> : <Body weight="700" color={colors.primaryFg}>{count ? `Send to ${patientCount(count)}` : "Send"}</Body>}
          </Pressable>
        </View>
      </KeyboardAvoidingView>
      {result && (
        <BlurCard testID="message-all-sent" icon={CheckCheck} tone={result.failed ? colors.warning : colors.success} title={`Sent to ${patientCount(result.sent)}`} busy={busy}
          message={result.failed ? `${patientCount(result.failed)} did not get it. Try again: nobody gets it twice.` : "Each one got it in a private chat. Their replies come to your Messages."}
          onBack={onDone} actions={result.failed ? [{ label: "Try again", go: () => void send() }, { label: "Close", go: onDone }] : [{ label: "Done", go: onDone }]} />
      )}
    </SafeAreaView>
  );
}

const s = StyleSheet.create({
  page: { flex: 1, backgroundColor: colors.background },
  header: { flexDirection: "row", alignItems: "center", paddingHorizontal: spacing.md, paddingVertical: 14, backgroundColor: colors.primaryDeep },
  groupToggle: { flexDirection: "row", alignItems: "center", gap: 5, paddingHorizontal: 10, height: 28, borderRadius: radii.pill, borderWidth: 1, borderColor: colors.overlay25, backgroundColor: colors.overlay10 },
  groupToggleOn: { backgroundColor: colors.primaryFg, borderColor: colors.primaryFg },
  search: { flexDirection: "row", alignItems: "center", gap: 8, backgroundColor: colors.background, borderWidth: 1, borderColor: colors.border, borderRadius: 14, paddingHorizontal: 12 },
  titleInput: { minHeight: 44, color: colors.foreground, fontSize: 15, fontFamily: fonts.regular },
  all: { flexDirection: "row", alignItems: "center", gap: 12, padding: 13, marginTop: 4, marginBottom: 8, borderRadius: 16, borderWidth: 1, borderColor: colors.primary + "40", backgroundColor: colors.secondary },
  allIcon: { width: 40, height: 40, borderRadius: 12, alignItems: "center", justifyContent: "center", backgroundColor: colors.primary },
  person: { flexDirection: "row", alignItems: "center", paddingVertical: 10, gap: 10 },
  avatar: { width: 36, height: 36, borderRadius: 18, alignItems: "center", justifyContent: "center", backgroundColor: colors.secondary },
  online: { width: 8, height: 8, borderRadius: 4, backgroundColor: colors.success },
  checkbox: { width: 22, height: 22, borderRadius: 6, borderWidth: 1.5, borderColor: colors.primary + "66", alignItems: "center", justifyContent: "center" },
  checkboxOn: { backgroundColor: colors.primary, borderColor: colors.primary },
  foot: { padding: spacing.md, borderTopWidth: 1, borderTopColor: colors.border, backgroundColor: colors.card },
  create: { marginTop: 10, minHeight: 46, alignItems: "center", justifyContent: "center", borderRadius: radii.pill, borderWidth: 1, borderColor: colors.primary + "44", backgroundColor: colors.primary + "0D" },
  trial: { flexDirection: "row", alignItems: "center", gap: 10, padding: 14, borderRadius: 16, borderWidth: 1.5, borderColor: colors.border, backgroundColor: colors.card },
  trialOn: { borderColor: colors.primary },
  count: { paddingHorizontal: 11, paddingVertical: 6, borderRadius: radii.pill, backgroundColor: colors.secondary },
  message: { minHeight: 140, padding: 14, borderRadius: 16, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card, color: colors.foreground, fontFamily: fonts.regular, fontSize: 16, lineHeight: 24, textAlignVertical: "top" },
  note: { padding: 13, borderRadius: 14, backgroundColor: colors.violet + "14" },
  send: { minHeight: 50, borderRadius: 14, alignItems: "center", justifyContent: "center", backgroundColor: colors.primary },
});
