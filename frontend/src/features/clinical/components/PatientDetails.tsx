// "Details of 1001": the patient's own PI and CRC correct the name, birth date and phone, always with a typed reason, and
// see the stored consents (no. 270). For an invited patient it corrects the waiting invitation. The server keeps the rules
// (backend patient_details.py): a new phone of somebody who has joined works only once they confirmed it.
import React, { useCallback, useEffect, useState } from "react";
import { ActivityIndicator, Pressable, StyleSheet, Text, TextInput, View } from "react-native";
import { api } from "@/src/api/client";
import { errorText } from "@/src/api/errorText";
import { FlowButton, FlowSheet, flowStyles as f } from "@/src/features/common/FlowScreen";
import { FOCUS as G } from "@/src/features/common/focus";
import { DateField } from "@/src/features/brief/RecordViews";
import { dmyToIso, short } from "@/src/features/brief/record";
import { deviceToday } from "@/src/features/brief/recordApi";
import { isoToDmy } from "@/src/features/brief/timeline";
import { enoughWords } from "@/src/features/brief/reasons";
import { say } from "@/src/lib/messages";
import { sanitizeName } from "@/src/lib/validators";
import { fonts } from "@/src/theme/tokens";
import { ageOn, clockNow, consentNeeds, guardianNeeds, isMinor, NO_CONSENT, NOBODY, type Consent, type Guardian } from "../patientPapers";
import { ConsentFields, GuardianFields, PhoneBox } from "./PatientPapers";

type Details = {
  full_name: string; subject_id: string; dob: string; phone: string; guardian: Guardian | null; asked_phone: string; joined: boolean;
  consent: (Consent & { by_name?: string }) | null; consents: { type: string; version: string; at?: string }[]; new_code?: string | null; sms_sent?: boolean;
};
const TERMS: Record<string, string> = { ToS: "Terms of the app", Privacy: "Privacy notice of the app" };
const tenDigits = (phone: string) => phone.replace(/\D/g, "").slice(-10);

export function PatientDetails({ of, onClose, onSaved }: { of: { kind: "patients" | "invitations"; id: string }; onClose: () => void; onSaved: () => void }) {
  const path = `/${of.kind}/${of.id}`;
  const [data, setData] = useState<Details | null>(null);
  const [name, setName] = useState(""), [dob, setDob] = useState(""), [phone, setPhone] = useState("");
  const [guardian, setGuardian] = useState<Guardian | null>(null);
  const [why, setWhy] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [paper, setPaper] = useState<Consent | null>(null);      // the signed consent while it is typed
  const [earlier, setEarlier] = useState("");                    // a visit is recorded before it: asked once
  const show = useCallback((d: Details) => { setData(d); setName(d.full_name); setDob(isoToDmy(d.dob)); setPhone(tenDigits(d.asked_phone || d.phone)); setGuardian(d.guardian); setWhy(""); }, []);
  const load = useCallback(() => {
    setError("");
    api.get<Details>(`${path}/details`).then((r) => show(r.data)).catch((e) => setError(errorText(e, "Couldn't load the details. Try again.")));
  }, [path, show]);
  useEffect(load, [load]);

  const born = dmyToIso(dob) || "", today = deviceToday();
  const age = isMinor(born, today) ? ageOn(born, today) : null;
  const theirs = age !== null ? guardian ?? NOBODY : guardian;
  const changed = !!data && (name.trim() !== data.full_name || born !== data.dob || phone !== tenDigits(data.asked_phone || data.phone)
    || (theirs?.name.trim() ?? "") !== (data.guardian?.name ?? "") || (theirs?.relation ?? "") !== (data.guardian?.relation ?? ""));
  const needs = !name.trim() ? "Enter the full name" : (data?.dob || dob) && !born ? "Enter the birth date as DD/MM/YYYY"
    : (data?.phone || phone) && phone.length !== 10 ? "Enter a 10-digit phone number" : guardianNeeds(theirs, age !== null)
    ?? (changed && !enoughWords(why) ? "Write why you change it" : null);

  const save = async () => {
    setBusy(true); setError("");
    try {
      const { data: d } = await api.put<Details>(`${path}/details`, {
        full_name: name.trim(), dob: born || null, phone: phone ? `+91${phone}` : "", reason: why.trim(),
        guardian: theirs ? { name: theirs.name.trim(), relation: theirs.relation } : null,
      });
      onSaved(); onClose();
      say(d.new_code ? `Saved. The new code is ${d.new_code}.${d.sms_sent ? " We sent it by SMS." : " Give it to the patient."}`
        : d.asked_phone && d.asked_phone !== data?.asked_phone ? "Saved. The new phone number works once the patient has confirmed it in the app." : "Details saved.");
    } catch (e) { setError(errorText(e, "Couldn't save. What you typed is still here.")); setBusy(false); }
  };
  const paperISO = dmyToIso(paper?.date ?? "") || "";
  const paperNeeds = paper ? consentNeeds(paper, paperISO, { day: today, time: clockNow() }) ?? (data?.consent && !enoughWords(why) ? "Write why you change it" : null) : null;
  const savePaper = async (anyway = false) => {
    if (!paper) return;
    setBusy(true); setError("");
    try {
      show((await api.put<Details>(`${path}/consent`, { ...paper, date: paperISO, version: paper.version.trim(), reason: why.trim(), anyway })).data);
      setPaper(null); setEarlier(""); onSaved();
    } catch (e: any) {
      const detail = e?.response?.data?.detail;
      if (detail?.earlier_visit) setEarlier(detail.message); else setError(errorText(e, "Couldn't save. What you typed is still here."));
    } finally { setBusy(false); }
  };

  const reason = <View style={s.field}>
    <Text style={f.label}>Reason</Text>
    <TextInput testID="details-reason" value={why} onChangeText={setWhy} placeholder="A few words, without the patient's name" placeholderTextColor={G.muted} maxLength={1000} style={f.input} />
  </View>;
  const c = data?.consent;
  return <FlowSheet visible title={paper ? "Signed consent" : `Details${data?.subject_id ? ` of ${data.subject_id}` : ""}`}
    onClose={() => { if (busy) return; if (paper) { setPaper(null); setEarlier(""); setError(""); setWhy(""); } else onClose(); }}>
    {!data && !error && <ActivityIndicator color={G.accent} style={{ marginVertical: 24 }} />}
    {!data && !!error && <FlowButton label="Try again" variant="secondary" onPress={load} />}
    {!!data && paper && <>
      <ConsentFields value={paper} onChange={(next) => { setPaper(next); setEarlier(""); }} />
      {!!c && reason}
      {!!earlier && <Text testID="consent-earlier" style={f.error}>{earlier}</Text>}
      {!!paperNeeds && <Text style={f.hint}>{paperNeeds}</Text>}
      <FlowButton testID="consent-save" label={earlier ? "The day is right, save it" : "Save"} loading={busy} disabled={!!paperNeeds || busy} onPress={() => void savePaper(!!earlier)} />
    </>}
    {!!data && !paper && <>
      <View style={s.field}><Text style={f.label}>Full name</Text>
        <TextInput testID="details-name" value={name} onChangeText={(v) => setName(sanitizeName(v))} autoCapitalize="words" style={f.input} /></View>
      <DateField testID="details-dob" label="Birth date" value={dob} onChange={setDob} />
      <View style={s.field}><Text style={f.label}>{theirs ? `Phone of ${theirs.name.trim() || "the parent or guardian"}` : "Phone"}</Text>
        <PhoneBox testID="details-phone" value={phone} onChange={setPhone} />
        {!!data.asked_phone && <Text testID="details-asked" style={f.hint}>{`Waiting for the patient to confirm this number. Until then ${data.phone} works.`}</Text>}
        {data.joined && !data.asked_phone && <Text style={f.hint}>They sign in with this number. A new one works once they have confirmed it with a code.</Text>}</View>
      {!!born && <GuardianFields age={age} value={theirs} onChange={setGuardian} />}
      {changed && reason}
      {data.joined && <View style={s.field}>
        <Text style={s.small}>CONSENTS</Text>
        <View style={s.box}>
          <View style={s.line}>
            <Text testID="details-consent" style={s.text}>{c ? `Study consent ${c.version} · ${short(c.date)}, ${c.time}${c.video ? " · video needed" : ""}` : "Study consent: not entered"}</Text>
            <Pressable testID="details-consent-change" accessibilityRole="button" hitSlop={10} onPress={() => { setWhy(""); setError(""); setPaper(c ? { date: isoToDmy(c.date), time: c.time, version: c.version, video: c.video } : NO_CONSENT); }}>
              <Text style={s.link}>{c ? "Change" : "Enter"}</Text></Pressable>
          </View>
          {data.consents.map((x, i) => <Text key={i} style={s.text}>{`${TERMS[x.type] ?? x.type} ${x.version}${x.at ? ` · ${short(x.at.slice(0, 10))}` : ""}`}</Text>)}
        </View>
      </View>}
      {changed && !!needs && <Text style={f.hint}>{needs}</Text>}
      <FlowButton testID="details-save" label="Save" loading={busy} disabled={!changed || !!needs || busy} onPress={() => void save()} />
    </>}
    {!!error && <Text testID="details-error" style={f.error}>{error}</Text>}
  </FlowSheet>;
}

const s = StyleSheet.create({
  field: { gap: 6 },
  small: { color: G.muted, fontFamily: fonts.semibold, fontSize: 12, letterSpacing: 1.2 },
  box: { gap: 6, padding: 14, borderRadius: 12, borderWidth: 1, borderColor: G.line },
  line: { flexDirection: "row", alignItems: "flex-start", gap: 10 },
  text: { flex: 1, color: G.ink, fontFamily: fonts.regular, fontSize: 14, lineHeight: 20 },
  link: { color: G.accent, fontFamily: fonts.semibold, fontSize: 14, lineHeight: 20 },
});
