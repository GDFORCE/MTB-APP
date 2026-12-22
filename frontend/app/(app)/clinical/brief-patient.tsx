// A protocol-brief patient's schedule for site staff (GET/PUT /patients/{id}/brief), drawn as the visit-schedule
// timeline design (BriefPatientView). The server calculates dates using the trial's schedule template.
import React, { useCallback, useEffect, useState } from "react";
import { useLocalSearchParams, useRouter } from "expo-router";
import { useReconnect } from "@/src/hooks/use-reconnect";
import { useAuth } from "@/src/auth/AuthContext";
import { BriefPatientView, type BriefPatient } from "@/src/features/brief/BriefPatientView";
import { errorText } from "@/src/features/brief/recordApi";
import { getPatientBrief, savePatientBrief } from "@/src/features/brief/api";

export default function BriefPatientScreen() {
  const router = useRouter();
  const { id } = useLocalSearchParams<{ id: string }>();
  const { user } = useAuth();
  const [data, setData] = useState<BriefPatient | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    setError("");
    getPatientBrief(String(id)).then(setData).catch((e: any) => setError(errorText(e, "Couldn't load this patient's schedule.")));
  }, [id]);
  useEffect(load, [load]);
  useReconnect(load);

  return <BriefPatientView data={data} loadError={error} canEdit={user?.role === "pi" || user?.role === "crc"}
    onBack={() => router.back()}
    onHistory={user?.role === "pi" || user?.role === "crc" ? () => router.push({ pathname: "/(app)/clinical/patient-history", params: { id: String(id) } }) : undefined}
    persist={async (record) => { if (data) setData(await savePatientBrief(String(id), record, data.revision)); }} />;
}
