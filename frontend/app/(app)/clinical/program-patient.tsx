// A schedule-program patient's schedule for site staff (GET/PUT /patients/{id}/program). Dates are worked out on the
// server by the trial's approved schedule program.
import React, { useCallback, useEffect, useState } from "react";
import { useLocalSearchParams, useRouter } from "expo-router";
import { useAuth } from "@/src/auth/AuthContext";
import { ProgramPatientView } from "@/src/features/program/ProgramPatientView";
import { errorText, getPatientProgram, savePatientProgram, type ProgramPatient } from "@/src/features/program/api";

export default function ProgramPatientScreen() {
  const router = useRouter();
  const { id } = useLocalSearchParams<{ id: string }>();
  const { user } = useAuth();
  const [data, setData] = useState<ProgramPatient | null>(null);
  const [error, setError] = useState("");

  const load = useCallback(() => {
    setError("");
    getPatientProgram(String(id)).then(setData).catch((e: any) => setError(errorText(e, "Couldn't load this patient's schedule.")));
  }, [id]);
  useEffect(load, [load]);

  return <ProgramPatientView data={data} loadError={error} canEdit={user?.role === "pi" || user?.role === "crc"}
    onBack={() => router.back()}
    persist={async (record) => { if (data) setData(await savePatientProgram(String(id), record, data.revision)); }} />;
}
