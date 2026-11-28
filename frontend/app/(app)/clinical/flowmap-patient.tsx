// A flow-map patient's schedule for site staff (GET/PUT /patients/{id}/flowmap). Dates are worked out on the server.
import React, { useCallback, useEffect, useState } from "react";
import { useLocalSearchParams, useRouter } from "expo-router";
import { useAuth } from "@/src/auth/AuthContext";
import { FlowmapPatientView } from "@/src/features/flowmap/FlowmapPatientView";
import { confirmRuntimeRule, errorText, getPatientFlowmap, savePatientFlowmap, type FlowmapPatientRecord } from "@/src/features/flowmap/patients";

export default function FlowmapPatientScreen() {
  const router = useRouter();
  const { id } = useLocalSearchParams<{ id: string }>();
  const { user } = useAuth();
  const [data, setData] = useState<FlowmapPatientRecord | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    setError("");
    getPatientFlowmap(String(id)).then(setData).catch((e: any) => setError(errorText(e, "Couldn't load this patient's schedule.")));
  }, [id]);
  useEffect(load, [load]);

  return <FlowmapPatientView data={data} loadError={error} role={user?.role || ""}
    canEdit={user?.role === "pi" || user?.role === "crc"} onBack={() => router.back()}
    persist={async (record, site) => { if (data) setData(await savePatientFlowmap(String(id), record, site, data.revision)); }}
    confirmRule={async (ruleId) => { if (data) { await confirmRuntimeRule(data.patient.trial_id, ruleId, data.version); load(); } }} />;
}
