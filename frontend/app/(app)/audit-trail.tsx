// Audit Trail for staff: a person's own actions, or their organization's for its admin (the server decides).
import React from "react";
import { useRouter } from "expo-router";
import { AuditTrail } from "@/src/features/audit/AuditTrail";

export default function AuditTrailScreen() {
  const router = useRouter();
  return <AuditTrail onBack={() => router.back()} />;
}
