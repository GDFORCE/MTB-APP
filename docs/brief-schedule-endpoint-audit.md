# Brief schedule endpoint audit

The brief engine stores trial briefs, template versions and patient records in MongoDB. It calculates each patient's schedule using their pinned template and recorded inputs. Legacy scheduling stores each visit separately in MongoDB's `visit_instances` collection. UCTSM is a separate Postgres engine. Its per-trial read gate and parity requirements are described in [the implementation handoff](../MTB_IMPLEMENTATION_HANDOFF.txt).

## Visit reads and reports

These endpoints access legacy visit rows directly or through a shared payload function. Paths are relative to `/api`.

| Endpoints | Current behavior |
|---|---|
| `GET /calendar/team` | Uses the pinned brief schedule for brief patients and legacy rows for other patients. PI and CRC assignment still scopes the results. |
| `GET /pi/dashboard`, `GET /crc/dashboard` | Upcoming and today's visits use the team calendar. The overdue count and task queue still read legacy visit rows. |
| `GET /tasks`, `GET /smo/dashboard`, `GET /site/dashboard` | Legacy visit rows feed visit alerts and tasks. The brief Needs Attention endpoints have their own calculation. |
| `GET /visits/mine`, `GET /visits/mine/{visit_id}` | Legacy patient schedule list and detail. The brief patient flow uses `GET /me/brief`. |
| `GET /patients`, `GET /patients/{patient_id}`, `GET /patients/{patient_id}/visits` | Patient list already blends in brief summaries. Detail and the legacy visit list still look up visit instances. The brief patient schedule has its own `GET /patients/{patient_id}/brief` route. |
| `GET /sponsor/dashboard`, `GET /trials/{trial_id}/subjects/{subject_id}/visits` | Sponsor aggregates and subject visit rows use legacy instances. |
| `GET /sponsor/trials/{trial_id}`, `GET /sponsor/trials/{trial_id}/subjects`, `GET /trials/{trial_id}/recruitment`, `GET /trials/{trial_id}/subjects`, `GET /trials/{trial_id}/team`, `GET /trials/{trial_id}/documents` | Shared trial payload reads legacy instances and can calculate a brief patient's next visit. Some responses return other parts of that shared payload. |
| `POST /reports/generate`, `GET /admin/trials`, `GET /admin/trials/{trial_id}`, `POST /admin/reports/generate` | Visit metrics in relevant report types and admin summaries still count legacy rows. |
| `GET /trials/{trial_id}/uctsm-link` | Explicitly counts legacy rows to report migration requirements. |

## Writes and enrollment

| Endpoints or operation | Current behavior |
|---|---|
| `PATCH /visit-instances/{instance_id}`, `PATCH /visit-instances/{instance_id}/tasks/{task_id}`, `POST /visit-instances/{instance_id}/comments` | Mutate a materialized row or its attached workflow. Brief clinical entries go through the patient brief record. Tasks and comments need an equivalent data model before these routes can move. |
| `POST /patients/{patient_id}/visits`, `DELETE /patients/{patient_id}/visits/{instance_id}` | Add or remove a legacy ad hoc visit. Brief event-driven visits come from the template and patient record. |
| `POST /patients`, `POST /auth/register/verify`, `POST /auth/register/complete` | Enrollment paths can materialize legacy visit rows. Brief invitation enrollment carries the pinned brief and record. |
| `POST /patients/{patient_id}/uctsm-reconcile`, `POST /seed` | Explicit UCTSM reconciliation and demo data generation touch legacy rows. |
| Legacy template edits and startup backfill | Internal helpers materialize or reconcile legacy visit rows. The startup index and backfill support existing patients. |

Sources are [API handlers and shared calendar logic](../backend/server.py), [brief routes](../backend/brief_routes.py) and [admin reporting](../backend/admin_routes.py).
