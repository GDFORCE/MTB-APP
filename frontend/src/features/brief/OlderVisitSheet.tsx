// A visit of an older trial (stored visit by visit, before protocols were read by the app), in the same pop-up as every
// other visit (VisitSheet): which PI, the allowed dates, what to do there, and what happened. It saves the visit row itself.
import React, { useState } from "react";
import { ActivityIndicator, KeyboardAvoidingView, Platform, Pressable, ScrollView, Text, View } from "react-native";
import { ChevronRight, X } from "lucide-react-native";
import { api } from "@/src/api/client";
import { MessageLayer } from "@/src/components/MessageLayer";
import { Modal } from "@/src/components/Modal";
import { endsStudy } from "@/src/features/clinical/crcHome";
import { colors } from "@/src/theme/tokens";
import { olderPatch, olderStart, type OlderResult, type OlderVisit } from "./olderVisit";
import { NotSaid, useReason } from "./ReasonPopup";
import { deviceToday, errorText } from "./recordApi";
import { DayPicker, sheetStyles as s, VISIT_RESULTS } from "./VisitSheet";
import { SeenBy, VisitToDo } from "./VisitToDo";
import { allowedDates, visitTiming } from "./visitUpdate";

export function OlderVisitSheet({ target, onClose, onSaved, onFullSchedule }: {
  target: OlderVisit; onClose: () => void; onSaved: (saved: { title: string; detail: string }) => void; onFullSchedule: () => void;
}) {
  const [today] = useState(deviceToday);
  const timing = visitTiming(target, today);
  const start = olderStart(timing.kind, today);
  const [status, setStatus] = useState<OlderResult | null>(start.status);
  const [day, setDay] = useState(start.day);
  const [saving, setSaving] = useState(false);
  const [error, setError] = useState("");
  const reason = useReason();
  const tone = timing.kind === "overdue" || timing.kind === "last" ? colors.destructive : timing.kind === "today" ? colors.primary : colors.mutedFg;
  const word = VISIT_RESULTS.find((x) => x.id === status)?.name.toLowerCase().replace("visit ", "") ?? "";
  const ready = !!status && (status !== "done" || !!day);
  const close = () => { if (!saving) onClose(); };

  const save = async () => {
    if (!ready || saving) return;
    setSaving(true); setError("");
    try {
      await reason.withReason((why) => api.patch(`/visit-instances/${target.id}`, { ...olderPatch(status!, day, today), reason: why }));
      onSaved({ title: `${target.name} saved as ${word}`, detail: target.title });
    } catch (e) {
      if (!(e instanceof NotSaid)) setError(errorText(e, "Couldn't save. Check your connection and try again."));
    } finally { setSaving(false); }
  };

  return <Modal visible transparent animationType="slide" onRequestClose={close}>
    <KeyboardAvoidingView behavior={Platform.OS === "ios" ? "padding" : undefined} style={s.backdrop}>
      <Pressable style={{ flex: 1, minHeight: 40 }} onPress={close} accessibilityLabel="Close" />
      <View style={s.sheet} testID="older-visit-sheet">
        <View style={s.handle} />
        <View style={s.head}>
          <View style={{ flex: 1 }}>
            <Text style={s.title}>{target.title}</Text>
            {!!target.subtitle && <Text style={s.meta}>{target.subtitle}</Text>}
          </View>
          <Pressable accessibilityRole="button" accessibilityLabel="Close" testID="outcome-close" onPress={close} hitSlop={8} style={s.close}>
            <X size={18} color={colors.mutedFg} /></Pressable>
        </View>

        <ScrollView style={{ flexGrow: 0, flexShrink: 1 }} contentContainerStyle={{ paddingBottom: 12 }} keyboardShouldPersistTaps="handled">
          <SeenBy pi={target.pi} />
          <View style={s.visit}>
            <View style={s.between}>
              <Text style={s.visitName}>{target.name}</Text>
              <Text style={[s.pill, { color: tone, backgroundColor: `${tone}14` }]}>{timing.label}</Text>
            </View>
            <Text style={s.meta}>{allowedDates(target) || "No date yet"}</Text>
          </View>
          <VisitToDo items={target.toDo} />

          <Text style={s.section}>WHAT HAPPENED?</Text>
          <View style={s.options}>
            {VISIT_RESULTS.map((x, i) => {
              const on = status === x.id;
              return <Pressable key={x.id} testID={`outcome-${x.id}`} accessibilityRole="radio" accessibilityState={{ checked: on }} disabled={saving}
                onPress={() => { setStatus(on ? null : x.id); setError(""); }} style={[s.option, i > 0 && s.line, on && { backgroundColor: colors.primary + "10" }]}>
                <View style={[s.radio, on && s.radioOn]} />
                <View style={{ flex: 1 }}><Text style={s.optionName}>{x.name}</Text><Text style={s.meta}>{x.about}</Text></View>
              </Pressable>;
            })}
          </View>
          {status === "done" && <>
            <Text style={s.section}>DATE IT TOOK PLACE</Text>
            <DayPicker value={day} onChange={setDay} max={today} testID="outcome-day" />
          </>}
          {status === "missed" && timing.kind === "future" && <Text style={s.warn}>This visit is not due yet.</Text>}
          {!!endsStudy(status) && <Text testID="outcome-ends-study" style={[s.warn, s.warnRed]}>{endsStudy(status)}</Text>}
        </ScrollView>

        <View style={s.foot}>
          {!!error && <Text style={s.error}>{error}</Text>}
          {!!status && <Pressable accessibilityRole="button" testID="outcome-save" disabled={!ready || saving} onPress={() => void save()}
            style={[s.save, status !== "done" && { backgroundColor: colors.destructive }, (!ready || saving) && { opacity: 0.4 }]}>
            {saving ? <ActivityIndicator color="#FFFFFF" /> : <Text style={s.saveText}>{`Save as ${word}`}</Text>}
          </Pressable>}
          <Pressable accessibilityRole="button" testID="outcome-patient" hitSlop={8} onPress={onFullSchedule} style={s.full}>
            <Text style={s.fullText}>See full schedule</Text><ChevronRight size={16} color={colors.primary} /></Pressable>
        </View>
      </View>
    </KeyboardAvoidingView>
    {reason.card()}
    <MessageLayer inWindow />
  </Modal>;
}
