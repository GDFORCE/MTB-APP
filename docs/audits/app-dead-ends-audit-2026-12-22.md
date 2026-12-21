# App dead-ends audit — 2026-12-22 (branch `brief-only`)

Scope: buttons, links and settings that exist in the app but do nothing, fail, or lead to a screen that cannot work on the current setup (protocol brief only, no UCTSM for new trials).

Method (static, every file):
- every navigation target in `frontend/app` + `frontend/src` (273 links, 90 distinct) checked against the 117 screen files;
- every screen route the server puts in notifications (13) checked against the screens;
- every `api.get/post/put/patch/delete` call checked against the live server's route list (`https://mtb-app-test.onrender.com/openapi.json`, 376 routes, deploy `fe77979`) plus route decorators in the backend source;
- every local import checked for a file;
- searches for empty handlers, "Coming soon", settings keys that are saved but never read, screens nothing links to.

Not covered: clicking through each screen per role on a running app (server errors for one role, empty lists, layout). That needs a run with demo accounts.

## Clean

- 0 broken navigation links: every link opens a screen that exists.
- 0 broken notification links from the server.
- 0 missing local imports.
- Every API call matches a live server route, except paths built by helpers in `src/features/uctsm/api.ts` (13, older schedule engine, not checked statically).

## Broken or doing nothing — ranked

| # | Where | What the user sees | Cause | Fix |
|---|---|---|---|---|
| 1 | Trial summary → Visit schedule → **Versions** on a trial with no saved brief (`app/(app)/clinical/trial-summary.tsx:749`) | Opens the older schedule-versions screen; its protocol upload always fails | That screen's upload calls `/protocols/extract`, which returns 503 on this branch (`server.py:2436`) | Send trials without a brief to Add Trial's brief upload (or hide Versions) |
| 2 | Settings that save but nothing reads | Patient profile: SMS reminders, Email reminders, "remind me N days before", medicine push/SMS, Trial updates, Messages from PI, System notifications. Staff profile: Email, SMS. Calendar settings: default view, week start, visit/medicine reminders, hours before (`patient/profile.tsx:719-721`, `clinical/profile/[slug].tsx:620-621`, `clinical/calendar-settings.tsx`) | Switches move and save; nothing changes | No server or screen code reads these keys; only `notifications_push`, `visit_push` and `language` are used; no email/SMS sending exists for notices | Wire the ones that can work (remind days, medicine push, PI messages, calendar view/week start); hide SMS/Email until sending exists |
| 3 | Remote audit: sponsor evidence viewer (`app/(app)/sponsor/remote-audit/evidence/[id].tsx`) | Sponsor can't open the site's evidence photos | No screen links to it, and the server has no "list evidence of an audit" route | Add the list route + an Evidence section on the audit screen |
| 4 | Chat menus (`app/(app)/chat.tsx:920`, `:1345`) | "Notification settings" and "Search in conversation" show "Coming soon" | Not built | Point Notification settings to the profile's notification section; build search or remove the item |
| 5 | Trial summary subject list (`trial-summary.tsx:318`) | Tapping a subject not on a brief schedule (and not on the older engine) does nothing | Handler returns silently | Show the patient's basic page or a message |

## Minor

- Old notifications with no screen named, for sponsor/CRO/admin, open the older engine's review inbox (`app/(app)/notifications.tsx:41`).
- PI "Review visit schedule" tasks for older non-brief trials open the older engine's review inbox (`server.py:9663`, `:9686`).
- Brief "What the site enters" shows answer choices as tappable chips that do nothing (`src/features/brief/BriefViews.tsx:198`).
- Screens nothing links to: `clinical/invite-patient`, `sponsor/trial-detail` (both known orphans). `patient/medication-reminder` is only a redirect and is fine.

## Fixed the same day (all but #3; remote audit is not in this release)

1. **Versions**: shown only when the trial has a schedule (saved brief or older-engine versions); the older engine's protocol upload (always 503) is removed from its versions screen.
2. **Settings**: every switch left on screen now changes something. SMS switches are removed: SMS needs a DLT-approved template per message and only the OTP template exists.
   - Server (`notify_service`): push and email per kind of notice. Kinds: visit (`visit_push`; staff "Visit alerts" covers S2-S5, S7), messages (`pi_messages`), trial updates (`trial_updates`) and other (`system_notifs`). Urgent safety notices ignore the per-kind switches. The in-app row is always kept.
   - Email through Brevo (same sender as sign-up): patients get visit emails only with `visit_email` on. Staff (`notifications_email`) get urgent notices, the daily/weekly summaries and protocol results. The text is the same privacy-safe text as the push. `NOTIFY_EMAIL=0` turns email off; tests default to off (`tests/conftest.py`).
   - The patient's "Early reminder" (2/3 days/1 week, `visit_remind_days`) moves P2. `GET /preferences` returns the real defaults. `PATCH` accepts only keys that are read and validates values.
   - `med_push` off cancels the phone's medicine alarms.
   - The calendars open in `calendar_default_view` and start the week on `week_start`. Calendar settings use the same keys as the profile.
3. Not done (remote audit, not in this release).
4. **Chat**: "Notification settings" opens the person's notification settings. "Search in conversation" searches the loaded messages.
5. **Trial summary**: site staff can open any patient (patient page when there is no schedule engine).
- Minor: brief answer choices are plain labels now (`Chip` without `onPress`).

Tests: `tests/test_notifications.py` (per-kind switches, email, reminder days), `tests/test_foundation.py::TestPreferences`, frontend `npm run test:brief`, typecheck `npx tsc -p tsconfig.brief-check.json` (now includes every changed screen).
