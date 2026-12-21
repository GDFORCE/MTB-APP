# Which screens still use the old systems (21 December 2026)

Branch `brief-only`. The new system is the **protocol brief**: trials and patients are saved in Mongo (`trial_briefs`, `patients.brief`), and every patient's visit dates are worked out on read by the trial's `schedule.py` (`brief_routes.schedule_for`). Nothing is stored per visit.

The old systems still in the code:

- **Legacy visit rows:** Mongo `visit_instances`, one stored row per visit. These rows are created only for patients enrolled before the brief.
- **UCTSM:** the Postgres schedule engine (`/api/uctsm/*`), with schedule versions, its own patient schedule, amendments, the mongo-plane and operations.
- **Old protocol extraction:** `/protocols/extract`, `/trials/{id}/extract-schedule` and protocol identities. These routes now always return 503 because no extraction engine is installed.

Method: each of the 117 screens was followed through its imports to every `api.*` call and matched to its backend handler, and then the schedule-related ones were read by hand. The scripts are in `D:/claude-scratch/` (`screens.py`, `routes.py`, `join.py`).

## 1. Broken or empty for a brief patient today

These screens are reachable from the normal menus, but they read only the old data. For a patient enrolled through the brief, they show nothing or show something wrong.

| # | Where | What happens | Reads |
|---|---|---|---|
| 1 | Patient **My visits** (`patient/my-visits.tsx`) | The list is empty. Tapping a notification takes the patient here (`notifications.tsx:30`). | `GET /visits/mine` → `visit_instances` only (`server.py:4970`) |
| 2 | **Visit reminders** (patient notifications) | Brief patients never get a visit reminder. The worker skips any patient without `uctsm_patient_id`. | `_sync_reminders_for_one_patient`, `server.py:6103` (UCTSM projection) |
| 3 | PI dashboard **Overdue** chip and list; PI **Reviews** | The overdue count and list leave out brief patients. | `/pi/dashboard` overdue = `visit_instances.count_documents` (`server.py:9469`); list = `/tasks` (`server.py:9195`, `visit_instances`) |
| 4 | CRC dashboard **Overdue** section, task outcome sheet, admin tasks | Same as #3. "Review" always opens the legacy `clinical/visit-detail` (`crc/dashboard.tsx:476`, `:153`), never `brief-patient`. Setting an outcome PATCHes `/visit-instances/...` (`:199`). | `/tasks` + `/visit-instances` |
| 5 | SMO / Site dashboard (`site/dashboard.tsx` → `pi/dashboard`) | Upcoming visits and visit alerts leave out brief patients. | `/smo/dashboard`, `/site/dashboard` → `visit_instances` (`server.py:4012`) |
| 6 | Sponsor dashboard, Sites, Patients, PIs | Per-site visit totals, completed and overdue counts are 0 for brief patients. | `/sponsor/dashboard` → `visit_instances` (`server.py:2990`) |
| 7 | Trial summary → **Versions** button (`trial-summary.tsx:747`) | Opens the UCTSM schedule-versions screen. Its upload calls `/protocols/extract`, which returns 503. A brief trial has no versions there. | `ScheduleVersionsScreen` (UCTSM) + `ProtocolUploadReview` |
| 8 | Sponsor dashboard **Protocol Review** (`sponsor/dashboard.tsx:289`) | Opens the old protocol-identity review queue, which belongs to the removed extraction. It is always empty for brief uploads. | `/protocol-identities*` (`server.py:4512`) |
| 9 | Notifications tap for staff (`notifications.tsx:31`) | Opens the UCTSM schedule-review inbox (`clinical/schedule-review`), not anything brief. | `ScheduleReviewInboxScreen` (UCTSM) |
| 10 | PI and CRC **schedule_review** tasks | They come from `db.schedule_reviews`/trial flags, which belong to the legacy and UCTSM review. Brief trials never create one. | `/tasks` |
| 11 | Admin **Reports**, admin **Trials** visit metrics, `/reports/generate` | Visit counts come only from `visit_instances`. | `admin_routes.py`, `server.py` |
| 12 | Team calendar **time** | Brief visits are listed but always show "Time to be confirmed". The brief schedule has dates only, and no screen lets staff book a time. | `/calendar/team` (already mixed, see §2) |

## 2. Already on the brief, or mixed and working

| Screen | State |
|---|---|
| Add Trial, Brief review, Unsaved-trial prompt | Brief only |
| Add Patient (`/patients/invite` with `brief`) | Brief |
| `clinical/brief-patient` (staff patient schedule, events, answers) | Brief |
| Needs Attention (`clinical/action-board` → `AttentionScreen`, `GET /brief/attention`) | Brief only. Legacy patients are **not** listed here; they appear only in the old `/tasks` overdue list. Not committed yet. |
| Team calendar (`/calendar/team`), PI/CRC "today" and "upcoming" lists | Mixed: brief and legacy rows together. Brief rows open `brief-patient`. |
| Patients list (`/patients`) | Mixed: brief rows carry `brief` and open `brief-patient`. |
| Trial summary subjects list | Mixed: `brief_schedule` → `brief-patient`, `uctsm_patient_id` → UCTSM `patient-schedule`, others → nothing. |
| Patient dashboard, Calendar, My trial, About trial, Visit detail | Brief first (`fetchMyVisits` → `/me/brief`), with `/visits/mine` for everyone else. |

## 3. Legacy-only screens still reachable (they work only for old patients)

| Screen | Reached from | System |
|---|---|---|
| `clinical/visit-detail` (edit, complete, add or delete visits, tasks, comments) | `dashboard.tsx:168`, CRC overdue "Review", CRC task default, `patients.tsx` for non-brief | `visit_instances` + `PATCH /visit-instances/*` |
| `clinical/patient-schedule` | trial summary (UCTSM subjects), `clinical/visit-detail:422` | UCTSM |
| `sponsor/schedule-versions`, `sponsor/protocol-schedule`, `dev/uctsm-workbench`, `clinical/protocol-review` | trial summary "Versions" and UCTSM schedule rows; from each other | UCTSM + the old extraction (503) |
| `clinical/schedule-review` | PI and CRC review tasks, notifications | UCTSM |
| `clinical/amendment-review`, `clinical/plane-operations` | `PatientAmendmentPanel` / `PlaneScheduleScreen` (UCTSM screens only) | UCTSM amendments |
| `sponsor/protocol-identity-review` | sponsor dashboard "Protocol Review" | old extraction |

The AGENTS.md policy still applies: `schedule-review`, `trial-summary` and `sponsor/visit-schedule` must not be moved to UCTSM without checking the handoff. Moving them to the **brief** is not covered by that rule, but it is still a decision for you to make.

## 4. Screens no menu reaches

| Screen | Note |
|---|---|
| `app/(app)/dashboard.tsx` | Old generic dashboard. `app/index.tsx` sends every role to its own dashboard, so this screen is never opened. It is also legacy-only (`/visits/mine`). |
| `clinical/plane-schedule` | Its only entry was `uctsm/ActionBoardScreen`, which `action-board` replaced with `AttentionScreen`. Now unreachable. |
| `src/features/uctsm/ActionBoardScreen.tsx` | No importers. |
| `patient/medication-reminder.tsx` | No route points to it. The medication alarms (`db.reminders`, `/reminders`) have no screen. |
| `clinical/invite-patient.tsx`, `sponsor/trial-detail.tsx` | Already known orphans (AGENTS.md). |
| `ScheduleTable.tsx` exports `ProtocolActivityTable`/`DayScheduleTable`/`QualifierPanel` | Already known orphans. |
| Dead branch `v.kit ? my-visits` in patient dashboard, calendar and my-trial | Brief rows carry `program: true`, never `kit`, so this branch never runs. |

## 5. Backend-only legacy that no screen shows

- `/patients/{id}`, `/patients/{id}/visits`, `/trials/{id}/subjects/{sid}/visits` and `/visits/mine/{id}` read `visit_instances`. `/visits/mine/{id}` also tries UCTSM.
- Enrolment (`POST /patients`, `/auth/register/verify|complete`) can still create legacy visit rows. Brief invitations do not.
- Reminder sync status (`/reminder-sync-status`) reports UCTSM sync only.
- The audit trail is still two logs: Mongo `audit_logs` and Postgres `uctsm_audit_events`.
- `docs/brief-schedule-endpoint-audit.md` lists the same endpoints from the backend side.

## 6. Suggested order to connect them

1. **Patient app:** point `patient/my-visits` at `fetchMyVisits`, and send brief notification taps to `patient/calendar` or the visit detail. This is small and fixes an empty screen.
2. **Staff overdue and tasks:** make `/tasks` and the dashboard overdue count include brief patients using `bs.attention` (the same logic as Needs Attention), and send brief items to `brief-patient`. Also add legacy overdue to Needs Attention, so one list covers both.
3. **Visit reminders for brief patients:** a brief branch in the reminder worker, built from `schedule_for`.
4. **SMO/Site and sponsor dashboards, and reports:** count brief visits with `schedule_for` and `summary` (de-identified for sponsor and CRO).
5. **Trial summary "Versions" and sponsor "Protocol Review":** for brief trials, open `brief-review` (brief history) and hide the UCTSM and old-extraction entries. Decide whether to keep them for old trials.
6. **Clean-up:** remove or archive the unreachable screens in §4. This is your decision.

## 7. Connected the same day (21 December 2026)

| §1 item | Change |
|---|---|
| 1 My visits | `patient/my-visits` loads `fetchMyVisits` (brief first). A date-only brief visit shows no clock time. |
| 2 Visit reminders | `sync_all_brief_reminders` in the reminder worker (`server.py`). It reuses `project` + `sync_patient_reminders` with `brief_service.reminder_visits`, which covers planned, dated visits from 7 days back to 14 ahead. Wording comes from the brief visit `mode` (onsite → CLINIC, telephone, home, remote); `other` or no mode gets the neutral wording. Failures are recorded on `brief_reminder_sync` and shown by `/patients/reminder-sync-status`. A patient tapping a `brief:` reminder opens that visit. |
| 3, 4 PI/CRC overdue and tasks | `/tasks` (`_build_tasks` → `_brief_tasks`) adds brief overdue, today and window-closes-today visits, plus `brief_decision` questions (`source: 'brief'`, `visit_key`). The dashboard overdue count adds the brief overdue visits. The dashboard works each schedule out once for both lists (`brief_routes.schedules_for` memo). CRC and PI dashboards open `brief-patient` for brief items, and `clinical/visit-detail` redirects brief patients there. |
| 5 SMO/Site | `_brief_workload_rows`: overdue visits and those due in the next 14 days, de-identified. |
| 6 Sponsor | Per-site visit totals, completed and overdue counts include `brief_service.visit_counts`. |
| 7 Versions | For a brief trial, trial summary **Versions** opens `sponsor/brief-review`. |
| 8 Protocol Review | Sponsor dashboard action opens the trials list (each trial → Visit schedule → brief). |
| 9 Staff notification tap | PI/CRC go to Needs Attention. |
| 10 Review tasks | Trials with a saved brief never get a legacy `schedule_review` task. |
| 11 Reports | The `visit-compliance` report and admin trial aggregates add brief visit counts. |

Not done: times for brief visits (needs a booking feature), Needs Attention listing legacy patients, and removing the unreachable screens in §4 (owner's decision). Tests: `backend/tests/test_brief_everywhere.py` (5). The Mongo-backed dashboard/report tests and the frontend typecheck could not run: the machine had no free memory (C: full, so no page file).
