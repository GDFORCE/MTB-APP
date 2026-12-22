// Everyone's recorded actions for one patient, for their PI and CRC.
import React from "react";
import { useLocalSearchParams, useRouter } from "expo-router";
import { PatientHistory } from "@/src/features/audit/AuditTrail";

export default function PatientHistoryScreen() {
  const router = useRouter();
  const { id } = useLocalSearchParams<{ id: string }>();
  return <PatientHistory id={String(id)} onBack={() => router.back()} />;
}
