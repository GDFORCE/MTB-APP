// "Before your first patient" (owner, 2026-12-28, no. 254): a PI or CRC reads it once, and the audit trail keeps the day.
// Each of the three lines opens its text and is ticked by reading it. "Later" lets them go on; it is asked again next time.
import React, { useEffect, useState } from "react";
import { Pressable, ScrollView, StyleSheet, useWindowDimensions, View } from "react-native";
import { BookOpen, Check, ChevronDown, ChevronUp } from "lucide-react-native";
import { errorText } from "@/src/api/errorText";
import { BlurCard } from "@/src/components/BlurCard";
import { Small } from "@/src/components/ui";
import { colors, radii } from "@/src/theme/tokens";
import { askGuides, guideDone, type Guides } from "./api";

const PARTS: [string, string[]][] = [
  ["How a visit is recorded", [
    "Open the patient and tap the visit. Choose what happened and the day it really happened.",
    "The later dates are worked out from that day. Check them against the protocol.",
    "A missed visit, or one outside its days, needs a short reason.",
    "A wrong entry can be corrected. What was there before stays in History.",
  ]],
  ["What to do when a patient leaves", [
    "Open a visit and choose Screen failure, Withdrawn or Dropout, with the day.",
    "The later visits are cancelled. A last visit that the protocol asks for stays.",
    "The PI is told. If it was a mistake, you can undo it.",
  ]],
  ["What the app does not do", [
    "It does not decide if a patient may join or go on. You decide.",
    "It sends no reports to the sponsor, the ethics committee or the authorities.",
    "It does not replace the patient's file at the hospital.",
    "Messages are not for emergencies: nobody watches them all the time.",
  ]],
];

export function BeforePatient() {
  const [guides, setGuides] = useState<Guides | null>(null);
  const [open, setOpen] = useState<number | null>(null);
  const [read, setRead] = useState<number[]>([]);
  const [busy, setBusy] = useState(false), [error, setError] = useState("");
  const { height } = useWindowDimensions();
  useEffect(() => { let alive = true; void askGuides().then((g) => { if (alive) setGuides(g); }); return () => { alive = false; }; }, []);
  if (!guides?.before_patient) return null;
  const done = async () => {
    setBusy(true); setError("");
    try { await guideDone("before_patient", "read"); setGuides(null); }
    catch (e) { setError(errorText(e, "Couldn't save this. Check your internet and try again.")); }
    finally { setBusy(false); }
  };
  const left = PARTS.length - read.length;
  return (
    <BlurCard testID="before-patient" icon={BookOpen} title={guides.has_patients ? "Before your next patient" : "Before your first patient"}
      message="You enter what happened. The app works out the dates. You always check them against the protocol."
      error={error} busy={busy} onBack={() => setGuides(null)}
      actions={[{ label: left ? "Read all three first" : "I have read this", go: () => void done(), disabled: left > 0 }, { label: "Later", go: () => setGuides(null) }]}>
      <ScrollView nestedScrollEnabled style={[s.list, { maxHeight: Math.max(150, height * 0.42) }]}>
        {PARTS.map(([title, lines], i) => {
          const ticked = read.includes(i), on = open === i;
          return <View key={title} style={s.part}>
            <Pressable testID={`guide-${i + 1}`} accessibilityRole="button" accessibilityState={{ expanded: on, checked: ticked }}
              onPress={() => { setOpen(on ? null : i); if (!ticked) setRead([...read, i]); }} style={s.head}>
              <View style={[s.box, ticked && s.boxOn]}>{ticked ? <Check size={13} color={colors.white} strokeWidth={3} /> : null}</View>
              <Small weight="700" color={colors.foreground} style={{ flex: 1 }}>{title}</Small>
              {on ? <ChevronUp size={18} color={colors.mutedFg} /> : <ChevronDown size={18} color={colors.mutedFg} />}
            </Pressable>
            {on ? lines.map((line) => <Small key={line} style={s.line}>{line}</Small>) : null}
          </View>;
        })}
      </ScrollView>
    </BlurCard>
  );
}

const s = StyleSheet.create({
  list: { alignSelf: "stretch", flexGrow: 0, marginTop: 12 },
  part: { borderTopWidth: 1, borderTopColor: colors.border, paddingBottom: 2 },
  head: { minHeight: 46, flexDirection: "row", alignItems: "center", gap: 10 },
  box: { width: 20, height: 20, borderRadius: radii.sm, borderWidth: 2, borderColor: colors.primary, alignItems: "center", justifyContent: "center" },
  boxOn: { backgroundColor: colors.primary },
  line: { marginLeft: 30, marginBottom: 8, lineHeight: 19 },
});
