// A blinded trial (no. 253): mark it, name who is unblinded, and (for them only) enter and see the treatment groups.
import React, { useCallback, useEffect, useState } from "react";
import { ActivityIndicator, Pressable, StyleSheet, Text, TextInput, View } from "react-native";
import { Modal } from "@/src/components/Modal";
import { useLocalSearchParams, useRouter } from "expo-router";
import { Check, EyeOff } from "lucide-react-native";
import { fonts } from "@/src/theme/tokens";
import { BlurCard } from "@/src/components/BlurCard";
import { errorText } from "@/src/api/errorText";
import { useReconnect } from "@/src/hooks/use-reconnect";
import { FlowButton, FlowScreen, FlowSheet, flowStyles as f } from "@/src/features/common/FlowScreen";
import { FOCUS as G } from "@/src/features/common/focus";
import { Chip } from "@/src/features/common/forms";
import { DateField } from "@/src/features/brief/RecordViews";
import { dmyToIso, short } from "@/src/features/brief/record";
import { deviceToday } from "@/src/features/brief/recordApi";
import { enoughWords } from "@/src/features/brief/reasons";
import { isoToDmy } from "@/src/features/brief/timeline";
import { getBlinding, getGroups, saveGroup, setBlinding, setUnblinded, type Blinding, type GroupQuestion, type PatientGroup } from "@/src/features/blinding/api";
import { say } from "@/src/lib/messages";

const ROLE: Record<string, string> = { pi: "PI", crc: "Coordinator", site: "Site staff", smo: "SMO staff", sponsor: "Sponsor", cro: "CRO" };
const FAILED = "This could not be saved. Please try again.";

function Tick({ on, title, text, onPress, testID }: { on: boolean; title: string; text?: string; onPress: () => void; testID: string }) {
  return <Pressable testID={testID} accessibilityRole="checkbox" accessibilityState={{ checked: on }} aria-checked={on} onPress={onPress} style={s.tickRow}>
    <View style={[s.box, on && s.boxOn]}>{on && <Check size={15} color="#FFFFFF" />}</View>
    <View style={{ flex: 1, minWidth: 0 }}><Text style={s.name}>{title}</Text>{!!text && <Text style={f.hint}>{text}</Text>}</View>
  </Pressable>;
}

export default function BlindingScreen() {
  const router = useRouter();
  const id = String(useLocalSearchParams<{ id: string }>().id);
  const [got, setGot] = useState<Blinding | null>(null);
  const [groups, setGroups] = useState<{ questions: GroupQuestion[]; patients: PatientGroup[] } | null>(null);
  const [picked, setPicked] = useState<string[]>([]);
  const [people, setPeople] = useState<string[]>([]);
  const [error, setError] = useState("");
  const [failed, setFailed] = useState("");
  const [busy, setBusy] = useState("");
  const [ending, setEnding] = useState<string | null>(null);        // the reason being typed
  const [open, setOpen] = useState<PatientGroup | null>(null);

  const load = useCallback(async () => {
    setError("");
    try {
      const now = await getBlinding(id);
      const list = now.unblinded ? await getGroups(id) : null;
      setGot(now); setGroups(list);
      setPicked((now.questions ?? []).filter((q) => q.picked).map((q) => q.id));
      setPeople((now.people ?? []).filter((p) => p.unblinded).map((p) => p.id));
    } catch (e: any) { setError(errorText(e, "Couldn't load this page.")); }
  }, [id]);
  useEffect(() => { void load(); }, [load]);
  useReconnect(load);

  const save = async (what: string, send: () => Promise<void>, done: string) => {
    if (busy) return false;
    setBusy(what); setFailed("");
    try { await send(); say(done); await load(); return true; }
    catch (e: any) { setFailed(errorText(e, FAILED)); return false; }
    finally { setBusy(""); }
  };
  const flip = (list: string[], one: string) => (list.includes(one) ? list.filter((x) => x !== one) : [...list, one]);

  const questions = got?.questions ?? [], staff = got?.people ?? [];
  const shows = [...new Set(questions.filter((q) => picked.includes(q.id)).flatMap((q) => q.shows))];
  const otherQuestions = questions.some((q) => q.picked !== picked.includes(q.id));
  const otherPeople = staff.some((p) => p.unblinded !== people.includes(p.id));

  return <FlowScreen title="Blinded trial" onBack={() => router.back()} heading={!got ? "Blinded trial" : got.blinded ? "This trial is blinded" : "This trial is not blinded"}
    sub={got?.blinded ? "Only unblinded people see the treatment group." : got ? "Everybody who treats a patient sees the treatment group." : undefined}>
    {!got && !error && <ActivityIndicator color={G.accent} style={{ marginTop: 32 }} />}
    {!!error && <View style={{ marginTop: 16, gap: 12 }}><Text style={f.error}>{error}</Text>{!got && <FlowButton label="Try again" variant="secondary" onPress={() => void load()} />}</View>}
    {!!failed && !open && ending === null && <Text style={[f.error, { marginTop: 12 }]} testID="blinding-failed">{failed}</Text>}

    {!!groups && <View style={s.part} testID="groups">
      <Text style={s.title}>Treatment groups</Text>
      <Text style={f.hint}>You are unblinded. Do not tell the people who treat these patients.</Text>
      {groups.patients.map((p) => {
        const given = groups.questions.map((q) => p.answers[q.id]).filter(Boolean);
        return <Pressable key={p.id} accessibilityRole="button" testID={`group-${p.subject}`} style={s.patient} onPress={() => { setFailed(""); setOpen(p); }}>
          <View style={{ flex: 1, minWidth: 0 }}><Text style={s.name}>{p.subject}</Text>
            <Text style={f.hint}>{given.length ? [p.date ? `Since ${short(p.date)}` : "", p.by ? `entered by ${p.by}` : ""].filter(Boolean).join(" · ") : "Not entered yet"}</Text></View>
          <Text style={[s.value, !given.length && { color: G.accent }]}>{given.join(" · ") || "Enter"}</Text>
        </Pressable>;
      })}
      {!groups.patients.length && <Text style={[f.hint, { marginTop: 8 }]}>No patients yet.</Text>}
    </View>}

    {!!got?.canName && <View style={s.part} testID="unblinded-people">
      <Text style={s.title}>Who is unblinded?</Text>
      <Text style={f.hint}>They enter and see the groups. Everybody else does not.</Text>
      {staff.map((p) => <Tick key={p.id} testID={`unblinded-${p.id}`} on={people.includes(p.id)} title={p.name} text={ROLE[p.role] ?? ""} onPress={() => setPeople((x) => flip(x, p.id))} />)}
      <FlowButton testID="save-people" label="Save" disabled={!otherPeople || !!busy} loading={busy === "people"} onPress={() => void save("people", () => setUnblinded(id, people), "Saved.")} />
    </View>}

    {!!got?.canMark && !got.possible && <Text style={[f.hint, { marginTop: 18 }]}>This trial has no visit schedule from its protocol, so it cannot be marked as blinded.</Text>}
    {!!got?.canMark && got.possible && <View style={s.part} testID="mark">
      <Text style={s.title}>Which answer is the treatment group?</Text>
      <Text style={f.hint}>{questions.length ? "Tick every question that shows it." : "The schedule has no question for it. The group is then entered only for the record."}</Text>
      {questions.map((q) => <Tick key={q.id} testID={`question-${q.id}`} on={picked.includes(q.id)} title={q.name} text={q.choices.join(", ")} onPress={() => setPicked((x) => flip(x, q.id))} />)}
      {shows.length > 0 && <View style={s.warn} testID="cannot-hide"><Text style={s.warnTitle}>This cannot be hidden</Text>{shows.map((x) => <Text key={x} style={s.warnText}>{x}</Text>)}</View>}
      {!got.blinded ? <FlowButton testID="mark-blinded" label="Mark as blinded" disabled={!!busy} loading={busy === "mark"} onPress={() => void save("mark", () => setBlinding(id, { blinded: true, questions: picked }), "The trial is blinded now.")} />
        : <>
          <FlowButton testID="save-questions" label="Save" disabled={!otherQuestions || !!busy} loading={busy === "mark"} onPress={() => void save("mark", () => setBlinding(id, { blinded: true, questions: picked }), "Saved.")} />
          <Pressable accessibilityRole="button" testID="end-blinding" hitSlop={8} style={{ paddingVertical: 12, alignSelf: "center" }} onPress={() => { setFailed(""); setEnding(""); }}><Text style={s.end}>End the blinding</Text></Pressable>
        </>}
    </View>}
    {!!got && !got.canMark && !got.canName && !got.unblinded && <Text style={[f.hint, { marginTop: 18 }]}>There is nothing for you to do here.</Text>}

    {ending !== null && <Modal visible transparent animationType="fade" onRequestClose={() => setEnding(null)}>
      <BlurCard testID="end-card" icon={EyeOff} tone="#B42318" title="End the blinding?" message="Everybody who treats a patient will see the treatment group at once." busy={!!busy} error={failed} onBack={() => setEnding(null)}
        actions={[{ label: busy ? "Saving…" : "End the blinding", tone: "#B42318", disabled: !enoughWords(ending), go: () => void save("end", () => setBlinding(id, { blinded: false, reason: ending.trim() }), "The blinding has ended.").then((ok) => { if (ok) setEnding(null); }) },
          { label: "Cancel", go: () => setEnding(null) }]}>
        <TextInput testID="end-reason" value={ending} onChangeText={setEnding} multiline maxLength={1000} accessibilityLabel="Why does it end?" placeholder="Why does it end?" placeholderTextColor={G.muted} style={[s.input, { marginTop: 12 }]} />
      </BlurCard>
    </Modal>}
    {!!open && !!groups && <GroupSheet key={open.id} patient={open} questions={groups.questions} busy={busy === "group"} error={failed} onClose={() => setOpen(null)}
      onSave={(body) => void save("group", () => saveGroup(open.id, body), "Saved.").then((ok) => { if (ok) setOpen(null); })} />}
  </FlowScreen>;
}

function GroupSheet({ patient, questions, busy, error, onClose, onSave }: {
  patient: PatientGroup; questions: GroupQuestion[]; busy: boolean; error: string; onClose: () => void;
  onSave: (body: { answers: Record<string, string>; date: string; reason?: string }) => void;
}) {
  const [answers, setAnswers] = useState(patient.answers);
  const [day, setDay] = useState(isoToDmy(patient.date ?? deviceToday()));
  const [reason, setReason] = useState("");
  const known = Object.keys(patient.answers).length > 0;
  const iso = dmyToIso(day);
  const changed = iso !== patient.date || questions.some((q) => (answers[q.id] ?? "") !== (patient.answers[q.id] ?? ""));
  const ready = !!iso && iso <= deviceToday() && questions.every((q) => !!(answers[q.id] ?? "").trim()) && changed && (!known || enoughWords(reason));
  return <FlowSheet visible title={`Patient ${patient.subject}`} onClose={onClose}>
    <View style={{ gap: 14, paddingBottom: 8 }} testID="group-sheet">
      {questions.map((q) => <View key={q.id} style={{ gap: 8 }}>
        <Text style={s.name}>{q.name}</Text>
        {q.choices.length ? <View style={{ flexDirection: "row", flexWrap: "wrap", gap: 8 }}>
          {q.choices.map((c) => <Chip key={c} testID={`pick-${c}`} label={c} on={answers[q.id] === c} onPress={() => setAnswers((a) => ({ ...a, [q.id]: c }))} />)}</View>
          : <TextInput value={answers[q.id] ?? ""} onChangeText={(v) => setAnswers((a) => ({ ...a, [q.id]: v }))} maxLength={200} accessibilityLabel={q.name} style={[s.input, { minHeight: 48 }]} />}
      </View>)}
      <DateField label="Since when?" value={day} onChange={setDay} testID="group-day" />
      {known && changed && <TextInput testID="group-change-reason" value={reason} onChangeText={setReason} multiline maxLength={1000} accessibilityLabel="Why is it changed?" placeholder="Why is it changed?" placeholderTextColor={G.muted} style={s.input} />}
      {patient.changes.map((c, i) => <Text key={i} style={f.hint}>{`Was ${c.from}. Changed by ${c.name} on ${short(String(c.at).slice(0, 10))}: ${c.reason}`}</Text>)}
      {!!error && <Text style={f.error}>{error}</Text>}
      <FlowButton testID="save-group" label="Save" disabled={!ready} loading={busy} onPress={() => onSave({ answers, date: iso!, reason: reason.trim() || undefined })} />
    </View>
  </FlowSheet>;
}

const s = StyleSheet.create({
  part: { marginTop: 22, gap: 8 },
  title: { color: G.ink, fontFamily: fonts.semibold, fontSize: 17 },
  name: { color: G.ink, fontFamily: fonts.semibold, fontSize: 15, lineHeight: 21 },
  value: { flexShrink: 1, maxWidth: "55%", textAlign: "right", color: G.ink, fontFamily: fonts.semibold, fontSize: 14 },
  patient: { flexDirection: "row", alignItems: "center", gap: 12, minHeight: 56, paddingVertical: 10, borderBottomWidth: 1, borderBottomColor: G.softLine },
  tickRow: { flexDirection: "row", alignItems: "center", gap: 12, minHeight: 48, paddingVertical: 8, borderBottomWidth: 1, borderBottomColor: G.softLine },
  box: { width: 24, height: 24, borderRadius: 7, borderWidth: 1.5, borderColor: G.line, alignItems: "center", justifyContent: "center", backgroundColor: "#FFFFFF" },
  boxOn: { backgroundColor: G.accent, borderColor: G.accent },
  warn: { gap: 4, padding: 14, borderRadius: 12, backgroundColor: "#FDF4DC" },
  warnTitle: { color: "#7A5200", fontFamily: fonts.semibold, fontSize: 14 },
  warnText: { color: "#7A5200", fontFamily: fonts.regular, fontSize: 14, lineHeight: 20 },
  end: { color: "#B42318", fontFamily: fonts.semibold, fontSize: 14 },
  input: { alignSelf: "stretch", minHeight: 76, padding: 12, borderRadius: 12, borderWidth: 1, borderColor: G.line, color: G.ink, fontFamily: fonts.regular, fontSize: 15, textAlignVertical: "top" },
});
