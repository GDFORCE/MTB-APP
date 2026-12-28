// ADM-08 — Audit Trail for the MTB admin: everyone's actions, patients as a number (backend/audit_trail.py).
import React from "react";
import { AuditTrail } from "@/src/features/audit/AuditTrail";
import { useAdminDrawer } from "./_layout";

export default function AuditLogs() {
  const { open, persistent } = useAdminDrawer();
  return <AuditTrail onMenu={persistent ? undefined : open} />;
}
