import React, { useState } from "react";
import { Pressable, StyleSheet, Text, View } from "react-native";
import { ChevronDown, ChevronRight } from "lucide-react-native";
import { s } from "../flowmap/FlowmapForms";
import { FlowSheet } from "../kit/FlowScreen";
import { FOCUS as G } from "../kit/focus";
import { visitPathTree, type RuleBookSummary } from "./model";

type Decision = NonNullable<RuleBookSummary["decisions"]>[number];

export function ProgramVisitTree({ book }: { book: RuleBookSummary }) {
  const [selected, setSelected] = useState<string | null>(null);
  const [expanded, setExpanded] = useState<string | null>(null);
  const visits = new Map(book.visits.map((visit) => [visit.id, visit]));
  const decisions = book.decisions ?? [];
  const paths = book.paths ?? [];
  const tree = visitPathTree(paths);
  const onPath = new Set(paths.flatMap((path) => path.visits));
  const unplaced = book.visits.filter((visit) => !onPath.has(visit.id));
  const other = decisions.filter((decision) => !decision.at || !visits.has(decision.at));
  const name = (id: string) => visits.get(id)?.name || id;
  const open = (id: string) => { setExpanded(null); setSelected(id); };
  const visit = selected ? visits.get(selected) : undefined;

  function visitButton(id: string, detail?: string) {
    return <Pressable key={id} accessibilityRole="button" onPress={() => open(id)} style={styles.visitButton}
      testID={`program-tree-visit-${id}`}>
      <View style={styles.visitText}>
        <Text style={s.title}>{name(id)}</Text>
        {!!detail && <Text style={s.meta}>{detail}</Text>}
      </View>
      <ChevronRight size={16} color={G.accent} />
    </Pressable>;
  }

  function rows(node: typeof tree, depth: number) {
    const nextDepth = Math.min(3, depth + Number(node.children.length + node.endings.length > 1));
    const rowDecisions = decisions.filter((decision) => decision.at === node.visit);
    const detail = [visits.get(node.visit)?.when,
      rowDecisions.length > 0 ? `${rowDecisions.length} decision${rowDecisions.length === 1 ? "" : "s"}` : ""].filter(Boolean).join("\n");
    const addedVisits = rowDecisions.find((decision) =>
      decision.options.some((option) => option.adds.some((id) => !onPath.has(id) && visits.has(id))));
    return <React.Fragment key={node.visit}>
      <View style={[styles.branch, styles.connected, { marginLeft: depth * 12 }]}>
        {visitButton(node.visit, detail)}
      </View>
      {addedVisits && <Pressable accessibilityRole="button" onPress={() => {
        setSelected(node.visit); setExpanded(addedVisits.id);
      }} style={[styles.branch, styles.visitButton, { marginLeft: nextDepth * 12 }]}>
        <Text style={[s.meta, styles.visitText, styles.condition]}>{addedVisits.name}</Text>
        <ChevronRight size={16} color={G.violet} />
      </Pressable>}
      {node.endings.map((ending) => <View key={ending.id} style={[styles.branch, { marginLeft: nextDepth * 12 }]}>
          <Text style={[s.meta, styles.ending]}>Ends · {ending.label}</Text>
      </View>)}
      {node.children.map((child) => rows(child, nextDepth))}
    </React.Fragment>;
  }

  function decisionCard(decision: Decision) {
    const isOpen = expanded === decision.id;
    return <View key={decision.id} style={styles.decision}>
      <Pressable accessibilityRole="button" accessibilityState={{ expanded: isOpen }}
        onPress={() => setExpanded(isOpen ? null : decision.id)} style={styles.visitButton}>
        <Text style={[s.title, styles.visitText]}>{decision.name}</Text>
        <ChevronDown size={16} color={G.violet} />
      </Pressable>
      {isOpen && <View style={styles.children}>{decision.options.map((option) => <View key={option.id} style={[styles.branch, styles.option]}>
        <Text style={s.title}>{option.label}</Text>
        {!!option.condition && option.condition !== option.label && <Text style={s.meta}>{option.condition}</Text>}
        {option.ends && <Text style={[s.meta, styles.ending]}>Participation ends</Text>}
        {option.effects.map((effect, index) => <Text key={index} style={s.meta}>{effect}</Text>)}
        {!!option.removes.length && <Text style={s.meta}>Skip {option.removes.map(name).join(", ")}</Text>}
        {!!option.keeps.length && <Text style={s.meta}>Keep {option.keeps.map(name).join(", ")}</Text>}
        {option.adds.filter((id) => visits.has(id)).map((id) => visitButton(id, "Visit added by this decision"))}
      </View>)}</View>}
    </View>;
  }

  if (!book.paths) return <Text style={[s.meta, styles.hint]}>Reopen this review to load the visit tree.</Text>;

  return <View testID="program-visit-tree" style={styles.hint}>
    {tree.endings.map((ending) => <Text key={ending.id} style={[s.meta, styles.ending]}>Ends before the first visit · {ending.label}</Text>)}
    {tree.children.length
      ? <View style={styles.tree}>{tree.children.map((node) => rows(node, 0))}</View>
      : <Text style={[s.meta, styles.hint]}>The rule book has no resolved visit paths yet.</Text>}
    {other.length > 0 && <Pressable accessibilityRole="button" onPress={() => open("other")} style={styles.disclosure}>
      <Text style={s.title}>Decisions before or between visits</Text>
      <ChevronRight size={16} color={G.accent} />
    </Pressable>}
    {unplaced.length > 0 && <Pressable accessibilityRole="button" onPress={() => open("unplaced")} style={styles.disclosure}>
      <Text style={s.title}>Visits outside resolved paths</Text>
      <ChevronRight size={16} color={G.accent} />
    </Pressable>}
    <FlowSheet visible={!!selected} title={selected === "other" ? "Decisions and events"
      : selected === "unplaced" ? "Visits outside resolved paths" : visit?.name || ""} onClose={() => setSelected(null)}>
      {selected === "other" && other.map(decisionCard)}
      {selected === "unplaced" && unplaced.map((row) => visitButton(row.id, row.when))}
      {visit && <>
        {!!visit.when && <Text style={s.title}>{visit.when}</Text>}
        {!!visit.page && <Text style={s.meta}>Protocol page {visit.page}</Text>}
        {decisions.filter((decision) => decision.at === visit.id).map(decisionCard)}
        {!!visit.activities.length && <>
          <Text style={s.title}>Visit activities</Text>
          {visit.activities.map((activity, index) => <Text key={index} style={s.meta}>{activity}</Text>)}
        </>}
      </>}
    </FlowSheet>
  </View>;
}

const styles = StyleSheet.create({
  tree: { marginTop: 8 },
  branch: { borderLeftWidth: 2, borderLeftColor: G.line, paddingLeft: 12 },
  connected: { borderLeftColor: G.accent },
  children: { marginLeft: 12, paddingBottom: 6 },
  visitButton: { flexDirection: "row", alignItems: "center", gap: 12, paddingVertical: 10, minHeight: 44 },
  visitText: { flex: 1, minWidth: 0 },
  ending: { color: G.amberInk, paddingVertical: 6 },
  disclosure: { flexDirection: "row", alignItems: "center", justifyContent: "space-between", gap: 12,
    borderTopWidth: 1, borderTopColor: G.softLine, minHeight: 48 },
  decision: { borderWidth: 1, borderColor: G.line, borderRadius: 12, paddingHorizontal: 12, backgroundColor: G.selected },
  option: { paddingVertical: 6, gap: 4 },
  condition: { color: G.violetInk },
  hint: { marginVertical: 12 },
});
