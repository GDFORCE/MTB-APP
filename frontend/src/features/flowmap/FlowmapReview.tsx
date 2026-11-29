// The flowchart a reviewer checks before approving a map, in the patient timeline's look:
// - each lane is a section, its steps a rail of dots (as kit's schedule preview shows visits);
// - the rules that change the schedule are listed with an event diamond, their condition in plain words;
// - the checker's result is a banner on top; the reviewer questions are in the Questions tab.
// Every lane, step and rule shows its page quote.
import React, { useState } from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";
import { fonts } from "@/src/theme/tokens";
import { FOCUS as G } from "../kit/focus";
import { Banner, s, SectionHead } from "./FlowmapForms";
import { FlowSheet } from "../kit/FlowScreen";
import { Tags } from "./FlowTimeline";
import { VisitWorkList } from "./FlowmapSchedule";
import type { Graph, GraphEdge, GraphNode, Problem } from "./types";

const KIND_WORD: Record<string, string> = {
  VISIT: "Visit", CONTACT: "Contact", PROCEDURE: "Procedure", SAMPLE: "Sample", DOSE: "Dose", DISPENSE: "Dispense",
  TASK: "Task", NOTIFY: "Notify", DECISION: "Decision", CHECK: "Check", END: "End",
  STOP: "Stops", PAUSE: "Pauses", ADD: "Adds", SUBSTITUTE: "Replaces", MOVE: "Moves", "CHANGE-INTERVAL": "Changes the interval",
  SWITCH: "Switches", "RE-ENTER": "Re-enters", "SET-ANCHOR": "Sets a date", "DOSE-STEP": "Changes the dose",
  "STUDY-WIDE": "Every participant", NEXT: "Then",
};
const word = (k?: string) => (k ? KIND_WORD[k] ?? k.charAt(0) + k.slice(1).toLowerCase().replace(/-/g, " ") : "");

function Quote({ source }: { source?: { page?: number; quote?: string } }) {
  if (!source?.page) return null;
  return <Text style={s.quote}>p. {source.page}: “{source.quote}”</Text>;
}

function RailRow({ dot, last, title, detail, source, tags, onPress, testID }: {
  dot: "todo" | "decision" | "event"; last: boolean; title: string; detail?: string; source?: GraphNode["source"];
  tags: { text: string; tone: "green" | "grey" | "violet" | "amber" | "red" }[]; onPress?: () => void; testID?: string;
}) {
  return <Pressable disabled={!onPress} onPress={onPress} accessibilityRole={onPress ? "button" : undefined} testID={testID}
    style={rv.row}>
    <View style={rv.railCol}><View style={DOT[dot]} />{!last && <View style={rv.rail} />}</View>
    <View style={rv.content}>
      <Text style={rv.name}>{title}</Text>
      {!!detail && <Text style={rv.meta}>{detail}</Text>}
      <Quote source={source} />
      <Tags tags={tags} />
    </View>
  </Pressable>;
}

export function FlowchartView({ graph, problems }: { graph: Graph; problems: Problem[] }) {
  // Tapping a visit that has a list of what to do (from the schedule table) opens it.
  const [open, setOpen] = useState<GraphNode | null>(null);
  const hasWork = (n: GraphNode) => !!(n.activities?.length || n.requirements?.length);
  const label = (id: string | null) => graph.nodes.find((n) => n.id === id)?.label ?? id ?? "?";
  const lanes = graph.nodes.filter((n) => n.type === "lane");
  const loose = graph.nodes.filter((n) => n.type === "step" && !n.lane);
  const blocking = problems.filter((p) => p.blocking);
  const rules = graph.edges.filter((e) => e.kind !== "NEXT" && e.to);
  const order = graph.edges.filter((e) => e.kind === "NEXT" && e.to);
  const stepRow = (n: GraphNode, i: number, all: GraphNode[]) => <RailRow key={n.id} last={i === all.length - 1}
    dot={n.kind === "DECISION" || n.kind === "CHECK" ? "decision" : "todo"} title={n.label} detail={n.detail} source={n.source}
    tags={[{ text: word(n.kind), tone: "grey" }, ...(n.fromPiece ? [{ text: n.fromPiece, tone: "violet" as const }] : [])]}
    onPress={hasWork(n) ? () => setOpen(n) : undefined} testID={`flowchart-${n.id}`} />;
  const ruleRow = (e: GraphEdge, i: number, all: GraphEdge[]) => <RailRow key={e.id ?? `${e.from}-${e.to}-${i}`} last={i === all.length - 1}
    dot="event" title={`${label(e.from)} → ${label(e.to)}`} detail={e.label ? e.label.charAt(0).toUpperCase() + e.label.slice(1) : undefined}
    source={e.source} tags={[{ text: word(e.kind), tone: "amber" }, ...(e.studyWide ? [{ text: "Every participant", tone: "violet" as const }] : [])]} />;
  return <View>
    <View style={s.banners}>
      {blocking.length
        ? <Banner tone="red" title={`${blocking.length} problem${blocking.length === 1 ? "" : "s"} block approval.`} text="Fix them, then check again." />
        : <Banner tone="green" title="Ready for review." text="Every box has its quote, every reference exists, nothing can never happen." />}
      {graph.questions.length > 0 && <Banner tone="violet" title={`${graph.questions.length} question${graph.questions.length === 1 ? "" : "s"} for the reviewer.`}
        text="What the protocol does not state. Answer them in Questions." />}
    </View>
    {problems.length > 0 && <View style={[s.card, { gap: 6 }]}>
      {problems.map((p, i) => <Text key={i} style={p.blocking ? s.error : s.meta}>{p.where}: {p.message}</Text>)}
    </View>}
    {Object.keys(graph.conventions).length > 0 && <>
      <SectionHead title="How this protocol counts" right="from the protocol's own words" />
      <Tags tags={Object.entries(graph.conventions).map(([k, v]) => ({ text: `${k}: ${typeof v === "string" ? v : JSON.stringify(v)}`, tone: "green" as const }))} />
    </>}
    {lanes.map((lane) => {
      const steps = graph.nodes.filter((n) => n.lane === lane.id);
      return <View key={lane.id}>
        <SectionHead title={lane.label} right={word(lane.kind)} />
        {!!lane.detail && <Text style={[rv.meta, { marginBottom: 4 }]}>{lane.detail.charAt(0).toUpperCase() + lane.detail.slice(1)}</Text>}
        <Quote source={lane.source} />
        <View style={{ marginTop: 10 }}>{steps.map(stepRow)}</View>
      </View>;
    })}
    {loose.length > 0 && <View>
      <SectionHead title="Events and tasks" right="added when something happens" />
      <View style={{ marginTop: 10 }}>{loose.map(stepRow)}</View>
    </View>}
    {rules.length > 0 && <View>
      <SectionHead title="What changes the schedule" right={`${rules.length} rule${rules.length === 1 ? "" : "s"}`} />
      <View style={{ marginTop: 10 }}>{rules.map(ruleRow)}</View>
    </View>}
    {order.length > 0 && <View>
      <SectionHead title="What starts what" />
      <View style={{ marginTop: 10 }}>{order.map(ruleRow)}</View>
    </View>}
    <FlowSheet visible={!!open} title={open?.label ?? ""} onClose={() => setOpen(null)}>
      {open && <VisitWorkList work={{ activities: open.activities ?? [], requirements: open.requirements ?? [] }} />}
    </FlowSheet>
  </View>;
}

const DOT = StyleSheet.create({
  todo: { width: 12, height: 12, borderRadius: 6, borderWidth: 2, borderColor: G.accent, backgroundColor: "#FFFFFF", marginTop: 5 },
  decision: { width: 11, height: 11, backgroundColor: G.violet, transform: [{ rotate: "45deg" }], marginTop: 6 },
  event: { width: 11, height: 11, backgroundColor: "#B4432A", transform: [{ rotate: "45deg" }], marginTop: 6 },
});

const rv = StyleSheet.create({
  row: { flexDirection: "row", gap: 12 },
  railCol: { width: 14, alignItems: "center" },
  rail: { flex: 1, width: 2, backgroundColor: G.line, marginTop: 4 },
  content: { flex: 1, minWidth: 0, paddingBottom: 14, gap: 2 },
  name: { color: G.ink, fontFamily: fonts.semibold, fontSize: 15, lineHeight: 20 },
  meta: { color: G.muted, fontFamily: fonts.regular, fontSize: 12, lineHeight: 17 },
});
