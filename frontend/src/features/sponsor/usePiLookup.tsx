// The PI of a site, found by email while it is typed, and compared with the site's hospital: a mistyped email that belongs
// to another hospital's PI must not open the trial for that person unnoticed (owner, 2026-12-28). Add Site and Change PI.
import React, { useEffect, useRef, useState } from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";
import { AlertTriangle, Check } from "lucide-react-native";
import { api } from "@/src/api/client";
import { cleanEmail, emailProblem } from "@/src/lib/email";
import { colors, fonts } from "@/src/theme/tokens";

export type PiAccount = { email: string; full_name: string; phone: string; organization: string; department: string; hospital: string; not_in_list: boolean; active_trials?: number };
type Answer = { key: string; pi?: PiAccount; taken?: string; failed?: boolean };

/** `status`: nothing typed or not an email yet, being asked, a PI with an account, nobody (they are invited), an account
 * that is not a PI's, or the server could not be asked (it checks again on saving). */
export function usePiLookup(email: string, site: string, on = true) {
  const typed = cleanEmail(email), place = site.trim().replace(/\s+/g, " ").toLowerCase(), key = `${typed}|${place}`;
  const [answer, setAnswer] = useState<Answer | null>(null);
  const [confirmed, setConfirmed] = useState("");      // the email and hospital the person ticked: changing either unticks
  const [round, setRound] = useState(0);
  const latest = useRef(key);
  latest.current = key;
  const asks = on && !!typed && !emailProblem(typed);
  useEffect(() => {
    if (!asks) return;
    const timer = setTimeout(async () => {
      let next: Answer = { key, failed: true };
      try {
        const { data } = await api.get("/sponsor/pi-lookup", { params: { email: typed, site: site.trim() || undefined } });
        next = data?.found ? { key, pi: { ...data.pi, email: typed } } : { key, taken: data?.taken ? data.message : undefined };
      } catch { /* the server checks the email again on saving */ }
      if (latest.current === key) setAnswer(next);
    }, 500);
    return () => clearTimeout(timer);
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [key, asks, round]);
  const now = asks && answer?.key === key ? answer : null;
  const pi = now?.pi ?? null, other = !!pi?.not_in_list, ticked = other && confirmed === key;
  return {
    status: !asks ? "idle" as const : !now ? "checking" as const : now.failed ? "failed" as const : pi ? "found" as const : now.taken ? "taken" as const : "unknown" as const,
    typed, pi, taken: now?.taken || "", other, ticked,
    tick: () => setConfirmed(ticked ? "" : key),
    /** The person still has to say that this PI is right. */
    open: other && !ticked,
    /** Ask again: the server refused because the PI's hospital changed meanwhile. */
    again: () => { setAnswer(null); setRound((n) => n + 1); },
  };
}

const possessive = (name: string) => `${name}'s`;
/** Instead of "PI found": who it is, or that they are not in this hospital's list (never where they work), with the box that says it is right. */
export function PiMatch({ lookup, site }: { lookup: ReturnType<typeof usePiLookup>; site: string }) {
  const { pi, other, ticked, tick } = lookup;
  if (!pi) return null;
  const name = pi.full_name || pi.email, here = site.trim().replace(/\s+/g, " ");
  const work = typeof pi.active_trials === "number" ? <Text testID="pi-active-trials" style={s.work}>{`Active trials on the platform: ${pi.active_trials}`}</Text> : null;
  if (!other) return <View><Text testID="pi-found" style={s.found}>{`Found: ${[name, here || pi.hospital].filter(Boolean).join(", ")}`}</Text>{work}</View>;
  return (
    <View testID="pi-other-hospital" style={s.other}>
      <View style={s.row}><AlertTriangle size={17} color={colors.warning} /><Text style={s.title}>{`This PI is not in ${possessive(here)} list.`}</Text></View>
      <Text style={s.text}>Check the email. This PI will open the trial and add patients.</Text>
      <Pressable testID="pi-is-right" accessibilityRole="checkbox" accessibilityState={{ checked: ticked }} aria-checked={ticked} onPress={tick}
        style={({ pressed }) => [s.row, s.tick, pressed && { opacity: 0.7 }]}>
        <View style={[s.box, ticked && s.boxOn]}>{ticked ? <Check size={13} color={colors.primaryFg} strokeWidth={3} /> : null}</View>
        <Text style={s.tickText}>{`Yes, this is the PI for ${here}`}</Text>
      </Pressable>
      {work}
    </View>
  );
}

const s = StyleSheet.create({
  work: { marginTop: 7, fontFamily: fonts.medium, fontSize: 13, lineHeight: 18, color: colors.mutedFg },
  found: { marginTop: 8, padding: 11, borderRadius: 12, overflow: "hidden", backgroundColor: "rgba(30,122,70,0.10)", fontFamily: fonts.regular, fontSize: 13, lineHeight: 18, color: colors.success },
  other: { marginTop: 8, padding: 12, borderRadius: 12, borderWidth: 1, borderColor: colors.warning + "4D", backgroundColor: colors.warning + "14" },
  row: { flexDirection: "row", alignItems: "flex-start", gap: 9 },
  title: { flex: 1, fontFamily: fonts.semibold, fontSize: 13.5, lineHeight: 19, color: colors.foreground },
  text: { marginTop: 5, fontFamily: fonts.regular, fontSize: 13, lineHeight: 18, color: colors.mutedFg },
  tick: { alignItems: "center", minHeight: 44, marginTop: 6 },
  tickText: { flex: 1, fontFamily: fonts.semibold, fontSize: 13.5, lineHeight: 19, color: colors.foreground },
  box: { width: 21, height: 21, borderRadius: 6, borderWidth: 1.5, borderColor: colors.mutedFg, backgroundColor: colors.card, alignItems: "center", justifyContent: "center" },
  boxOn: { borderColor: colors.primary, backgroundColor: colors.primary },
});
