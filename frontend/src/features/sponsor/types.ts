export type SponsorCapability = {
  canAddTrial?: boolean;
  canAddSite?: boolean;
  canShareSchedule?: boolean;
  canManageOrganization?: boolean;
};

export type SponsorTrial = {
  id: string;
  protocolId: string;
  title: string;
  phase?: string;
  condition?: string;
  drug?: string;
  status: string;
  recruitmentStatus?: string;
  enrolled: number;
  randomized: number;
  target: number;
  sites: number;
  createdByName?: string;
  createdByRole?: string;
  createdAt?: string;
  recruitment?: RecruitmentFunnel;
};

export type RecruitmentFunnel = {
  screened: number;
  screen_fail: number;
  randomized: number;
  active: number;
  withdrawn: number;
  dropout: number;
  follow_up: number;
  completed: number;
  /** Left the study, without one of the reasons above being chosen. */
  ended: number;
};

export type SponsorTrialSubject = {
  id: string;
  subject_id: string;
  initials?: string;
  site: string;
  status: string;
  enrolled_at?: string;
  visits_completed: number;
  current_visit?: {
    id: string;
    visit_number?: number;
    name: string;
    status: string;
    visit_type?: string;
    scheduled_date?: string;
    window_start?: string;
    window_end?: string;
  } | null;
  uctsm_patient_id?: string | null;
  // On the trial's protocol brief: dates are worked out on the server by its schedule template (brief_routes.py).
  brief_schedule?: boolean;
  // The reader is this patient's own PI or CRC and may open their page.
  can_open?: boolean;
  deidentified: true;
};

export type SponsorTrialTeamMember = {
  id: string;
  name: string;
  role: string;
  organization?: string;
  designation?: string;
  email?: string;
  phone?: string;
};

export type SponsorTrialSite = {
  id: string;
  name: string;
  address?: string;
  city?: string;
  state?: string;
  hospital_type?: string;
  department?: string;
  status: string;
  pi_name?: string;
  pi_email?: string;
  pi_phone?: string;
  crc_name?: string;
  enrolled: number;
  target_enrollment?: number;
  enrollment_pct: number;
  visit_compliance: number;
  overdue_visits: number;
  recruitment: RecruitmentFunnel;
};

export type SponsorTrialDetail = {
  id: string;
  protocol_id: string;
  title: string;
  phase?: string;
  condition?: string;
  drug?: string;
  status: string;
  description?: string;
  sponsor_name?: string;
  duration?: string;
  target_enrollment?: number;
  recruitment_status?: string;
  ctri_number?: string;
  total_visits: number;
  site_count: number;
  enrolled_count: number;
  created_at?: string;
  created_by_name?: string;
  created_by_role?: string;
  recruitment: RecruitmentFunnel;
  sites: SponsorTrialSite[];
  subjects: SponsorTrialSubject[];
  team: SponsorTrialTeamMember[];
  visits: {
    id: string;
    name: string;
    visit_number: number;
    day_offset: number | null;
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
    window_days: number | null;
    window_before?: number | null;
    window_after?: number | null;
    activities?: string[];
    procedures?: import("@/src/lib/visit-timing").ProtocolProcedure[];
    operational_constraints?: string[];
  }[];
  documents: {
    id: string;
    name: string;
    size: number;
    content_type?: string;
    created_at?: string;
    url: string;
  }[];
  capabilities: {
    can_add_site: boolean;
    can_manage_schedule: boolean;
    can_share: boolean;
  };
};

export type SponsorSiteTrial = {
  id: string;
  protocolId: string;
  title: string;
  phase?: string;
  condition?: string;
  drug?: string;
  status?: string;
  recruitmentStatus?: string;
  piName?: string;
  /** The PI named for the trial there, then the others there who treat its patients. */
  piNames?: string[];
  department?: string;
  /** The sponsor's administrator may change this hospital's PI in the trial, or take it out of the trial. */
  canChangeSite?: boolean;
  /** When this hospital archived the trial for itself; empty when it did not. */
  archivedBySiteAt?: string;
  /** The PI has not joined the app yet. */
  piInvited?: boolean;
  /** Patients of the hospital, and of its PI, in this trial. */
  sitePatients?: number;
  piPatients?: number;
};

export type SponsorSitePi = {
  id?: string;
  name: string;
  email?: string;
  phone?: string;
  department?: string;
  /** active, invited, completed, terminated or archived, over their trials at this hospital. */
  status?: string;
  /** Not joined yet: when the invitation ends or ended, and whether the reader may send it again. */
  inviteEndsAt?: string;
  canSendAgain?: boolean;
};

export type SponsorSite = {
  id: string;
  name: string;
  hospital?: string;
  address?: string;
  city?: string;
  state?: string;
  department?: string;
  hospitalType?: string;
  status: string;
  pi?: string;
  piId?: string;
  piEmail?: string;
  piPhone?: string;
  pis?: SponsorSitePi[];
  crc?: string;
  /** Every coordinator who treats patients there. */
  crcs?: string[];
  enrolled: number;
  target: number;
  enrollmentPct: number;
  /** Missing while nothing is known about the site yet. */
  performanceScore?: number;
  visitCompliance?: number;
  adherencePct?: number;
  overdueVisits?: number;
  recruitment?: RecruitmentFunnel;
  trials: SponsorSiteTrial[];
};

export type SponsorNotification = {
  id: string;
  title: string;
  message: string;
  type?: string;
  unread?: boolean;
  time?: string;
};

export type SponsorDashboard = {
  portfolio: {
    healthScore?: number;
    status: string;
    activeTrials: number;
    alerts: number;
    enrolled: number;
    target: number;
    enrollmentPct: number;
    compliancePct?: number;
    adherencePct?: number;
    recruitment: RecruitmentFunnel;
  };
  totals: { trials: number; sites: number; subjects: number; pis: number };
  trials: SponsorTrial[];
  /** Given to this organization only to look at; not in any number. */
  lookingTrials: SponsorTrial[];
  sites: SponsorSite[];
  recentNotifications: SponsorNotification[];
  capabilities: SponsorCapability;
};
