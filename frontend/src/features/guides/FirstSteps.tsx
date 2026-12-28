// Four short pages for a new patient (owner, 2026-12-28, no. 283): once per person over Home, later under Help. They say only
// what the app really does.
import React, { useEffect, useState } from "react";
import { StyleSheet, View } from "react-native";
import { CalendarDays, FlaskConical, MessageCircle, UserRound, type LucideIcon } from "lucide-react-native";
import { BlurCard } from "@/src/components/BlurCard";
import { Small } from "@/src/components/ui";
import { colors } from "@/src/theme/tokens";
import { askGuides, guideDone } from "./api";

const PAGES: { icon: LucideIcon; line: string; more: string }[] = [
  { icon: CalendarDays, line: "Your next visit is always on Home.", more: "We remind you one day before." },
  { icon: FlaskConical, line: "All your visits are under My Trial.", more: "You see what is done and what comes next." },
  { icon: MessageCircle, line: "Write to your study team in Messages.", more: "Your study doctor and your coordinator read it there." },
  { icon: UserRound, line: "Your details and help are under Me.", more: "You find these pages again there, under Help & Support." },
];

export function FirstStepsCard({ name, again = false, onClose }: { name: string; /** Opened from Help. */ again?: boolean; onClose: (how: "read" | "skipped") => void }) {
  const [page, setPage] = useState(0);
  const last = page === PAGES.length - 1;
  const { icon, line, more } = PAGES[page];
  return (
    <BlurCard testID="first-steps" icon={icon} title={page || again ? line : `Welcome, ${name}`} message={page || again ? more : ""}
      onBack={() => (page ? setPage(page - 1) : onClose("skipped"))}
      actions={last ? [{ label: "Done", go: () => onClose("read") }]
        : [{ label: "Next", go: () => setPage(page + 1) }, { label: again ? "Close" : "Skip", go: () => onClose("skipped") }]}>
      {!page && !again ? <>
        <Small weight="700" color={colors.foreground} style={s.text}>{line}</Small>
        <Small style={s.text}>{more}</Small>
      </> : null}
      <View style={s.dots} accessibilityLabel={`Page ${page + 1} of ${PAGES.length}`}>
        {PAGES.map((p, i) => <View key={p.line} style={[s.dot, i === page && s.on]} />)}
      </View>
    </BlurCard>
  );
}

/** On Home: only for a new patient who has not seen them, on any phone. */
export function FirstSteps({ name }: { name: string }) {
  const [open, setOpen] = useState(false);
  useEffect(() => {
    let alive = true;
    void askGuides().then((g) => { if (alive && g?.first_steps) setOpen(true); });
    return () => { alive = false; };
  }, []);
  if (!open) return null;
  return <FirstStepsCard name={name} onClose={(how) => { setOpen(false); guideDone("first_steps", how).catch(() => undefined); }} />;
}

const s = StyleSheet.create({
  text: { textAlign: "center", lineHeight: 20 },
  dots: { flexDirection: "row", gap: 8, marginTop: 16 },
  dot: { width: 8, height: 8, borderRadius: 4, borderWidth: 1, borderColor: colors.primary },
  on: { backgroundColor: colors.primary },
});
