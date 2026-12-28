import { useCallback, useEffect, useRef, useState } from "react";
import { api } from "@/src/api/client";
import { errorText } from "@/src/api/errorText";
import { useReconnect } from "@/src/hooks/use-reconnect";

export type LegalDoc = { version: string; effective_date: string; version_id?: string | null; blocks: { heading: string; body: string }[] };
export type Legal = { terms: LegalDoc; privacy: LegalDoc };

/** The newest published terms and privacy policy, for sign-up. Without them nothing can be accepted. */
export function useLegal(patient: boolean) {
  const [legal, setLegal] = useState<Legal | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const asking = useRef(false);
  const load = useCallback(async () => {
    if (asking.current) return;
    asking.current = true;
    setBusy(true); setError("");
    try {
      const params = patient ? undefined : { audience: "staff" };
      const [terms, privacy] = await Promise.all([api.get<LegalDoc>("/legal/terms", { params }), api.get<LegalDoc>("/legal/privacy", { params })]);
      if (!terms.data?.blocks?.length || !privacy.data?.blocks?.length) throw new Error("empty");
      setLegal({ terms: terms.data, privacy: privacy.data });
    } catch (e) { setError(errorText(e, "The terms could not be loaded. Try again in a moment.")); }
    finally { asking.current = false; setBusy(false); }
  }, [patient]);
  useEffect(() => { void load(); }, [load]);
  useReconnect(load);
  return { legal, error, busy, load };
}

/** "27 Dec 2026", also when it was written as 2026-12-27. */
export const legalDay = (value: string): string => {
  const date = /^\d{4}-\d{2}-\d{2}/.test(value) ? new Date(`${value.slice(0, 10)}T00:00:00`) : null;
  return date ? date.toLocaleDateString("en-GB", { day: "numeric", month: "short", year: "numeric" }) : value;
};
