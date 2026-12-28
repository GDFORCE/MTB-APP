// The time zone of a hospital, opened from the organization's name (owner, 2026-12-28, no. 275). In an SMO each hospital has its own.
import React, { useEffect, useMemo, useState } from "react";
import { Pressable, StyleSheet, View } from "react-native";
import { Check, ChevronDown, ChevronRight } from "lucide-react-native";
import { api } from "@/src/api/client";
import { errorText } from "@/src/api/errorText";
import { Body, Eyebrow, Small } from "@/src/components/ui";
import { ErrorCard, Field, KitInput, Loading, PrimaryButton, Sheet } from "@/src/components/org-admin-kit";
import { ListGroup } from "@/src/components/list-parts";
import { cityOf, clockIn, momentAt, twoClocks } from "@/src/lib/clocks";
import { say } from "@/src/lib/messages";
import { askSystem } from "@/src/lib/system";
import { colors, fonts } from "@/src/theme/tokens";

type Zone = { id: string; words: string };
type Hospital = { id: string; name: string; zone: string; words: string };
type Page = { hospitals: Hospital[]; suggested: string; zones: Zone[] };
const SHOWN = 40;      // as many as fit a list one can read; typing finds the others

export function TimeZoneSheet({ orgId, onClose }: { orgId: string; onClose: () => void }) {
  const [page, setPage] = useState<Page | null>(null);
  const [failed, setFailed] = useState("");
  const [tries, setTries] = useState(0);
  const [at, setAt] = useState<Hospital | null>(null);
  const [zone, setZone] = useState("");
  const [choosing, setChoosing] = useState(false);
  const [typed, setTyped] = useState("");
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");

  useEffect(() => {
    let here = true;
    setFailed("");
    api.get<Page>(`/org/${orgId}/time-zone`).then((r) => {
      if (!here) return;
      setPage(r.data);
      if (r.data.hospitals.length === 1) { setAt(r.data.hospitals[0]); setZone(r.data.hospitals[0].zone || r.data.suggested); }
    }).catch((e) => { if (here) setFailed(errorText(e, "Couldn't load the time zone. Please try again.")); });
    return () => { here = false; };
  }, [orgId, tries]);

  const words = page?.zones.find((z) => z.id === zone)?.words || "";
  const found = useMemo(() => {
    const parts = typed.trim().toLowerCase().split(/\s+/).filter(Boolean);
    return (page?.zones ?? []).filter((z) => parts.every((p) => `${z.words} ${z.id.replace(/_/g, " ")}`.toLowerCase().includes(p)));
  }, [page, typed]);
  // The same moment for a patient who is away; London for a hospital that shares Dubai's clock.
  const example = useMemo(() => {
    if (!zone) return null;
    const moment = momentAt(zone, "2026-12-31", "10:30");
    const away = ["Asia/Dubai", "Europe/London"].find((z) => clockIn(z, moment).getTime() !== clockIn(zone, moment).getTime());
    return away ? twoClocks(moment, zone, away) : null;
  }, [zone]);

  const save = async () => {
    if (!at || !zone || busy) return;
    setBusy(true); setError("");
    try {
      await api.put(`/org/${orgId}/time-zone`, { zone, site_id: at.id || undefined });
      await askSystem();      // this phone's own "today" too
      say(`${at.name}: ${words} is saved.`);
      onClose();
    } catch (e) { setError(errorText(e, "Couldn't save the time zone.")); setBusy(false); }
  };

  return (
    <Sheet open onClose={onClose} title={at?.name || "Time zones"}>
      {failed ? <ErrorCard message={failed} onRetry={() => setTries((n) => n + 1)} /> : !page ? <Loading /> : !at ? (
        <ListGroup testID="zone-hospitals" title="Hospitals in your network" note={page.hospitals.length ? undefined : "Add a hospital first. Each one has its own time zone."}>
          {page.hospitals.map((h) => (
            <Pressable key={h.id} testID={`zone-of-${h.id}`} accessibilityRole="button" onPress={() => { setAt(h); setZone(h.zone || page.suggested); }} style={s.row}>
              <View style={{ flex: 1, minWidth: 0 }}><Body weight="600">{h.name}</Body><Small style={{ marginTop: 2 }}>{h.words || "Not chosen yet"}</Small></View>
              <ChevronRight size={18} color={colors.mutedFg} />
            </Pressable>
          ))}
        </ListGroup>
      ) : (
        <View style={{ gap: 14 }}>
          <Field label="Time zone">
            <Pressable testID="zone-box" accessibilityRole="button" accessibilityLabel={`Time zone: ${words || "choose"}`} onPress={() => { setChoosing((x) => !x); setTyped(""); }} style={s.box}>
              <Body style={{ flex: 1 }} color={words ? colors.foreground : colors.mutedFg}>{words || "Choose"}</Body>
              <ChevronDown size={18} color={colors.mutedFg} />
            </Pressable>
          </Field>
          {choosing ? (
            <View>
              <KitInput testID="zone-search" value={typed} onChangeText={setTyped} placeholder="Type a country or city" autoFocus autoCorrect={false} />
              {found.slice(0, SHOWN).map((z) => (
                <Pressable key={z.id} testID={`zone-${z.id}`} accessibilityRole="button" accessibilityState={{ selected: z.id === zone }} onPress={() => { setZone(z.id); setChoosing(false); setError(""); }} style={s.row}>
                  <Body style={{ flex: 1 }}>{z.words}</Body>{z.id === zone ? <Check size={18} color={colors.primary} /> : null}
                </Pressable>
              ))}
              {!found.length ? <Small style={{ marginTop: 10 }}>Nothing found. Try the largest city of that country.</Small>
                : found.length > SHOWN ? <Small style={{ marginTop: 10 }}>{`${found.length - SHOWN} more. Type to find them.`}</Small> : null}
            </View>
          ) : (
            <>
              {!at.zone && zone ? <Small testID="zone-suggested">{`This is the time zone of your phone (${cityOf(zone)}). It counts once you save it.`}</Small> : null}
              <Small>Used for “today”, “late” and reminders of visits. No saved date changes.</Small>
              {example ? <View>
                <Eyebrow>What a travelling patient sees</Eyebrow>
                <View testID="zone-example" style={s.example}>
                  <Body><Body style={{ fontFamily: fonts.semibold }}>{`31 Dec, ${example.there}`}</Body> at the hospital</Body>
                  <Small style={{ marginTop: 3 }}>{example.here}</Small>
                </View>
              </View> : null}
              {error ? <Small testID="zone-error" color={colors.destructive}>{error}</Small> : null}
              <PrimaryButton label="Save" gradient={false} loading={busy} disabled={!zone || zone === at.zone} onPress={() => void save()} />
            </>
          )}
        </View>
      )}
    </Sheet>
  );
}

const s = StyleSheet.create({
  row: { minHeight: 48, flexDirection: "row", alignItems: "center", gap: 10, paddingVertical: 10, borderBottomWidth: StyleSheet.hairlineWidth, borderBottomColor: colors.border },
  box: { minHeight: 48, flexDirection: "row", alignItems: "center", gap: 10, borderWidth: 1, borderColor: colors.border, borderRadius: 12, paddingHorizontal: 14, backgroundColor: colors.card },
  example: { marginTop: 8, borderWidth: 1, borderColor: colors.border, borderRadius: 14, padding: 14, backgroundColor: colors.card },
});
