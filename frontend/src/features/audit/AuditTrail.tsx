// The Audit Trail: who did what, when, from where, and what changed. One person sees their own actions; an organization
// admin and the MTB admin see the people the server allows. The same list shows one person, one organization, one
// patient, and a patient's whole history.
import React, { useCallback, useEffect, useMemo, useRef, useState } from "react";
import { ActivityIndicator, BackHandler, FlatList, Pressable, ScrollView, StatusBar, StyleSheet, Text, TextInput, View } from "react-native";
import { SafeAreaView } from "react-native-safe-area-context";
import { AlertTriangle, ArrowRight, CalendarCheck, ChevronLeft, ChevronRight, Download, FlaskConical, Lock, Menu, Search, SlidersHorizontal, User, UserCog, Users, X } from "lucide-react-native";
import { BlurCard } from "@/src/components/BlurCard";
import { OfflineSign } from "@/src/components/OfflineSign";
import { ScreenHeader } from "@/src/components/ScreenHeader";
import { Body, Small } from "@/src/components/ui";
import { RefreshControl } from "@/src/components/RefreshControl";
import { useAuth } from "@/src/auth/AuthContext";
import { downloadFile } from "@/src/lib/downloadFile";
import { api } from "@/src/api/client";
import { WhyCard } from "@/src/features/downloads/WhatFor";
import type { Why } from "@/src/features/downloads/why";
import { colors, fonts, spacing } from "@/src/theme/tokens";
import {
  active, byDay, countEntries, dateText, dayText, getEntries, getGroups, getPatientHistory, getScope, NO_FILTERS, params, roleText, thousands, timeText, valueText, zoneText,
  type Area, type Entry, type Filters, type Group, type GroupRow, type Scope,
} from "./api";
import { useReconnect } from "@/src/hooks/use-reconnect";
import { FiltersCard } from "./FiltersCard";

const AREAS: { key: Area | ""; label: string }[] = [{ key: "", label: "All" }, { key: "patients", label: "Patients" }, { key: "trials", label: "Trials" }, { key: "team", label: "Team" }, { key: "account", label: "Account" }];
const GROUP_LABEL: Record<Group, string> = { day: "Day", patient: "Patient", person: "Person", organization: "Organization" };
const XLSX = "application/vnd.openxmlformats-officedocument.spreadsheetml.sheet";
type Kind = Scope["kind"] | "history";
type Fixed = { by: "person" | "organization" | "patient"; id: string; label: string };
/** Another page that shows the Audit Trail as one of its tabs: its header, and what stands under it. */
type Frame = { eyebrow: string; title: string; below: React.ReactNode };
const count = (n: number) => `${n} ${n === 1 ? "action" : "actions"}`;
const initials = (name: string) => name.replace(/^(Dr|Mr|Mrs|Ms)\.?\s+/i, "").split(/\s+/).map((w) => w[0]).join("").slice(0, 2).toUpperCase();
const failText = (e: any, fallback: string) => typeof e?.response?.data?.detail === "string" ? e.response.data.detail : fallback;

function useBack(onBack?: () => void) {
  useEffect(() => {
    if (!onBack) return;
    const sub = BackHandler.addEventListener("hardwareBackPress", () => { onBack(); return true; });
    return () => sub.remove();
  }, [onBack]);
}

function Header({ eyebrow, title, onBack, onMenu, onDownload, downloading, frame }: { eyebrow: string; title: string; onBack?: () => void; onMenu?: () => void; onDownload?: () => void; downloading?: boolean; frame?: Frame }) {
  const save = onDownload ? <Pressable testID="audit-download" accessibilityRole="button" disabled={downloading} onPress={onDownload} style={s.download}>
    {downloading ? <ActivityIndicator size="small" color={colors.white} /> : <Download size={16} color={colors.white} />}<Small weight="700" color={colors.white}>Download</Small></Pressable> : null;
  if (frame) return <><ScreenHeader eyebrow={frame.eyebrow} title={frame.title} onBack={onBack} right={save} />{frame.below}</>;
  return (
    <View style={s.header}>
      {onMenu || onBack ? <Pressable testID={onMenu ? "admin-menu" : "audit-back"} accessibilityRole="button" accessibilityLabel={onMenu ? "Menu" : "Back"} hitSlop={8} onPress={onMenu || onBack} style={s.back}>
        {onMenu ? <Menu size={20} color={colors.white} /> : <ChevronLeft size={22} color={colors.white} />}</Pressable> : null}
      <View style={{ flex: 1, minWidth: 0 }}><Text numberOfLines={1} style={s.eyebrow}>{eyebrow.toUpperCase()}</Text><Text numberOfLines={1} style={s.title}>{title}</Text></View>
      <OfflineSign />
      {save}
    </View>
  );
}

function Icon({ row }: { row: Entry }) {
  const visit = row.area === "patients" && /visit/i.test(row.title);
  const [Shape, tone] = visit ? [CalendarCheck, colors.violet] as const : ({ patients: [User, colors.primary], trials: [FlaskConical, colors.accent], team: [Users, colors.success], account: [UserCog, "#8F5500"] } as const)[row.area];
  const color = row.failed ? colors.destructive : tone;
  return <View style={[s.icon, { backgroundColor: `${color}16` }]}><Shape size={18} color={color} /></View>;
}

/** `in`: what the list around it already says, so the row does not repeat it. */
function Row({ row, line, inside, who, org, onPress }: { row: Entry; line: boolean; inside: Group; who: boolean; org: boolean; onPress: () => void }) {
  const first = row.changes[0], at = new Date(row.at);
  const about = [inside !== "patient" ? row.patient : "", row.trial].filter(Boolean).join(" · ");
  return (
    <Pressable testID={`audit-${row.id}`} accessibilityRole="button" onPress={onPress} style={[s.row, line && s.line]}>
      <Icon row={row} />
      <View style={{ flex: 1, minWidth: 0 }}>
        <View style={[s.between, { alignItems: "flex-start" }]}>
          <Body weight="600" color={row.failed ? colors.destructive : colors.foreground} style={{ flex: 1 }}>{row.title}</Body>
          <Small style={{ fontSize: 12 }}>{inside === "day" ? timeText(at) : `${dayText(row.at)}, ${timeText(at)}`}</Small>
        </View>
        {about ? <Small style={{ marginTop: 2 }}>{about}</Small> : null}
        {!about && !first && row.detail ? <Small style={{ marginTop: 2 }}>{row.detail}</Small> : null}
        {first ? <View style={s.change}>
          {first.from !== null && first.to !== null ? <><Small numberOfLines={1} style={{ textDecorationLine: "line-through", flexShrink: 1 }}>{valueText(first.from) || "Empty"}</Small><Small>→</Small></> : null}
          <Small numberOfLines={1} weight="700" color={colors.foreground} style={{ flexShrink: 1 }}>{first.to === null ? first.what : valueText(first.to) || "Empty"}</Small>
          {row.changes.length > 1 ? <Small color={colors.primary}>{`+${row.changes.length - 1} more`}</Small> : null}</View> : null}
        {who ? <Small style={{ marginTop: 3 }}>{`by ${row.mine ? "you" : row.who}${row.role && row.role !== "patient" ? `, ${roleText(row.role)}` : ""}${org && row.org ? ` · ${row.org}` : ""}`}</Small> : null}
      </View>
    </Pressable>
  );
}

function Detail({ row, onBack }: { row: Entry; onBack: () => void }) {
  useBack(onBack);
  const at = new Date(row.at);
  const info: [string, string, string][] = ([
    ["Who", `${row.mine ? "You" : row.who}${row.role && row.role !== "patient" ? `, ${roleText(row.role)}` : ""}`, row.org],
    ["When", `${dateText(at)}, ${timeText(at, true)}`, `Time on this phone (${zoneText(at)})`],
    ["Where from", row.device || (row.ip ? `IP address ${row.ip}` : ""), row.device && row.ip ? `IP address ${row.ip}` : ""],
    ["Trial", row.trial, ""], ["Patient", row.patient, ""], ["Reason", row.reason, ""], ["Result", row.failed ? "Failed" : "", ""], ["Note", row.changes.length ? "" : row.detail, ""],
  ] as [string, string, string][]).filter(([, value]) => value);
  return (
    <SafeAreaView edges={["top"]} style={[StyleSheet.absoluteFill, s.screen, { zIndex: 30, elevation: 30 }]}>
      <Header eyebrow="Audit trail" title="Details" onBack={onBack} />
      <ScrollView testID="audit-detail" style={s.page} contentContainerStyle={[s.width, { padding: spacing.md, paddingBottom: 40 }]}>
        <View style={{ flexDirection: "row", gap: 12, alignItems: "center", marginBottom: 4 }}><Icon row={row} /><Body weight="700" color={row.failed ? colors.destructive : colors.foreground} style={{ fontSize: 18, flex: 1 }}>{row.title}</Body></View>
        {row.changes.length ? <><Body weight="700" style={s.section}>What changed</Body>{row.changes.map((c, i) => (
          <View key={`${c.what}-${i}`} style={[s.card, { padding: 14, marginBottom: 10 }]}><Small weight="700">{c.what}</Small>
            {c.to === null ? <Small style={{ marginTop: 4 }}>Changed</Small> : <View style={{ flexDirection: "row", gap: 8, marginTop: 8, alignItems: "center" }}>
              {c.from !== null ? <><View style={[s.value, { backgroundColor: colors.surface }]}><Small style={{ fontSize: 11 }}>Before</Small><Body color={colors.mutedFg}>{valueText(c.from) || "Empty"}</Body></View>
                <ArrowRight size={16} color={colors.mutedFg} /></> : null}
              <View style={[s.value, { backgroundColor: colors.secondary }]}><Small style={{ fontSize: 11 }}>{c.from !== null ? "After" : "New value"}</Small><Body weight="700">{valueText(c.to) || "Empty"}</Body></View>
            </View>}</View>))}</> : null}
        <Body weight="700" style={s.section}>Record</Body>
        <View style={[s.card, { paddingHorizontal: 16 }]}>{info.map(([label, value, sub], i) => <View key={label} style={[s.info, i > 0 && s.line]}><Small style={{ width: 84 }}>{label}</Small><View style={{ flex: 1 }}><Body weight="600">{value}</Body>{sub ? <Small style={{ marginTop: 1 }}>{sub}</Small> : null}</View></View>)}</View>
        <View style={s.lock}><Lock size={13} color={colors.mutedFg} /><Small style={{ fontSize: 12 }}>The app never edits or deletes this record</Small></View>
      </ScrollView>
    </SafeAreaView>
  );
}

type Line =
  | { type: "head"; key: string; label: string; side: string }
  | { type: "row"; key: string; row: Entry; first: boolean; last: boolean }
  | { type: "more"; key: string; group: GroupRow }
  | { type: "person"; key: string; group: GroupRow; first: boolean; last: boolean };

function List({ scope, kind, fixed, history, start, startArea, startWords = "", onBack, onMenu, frame, onDays }: {
  onDays?: () => void;
  scope: Scope | null; kind: Kind; fixed?: Fixed; history?: string; start?: Filters; startArea?: Area | ""; startWords?: string; onBack?: () => void; onMenu?: () => void; frame?: Frame;
}) {
  const { user } = useAuth();
  const [filters, setFilters] = useState<Filters>({ ...(start ?? NO_FILTERS), ...(fixed ? { [fixed.by]: fixed.id } : {}) });
  const [area, setArea] = useState<Area | "">(startArea ?? "");
  const [group, setGroup] = useState<Group>("day");
  const [typed, setTyped] = useState(startWords), [q, setQ] = useState(startWords);
  const [rows, setRows] = useState<Entry[]>([]), [groups, setGroups] = useState<GroupRow[]>([]);
  const [next, setNext] = useState<string | number | null>(null);
  const [state, setState] = useState<"loading" | "ready" | "failed">("loading");
  const [error, setError] = useState(""), [more, setMore] = useState<"" | "loading" | "failed">(""), [refreshing, setRefreshing] = useState(false);
  const [open, setOpen] = useState<Entry | null>(null), [inner, setInner] = useState<Fixed | null>(null), [choosing, setChoosing] = useState(false);
  const [download, setDownload] = useState<"" | "busy" | "failed">("");
  const [asking, setAsking] = useState(false);                       // what the file is for, before it is made
  const [whole, setWhole] = useState<number | null | undefined>();   // no dates are chosen: everything is downloaded, once that is confirmed
  const [name, setName] = useState("");
  const asked = useRef(0);
  useBack(fixed ? onBack : undefined);

  useEffect(() => { const t = setTimeout(() => setQ(typed.trim()), 350); return () => clearTimeout(t); }, [typed]);
  const load = useCallback(async (quiet = false) => {
    const mine = ++asked.current;
    if (!quiet) setState("loading");
    setMore("");
    try {
      if (history) { const page = await getPatientHistory(history); if (mine !== asked.current) return; setRows(page.items); setNext(page.next); setName(page.patient); }
      else if (group === "day") { const page = await getEntries(params(filters, area, q)); if (mine !== asked.current) return; setRows(page.items); setNext(page.next); }
      else { const page = await getGroups(group, params(filters, area, q)); if (mine !== asked.current) return; setGroups(page.items); setNext(page.next); }
      setState("ready");
    } catch (e) {
      if (mine !== asked.current) return;
      setError(failText(e, "Couldn’t load the audit trail. Check your internet and try again.")); setState("failed");
    }
  }, [history, group, filters, area, q]);
  useEffect(() => { void load(); }, [load]);
  useReconnect(load);

  const loadMore = async () => {
    if (next === null || more === "loading" || state !== "ready") return;
    const mine = asked.current;
    setMore("loading");
    try {
      if (group === "day" || history) {
        const page = history ? await getPatientHistory(history, String(next)) : await getEntries(params(filters, area, q), String(next));
        if (mine !== asked.current) return;
        setRows((now) => { const seen = new Set(now.map((r) => r.id)); return [...now, ...page.items.filter((r) => !seen.has(r.id))]; }); setNext(page.next);
      } else {
        const page = await getGroups(group, params(filters, area, q), Number(next));
        if (mine !== asked.current) return;
        setGroups((now) => { const seen = new Set(now.map((g) => g.key)); return [...now, ...page.items.filter((g) => !seen.has(g.key))]; }); setNext(page.next);
      }
      setMore("");
    } catch { if (mine === asked.current) setMore("failed"); }
  };
  // Without dates the file holds every action there is, however many: say so first, and offer to pick dates.
  const askDownload = async () => {
    const query = params(filters, area, q);
    if (query.from || query.to) { setAsking(true); return; }
    setDownload("busy");
    const n = await countEntries(query).catch(() => null);
    setDownload(""); setWhole(n);
  };
  const save = async (why: Why) => {
    setAsking(false); setDownload("busy");
    try {
      const { data } = await api.post("/downloads/why", why);
      const tz = Intl.DateTimeFormat().resolvedOptions().timeZone || "UTC";
      await downloadFile("/audit/export", `audit-trail-${dateText(new Date()).replace(/ /g, "-")}.xlsx`, XLSX, { ...params(filters, area, q), tz, why: data.why });
      setDownload("");
    } catch { setDownload("failed"); }
  };

  const lines = useMemo<Line[]>(() => {
    const entries = (key: string, items: Entry[], open = false): Line[] => items.map((row, i) => ({ type: "row", key: `${key}/${row.id}`, row, first: i === 0, last: i === items.length - 1 && !open }));
    if (group === "day") {
      const days = byDay(rows);
      // The last day may go on in the next page, so it has no count yet.
      return days.flatMap((d, i) => [{ type: "head", key: d.label, label: d.label, side: i < days.length - 1 || next === null ? count(d.items.length) : "" } as Line, ...entries(d.label, d.items)]);
    }
    if (group === "person") return groups.map((g, i) => ({ type: "person", key: g.key, group: g, first: i === 0, last: i === groups.length - 1 }));
    return groups.flatMap((g) => {
      const longer = g.count > g.items.length;
      return [{ type: "head", key: `h${g.key}`, label: g.label, side: group === "patient" && g.trial ? g.trial : count(g.count) } as Line, ...entries(g.key, g.items, longer), ...(longer ? [{ type: "more", key: `m${g.key}`, group: g } as Line] : [])];
    });
  }, [group, rows, groups, next]);

  const everyone = kind !== "mine", showWho = everyone && fixed?.by !== "person", showOrg = kind !== "hospital" && kind !== "history" && group !== "organization" && fixed?.by !== "organization";
  const box = (first: boolean, last: boolean) => [s.box, first && s.top, last && s.bottom];
  const renderLine = ({ item }: { item: Line }) => {
    if (item.type === "head") return <View style={[s.between, { marginTop: 14, marginBottom: 8 }]}><Body weight="700" style={{ flexShrink: 1 }}>{item.label}</Body><Small>{item.side}</Small></View>;
    if (item.type === "row") return <View style={box(item.first, item.last)}><Row row={item.row} line={!item.first} inside={group} who={showWho} org={showOrg} onPress={() => setOpen(item.row)} /></View>;
    const g = item.group, pick = () => setInner({ by: group as Fixed["by"], id: g.key, label: g.label });
    if (item.type === "more") return <View style={box(false, true)}><Pressable testID={`audit-all-${g.key}`} accessibilityRole="button" onPress={pick} style={[s.all, s.line]}><Small weight="700" color={colors.primary}>{`See all ${g.count}`}</Small></Pressable></View>;
    return <View style={box(item.first, item.last)}><Pressable testID={`audit-person-${g.key}`} accessibilityRole="button" onPress={pick} style={[s.row, { alignItems: "center" }, !item.first && s.line]}>
      <View style={s.avatar}><Small weight="700" color={colors.primary}>{initials(g.label)}</Small></View>
      <View style={{ flex: 1, minWidth: 0 }}><Body weight="600">{g.label}</Body>
        <Small style={{ marginTop: 1 }}>{[roleText(g.role), kind === "hospital" ? "" : g.org].filter(Boolean).join(" · ")}</Small><Small style={{ marginTop: 1 }}>{`Last action ${dayText(g.last).replace("Today", "today").replace("Yesterday", "yesterday")}, ${timeText(new Date(g.last))}`}</Small></View>
      <View style={{ alignItems: "flex-end" }}><Body weight="700">{g.count}</Body><Small color={g.failed ? colors.destructive : colors.mutedFg} style={{ fontSize: 12 }}>{g.failed ? `${g.failed} failed` : g.count === 1 ? "action" : "actions"}</Small></View>
      <ChevronRight size={18} color={colors.mutedFg} /></Pressable></View>;
  };

  const on = active(filters) - (fixed ? 1 : 0), narrowed = on > 0 || !!area || !!q;
  const alerts = !fixed && !history && !narrowed && group === "day" ? scope?.alerts ?? [] : [];
  const hide: string[] = fixed ? [fixed.by, ...(fixed.by === "person" ? ["role", "organization"] : [])] : [];
  const eyebrow = history ? "Patient history" : fixed ? "Audit trail" : kind === "mine" ? "Your own actions" : kind === "admin" ? "Everyone" : user?.organization || "Your organization";
  return (
    <SafeAreaView edges={["top"]} style={[s.screen, fixed ? [StyleSheet.absoluteFill, { zIndex: 10, elevation: 10 }] : { flex: 1 }]}>
      <StatusBar barStyle="light-content" backgroundColor={colors.primaryDeep} />
      <Header eyebrow={eyebrow} title={fixed?.label || (history ? name || "Patient" : "Audit Trail")} onBack={onBack} onMenu={onMenu} onDownload={(everyone || user?.role === "pi" || user?.role === "crc") && !history ? () => void askDownload() : undefined} downloading={download === "busy"} frame={frame} />
      <View style={s.page}>
        {history ? null : <View style={[s.width, { padding: spacing.md, paddingBottom: 4, gap: 12 }]}>
          <View style={{ flexDirection: "row", gap: 10 }}>
            <View style={s.search}><Search size={18} color={colors.mutedFg} /><TextInput testID="audit-search" value={typed} onChangeText={setTyped} placeholder={everyone && !fixed ? "Search person, trial or action" : "Search patient, trial or action"} placeholderTextColor={colors.mutedFg} style={s.input} returnKeyType="search" />
              {typed ? <Pressable testID="audit-search-clear" accessibilityLabel="Clear search" hitSlop={8} onPress={() => setTyped("")}><X size={16} color={colors.mutedFg} /></Pressable> : null}</View>
            <Pressable testID="audit-filters" accessibilityRole="button" accessibilityLabel={on ? `Filters, ${on} on` : "Filters"} onPress={() => setChoosing(true)} style={[s.filter, on > 0 && { borderColor: colors.primary }]}><SlidersHorizontal size={18} color={on > 0 ? colors.primary : colors.foreground} />{on > 0 ? <View style={s.badge}><Text style={s.badgeText}>{on}</Text></View> : null}</Pressable>
          </View>
          <ScrollView horizontal showsHorizontalScrollIndicator={false} contentContainerStyle={{ gap: 8 }}>{AREAS.map((a) => <Pressable key={a.label} testID={`audit-area-${a.label}`} accessibilityRole="button" accessibilityState={{ selected: area === a.key }} onPress={() => setArea(a.key)} style={[s.chip, area === a.key && s.chipOn]}><Small weight="700" color={area === a.key ? colors.white : colors.mutedFg}>{a.label}</Small></Pressable>)}</ScrollView>
          {fixed || !scope ? null : <View style={s.between}><Small>Group by</Small><View style={s.segment}>{scope.groups.map((g) => <Pressable key={g} testID={`audit-group-${g}`} accessibilityRole="button" accessibilityState={{ selected: group === g }} onPress={() => { if (g === group) return; setState("loading"); setGroups([]); setNext(null); setGroup(g); }} style={[s.seg, group === g && s.segOn]}><Small weight="700" color={group === g ? colors.primary : colors.mutedFg}>{GROUP_LABEL[g]}</Small></Pressable>)}</View></View>}
          {download === "failed" ? <Pressable testID="audit-download-failed" onPress={() => setAsking(true)}><Small color={colors.destructive}>Couldn’t download the file. <Small weight="700" color={colors.primary}>Try again</Small></Small></Pressable> : null}
        </View>}
        {state === "loading" ? <ActivityIndicator testID="audit-loading" color={colors.primary} style={{ marginTop: 40 }} />
          : state === "failed" ? <View testID="audit-error" style={s.middle}><Small style={{ textAlign: "center" }}>{error}</Small><Pressable testID="audit-retry" accessibilityRole="button" onPress={() => void load()} style={s.retry}><Body weight="700" color={colors.white}>Try again</Body></Pressable></View>
            : <FlatList testID="audit-list" data={lines} keyExtractor={(l) => l.key} renderItem={renderLine} style={{ flex: 1 }} contentContainerStyle={[s.width, { paddingHorizontal: spacing.md, paddingTop: group === "person" || history ? 14 : 0, paddingBottom: 40 }]} keyboardShouldPersistTaps="handled"
              onEndReached={() => { if (more !== "failed") void loadMore(); }} onEndReachedThreshold={0.4}
              refreshControl={<RefreshControl refreshing={refreshing} onRefresh={async () => { setRefreshing(true); await load(true); setRefreshing(false); }} tintColor={colors.primary} />}
              ListHeaderComponent={onDays ? <Pressable testID="history-days" accessibilityRole="button" onPress={onDays} style={[s.box, s.top, s.bottom, s.row, { alignItems: "center" }]}>
                <CalendarCheck size={18} color={colors.primary} /><Body weight="600" style={{ flex: 1 }}>How the schedule looked on an earlier day</Body><ChevronRight size={18} color={colors.mutedFg} /></Pressable> : alerts.length ? <View>{alerts.map((a) => <Pressable key={a.who_id} testID={`audit-alert-${a.who_id}`} accessibilityRole="button" onPress={() => setInner({ by: "person", id: a.who_id, label: a.who })} style={s.alert}><AlertTriangle size={18} color={colors.destructive} /><View style={{ flex: 1 }}><Body weight="700" color={colors.destructive}>{`${a.count} wrong passwords in 24 hours`}</Body><Small>{[`${a.who}, ${roleText(a.role)}`, kind === "admin" ? a.org : ""].filter(Boolean).join(" · ")}</Small></View><ChevronRight size={18} color={colors.destructive} /></Pressable>)}</View> : null}
              ListEmptyComponent={<View testID="audit-empty" style={s.middle}><Small style={{ textAlign: "center" }}>{narrowed ? "Nothing found. Try other words or filters." : "No actions yet."}</Small></View>}
              ListFooterComponent={more === "loading" ? <ActivityIndicator color={colors.primary} style={{ marginTop: 16 }} /> : more === "failed" ? <Pressable testID="audit-more-retry" onPress={() => void loadMore()} style={{ marginTop: 16, alignItems: "center" }}><Small color={colors.destructive}>Couldn’t load more. <Small weight="700" color={colors.primary}>Try again</Small></Small></Pressable> : null} />}
      </View>
      {inner ? <List key={`${inner.by}-${inner.id}`} scope={scope} kind={kind} fixed={inner} start={filters} startArea={area} startWords={q} onBack={() => setInner(null)} /> : null}
      {open ? <Detail row={open} onBack={() => setOpen(null)} /> : null}
      {whole !== undefined ? <BlurCard testID="audit-download-all" icon={Download} title="Download everything?"
        message={`No dates are chosen, so the file holds ${whole === null ? "all actions" : whole === 1 ? "1 action" : `all ${thousands(whole)} actions`}${on || area || q ? " of this list" : ""}. ${whole === null || whole > 5000 ? "This can take a few minutes. " : ""}You can also pick dates first.`}
        onBack={() => setWhole(undefined)} actions={[{ label: "Download all", go: () => { setWhole(undefined); setAsking(true); } }, { label: "Pick dates", go: () => { setWhole(undefined); setChoosing(true); } }]} /> : null}
      {asking ? <WhyCard title="Download the audit trail" onClose={() => setAsking(false)} actions={[{ label: "Excel", go: (why) => void save(why) }]} /> : null}
      {choosing ? <FiltersCard value={filters} hide={hide} onClose={() => setChoosing(false)} onApply={(f) => { setFilters(f); setChoosing(false); }} /> : null}
    </SafeAreaView>
  );
}

export function AuditTrail({ onBack, onMenu, frame }: { onBack?: () => void; onMenu?: () => void; frame?: Frame }) {
  const { user } = useAuth();
  const [scope, setScope] = useState<Scope | null>(null);
  // Until the server answers: the list itself is already right, only the group buttons wait.
  useEffect(() => {
    let live = true;
    const ask = (again: number) => getScope().then((v) => { if (live) setScope(v); }).catch(() => { if (live && again) setTimeout(() => ask(again - 1), 4000); });
    ask(5);
    return () => { live = false; };
  }, []);
  return <List scope={scope} kind={scope?.kind ?? ((user?.role as string) === "admin" ? "admin" : "mine")} onBack={onBack} onMenu={onMenu} frame={frame} />;
}

/** Everyone's actions for one patient, for their PI and CRC. */
/** `onDays`: the schedule of an earlier day, for a patient whose schedule comes from the protocol. */
export const PatientHistory = ({ id, onBack, onDays }: { id: string; onBack: () => void; onDays?: () => void }) => <List scope={null} kind="history" history={id} onBack={onBack} onDays={onDays} />;

const s = StyleSheet.create({
  screen: { backgroundColor: colors.primaryDeep }, page: { flex: 1, backgroundColor: colors.background }, width: { width: "100%", maxWidth: 820, alignSelf: "center" },
  header: { flexDirection: "row", alignItems: "center", gap: 12, paddingHorizontal: spacing.md, paddingTop: 12, paddingBottom: 14, backgroundColor: colors.primaryDeep }, back: { width: 36, height: 36, borderRadius: 12, backgroundColor: "rgba(255,255,255,0.10)", alignItems: "center", justifyContent: "center" },
  eyebrow: { color: "rgba(255,255,255,0.72)", fontFamily: fonts.semibold, fontSize: 11, letterSpacing: 1.4 }, title: { color: colors.white, fontFamily: fonts.display, fontSize: 20 },
  download: { minHeight: 36, flexDirection: "row", gap: 6, alignItems: "center", paddingHorizontal: 12, borderRadius: 999, backgroundColor: "rgba(255,255,255,0.18)" },
  between: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 8 },
  search: { flex: 1, height: 46, flexDirection: "row", alignItems: "center", gap: 10, paddingHorizontal: 14, borderRadius: 14, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card }, input: { flex: 1, minWidth: 0, padding: 0, fontFamily: fonts.regular, fontSize: 14, color: colors.foreground },
  filter: { width: 46, height: 46, borderRadius: 14, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card, alignItems: "center", justifyContent: "center" },
  badge: { position: "absolute", top: -6, right: -6, minWidth: 20, height: 20, borderRadius: 10, paddingHorizontal: 5, alignItems: "center", justifyContent: "center", backgroundColor: colors.primary }, badgeText: { color: colors.white, fontFamily: fonts.bold, fontSize: 11 },
  chip: { minHeight: 36, paddingHorizontal: 14, borderRadius: 999, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card, alignItems: "center", justifyContent: "center" }, chipOn: { backgroundColor: colors.primary, borderColor: colors.primary },
  segment: { flexDirection: "row", padding: 3, borderRadius: 12, backgroundColor: colors.surface }, seg: { minHeight: 34, justifyContent: "center", paddingHorizontal: 14, borderRadius: 10 }, segOn: { backgroundColor: colors.card },
  alert: { flexDirection: "row", alignItems: "center", gap: 12, marginTop: 12, padding: 14, borderRadius: 16, backgroundColor: colors.destructive + "10" },
  avatar: { width: 40, height: 40, borderRadius: 20, alignItems: "center", justifyContent: "center", backgroundColor: colors.secondary },
  card: { borderRadius: 18, borderWidth: 1, borderColor: colors.border, backgroundColor: colors.card },
  box: { paddingHorizontal: 14, borderLeftWidth: 1, borderRightWidth: 1, borderColor: colors.border, backgroundColor: colors.card }, top: { borderTopWidth: 1, borderTopLeftRadius: 18, borderTopRightRadius: 18 }, bottom: { borderBottomWidth: 1, borderBottomLeftRadius: 18, borderBottomRightRadius: 18 },
  row: { flexDirection: "row", gap: 12, paddingVertical: 13 }, line: { borderTopWidth: 1, borderTopColor: colors.border }, all: { minHeight: 44, alignItems: "center", justifyContent: "center" },
  icon: { width: 38, height: 38, borderRadius: 12, alignItems: "center", justifyContent: "center" }, change: { flexDirection: "row", gap: 6, marginTop: 4 },
  section: { marginTop: 20, marginBottom: 10, fontSize: 16 }, value: { flex: 1, padding: 10, borderRadius: 12 }, info: { flexDirection: "row", gap: 10, paddingVertical: 12 }, lock: { flexDirection: "row", gap: 6, alignItems: "center", justifyContent: "center", marginTop: 14 },
  middle: { alignItems: "center", gap: 14, marginTop: 40, paddingHorizontal: 24 }, retry: { minHeight: 46, paddingHorizontal: 24, borderRadius: 999, alignItems: "center", justifyContent: "center", backgroundColor: colors.primaryDeep },
});
