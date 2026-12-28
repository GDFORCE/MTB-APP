// Add Site -> Upload File (owner, 2026-12-25): any file, read by the server (site_files.py), shown site by site to be
// checked and corrected, and saved only when the person presses Save. Reading a file saves nothing.
import React, { useEffect, useRef, useState } from "react";
import { ActivityIndicator, FlatList, Platform, Pressable, ScrollView, StyleSheet, Text, TextInput, View } from "react-native";
import * as DocumentPicker from "expo-document-picker";
import { AlertTriangle, Check, ChevronDown, ChevronUp, FileText, Sparkles, Trash2, UploadCloud } from "lucide-react-native";
import { api } from "@/src/api/client";
import type { PickedAsset } from "@/src/lib/upload";
import { indianMobileDigits, sanitizeAddress, sanitizeDesignation, sanitizeDigits, sanitizeName, sanitizeOrgName } from "@/src/lib/validators";
import { colors, fonts } from "@/src/theme/tokens";
import { alreadyThere, changeSite, confirmSite, FIELD_WORDS, otherHospital, piKey, saveLabel, siteProblems, siteState, stateCounts, toFileSite, toSave, type FileSite, type SiteField, type SiteInTrial, type SiteState } from "./siteFile";

const said = (e: any, otherwise: string) => {
  const detail = e?.response?.data?.detail;
  return typeof detail === "string" ? detail : otherwise;
};
const siteWords = (n: number) => `${n} site${n === 1 ? "" : "s"}`;
const SAVE_AT_ONCE = 25;          // sites in one request
const ASK_EVERY = 3000;
const LOST_AFTER = 40;            // failed questions in a row: about two minutes without internet

export function SiteFileUpload({ trialId, trialPicker, protocolId, inTrial, onUnsaved, onSaving, onSaved, onDone }: {
  trialId: string; trialPicker: React.ReactNode; protocolId?: string; inTrial: SiteInTrial[];
  /** True while sites are on screen that are not saved yet, or being saved. */
  onUnsaved: (unsaved: boolean) => void;
  /** True while they are being saved: the sheet stays open until every site is done. */
  onSaving: (saving: boolean) => void; onSaved: () => void; onDone: () => void;
}) {
  const [asset, setAsset] = useState<PickedAsset | null>(null);
  const [sites, setSites] = useState<FileSite[] | null>(null);
  const [scan, setScan] = useState(false);
  const [open, setOpen] = useState("");
  const [saved, setSaved] = useState<string[]>([]);
  const [busy, setBusy] = useState<"" | "reading" | "saving">("");
  const [error, setError] = useState("");
  const [progress, setProgress] = useState({ done: 0, total: 0 });
  /** Pages the AI could not read. */
  const [missing, setMissing] = useState<string[]>([]);
  const [filter, setFilter] = useState<SiteState | "all">("all");
  const here = useRef(true);
  useEffect(() => { here.current = true; return () => { here.current = false; }; }, []);
  const checking = !!sites?.length;
  useEffect(() => { onUnsaved(checking || busy === "saving"); }, [checking, busy, onUnsaved]);
  useEffect(() => () => onUnsaved(false), [onUnsaved]);
  useEffect(() => { onSaving(busy === "saving"); return () => onSaving(false); }, [busy, onSaving]);

  // Each PI is compared with their hospital, after the file is read and again when an email or a hospital's name changes.
  // Without an answer nothing is lost: the server compares them once more when they are saved.
  const compared = useRef(new Map<string, boolean>());
  const [asked, setAsked] = useState(0);
  const waits = (sites ?? []).filter((site) => piKey(site) && !compared.current.has(piKey(site)));
  const waiting = [...new Set(waits.map(piKey))].slice(0, 500).join("\n");
  useEffect(() => {
    if (!waiting) return;
    const timer = setTimeout(async () => {
      const keys = waiting.split("\n");
      try {
        const { data } = await api.post<boolean[]>("/sponsor/pi-hospitals", { sites: keys.map((key) => { const at = key.lastIndexOf("|"); return { name: key.slice(0, at), pi_email: key.slice(at + 1) }; }) });
        keys.forEach((key, i) => compared.current.set(key, !!data[i]));
        if (here.current) setSites((all) => all && all.map((site) => ({ ...site, notInList: compared.current.get(piKey(site)) || undefined })));
      } catch { keys.forEach((key) => compared.current.set(key, false)); }
      if (here.current) setAsked((n) => n + 1);
    }, 600);
    return () => clearTimeout(timer);
  }, [waiting, asked]);

  const pick = async () => {
    setError("");
    const result = await DocumentPicker.getDocumentAsync({ type: "*/*", copyToCacheDirectory: true });
    const file = result.canceled ? null : result.assets[0];
    if (file) { setAsset({ uri: file.uri, name: file.name || "sites", mimeType: file.mimeType || undefined, file: file.file }); setSaved([]); }
  };

  /** A long file is read in the background on the server: ask until it is ready. A lost connection is only asked again. */
  const answerOf = async (reading: string) => {
    for (let lost = 0; here.current;) {
      await new Promise((resolve) => setTimeout(resolve, ASK_EVERY));
      try {
        const { data } = await api.get(`/sponsor/trials/${trialId}/sites/read-file/${reading}`);
        if (!data.reading) return data;
        lost = 0;
        if (here.current) setProgress({ done: data.done, total: data.total });
      } catch (e: any) {
        if (e?.response || ++lost > LOST_AFTER) throw e;
      }
    }
    return null;
  };

  const read = async () => {
    if (!asset) return;
    setBusy("reading"); setError(""); setProgress({ done: 0, total: 0 });
    try {
      const form = new FormData();
      if (Platform.OS === "web") form.append("file", (asset.file as Blob) ?? await (await fetch(asset.uri)).blob(), asset.name);
      else form.append("file", { uri: asset.uri, name: asset.name, type: asset.mimeType || "application/octet-stream" } as any);
      let { data } = await api.post(`/sponsor/trials/${trialId}/sites/read-file`, form, { headers: { "Content-Type": "multipart/form-data" }, timeout: 900000 });
      if (data.reading) data = await answerOf(data.reading);
      if (!data) return;
      setMissing(data.missing ?? []); setFilter("all");
      const found: FileSite[] = data.sites.map((row: any, i: number) => toFileSite(row, String(i + 1)));
      setSites(found); setScan(!!data.scan); setSaved([]);
      setOpen(found.find((site) => siteState(site, found) === "fix")?.key ?? "");
    } catch (e) { setError(said(e, "The file could not be read. Check your internet and try again.")); }
    finally { setBusy(""); }
  };

  const save = async () => {
    if (!sites) return;
    setBusy("saving"); setError(""); setFilter("all"); setOpen(""); setProgress({ done: 0, total: sites.length });
    const left: FileSite[] = [];
    let done = 0;
    try {
      while (done < sites.length) {
        const batch = sites.slice(done, done + SAVE_AT_ONCE);
        const { data } = await api.post(`/sponsor/trials/${trialId}/sites/bulk`, { sites: batch.map(toSave) }, { timeout: 330000 });
        const failed = new Map<number, any>(data.results.filter((r: any) => r.status !== "imported").map((r: any) => [r.row - 1, r]));
        left.push(...batch.flatMap((site, i) => {
          const why = failed.get(i);
          if (!why) return [];
          // Their PI is not in this hospital's list: that is to be confirmed, not wrong.
          if (why.status === "check") compared.current.set(piKey(site), true);
          return [why.status === "check" ? { ...site, notInList: true, confirmed: undefined } : { ...site, failed: why.error || "This site could not be added." }];
        }));
        setSaved((names) => [...names, ...batch.filter((_, i) => !failed.has(i)).map((site) => site.name)]);
        done += batch.length;
        setSites([...left, ...sites.slice(done)]); setProgress({ done, total: sites.length });
      }
      setOpen(left[0]?.key ?? "");
    } catch (e) { setError(said(e, `${done ? "Not all sites" : "The sites"} could not be saved. Check your internet and press Save again.`)); }
    finally { setBusy(""); if (done) onSaved(); }
  };

  const change = (key: string, field: SiteField, value: string) => setSites((all) => all && all.map((site) => {
    if (site.key !== key) return site;
    const next = changeSite(site, field, value);
    return { ...next, notInList: next.notInList ?? (compared.current.get(piKey(next)) || undefined) };
  }));
  const again = () => { setSites(null); setAsset(null); setSaved([]); setError(""); };

  if (sites && !sites.length && saved.length) {
    return <>
      <ScrollView style={s.scroll} contentContainerStyle={{ paddingVertical: 14 }} showsVerticalScrollIndicator={false}>
        <View testID="site-file-saved" style={[s.banner, { backgroundColor: "rgba(30,122,70,0.09)" }]}>
          <Check size={19} color={colors.success} />
          <View style={{ flex: 1 }}>
            <Text style={[s.bannerTitle, { color: colors.success }]}>{siteWords(saved.length)} added{protocolId ? ` to ${protocolId}` : ""}</Text>
            <Text style={s.bannerText}>A PI who is new gets an email invitation. A PI who already uses the app can open the trial at once.</Text>
          </View>
        </View>
        {saved.map((name, i) => <View key={i} style={s.savedRow}><Check size={15} color={colors.success} /><Text style={s.savedName}>{name}</Text></View>)}
      </ScrollView>
      <Main label="Done" onPress={onDone} testID="site-file-done" />
    </>;
  }

  if (sites && !sites.length) {
    return <View style={{ paddingVertical: 24 }}>
      <Text style={[s.bannerText, { textAlign: "center" }]}>You removed every site. Nothing was saved.</Text>
      <Main label="Choose another file" onPress={again} testID="site-file-again" />
    </View>;
  }

  if (sites) {
    const counts = stateCounts(sites), ready = !counts.fix && !counts.check;
    // The site being edited stays in view when it no longer matches the filter.
    const shown = filter === "all" || !counts[filter] ? sites : sites.filter((site) => site.key === open || siteState(site, sites) === filter);
    const numbers = new Map(sites.map((site, i) => [site.key, i + 1]));
    const filters: [SiteState | "all", string][] = [["all", `All ${sites.length}`], ["fix", `To fix ${counts.fix}`], ["check", `To check ${counts.check}`]];
    return <>
      <FlatList style={s.scroll} contentContainerStyle={{ paddingVertical: 14 }} keyboardShouldPersistTaps="handled" showsVerticalScrollIndicator={false}
        data={shown} keyExtractor={(site) => site.key} initialNumToRender={12} removeClippedSubviews={false} ListHeaderComponent={<>
        {!!saved.length && <Text style={s.partly}>{siteWords(saved.length)} saved. {sites.length === 1 ? "This one was" : "These were"} not:</Text>}
        <View style={s.banner}>
          <Sparkles size={18} color={colors.primary} />
          <View style={{ flex: 1 }}>
            <Text style={s.bannerTitle}>{siteWords(sites.length)} {saved.length ? "left" : "found"}{asset ? ` in ${asset.name}` : ""}</Text>
            <Text style={s.bannerText}>Nothing is saved yet. Check each site, then press Save.{scan ? " This file is a picture, so compare every email letter by letter." : ""}</Text>
          </View>
        </View>
        {!!missing.length && <View testID="site-file-missing" style={[s.banner, { backgroundColor: "rgba(178,106,0,0.10)" }]}>
          <AlertTriangle size={18} color={colors.warning} />
          <Text style={[s.bannerText, { flex: 1 }]}>We could not read {missing.join(", ")} of your file. Look there for more hospitals and add them by hand, or upload those pages again.</Text>
        </View>}
        {sites.length > 10 && !ready && <View style={[s.chips, { marginBottom: 12 }]}>{filters.filter(([key]) => key === "all" || counts[key]).map(([key, label]) => (
          <Pressable key={key} testID={`site-filter-${key}`} accessibilityRole="button" accessibilityState={{ selected: filter === key }} onPress={() => { setFilter(key); setOpen(""); }}
            style={[s.chip, filter === key && s.chipOn]}><Text style={[s.chipText, filter === key && { color: colors.white }]}>{label}</Text></Pressable>))}</View>}
        </>}
        renderItem={({ item: site }) => <SiteCard number={numbers.get(site.key)!} site={site} all={sites} note={alreadyThere(site, inTrial)} open={open === site.key} disabled={!!busy}
          onToggle={() => setOpen(open === site.key ? "" : site.key)} onChange={(field, value) => change(site.key, field, value)}
          onChecked={() => setSites((all) => all && all.map((other) => other.key === site.key ? confirmSite(other) : other))}
          onRemove={() => setSites((all) => all && all.filter((other) => other.key !== site.key))} />} />
      {!!error && <Text testID="site-file-error" style={s.error}>{error}</Text>}
      <Main label={busy ? `Saving${progress.total > SAVE_AT_ONCE ? ` ${progress.done} of ${progress.total}` : ""}…` : saveLabel(sites)} busy={!!busy} disabled={!ready} onPress={() => void save()} testID="site-file-save" />
    </>;
  }

  return <>
    <ScrollView style={s.scroll} contentContainerStyle={{ paddingVertical: 4 }} keyboardShouldPersistTaps="handled" showsVerticalScrollIndicator={false}>
      {trialPicker}
      <Pressable testID="site-file-pick" accessibilityRole="button" onPress={() => void pick()} disabled={!!busy} style={({ pressed }) => [s.drop, asset && s.dropFull, pressed && s.pressed]}>
        {asset ? <FileText size={27} color={colors.success} /> : <UploadCloud size={29} color={colors.primary} />}
        <Text style={s.dropTitle}>{asset?.name || "Choose your site list"}</Text>
        <Text style={s.dropHint}>{asset ? "Tap to choose another file" : "PDF, Word, Excel, CSV or a photo. Any number of pages."}</Text>
      </Pressable>
      {busy === "reading"
        ? <View testID="site-file-reading" style={s.banner}><ActivityIndicator color={colors.primary} />
          <View style={{ flex: 1 }}><Text style={s.bannerTitle}>Reading the file…{progress.total > 1 ? ` part ${Math.min(progress.done + 1, progress.total)} of ${progress.total}` : ""}</Text>
            <Text style={s.bannerText}>{progress.total > 1 ? "This is a long file, so it can take several minutes." : "A long file can take a few minutes."} Keep this page open.</Text></View></View>
        : <Text style={s.note}>AI reads the hospitals and their PIs from the file. You check them on the next page before anything is saved. Do not upload files with patient details.</Text>}
      {!!error && <Text testID="site-file-error" style={s.error}>{error}</Text>}
    </ScrollView>
    <Main label={busy ? "Reading…" : "Read the file"} busy={!!busy} disabled={!asset || !trialId} onPress={() => void read()} testID="site-file-read" />
  </>;
}

function Main({ label, onPress, disabled = false, busy = false, testID }: { label: string; onPress: () => void; disabled?: boolean; busy?: boolean; testID: string }) {
  return <Pressable testID={testID} accessibilityRole="button" accessibilityState={{ disabled: disabled || busy }} disabled={disabled || busy} onPress={onPress}
    style={({ pressed }) => [s.main, (disabled || busy || pressed) && { opacity: 0.5 }]}>
    {busy && <ActivityIndicator color={colors.white} />}<Text style={s.mainText}>{label}</Text>
  </Pressable>;
}

function SiteCard({ number, site, all, note, open, disabled, onToggle, onChange, onChecked, onRemove }: {
  number: number; site: FileSite; all: FileSite[]; note: string; open: boolean; disabled: boolean;
  onToggle: () => void; onChange: (field: SiteField, value: string) => void; onChecked: () => void; onRemove: () => void;
}) {
  const problems = siteProblems(site, all), state = siteState(site, all);
  const tone = { fix: colors.destructive, check: colors.warning, ready: colors.success }[state];
  const wrong = [site.failed, ...Object.values(problems)].filter(Boolean) as string[];
  const field = (name: SiteField, label: string, clean: (v: string) => string, more: object = {}, half = false) => <View style={half && { flex: 1 }}>
    <Text style={s.label}>{label}</Text>
    <TextInput testID={`site-${number}-${name}`} value={site[name]} onChangeText={(v) => onChange(name, clean(v))} editable={!disabled} placeholder="Not in the file" placeholderTextColor={colors.mutedFg}
      style={[s.input, problems[name] ? { borderColor: colors.destructive } : site.check.includes(name) && { borderColor: colors.warning }]} {...more} />
    {!!problems[name] && <Text style={s.fieldError}>{problems[name]}</Text>}
    {!problems[name] && site.check.includes(name) && <Text style={[s.fieldError, { color: colors.warning }]}>Compare this with your file.</Text>}
  </View>;
  const chips = (name: SiteField, options: [string, string][]) => <View style={s.chips}>
    {options.map(([value, label]) => <Pressable key={value} accessibilityRole="radio" accessibilityState={{ checked: site[name] === value }} disabled={disabled} onPress={() => onChange(name, value)}
      style={[s.chip, site[name] === value && s.chipOn]}><Text style={[s.chipText, site[name] === value && { color: colors.white }]}>{label}</Text></Pressable>)}
  </View>;
  return (
    <View testID={`site-card-${number}`} style={[s.card, { borderLeftColor: tone }]}>
      <Pressable testID={`site-open-${number}`} accessibilityRole="button" accessibilityState={{ expanded: open }} accessibilityLabel={`${open ? "Close" : "Edit"} ${site.name || `site ${number}`}`} onPress={onToggle} style={s.head}>
        <View style={{ flex: 1 }}>
          <Text style={s.name}>{site.name || `Site ${number}`}</Text>
          {!open && <>
            {!!(site.city || site.state) && <Text style={s.meta}>{[site.city, site.state].filter(Boolean).join(", ")}</Text>}
            <Text style={s.pi}>{[site.pi_name, site.department].filter(Boolean).join(" · ") || "No PI"}</Text>
            {!!site.pi_email && <Text selectable style={s.meta}>{site.pi_email}</Text>}
            {!!(site.pi_phone || site.target_enrollment) && <Text style={s.meta}>{[site.pi_phone, site.target_enrollment && `Target ${site.target_enrollment}`].filter(Boolean).join(" · ")}</Text>}
          </>}
        </View>
        <View style={s.edit}><Text style={s.editText}>{open ? "Close" : "Edit"}</Text>{open ? <ChevronUp size={15} color={colors.primary} /> : <ChevronDown size={15} color={colors.primary} />}</View>
      </Pressable>
      {!!site.failed && open && <Text style={s.fieldError}>{site.failed}</Text>}
      {!open && state === "fix" && <View style={s.flag}><AlertTriangle size={14} color={tone} /><Text style={[s.flagText, { color: tone }]}>{wrong.join(" ")}</Text></View>}
      {!!note && <Text style={s.already}>{note}</Text>}
      {open && <>
        {field("name", "Hospital name", sanitizeOrgName)}
        {field("address", "Address", sanitizeAddress)}
        <View style={s.two}>{field("city", "City", sanitizeAddress, {}, true)}{field("state", "State", sanitizeName, {}, true)}</View>
        <Text style={s.label}>Hospital type</Text>
        {chips("hospital_type", [["Private", "Private"], ["Government", "Government"]])}
        {field("pi_name", "PI name", sanitizeName)}
        {field("pi_email", "PI email", (v) => v, { keyboardType: "email-address", autoCapitalize: "none", autoCorrect: false })}
        <View style={s.two}>{field("pi_phone", "PI phone", indianMobileDigits, { keyboardType: "phone-pad" }, true)}{field("target_enrollment", "Target patients", (v) => sanitizeDigits(v, 6), { keyboardType: "number-pad" }, true)}</View>
        {field("department", "Department", sanitizeDesignation)}
        <Text style={s.label}>What the PI may do</Text>
      </>}
      {state === "check" && <>
        {!open && !!site.check.length && <View style={s.flag}><AlertTriangle size={14} color={tone} /><Text style={[s.flagText, { color: tone }]}>Compare the {site.check.map((f) => FIELD_WORDS[f]).join(" and ")} with your file.</Text></View>}
        {!!otherHospital(site) && <View testID={`site-other-hospital-${number}`} style={s.flag}><AlertTriangle size={14} color={tone} /><Text style={[s.flagText, { color: tone }]}>{otherHospital(site)}</Text></View>}
        <View style={{ flexDirection: "row", gap: 8 }}>
          {!open && !!otherHospital(site) && <Pressable testID={`site-edit-${number}`} accessibilityRole="button" disabled={disabled} onPress={onToggle} style={({ pressed }) => [s.checked, { flex: 1, backgroundColor: colors.secondary }, pressed && s.pressed]}>
            <Text style={s.editText}>Edit</Text>
          </Pressable>}
          <Pressable testID={`site-checked-${number}`} accessibilityRole="button" disabled={disabled} onPress={onChecked} style={({ pressed }) => [s.checked, { flex: 1 }, pressed && s.pressed]}>
            <Check size={15} color={colors.warning} /><Text style={[s.editText, { color: colors.warning }]}>It is right</Text>
          </Pressable>
        </View>
      </>}
      {open && <Pressable testID={`site-remove-${number}`} accessibilityRole="button" disabled={disabled} onPress={onRemove} style={({ pressed }) => [s.remove, pressed && s.pressed]}>
        <Trash2 size={15} color={colors.destructive} /><Text style={[s.editText, { color: colors.destructive }]}>Remove from this list</Text>
      </Pressable>}
    </View>
  );
}

const s = StyleSheet.create({
  scroll: { marginTop: 5, flexShrink: 1 },
  pressed: { opacity: 0.7 },
  drop: { minHeight: 150, marginTop: 14, padding: 20, borderRadius: 19, borderWidth: 1.5, borderStyle: "dashed", borderColor: colors.primary + "66", alignItems: "center", justifyContent: "center", backgroundColor: colors.card },
  dropFull: { borderColor: colors.success, backgroundColor: "rgba(30,122,70,0.07)" },
  dropTitle: { marginTop: 10, textAlign: "center", fontFamily: fonts.semibold, fontSize: 14, color: colors.foreground },
  dropHint: { marginTop: 4, fontFamily: fonts.regular, fontSize: 12.5, color: colors.mutedFg },
  note: { marginTop: 12, fontFamily: fonts.regular, fontSize: 12.5, lineHeight: 18, color: colors.mutedFg },
  banner: { marginTop: 4, marginBottom: 10, padding: 13, borderRadius: 15, flexDirection: "row", alignItems: "flex-start", gap: 10, backgroundColor: colors.secondary },
  bannerTitle: { fontFamily: fonts.semibold, fontSize: 14, color: colors.foreground },
  bannerText: { marginTop: 3, fontFamily: fonts.regular, fontSize: 12.5, lineHeight: 18, color: colors.mutedFg },
  partly: { marginBottom: 8, fontFamily: fonts.semibold, fontSize: 13, color: colors.success },
  error: { marginTop: 12, fontFamily: fonts.regular, fontSize: 13, lineHeight: 18, color: colors.destructive },
  main: { marginTop: 12, minHeight: 48, borderRadius: 999, flexDirection: "row", gap: 9, alignItems: "center", justifyContent: "center", backgroundColor: colors.primary },
  mainText: { fontFamily: fonts.bold, fontSize: 14, color: colors.white },
  savedRow: { flexDirection: "row", alignItems: "center", gap: 9, paddingVertical: 10, borderBottomWidth: StyleSheet.hairlineWidth, borderBottomColor: colors.border },
  savedName: { flex: 1, fontFamily: fonts.semibold, fontSize: 13.5, color: colors.foreground },
  card: { marginBottom: 10, padding: 13, borderRadius: 15, borderWidth: 1, borderLeftWidth: 4, borderColor: colors.border, backgroundColor: colors.card },
  head: { flexDirection: "row", alignItems: "flex-start", gap: 10 },
  name: { fontFamily: fonts.semibold, fontSize: 14.5, color: colors.foreground },
  meta: { marginTop: 2, fontFamily: fonts.regular, fontSize: 12.5, color: colors.mutedFg },
  pi: { marginTop: 7, fontFamily: fonts.regular, fontSize: 13, color: colors.foreground },
  edit: { minHeight: 30, flexDirection: "row", alignItems: "center", gap: 3 },
  editText: { fontFamily: fonts.semibold, fontSize: 13, color: colors.primary },
  flag: { marginTop: 9, flexDirection: "row", alignItems: "flex-start", gap: 6 },
  flagText: { flex: 1, fontFamily: fonts.regular, fontSize: 12.5, lineHeight: 17 },
  already: { marginTop: 9, fontFamily: fonts.regular, fontSize: 12.5, lineHeight: 17, color: colors.info },
  label: { marginTop: 12, marginBottom: 5, fontFamily: fonts.regular, fontSize: 12, color: colors.mutedFg },
  input: { minHeight: 44, paddingHorizontal: 12, paddingVertical: 10, borderRadius: 12, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.background, fontFamily: fonts.regular, fontSize: 14, color: colors.foreground, outlineStyle: "none" } as any,
  fieldError: { marginTop: 5, fontFamily: fonts.regular, fontSize: 12, lineHeight: 16, color: colors.destructive },
  two: { flexDirection: "row", gap: 9 },
  chips: { flexDirection: "row", gap: 7 },
  chip: { flex: 1, minHeight: 40, borderRadius: 12, borderWidth: 1, borderColor: colors.border, alignItems: "center", justifyContent: "center" },
  chipOn: { borderColor: colors.primary, backgroundColor: colors.primary },
  chipText: { fontFamily: fonts.semibold, fontSize: 12, color: colors.mutedFg },
  checked: { marginTop: 11, minHeight: 42, borderRadius: 12, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 6, backgroundColor: "rgba(178,106,0,0.10)" },
  remove: { marginTop: 11, minHeight: 42, borderRadius: 12, flexDirection: "row", alignItems: "center", justifyContent: "center", gap: 6, backgroundColor: "rgba(194,48,48,0.08)" },
});
