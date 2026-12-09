// Screens' building blocks for the protocol as code: the review a person approves (Add Trial and the trial's schedule
// screen), a participant's schedule as the server worked it out, and the small forms that enter what happened.
import React, { useCallback, useEffect, useState } from "react";
import { Pressable, Text, TextInput, View } from "react-native";
import { flowStyles as f } from "../kit/FlowScreen";
import { FOCUS as G } from "../kit/focus";
import { Banner, Chip, s, SectionHead } from "../flowmap/FlowmapForms";
import { errorText, getAnalyzedRuleBook } from "./api";
import { ProgramVisitTree } from "./ProgramVisitTree";
import {
  dmyToIso, inputKind, scheduleRows, short, statusText, whenText, type InputSpec, type ProgramResult, type ProgramReview,
  type RuleBookSummary,
} from "./model";

/** DD/MM/YYYY as typed, with the slashes put in. */
export function formatDmy(value: string): string {
  const digits = value.replace(/\D/g, "").slice(0, 8);
  return [digits.slice(0, 2), digits.slice(2, 4), digits.slice(4)].filter(Boolean).join("/");
}

export function DateField({ label, value, onChange, testID }: { label: string; value: string; onChange: (v: string) => void; testID?: string }) {
  const bad = !!value.trim() && value.length >= 10 && !dmyToIso(value);
  return <View style={s.field}>
    <Text style={s.label}>{label}</Text>
    <TextInput testID={testID} value={value} onChangeText={(v) => onChange(formatDmy(v))} placeholder="DD/MM/YYYY"
      placeholderTextColor={G.muted} keyboardType="number-pad" maxLength={10} style={s.input} />
    {bad && <Text style={s.error}>Not a real date.</Text>}
  </View>;
}

/** One value of an input, in the form its type takes. */
export function ValueField({ spec, value, onChange }: { spec: InputSpec; value: string; onChange: (v: string) => void }) {
  const kind = inputKind(spec);
  if (kind === "date") return <DateField label="Date" value={value} onChange={onChange} />;
  if (kind === "choice" || kind === "yes_no") {
    const options = kind === "yes_no" ? ["yes", "no"] : (spec.choices ?? []);
    return <View style={s.row}>{options.map((o) => <Chip key={o} label={kind === "yes_no" ? (o === "yes" ? "Yes" : "No") : o}
      on={value === o} onPress={() => onChange(o)} testID={`program-choice-${spec.id}-${o}`} />)}</View>;
  }
  return <TextInput value={value} onChangeText={onChange} keyboardType={kind === "number" ? "decimal-pad" : "default"}
    placeholder={kind === "number" ? `Number${spec.unit ? ` (${spec.unit})` : ""}` : "Value"} placeholderTextColor={G.muted}
    style={s.input} />;
}

/** Enter one input: its value and the day it happened or was decided (for a date input, the date is the value). */
export function InputForm({ spec, onSave, saving }: { spec: InputSpec; onSave: (value: unknown, date: string) => void; saving?: boolean }) {
  const kind = inputKind(spec);
  const [value, setValue] = useState("");
  const [day, setDay] = useState("");
  const valueIso = kind === "date" ? dmyToIso(value) : null;
  const dayIso = kind === "date" ? valueIso : dmyToIso(day);
  const ready = !!dayIso && (kind === "date" || value.trim() !== "");
  return <View style={s.card} testID={`program-input-${spec.id}`}>
    <Text style={s.title}>{spec.name || spec.id}</Text>
    {!!spec.by && <Text style={s.meta}>Entered by: {spec.by}</Text>}
    <ValueField spec={spec} value={value} onChange={setValue} />
    {kind !== "date" && <DateField label="The day it happened or was decided" value={day} onChange={setDay} />}
    <Pressable accessibilityRole="button" disabled={!ready || saving} onPress={() => {
      if (!dayIso) return;
      onSave(kind === "date" ? valueIso : kind === "number" ? Number(value) : value, dayIso);
      setValue(""); setDay("");
    }} style={[s.button, (!ready || saving) && { opacity: 0.4 }]}>
      <Text style={s.buttonText}>Save</Text>
    </Pressable>
  </View>;
}

/** A participant's schedule as the server worked it out: every visit, its status, its date or window, why. */
export function ScheduleList({ result, limit }: { result: ProgramResult; limit?: number }) {
  if (result.error) return <View style={s.banners}><Banner tone="red" title="The schedule could not be worked out." text={result.error} /></View>;
  const rows = scheduleRows(result);
  const shown = limit ? rows.slice(0, limit) : rows;
  return <View>
    {(result.problems ?? []).length > 0 && <View style={s.banners}>
      <Banner tone="amber" title="The program's answer has problems:" text={(result.problems ?? []).join("; ")} />
    </View>}
    {result.ended && <View style={s.banners}>
      <Banner tone="violet" title={`Participation ends on ${short(result.ended.date)}.`} text={result.ended.why || ""} />
    </View>}
    {shown.map((e) => <View key={`${e.visit}#${e.n ?? 1}`} style={s.line} testID={`program-row-${e.visit}-${e.n ?? 1}`}>
      <View style={{ flex: 1, gap: 2 }}>
        <Text style={[s.title, e.status === "cancelled" && { color: G.muted, textDecorationLine: "line-through" }]}>
          {(e.name || e.visit) + ((e.n ?? 1) > 1 ? ` (${e.n})` : "")}
        </Text>
        {!!e.because && <Text style={s.meta}>{e.because}</Text>}
        {!!e.activities?.length && <Text style={s.meta}>{e.activities.join(" · ")}</Text>}
      </View>
      <View style={{ alignItems: "flex-end", maxWidth: "48%" }}>
        <Text style={s.lineValue}>{whenText(e) || "—"}</Text>
        <Text style={[s.meta, e.status === "waiting" && { color: G.amberText }]}>{statusText(e.status)}</Text>
      </View>
    </View>)}
    {limit && rows.length > limit && <Text style={[f.hint, { marginTop: 8 }]}>And {rows.length - limit} more.</Text>}
    {(result.notes ?? []).map((n) => <Text key={n} style={[f.hint, { marginTop: 8 }]}>{n}</Text>)}
  </View>;
}

type ReviewPanelProps = {
  review: ProgramReview & { fileSha256?: string }; answers: Record<string, unknown>; onAnswer?: (name: string, value: string) => void;
  editable: boolean;
};

export function ReviewPanel(props: ReviewPanelProps) {
  const { state, ruleBook } = props.review;
  const sha = props.review.fileSha256;
  const [showChecks, setShowChecks] = useState(false);
  const [reloaded, setReloaded] = useState<{ sha: string; book: RuleBookSummary } | null>(null);
  const [loading, setLoading] = useState(false);
  const [error, setError] = useState("");
  const book = !ruleBook.paths && reloaded && reloaded.sha === sha ? reloaded.book : ruleBook;
  const loadVisitTree = useCallback(async () => {
    if (!sha) return;
    setLoading(true);
    setError("");
    try {
      setReloaded({ sha, book: await getAnalyzedRuleBook(sha) });
    } catch (e) {
      setError(errorText(e, "Couldn't load the visit tree."));
    } finally {
      setLoading(false);
    }
  }, [sha]);
  useEffect(() => {
    if (!book.paths && sha) void loadVisitTree();
  }, [book.paths, sha, loadVisitTree]);
  const status = [`${state.tests.passed} of ${state.tests.of} tests passed`];
  if (state.rulesNotExercised.length) status.push(`${state.rulesNotExercised.length} rules still need test coverage`);
  if (state.settings.unanswered.length) status.push(`${state.settings.unanswered.length} settings to answer`);
  return <View>
    <View style={s.banners}>
      <Banner tone={state.readyForUse ? "green" : "amber"} title={state.readyForUse ? "Ready for approval" : "Approval blocked"}
        text={status.join(" · ")} />
      {ruleBook.document.partial && <Banner tone="amber" title="Partial protocol" text={ruleBook.document.note} />}
    </View>
    <View style={[f.chips, { marginTop: 14 }]} accessibilityRole="tablist">
      {([["Visit tree", false], ["Checks", true]] as const).map(([label, checks]) => {
        const on = showChecks === checks;
        return <Pressable key={label} accessibilityRole="tab" accessibilityState={{ selected: on }}
          onPress={() => setShowChecks(checks)} style={[f.chip, on && f.chipOn]}>
          <Text style={[f.chipText, on && f.chipTextOn]}>{label}</Text>
        </Pressable>;
      })}
    </View>
    {showChecks ? <ProgramChecks {...props} /> : !book.paths && sha ? <View style={s.banners}>
      <Pressable accessibilityRole="button" disabled={loading} onPress={loadVisitTree} style={s.button}>
        <Text style={s.buttonText}>{loading ? "Loading…" : "Load visit tree"}</Text>
      </Pressable>
      {!!error && <Text style={s.error}>{error}</Text>}
    </View> : <ProgramVisitTree book={book} />}
  </View>;
}

function ProgramChecks({ review, answers, onAnswer, editable }: ReviewPanelProps) {
  const { state, ruleBook } = review;
  const [showBook, setShowBook] = useState(false);
  const verdicts = Object.values(state.verdicts.reduce<Record<string, { test?: string; verdict?: string; why?: string; n: number }>>(
    (acc, v) => { const k = `${v.test}|${v.verdict}|${v.why}`; acc[k] = { ...v, n: (acc[k]?.n ?? 0) + 1 }; return acc; }, {}));
  return <View>
    <View style={s.banners}>
      {state.blockers.filter((item) => !item.startsWith("No test exercises rule(s)")).map((item) =>
        <Text key={item} style={s.error}>{item}</Text>)}
      {state.warnings.map((warning) => <Text key={warning} style={s.meta}>{warning}</Text>)}
    </View>

    {state.settings.declared.length > 0 && <>
      <SectionHead title="What the protocol does not state" right={`${state.settings.unanswered.length} to answer`} />
      {state.settings.declared.map((setting) => {
        const value = answers[setting.name] == null ? "" : String(answers[setting.name]);
        return <View key={setting.name} style={s.card} testID={`program-setting-${setting.name}`}>
          <Text style={s.title}>{setting.question || setting.name}</Text>
          {!!setting.why && <Text style={s.meta}>{setting.why}</Text>}
          {setting.choices?.length
            ? <View style={s.row}>{setting.choices.map((c) => <Chip key={String(c)} label={String(c)} on={value === String(c)}
                onPress={() => editable && onAnswer?.(setting.name, String(c))} />)}</View>
            : <TextInput editable={editable} value={value} onChangeText={(v) => onAnswer?.(setting.name, v)}
                placeholder="Answer" placeholderTextColor={G.muted} style={s.input} />}
        </View>;
      })}
    </>}

    <SectionHead title="Tests" right={`${state.tests.passed} of ${state.tests.of} pass`} />
    <Text style={f.hint}>
      {`${state.tests.written} tests were written from the protocol by a separate request that never saw the program. ${state.tests.rejected} were rejected by the judge as not following the protocol; ${state.tests.unusable} could not be used; ${state.tests.onHold} are on hold.`}
    </Text>
    {state.failuresLeft.slice(0, 12).map((m) => <Text key={m} style={[s.error, { marginTop: 6 }]}>{m}</Text>)}
    {state.onHold.map((h) => <View key={h.test} style={s.banners}>
      <Banner tone="violet" title={`On hold (${h.test}):`} text={h.question || h.about || ""} />
    </View>)}
    {verdicts.length > 0 && <View style={{ marginTop: 10 }}>
      <Text style={s.label}>What the judge decided</Text>
      {verdicts.map((v) => <Text key={`${v.test}${v.verdict}${v.why}`} style={[s.meta, { marginTop: 4 }]}>
        {`${v.test}: ${String(v.verdict).replace(/_/g, " ")}${v.n > 1 ? ` (${v.n})` : ""}. ${v.why ?? ""}`}
      </Text>)}
    </View>}
    {state.missingFromRuleBook.length > 0 && <View style={s.banners}>
      <Banner tone="amber" title="The test writer found these in the protocol, but the rule book lacks them:"
        text={state.missingFromRuleBook.map((m) => m.text).join("; ")} />
    </View>}

    {state.typical.map((t) => <View key={t.id}>
      <SectionHead title="A typical participant" right={t.about} />
      <ScheduleList result={t.result} />
    </View>)}

    <SectionHead title="Rule book details" right={`${ruleBook.visits.length} visits · ${ruleBook.rules.length} rules · ${ruleBook.inputs.length} inputs`} />
    <Pressable accessibilityRole="button" accessibilityState={{ expanded: showBook }} onPress={() => setShowBook((v) => !v)} hitSlop={8}>
      <Text style={[s.bannerAction, { color: G.accent }]}>{showBook ? "Hide details" : "Show details"}</Text>
    </Pressable>
    {showBook && <View>
      {state.rulesNotExercised.length > 0 && <Text style={[s.error, { marginTop: 6 }]}>
        {`Rules without test coverage: ${state.rulesNotExercised.join(", ")}.`}
      </Text>}
      <Text style={[s.label, { marginTop: 14 }]}>What the site enters</Text>
      {ruleBook.inputs.map((i) => <Text key={i.id} style={[s.meta, { marginTop: 4 }]}>
        {`${i.id} ${i.name ?? ""} (${i.type ?? "?"}${i.choices?.length ? `: ${i.choices.join(" / ")}` : ""})`}
      </Text>)}
      <Text style={[s.label, { marginTop: 14 }]}>Rules</Text>
      {ruleBook.rules.map((r) => <Text key={r.id} style={[s.meta, { marginTop: 4 }]}>
        {`${r.id} ${r.name ?? ""}${r.page ? ` (p${r.page})` : ""}: ${r.text ?? ""}`}
      </Text>)}
      {ruleBook.questions.length > 0 && <>
        <Text style={[s.label, { marginTop: 14 }]}>Questions step 2 raised</Text>
        {ruleBook.questions.map((q, i) => <Text key={q.id ?? i} style={[s.meta, { marginTop: 4 }]}>{`${q.id ?? ""} ${q.question ?? ""} ${q.why ?? ""}`}</Text>)}
      </>}
      {ruleBook.problems.length > 0 && <>
        <Text style={[s.label, { marginTop: 14 }]}>Open problems in the rule book</Text>
        {ruleBook.problems.slice(0, 40).map((p, i) => <Text key={i} style={[p.level === "blocking" ? s.error : s.meta, { marginTop: 4 }]}>
          {`${p.level}: ${p.message ?? p.code}`}
        </Text>)}
      </>}
      {ruleBook.excluded.length > 0 && <Text style={[s.meta, { marginTop: 14 }]}>
        {`${ruleBook.excluded.length} requirement(s) were left out because they decide no visit, date or action at a visit.`}
      </Text>}
    </View>}
  </View>;
}
