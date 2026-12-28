import { api } from "@/src/api/client";

export type Guides = { first_steps: boolean; before_patient: boolean; has_patients: boolean };
type Guide = "first_steps" | "before_patient";

/** What this person has still to see. Without internet: nothing, and it is asked again next time. */
export const askGuides = (): Promise<Guides | null> => api.get<Guides>("/account/guides").then((r) => r.data).catch(() => null);
export const guideDone = (guide: Guide, how: "read" | "skipped") => api.post(`/account/guides/${guide}`, { how });
