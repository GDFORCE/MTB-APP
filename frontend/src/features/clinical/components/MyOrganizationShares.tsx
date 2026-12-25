// "My organization" on Trial Access: the PIs and CRCs of the same organization who were picked to view a trial.
//   list ... GET    /trial-shares   {people: [person], trials: [{id, protocol_id, title, shared_by, shared: [person], people_ids}]}
//   add .... POST   /trials/{id}/shares   {user_ids}
//   stop ... DELETE /trials/{id}/shares/{user_id}
import React, { useCallback, useEffect, useMemo, useState } from "react";
import { ActivityIndicator, KeyboardAvoidingView, Modal, Platform, Pressable, ScrollView, StyleSheet, TextInput, View } from "react-native";
import { AlertTriangle, Check, Search, UserPlus, X } from "lucide-react-native";
import { Body, Small } from "@/src/components/ui";
import { api } from "@/src/api/client";
import { colors, fonts, radii, spacing } from "@/src/theme/tokens";

type Person = { id: string; full_name?: string; role: "pi" | "crc"; designation?: string };
// people_ids: who can still be added (they cannot open the trial yet).
// shared_by: the other organization this trial belongs to, when it was shared with ours.
type SharedTrial = { id: string; protocol_id?: string; title?: string; shared_by?: string; shared: Person[]; people_ids: string[] };
type Shares = { people: Person[]; trials: SharedTrial[] };
type Role = "all" | "pi" | "crc";

const ROLE = { pi: "PI", crc: "CRC" } as const;
const ROLES: { key: Role; label: string }[] = [{ key: "all", label: "All" }, { key: "pi", label: "PIs" }, { key: "crc", label: "CRCs" }];
const nameOf = (person: Person) => person.full_name || "Unnamed member";
const initials = (person: Person) => nameOf(person).replace(/^Dr\.?\s+/i, "").split(/\s+/).slice(0, 2).map((part) => part[0]?.toUpperCase()).join("");
const errorText = (error: any, fallback: string) => {
  const detail = error?.response?.data?.detail;
  return typeof detail === "string" ? detail : fallback;
};

export function MyOrganizationShares() {
  const [data, setData] = useState<Shares | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(async () => {
    try {
      setData((await api.get<Shares>("/trial-shares")).data);
      setError("");
    } catch (loadError) { setError(errorText(loadError, "Couldn’t load your trials. Check your internet and try again.")); }
  }, []);
  useEffect(() => { void load(); }, [load]);

  if (error) {
    return (
      <View style={[s.card, { gap: 12, paddingVertical: 24 }]}>
        <Body style={{ textAlign: "center" }}>{error}</Body>
        <Pressable testID="share-retry" accessibilityRole="button" onPress={() => void load()} style={[s.button, s.main]}><Body weight="600" color={colors.white}>Try again</Body></Pressable>
      </View>
    );
  }
  if (!data) return <ActivityIndicator color={colors.primary} style={{ marginTop: 32 }} />;
  if (!data.trials.length) return <View style={[s.card, { paddingVertical: 24 }]}><Small style={{ textAlign: "center" }}>You have no trials to share yet.</Small></View>;
  return <View style={{ gap: 12 }}>{data.trials.map((trial) => <TrialCard key={trial.id} trial={trial} people={data.people} reload={load} />)}</View>;
}

function TrialCard({ trial, people, reload }: { trial: SharedTrial; people: Person[]; reload: () => Promise<void> }) {
  const [picking, setPicking] = useState(false);
  const [removing, setRemoving] = useState<Person | null>(null);
  const trialName = trial.protocol_id || trial.title || "this trial";
  return (
    <View style={s.card}>
      <View style={s.head}>
        <View style={{ flex: 1, minWidth: 0 }}>
          <Body weight="700" numberOfLines={1}>{trialName}</Body>
          {trial.protocol_id && trial.title ? <Small numberOfLines={1} style={{ marginTop: 1 }}>{trial.title}</Small> : null}
          {trial.shared_by ? <Small testID={`given-by-${trial.id}`} numberOfLines={1} color={colors.primary} style={{ marginTop: 2 }}>Shared with us by {trial.shared_by}</Small> : null}
        </View>
        <Pressable testID={`share-trial-${trial.id}`} accessibilityRole="button" accessibilityLabel={`Share ${trialName}`} onPress={() => setPicking(true)} hitSlop={6} style={s.add}>
          <UserPlus size={15} color={colors.primary} /><Small weight="700" color={colors.primary}>Share</Small>
        </Pressable>
      </View>
      {trial.shared.length ? <View style={[s.line, { marginTop: 10 }]}>{trial.shared.map((person, index) => (
        <View key={person.id} style={[s.row, index > 0 && s.line]}>
          <PersonText person={person} />
          <Pressable testID={`share-remove-${person.id}`} accessibilityRole="button" accessibilityLabel={`Stop sharing with ${nameOf(person)}`} onPress={() => setRemoving(person)} hitSlop={8}>
            <Small weight="700" color={colors.destructive}>Remove</Small>
          </Pressable>
        </View>
      ))}</View> : <Small style={{ marginTop: 8 }}>Not shared with anyone</Small>}
      {picking ? <PickSheet people={people.filter((person) => trial.people_ids.includes(person.id))} trialId={trial.id} trialName={trialName} owner={trial.shared_by} onClose={() => setPicking(false)} onDone={async () => { setPicking(false); await reload(); }} /> : null}
      {removing ? <RemoveSheet person={removing} trialId={trial.id} trialName={trialName} onClose={() => setRemoving(null)} onDone={async () => { setRemoving(null); await reload(); }} /> : null}
    </View>
  );
}

function PersonText({ person }: { person: Person }) {
  return (
    <>
      <View style={s.avatar}><Small weight="700" color={colors.primary}>{initials(person)}</Small></View>
      <View style={{ flex: 1, minWidth: 0 }}>
        <Body weight="600" numberOfLines={1}>{nameOf(person)}</Body>
        <Small numberOfLines={1} style={{ marginTop: 1 }}>{[ROLE[person.role], person.designation].filter(Boolean).join(" · ")}</Small>
      </View>
    </>
  );
}

function Sheet({ title, busy, onClose, children }: { title: string; busy: boolean; onClose: () => void; children: React.ReactNode }) {
  const close = busy ? undefined : onClose;
  return (
    <Modal visible transparent animationType="slide" onRequestClose={close}>
      <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : "height"} style={s.overlay}>
        <Pressable accessibilityLabel="Close" style={StyleSheet.absoluteFill} onPress={close} />
        <View style={s.sheet}>
          <View style={s.sheetHead}>
            <Body weight="700" style={s.sheetTitle}>{title}</Body>
            <Pressable accessibilityRole="button" accessibilityLabel="Close" onPress={close} hitSlop={8} style={s.close}><X size={19} color={colors.mutedFg} /></Pressable>
          </View>
          {children}
        </View>
      </KeyboardAvoidingView>
    </Modal>
  );
}

const ErrorLine = ({ text }: { text: string }) => text ? (
  <View testID="share-error" style={s.error}><AlertTriangle size={16} color={colors.destructive} /><Small color={colors.destructive} style={{ flex: 1 }}>{text}</Small></View>
) : null;

type SheetProps = { trialId: string; trialName: string; onClose: () => void; onDone: () => Promise<void> };

function PickSheet({ people, trialId, trialName, owner, onClose, onDone }: SheetProps & { people: Person[]; owner?: string }) {
  const [picked, setPicked] = useState<string[]>([]);
  const [role, setRole] = useState<Role>("all");
  const [search, setSearch] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const shown = useMemo(() => people.filter((person) => (role === "all" || person.role === role)
    && nameOf(person).toLowerCase().includes(search.trim().toLowerCase())), [people, role, search]);

  const toggle = (id: string) => setPicked((current) => current.includes(id) ? current.filter((item) => item !== id) : [...current, id]);
  const share = async () => {
    if (!picked.length || busy) return;
    setBusy(true); setError("");
    try {
      await api.post(`/trials/${trialId}/shares`, { user_ids: picked });
      await onDone();
    } catch (shareError) {
      setError(errorText(shareError, "Couldn’t share. Check your internet and try again."));
      setBusy(false);
    }
  };

  return (
    <Sheet title={`Share ${trialName}`} busy={busy} onClose={onClose}>
      <Small style={s.explain}>Only the people you pick can open it. They can view the trial, but can’t edit it or add patients.{owner ? ` They don’t see the patients of ${owner}.` : ""}</Small>
      <View style={s.search}>
        <Search size={17} color={colors.mutedFg} />
        <TextInput testID="share-search" value={search} onChangeText={setSearch} placeholder="Search by name" placeholderTextColor={colors.mutedFg} style={s.searchInput} />
      </View>
      <View style={s.filters}>
        {ROLES.map(({ key, label }) => (
          <Pressable key={key} testID={`share-role-${key}`} accessibilityRole="button" accessibilityState={{ selected: role === key }} onPress={() => setRole(key)} style={[s.filter, role === key && s.filterOn]}>
            <Small weight="700" color={role === key ? colors.primaryFg : colors.mutedFg}>{label}</Small>
          </Pressable>
        ))}
      </View>
      <ScrollView keyboardShouldPersistTaps="handled" style={s.list}>
        {shown.length ? shown.map((person, index) => {
          const on = picked.includes(person.id);
          return (
            <Pressable key={person.id} testID={`share-person-${person.id}`} accessibilityRole="checkbox" accessibilityState={{ checked: on }} disabled={busy} onPress={() => toggle(person.id)} style={[s.row, index > 0 && s.line]}>
              <PersonText person={person} />
              <View style={[s.tick, on && s.tickOn]}>{on ? <Check size={15} color={colors.white} strokeWidth={3} /> : null}</View>
            </Pressable>
          );
        }) : <Small style={{ paddingVertical: 24, textAlign: "center" }}>{people.length ? "No one matches." : "Everyone in your organization can already open this trial."}</Small>}
      </ScrollView>
      <ErrorLine text={error} />
      <Pressable testID="share-confirm" accessibilityRole="button" disabled={!picked.length || busy} onPress={() => void share()} style={[s.button, s.main, { marginTop: spacing.md }, !picked.length && s.off]}>
        {busy ? <ActivityIndicator color={colors.white} /> : <Body weight="600" color={picked.length ? colors.white : colors.mutedFg}>{picked.length ? `Share with ${picked.length} ${picked.length === 1 ? "person" : "people"}` : "Pick at least one person"}</Body>}
      </Pressable>
    </Sheet>
  );
}

function RemoveSheet({ person, trialId, trialName, onClose, onDone }: SheetProps & { person: Person }) {
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const remove = async () => {
    if (busy) return;
    setBusy(true); setError("");
    try {
      await api.delete(`/trials/${trialId}/shares/${person.id}`);
      await onDone();
    } catch (removeError) {
      setError(errorText(removeError, "Couldn’t remove. Check your internet and try again."));
      setBusy(false);
    }
  };
  return (
    <Sheet title={`Stop sharing with ${nameOf(person)}?`} busy={busy} onClose={onClose}>
      <Small style={s.explain}>{trialName} will no longer be shared with them. You can share it again any time.</Small>
      <ErrorLine text={error} />
      <View style={s.actions}>
        <Pressable accessibilityRole="button" disabled={busy} onPress={onClose} style={[s.button, { flex: 1 }]}><Body weight="600">Go back</Body></Pressable>
        <Pressable testID="share-remove-confirm" accessibilityRole="button" disabled={busy} onPress={() => void remove()} style={[s.button, s.danger, { flex: 1.3 }]}>
          {busy ? <ActivityIndicator color={colors.white} /> : <Body weight="600" color={colors.white}>Yes, remove</Body>}
        </Pressable>
      </View>
    </Sheet>
  );
}

const s = StyleSheet.create({
  card: { backgroundColor: colors.card, borderRadius: 18, borderWidth: 1, borderColor: colors.border, paddingHorizontal: 14, paddingVertical: 12 },
  head: { flexDirection: "row", alignItems: "center", gap: 8, minHeight: 36 },
  add: { flexDirection: "row", alignItems: "center", gap: 6, paddingHorizontal: 12, paddingVertical: 8, borderRadius: radii.pill, backgroundColor: colors.secondary },
  row: { flexDirection: "row", alignItems: "center", gap: 12, minHeight: 64, paddingVertical: 9 },
  line: { borderTopWidth: 1, borderTopColor: colors.border },
  avatar: { width: 42, height: 42, borderRadius: 21, alignItems: "center", justifyContent: "center", backgroundColor: colors.secondary },
  overlay: { flex: 1, justifyContent: "flex-end", backgroundColor: "rgba(15,27,45,0.5)" },
  sheet: { maxHeight: "88%", padding: spacing.md, paddingBottom: spacing.xl, borderTopLeftRadius: 26, borderTopRightRadius: 26, backgroundColor: colors.background },
  sheetHead: { flexDirection: "row", alignItems: "center", gap: 10, marginBottom: 8 },
  sheetTitle: { flex: 1, fontSize: 19, fontFamily: fonts.bold },
  close: { width: 38, height: 38, borderRadius: 19, alignItems: "center", justifyContent: "center", backgroundColor: colors.surface },
  explain: { fontSize: 14, lineHeight: 21, marginBottom: 12 },
  search: { flexDirection: "row", alignItems: "center", gap: 8, minHeight: 48, paddingHorizontal: 14, borderRadius: 14, borderWidth: 1, borderColor: colors.input, backgroundColor: colors.card },
  searchInput: { flex: 1, paddingVertical: 10, color: colors.foreground, fontFamily: fonts.regular, fontSize: 15 },
  filters: { flexDirection: "row", gap: 8, marginVertical: 12 },
  filter: { paddingHorizontal: 16, paddingVertical: 9, borderWidth: 1, borderColor: colors.border, borderRadius: radii.pill, backgroundColor: colors.card },
  filterOn: { backgroundColor: colors.primary, borderColor: colors.primary },
  list: { flexGrow: 0, paddingHorizontal: 14, borderRadius: 18, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card },
  tick: { width: 26, height: 26, borderRadius: 8, borderWidth: 1.5, borderColor: colors.input, alignItems: "center", justifyContent: "center", backgroundColor: colors.card },
  tickOn: { backgroundColor: colors.primary, borderColor: colors.primary },
  actions: { flexDirection: "row", gap: 10, marginTop: 4 },
  button: { minHeight: 50, alignItems: "center", justifyContent: "center", borderRadius: radii.pill, borderWidth: 1, borderColor: colors.input, backgroundColor: colors.card },
  main: { backgroundColor: colors.primaryDeep, borderColor: colors.primaryDeep },
  danger: { backgroundColor: colors.destructive, borderColor: colors.destructive },
  off: { backgroundColor: colors.border, borderColor: colors.border },
  error: { flexDirection: "row", alignItems: "center", gap: 8, marginTop: 12, padding: 12, borderRadius: 14, backgroundColor: colors.destructive + "12" },
});
