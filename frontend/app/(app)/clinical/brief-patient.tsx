// A protocol-brief patient's schedule for site staff (GET/PUT /patients/{id}/brief), drawn as the visit-schedule
// timeline design (BriefPatientView). The server calculates dates using the trial's schedule template.
import React, { useCallback, useEffect, useState } from "react";
import { useLocalSearchParams, useRouter } from "expo-router";
import { useReconnect } from "@/src/hooks/use-reconnect";
import { useAuth } from "@/src/auth/AuthContext";
import { BriefPatientView, type BriefPatient } from "@/src/features/brief/BriefPatientView";
import { PatientDetails } from "@/src/features/clinical/components/PatientDetails";
import { changedMeanwhile, errorText } from "@/src/features/brief/recordApi";
import { getPatientBrief, savePatientBrief } from "@/src/features/brief/api";

export default function BriefPatientScreen() {
  const router = useRouter();
  const { id } = useLocalSearchParams<{ id: string }>();
  const { user } = useAuth();
  const [data, setData] = useState<BriefPatient | null>(null);
  const [error, setError] = useState("");
  const [details, setDetails] = useState(false);
  const treats = user?.role === "pi" || user?.role === "crc";

  const load = useCallback(() => {
    setError("");
    getPatientBrief(String(id)).then(setData).catch((e: any) => setError(errorText(e, "Couldn't load this patient's schedule.")));
  }, [id]);
  useEffect(load, [load]);
  useReconnect(load);

  return <><BriefPatientView data={data} loadError={error} canEdit={treats} onDetails={treats ? () => setDetails(true) : undefined}
    onBack={() => router.back()} reload={load}
    onHistory={treats ? () => router.push({ pathname: "/(app)/clinical/patient-history", params: { id: String(id), days: "1" } }) : undefined}
    persist={async (record, reason) => {
      if (!data) return;
      try { setData(await savePatientBrief(String(id), record, data.revision, reason)); }
      catch (e) {
        if (changedMeanwhile(e)) setData(await getPatientBrief(String(id)));
        throw e;
      }
    }} />
    {details && <PatientDetails of={{ kind: "patients", id: String(id) }} onClose={() => setDetails(false)} onSaved={load} />}</>;
}
