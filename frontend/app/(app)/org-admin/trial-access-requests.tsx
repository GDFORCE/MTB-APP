// An old address: trials are not shared with other organizations any more (owner, 2026-12-28), and who of one's own
// people works on a trial is on the trial page. An old notice or link leads to its trial, or Home.
import React from "react";
import { Redirect, useLocalSearchParams } from "expo-router";

export default function OldTrialAccess() {
  const { trialId, trial_id } = useLocalSearchParams<{ trialId?: string; trial_id?: string }>();
  const id = trialId || trial_id;
  return <Redirect href={id ? { pathname: "/(app)/clinical/trial-summary", params: { id } } : "/"} />;
}
