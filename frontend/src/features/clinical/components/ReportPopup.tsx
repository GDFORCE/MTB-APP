// The report options as a floating card over the blurred Reports page: which trials, which dates, then make the file.
import React, { useEffect, useState } from "react";
import { ActivityIndicator, BackHandler, Pressable, ScrollView, StyleSheet, Text, View } from "react-native";
import { BlurView } from "expo-blur";
import { AlertTriangle, CalendarDays, Check, ChevronLeft, ChevronRight, X } from "lucide-react-native";
import { Body, Small } from "@/src/components/ui";
import { monthDays } from "@/src/features/brief/visitUpdate";
import { KEPT, WhatFor } from "@/src/features/downloads/WhatFor";
import { said, sent, type Why } from "@/src/features/downloads/why";
import { colors, fonts } from "@/src/theme/tokens";

export type ReportTrial = { id: string; label: string };
export type ReportPatient = { id: string; label: string; trial_id: string; trial: string };
export type ReportChoice = { trialIds: string[]; hospitals: string[]; patients: string[]; from: string; to: string; why?: Why; format: "pdf" | "xlsx" };
const MONTHS = ["January", "February", "March", "April", "May", "June", "July", "August", "September", "October", "November", "December"];
const short = (iso: string) => `${+iso.slice(8)} ${MONTHS[+iso.slice(5, 7) - 1].slice(0, 3)} ${iso.slice(0, 4)}`;

export function ReportPopup({ title, datesLabel, format, trials, hospitals = [], ofPatients = false, patients, trialsFailed, onRetryTrials, today, busy, error, onClose, onGenerate }: {
  /** An SMO's hospitals; with fewer than two nothing is asked. */
  hospitals?: string[]; title: string; /** "" = this report has no dates to choose. */ datesLabel: string;
  /** A file with patients in it: it asks what it is for. */ ofPatients?: boolean;
  /** The patients to choose from; without them nothing is asked. */ patients?: ReportPatient[]; trialsFailed: boolean; onRetryTrials: () => void; format: "pdf" | "xlsx"; trials: ReportTrial[]; today: string; busy: boolean; error?: string;
  onClose: () => void; onGenerate: (choice: ReportChoice) => void;
}) {
  const [picked, setPicked] = useState<string[]>([]);       // none = all trials
  const [at, setAt] = useState<string[]>([]);               // none = all hospitals
  const [people, setPeople] = useState<string[]>([]);       // none = all patients
  const [why, setWhy] = useState<Why | null>(null);
  const [dates, setDates] = useState({ from: "", to: "" });
  const [open, setOpen] = useState<"from" | "to" | null>(null);
  const [month, setMonth] = useState({ y: +today.slice(0, 4), m: +today.slice(5, 7) - 1 });
  // Drawn inside the page, not in a Modal: Android can only blur what is in the same window. So Back is handled here.
  useEffect(() => {
    const back = BackHandler.addEventListener("hardwareBackPress", () => { if (!busy) onClose(); return true; });
    return () => back.remove();
  }, [busy, onClose]);
  const move = (by: number) => setMonth(({ y, m }) => { const d = new Date(Date.UTC(y, m + by, 1)); return { y: d.getUTCFullYear(), m: d.getUTCMonth() }; });
  const show = (side: "from" | "to") => {
    const at = dates[side] || (side === "to" ? dates.from : dates.to) || today;
    setMonth({ y: +at.slice(0, 4), m: +at.slice(5, 7) - 1 });
    setOpen(open === side ? null : side);
  };
  const generate = (form: "pdf" | "xlsx") => onGenerate({ trialIds: picked, hospitals: at, from: dates.from, to: dates.to, format: form,
    // A patient of a trial that is not chosen any more is not meant.
    patients: people.filter((id) => !picked.length || picked.includes(patients?.find((p) => p.id === id)?.trial_id ?? "")), ...(said(why) ? { why: sent(why) } : {}) });
  const row = (key: string, label: string, on: boolean, press: () => void, first = false) => (
    <Pressable key={key} testID={`report-trial-${key}`} accessibilityRole="checkbox" accessibilityState={{ checked: on }} disabled={busy} onPress={press} style={[s.row, !first && s.line]}>
      <Body weight="600" numberOfLines={1} style={{ flex: 1 }}>{label}</Body>
      <View style={[s.tick, on && s.tickOn]}>{on ? <Check size={14} color={colors.white} strokeWidth={3} /> : null}</View>
    </Pressable>
  );
  return (
    <View style={[StyleSheet.absoluteFill, s.layer]} accessibilityViewIsModal>
      <BlurView intensity={35} tint="dark" experimentalBlurMethod="dimezisBlurView" style={StyleSheet.absoluteFill} />
      <Pressable testID="report-popup-backdrop" accessibilityLabel="Close" style={StyleSheet.absoluteFill} onPress={busy ? undefined : onClose} />
      <View testID="report-popup" style={s.card}>
        <View style={s.head}>
          <Body weight="700" style={s.title}>{title}</Body>
          <Pressable testID="report-popup-close" accessibilityRole="button" accessibilityLabel="Close" disabled={busy} hitSlop={8} onPress={onClose} style={s.close}><X size={18} color={colors.mutedFg} /></Pressable>
        </View>
        <ScrollView style={{ flexGrow: 0, flexShrink: 1 }} keyboardShouldPersistTaps="handled">
          <Small weight="700" style={s.label}>Trials</Small>
          {/* While a date is picked the list folds to one line, so the whole month fits. */}
          {open ? (
            <Pressable testID="report-trials-folded" accessibilityRole="button" onPress={() => setOpen(null)} style={[s.folded, s.between]}>
              <Body weight="600" numberOfLines={1} style={{ flex: 1 }}>{picked.length ? trials.filter((trial) => picked.includes(trial.id)).map((trial) => trial.label).join(", ") : "All trials"}</Body>
              <Small weight="700" color={colors.primary}>Change</Small>
            </Pressable>
          ) : (
            <ScrollView nestedScrollEnabled style={s.list}>
              {row("all", "All trials", !picked.length, () => setPicked([]), true)}
              {trials.map((trial) => row(trial.id, trial.label, picked.includes(trial.id),
                () => setPicked((now) => now.includes(trial.id) ? now.filter((id) => id !== trial.id) : [...now, trial.id])))}
            </ScrollView>
          )}
          {trialsFailed ? (
            <Pressable testID="report-trials-retry" accessibilityRole="button" onPress={onRetryTrials} hitSlop={6} style={{ marginTop: 8 }}>
              <Small color={colors.destructive}>Couldn’t load your trials. <Small weight="700" color={colors.primary}>Try again</Small></Small>
            </Pressable>
          ) : null}
          {hospitals.length > 1 && !open ? <>
            <Small weight="700" style={[s.label, { marginTop: 16 }]}>Hospitals</Small>
            <ScrollView nestedScrollEnabled style={s.list}>
              {row("all-hospitals", "All hospitals", !at.length, () => setAt([]), true)}
              {hospitals.map((h) => row(h, h, at.includes(h), () => setAt((now) => now.includes(h) ? now.filter((x) => x !== h) : [...now, h])))}
            </ScrollView>
          </> : null}
          {patients?.length && !open ? <>
            <Small weight="700" style={[s.label, { marginTop: 16 }]}>Patients</Small>
            <ScrollView nestedScrollEnabled style={s.list}>
              {row("all-patients", "All patients", !people.length, () => setPeople([]), true)}
              {patients.filter((p) => !picked.length || picked.includes(p.trial_id)).map((p) => row(p.id, `${p.label} · ${p.trial}`, people.includes(p.id),
                () => setPeople((now) => now.includes(p.id) ? now.filter((x) => x !== p.id) : [...now, p.id])))}
            </ScrollView>
          </> : null}
          {datesLabel ? <><View style={[s.between, { marginTop: 16 }]}>
            <Small weight="700" style={{ color: colors.foreground }}>{datesLabel}</Small>
            {dates.from || dates.to ? <Pressable testID="report-dates-clear" hitSlop={8} onPress={() => { setDates({ from: "", to: "" }); setOpen(null); }}><Small weight="700" color={colors.primary}>Clear</Small></Pressable> : null}
          </View>
          <View style={s.dates}>
            {(["from", "to"] as const).map((side) => (
              <Pressable key={side} testID={`report-date-${side}`} accessibilityRole="button" disabled={busy} onPress={() => show(side)} style={[s.date, open === side && { borderColor: colors.primary }]}>
                <View style={{ flex: 1, minWidth: 0 }}>
                  <Small style={{ fontSize: 11 }}>{side === "from" ? "From" : "To"}</Small>
                  <Body weight="600" numberOfLines={1} style={{ fontSize: 14 }} color={dates[side] ? colors.foreground : colors.mutedFg}>{dates[side] ? short(dates[side]) : "Any date"}</Body>
                </View>
                <CalendarDays size={16} color={colors.primary} />
              </Pressable>
            ))}
          </View></> : null}
          {open ? (
            <View style={s.month}>
              <View style={s.between}>
                <Pressable accessibilityLabel="Month before" hitSlop={8} onPress={() => move(-1)} style={s.arrow}><ChevronLeft size={20} color={colors.primary} /></Pressable>
                <Body weight="700">{`${MONTHS[month.m]} ${month.y}`}</Body>
                <Pressable accessibilityLabel="Month after" hitSlop={8} onPress={() => move(1)} style={s.arrow}><ChevronRight size={20} color={colors.primary} /></Pressable>
              </View>
              <View style={s.grid}>
                {["M", "T", "W", "T", "F", "S", "S"].map((d, i) => <Text key={i} style={[s.cell, s.weekday]}>{d}</Text>)}
                {monthDays(month.y, month.m).map((iso, i) => {
                  if (!iso) return <View key={i} style={s.cell} />;
                  // The two dates can never be the wrong way round.
                  const off = open === "from" ? !!dates.to && iso > dates.to : !!dates.from && iso < dates.from;
                  const on = iso === dates[open];
                  return <Pressable key={iso} testID={`day-${iso}`} accessibilityLabel={short(iso)} disabled={off} onPress={() => { setDates({ ...dates, [open]: iso }); setOpen(null); }} style={[s.cell, s.day]}>
                    <View style={[s.dot, on && { backgroundColor: colors.primary }]}><Text style={[s.dayText, off && { color: colors.border }, on && { color: colors.white }]}>{+iso.slice(8)}</Text></View>
                  </Pressable>;
                })}
              </View>
            </View>
          ) : null}
          {ofPatients && !open ? <View style={{ marginTop: 18, gap: 10 }}>
            <WhatFor value={why} onChange={setWhy} disabled={busy} />
            <Small>{KEPT}</Small>
          </View> : null}
        </ScrollView>
        {error ? <View testID="report-popup-error" style={s.error}><AlertTriangle size={15} color={colors.destructive} /><Small color={colors.destructive} style={{ flex: 1 }}>{error}</Small></View> : null}
        {ofPatients ? <View style={s.both}>
          {(["pdf", "xlsx"] as const).map((form) => {
            const off = busy || !said(why), first = form === format;
            return <Pressable key={form} testID={`report-make-${form}`} accessibilityRole="button" accessibilityState={{ disabled: off }} disabled={off} onPress={() => generate(form)}
              style={[s.main, { flex: 1 }, !first && s.second, !said(why) && { opacity: 0.45 }]}>
              {busy && first ? <ActivityIndicator color={colors.white} /> : <Body weight="700" color={first ? colors.white : colors.primary}>{form === "pdf" ? "PDF" : "Excel"}</Body>}
            </Pressable>;
          })}
        </View> : <Pressable testID="report-generate-configured" accessibilityRole="button" disabled={busy} onPress={() => generate(format)} style={s.main}>
          {busy ? <ActivityIndicator color={colors.white} /> : <Body weight="700" color={colors.white}>{`Generate ${format === "pdf" ? "PDF" : "Excel"}`}</Body>}
        </Pressable>}
      </View>
    </View>
  );
}

const s = StyleSheet.create({
  layer: { zIndex: 20, alignItems: "center", justifyContent: "center", padding: 20 },
  card: { width: "100%", maxWidth: 420, maxHeight: "88%", padding: 18, borderRadius: 24, backgroundColor: colors.card, shadowColor: "#0F1B2D", shadowOpacity: 0.25, shadowRadius: 30, shadowOffset: { width: 0, height: 14 }, elevation: 14 },
  head: { flexDirection: "row", alignItems: "center", gap: 12, marginBottom: 14 },
  title: { flex: 1, fontSize: 19, lineHeight: 24 },
  close: { width: 36, height: 36, borderRadius: 18, backgroundColor: colors.background, alignItems: "center", justifyContent: "center" },
  label: { color: colors.foreground, marginBottom: 8 },
  list: { maxHeight: 246, borderWidth: 1, borderColor: colors.border, borderRadius: 14, paddingHorizontal: 14 },
  folded: { minHeight: 48, gap: 10, paddingHorizontal: 14, borderWidth: 1, borderColor: colors.border, borderRadius: 14 },
  row: { minHeight: 48, flexDirection: "row", alignItems: "center", gap: 12 },
  line: { borderTopWidth: 1, borderTopColor: colors.border },
  tick: { width: 22, height: 22, borderRadius: 7, borderWidth: 1.5, borderColor: colors.input, alignItems: "center", justifyContent: "center" },
  tickOn: { backgroundColor: colors.primary, borderColor: colors.primary },
  between: { flexDirection: "row", alignItems: "center", justifyContent: "space-between" },
  dates: { flexDirection: "row", gap: 10, marginTop: 8 },
  date: { flex: 1, minWidth: 0, minHeight: 54, flexDirection: "row", alignItems: "center", gap: 6, paddingHorizontal: 12, borderRadius: 14, borderWidth: 1, borderColor: colors.border },
  month: { marginTop: 10, padding: 8, borderRadius: 14, borderWidth: 1, borderColor: colors.border },
  arrow: { width: 36, height: 36, alignItems: "center", justifyContent: "center" },
  grid: { flexDirection: "row", flexWrap: "wrap" },
  cell: { width: `${100 / 7}%`, alignItems: "center", textAlign: "center" },
  weekday: { paddingVertical: 6, color: colors.mutedFg, fontFamily: fonts.medium, fontSize: 12 },
  day: { height: 40, justifyContent: "center" },
  dot: { width: 34, height: 34, borderRadius: 17, alignItems: "center", justifyContent: "center" },
  dayText: { color: colors.foreground, fontFamily: fonts.medium, fontSize: 14 },
  error: { flexDirection: "row", gap: 8, marginTop: 12, padding: 10, borderRadius: 12, backgroundColor: colors.destructive + "10" },
  both: { flexDirection: "row", gap: 10 },
  second: { backgroundColor: colors.card, borderWidth: 1, borderColor: colors.border },
  main: { minHeight: 50, marginTop: 16, borderRadius: 999, alignItems: "center", justifyContent: "center", backgroundColor: colors.primaryDeep },
});
