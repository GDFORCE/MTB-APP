// Questions in one place, and only for doubts:
// - what the protocol does not state (reviewer questions);
// - questions staff raise about a rule;
// - calculations that could not finish for this participant (clarifications).
// Nobody is asked for a date. Answers are saved as answers.json, and the map-drawing stage applies them in its next
// correction. Open questions look like kit's decision cards (violet); answered ones become a plain card.
import React, { useState } from "react";
import { Pressable, StyleSheet, Text, TextInput, View } from "react-native";
import { fonts } from "@/src/theme/tokens";
import { FOCUS as G } from "../kit/focus";
import { FlowButton } from "../kit/FlowScreen";
import { Banner, Chip, s, SectionHead } from "./FlowmapForms";
import { Tags } from "./FlowTimeline";
import { answerQuestion, questionRows, raiseQuestion, type Answers, type QuestionRow } from "./model";
import { namesOf, short } from "./timeline";
import type { FlowMap, FollowResult, Graph } from "./types";

const KIND_TITLE: Record<QuestionRow["kind"], string> = {
  reviewer: "Not stated in the protocol",
  staff: "Raised by staff",
  clarification: "Could not be worked out for this participant",
};

function QuestionCard({ row, role, label, onAnswer }: {
  row: QuestionRow; role: string; label: (id?: string) => string | undefined; onAnswer: (text: string) => string | undefined;
}) {
  const [text, setText] = useState("");
  const [error, setError] = useState<string | undefined>();
  const where = [...new Set((row.where ?? []).map((w) => label(w.split(".")[1])).filter(Boolean))];
  const about = label(row.about);
  const context = [where.length ? `Used in ${where.join(", ")}` : about ? `About ${about}` : "",
    row.raisedBy ? `raised by ${row.raisedBy.toUpperCase()}` : "", row.affects ? "affects this schedule" : ""].filter(Boolean).join(" · ");
  if (row.answer) return <View style={[s.card, { gap: 6 }]} testID={`question-${row.id}`}>
    <Tags tags={[{ text: "Answered", tone: "green" }]} />
    <Text style={s.title}>{row.text}</Text>
    <Text style={q.answer}>“{row.answer.text}”</Text>
    <Text style={s.meta}>{row.answer.by.toUpperCase()}, {short(row.answer.date)} · {row.kind === "clarification"
      ? "the calculation is corrected from it." : "applied at the next map correction."}</Text>
  </View>;
  return <View style={q.card} testID={`question-${row.id}`}>
    <Text style={q.eyebrow}>{row.id.startsWith("clarify:") ? "Calculation" : row.id}{about ? ` · ${about}` : ""}</Text>
    <Text style={q.text}>{row.text}</Text>
    {!!context && <Text style={s.meta}>{context.charAt(0).toUpperCase() + context.slice(1)}</Text>}
    <TextInput value={text} onChangeText={setText} placeholder="Your answer (cite the protocol where you can)"
      multiline style={[s.input, { marginTop: 10, minHeight: 64 }]} accessibilityLabel={`Answer to ${row.id}`} />
    {!!error && <Text style={[s.error, { marginTop: 6 }]}>{error}</Text>}
    <Pressable accessibilityRole="button" style={q.answerButton}
      onPress={() => { const e = onAnswer(text); setError(e); if (!e) setText(""); }}>
      <Text style={q.answerButtonText}>Answer as {role.toUpperCase()}</Text>
    </Pressable>
  </View>;
}

export function QuestionsPanel({ map, graph, result, answers, role, today, about, onAnswers, onMap }: {
  map: FlowMap; graph: Graph; result?: FollowResult; answers: Answers; role: string; today: string; about?: string;
  onAnswers: (a: Answers) => void; onMap: (m: FlowMap) => void;
}) {
  const rows = questionRows(map, answers, result);
  const names = namesOf(graph).label;
  const label = (id?: string) => (id ? names[id] ?? id : undefined);
  const steps = graph.nodes.filter((n) => n.type === "step");
  const [target, setTarget] = useState<string | undefined>(about);
  const [question, setQuestion] = useState("");
  const [error, setError] = useState<string | undefined>();
  const open = rows.filter((r) => !r.answer).length;
  return <View>
    <View style={s.banners}>
      <Banner tone={open ? "violet" : "green"} title={open ? `${open} open question${open === 1 ? "" : "s"}.` : "No open questions."}
        text="Questions are doubts about what the protocol means. Dates are never asked: the map works them out." />
    </View>
    {(["reviewer", "staff", "clarification"] as const).map((kind) => {
      const list = rows.filter((r) => r.kind === kind);
      if (!list.length) return null;
      const waiting = list.filter((r) => !r.answer).length;
      return <View key={kind}>
        <SectionHead title={KIND_TITLE[kind]} right={waiting ? `${waiting} open` : "all answered"} />
        <View style={{ gap: 10, marginTop: 6 }}>
          {list.map((row) => <QuestionCard key={row.id} row={row} role={role} label={label} onAnswer={(text) => {
            const next = answerQuestion(answers, row.id, text, role, today);
            if (!next.ok) return next.error;
            onAnswers(next.answers);
            return undefined;
          }} />)}
        </View>
      </View>;
    })}
    <SectionHead title="Ask a question about a rule" />
    <View style={{ gap: 10, marginTop: 6 }} testID="raise-question">
      <Text style={s.meta}>Pick the visit, task or check it is about. It goes to the reviewer with that box.</Text>
      <View style={s.row}>{steps.map((n) => <Chip key={n.id} label={n.label} on={target === n.id.replace("steps.", "")}
        onPress={() => setTarget(n.id.replace("steps.", ""))} />)}</View>
      <TextInput value={question} onChangeText={setQuestion} multiline placeholder="What is unclear?"
        style={[s.input, { minHeight: 64 }]} accessibilityLabel="Your question" />
      {!!error && <Text style={s.error}>{error}</Text>}
      <FlowButton label="Send to the reviewer" onPress={() => {
        if (!target) { setError("Pick what the question is about."); return; }
        const next = raiseQuestion(map, question, target, role, today);
        if (!next.ok) { setError(next.error); return; }
        setError(undefined); setQuestion(""); onMap(next.map);
      }} />
    </View>
    {Object.keys(answers).length > 0 && <View style={s.card}>
      <Text style={s.title}>answers.json</Text>
      <Text style={s.meta}>Saved with the map; the drawing stage applies these in its next correction.</Text>
      <Text selectable style={[s.meta, { fontFamily: fonts.mono }]}>{JSON.stringify(answers, null, 1)}</Text>
    </View>}
  </View>;
}

const q = StyleSheet.create({
  card: { borderWidth: 1.5, borderColor: "#B9AEE6", backgroundColor: "#FBFAFF", borderRadius: 12, padding: 12 },
  eyebrow: { color: G.violetInk, fontFamily: fonts.semibold, fontSize: 11, letterSpacing: 1.2, textTransform: "uppercase" },
  text: { color: G.ink, fontFamily: fonts.semibold, fontSize: 16, lineHeight: 22, marginTop: 4, marginBottom: 2 },
  answer: { color: G.ink, fontFamily: fonts.regular, fontSize: 14, lineHeight: 20 },
  answerButton: { alignSelf: "stretch", marginTop: 10, minHeight: 44, borderRadius: 10, borderWidth: 1, borderColor: G.violet,
                  alignItems: "center", justifyContent: "center", paddingHorizontal: 12, backgroundColor: "#FFFFFF" },
  answerButtonText: { color: G.violetInk, fontFamily: fonts.semibold, fontSize: 15 },
});
