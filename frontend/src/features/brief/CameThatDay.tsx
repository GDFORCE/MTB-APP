// The patient left on a day one of their visits could take place: asked before the visit is cancelled with the others.
// Drawn inside the pop-up it belongs to: two pop-ups open together do not work on every phone.
import React from "react";
import { CalendarCheck } from "lucide-react-native";
import { BlurCard } from "@/src/components/BlurCard";
import { short } from "./record";

export type Came = { visit: string; n: number; name: string };

export function CameThatDay({ came, day, how, saving, error, onAnswer, onBack }: {
  came: Came; day: string; how: string; saving: boolean; error?: string; onAnswer: (tookPlace: boolean) => void; onBack: () => void;
}) {
  return <BlurCard testID="came-that-day" icon={CalendarCheck} title={`Did ${came.name} take place on ${short(day).replace(/ \d{4}$/, "")}?`}
    message={`You are saving “${how}” for this day. If the patient came for the visit, it is saved as done too.`} busy={saving} error={error} onBack={onBack}
    actions={[{ label: "Yes, it took place", go: () => onAnswer(true) }, { label: "No, cancel it", go: () => onAnswer(false) }]} />;
}
