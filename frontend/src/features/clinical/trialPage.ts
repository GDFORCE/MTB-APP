// What the trial page gets from the server, and the words for its days and schedule states. Shared by the page everybody
// has (clinical/trial-summary) and the sponsor's own one (features/sponsor/trial).
import type { TrialKind } from "@/src/components/KindOfTrial";
import type { RemovedSite } from "@/src/features/sponsor/RemovedSites";
import type { HospitalCard } from "@/src/features/sponsor/trial/byHospital";
import type { RecruitmentFunnel } from "@/src/features/sponsor/types";
import { formatIsoCalendarDate } from "@/src/lib/visit-timing";

export type Trial = {
  id: string;
  protocol_id: string;
  title: string;
  phase?: string;
  condition?: string;
  drug?: string;
  status?: string;
  description?: string;
  sponsor_name?: string;
  /** Set when a CRO added the trial; then sponsor_name is the sponsor it runs it for, if it gave one. */
  cro_name?: string;
  duration?: string;
  target_enrollment?: number;
  recruitment_status?: string;
  ctri_number?: string;
  trial_kind?: TrialKind;
  cdsco_number?: string;
  created_by?: string;
  created_by_name?: string;
  created_by_organization?: string;
  /** "view": another organization, or a colleague, shared this trial with the reader. */
  access?: "full" | "view";
  shared_by?: string;
  /** Read only for everyone until its administrator brings it back. */
  archived?: boolean;
  /** A sponsor or CRO runs it in the app. */
  has_sponsor?: boolean;
  own_org_type?: string;
  /** The reader's organization is the sponsor that added it: it may take the whole trial out as one file. */
  whole_trial?: boolean;
  /** The reader may put colleagues on this trial; nobody of their organization can open it yet. */
  can_add_people?: boolean;
  /** A sponsor took the reader's hospital out of it: only its own patients go on. */
  removed_here?: boolean;
  nobody_yet?: boolean;
  created_at?: string;
  updated_at?: string;
  updated_by_name?: string;
  visits?: VisitTemplate[];
};

type VisitTemplate = {
  id: string;
  visit_number?: number;
  name: string;
  day_offset?: number | null;
  day_end?: number | null;
  hour_offset?: number | null;
  hour_end?: number | null;
  hour_offset_basis?: "absolute" | "within_day" | null;
  relative_to?: string | null;
  relative_offset_days?: number | null;
  source_day_label?: string | null;
  source_timing_label?: string | null;
  anchor_study_day?: 0 | 1 | null;
  includes_day_zero?: boolean | null;
  window_days?: number;
  window_before?: number | null;
  window_after?: number | null;
};

export type RecruitmentPayload = {
  recruitment: RecruitmentFunnel;
  sites: {
    id: string;
    name: string;
    address?: string;
    city?: string;
    state?: string;
    target_enrollment?: number;
    enrolled: number;
    enrollment_pct: number;
    department?: string;
    pi_name?: string;
    pi_email?: string;
    pi_phone?: string;
    crc_name?: string;
    /** A hospital of an SMO: everybody who works on the trial there. */
    pi_names?: string[]; crc_names?: string[];
    /** Patients without one clear hospital: listed, but no hospital. */
    unclear?: boolean;
    recruitment?: RecruitmentFunnel;
  }[];
  removed_sites?: RemovedSite[];
  /** Only for a sponsor's people: one card for each hospital of the trial. */
  hospitals?: HospitalCard[];
};

export type Version = {
  id: string;
  version?: number;
  version_note?: string;
  /** Only for the visit schedule read from the protocol. */
  saved_at?: string;
  in_use?: boolean;
  created_at?: string;
  created_by_name?: string;
  document_name?: string;
};

export function dateLabel(value?: string) {
  if (!value) return "Not recorded";
  const parsed = new Date(value);
  return Number.isNaN(parsed.getTime())
    ? value
    : parsed.toLocaleDateString(undefined, { day: "numeric", month: "short", year: "numeric" });
}

export const scheduledDateLabel = (value?: string) => formatIsoCalendarDate(value, value || "Not recorded");

const SCHEDULE_STATUS_LABELS: Record<string, string> = {
  DRAFT: "Draft",
  VALIDATION_REQUIRED: "Needs review",
  IN_REVIEW: "In review",
  APPROVED: "Approved",
  REJECTED: "Rejected",
  EXTRACTED: "Extracted",
};
export function scheduleStatusLabel(status: string) {
  return SCHEDULE_STATUS_LABELS[status]
    || status.replace(/_/g, " ").toLowerCase().replace(/^./, (c) => c.toUpperCase());
}
