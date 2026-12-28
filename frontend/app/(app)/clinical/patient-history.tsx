// Everyone's recorded actions for one patient, for their PI and CRC.
import React from "react";
import { useLocalSearchParams, useRouter } from "expo-router";
import { deviceToday } from "@/src/features/brief/recordApi";
import { today } from "@/src/lib/today";
import { PatientHistory } from "@/src/features/audit/AuditTrail";

const isoDay = (by: number) => { const d = today(); d.setDate(d.getDate() + by); return deviceToday(d); };

export default function PatientHistoryScreen() {
  const router = useRouter();
  const { id, days } = useLocalSearchParams<{ id: string; days?: string }>();
  return <PatientHistory id={String(id)} onBack={() => router.back()}
    onDays={days ? () => router.push({ pathname: "/(app)/clinical/earlier-day", params: { id: String(id), day: isoDay(-1) } } as any) : undefined} />;
}
