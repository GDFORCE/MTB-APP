# Notifications: what to send to patients, PIs and CRCs (21 December 2026)

What each person should be told, the short wording, and whether the app sends it today. Checked against the code on branch `brief-only` (uncommitted work included).

## Built later the same day (21 December 2026)

The tables below are the **before** picture. After the build, every row is sent except **P15** (no consent/amendment feature exists to trigger it) and **S5** (sent as a 16:00 count of tomorrow's visits; there is no booking/confirmation feature). Current statuses are in the [spreadsheet](notifications-sheet-2026-12-21.xlsx).

- **Push:** the app registers the phone (`frontend/src/notifications/`, `expo-notifications`) with its time zone; the server sends through Expo (`backend/push_service.py`). Android needs Firebase's `google-services.json` in the build (`frontend/app.config.js`: EAS file variable `GOOGLE_SERVICES_JSON`, or the file in `frontend/`). Push never works in Expo Go.
- **Delivery:** `backend/notify_service.py` writes the in-app row and sends the push. The same notice is never delivered twice (unique `user_id` + `dedupe_key`). `notifications_push` and `visit_push` preferences are honoured. Quiet hours run 21:00–07:00 in the person's own time zone: the push waits and the in-app row is there at once. Urgent safety events and chat messages are never held.
- **What to tell, for brief patients:** `backend/brief_notices.py` (pure). `server.brief_notification_pass` runs every 15 minutes in the reminder worker and replaced the old 14-day brief reminders, which it withdraws. Hooks: enrolment (P1/S8), chat (P13/S16), record saved (S10/S11), analysis finished and brief saved (S13–S15), site assignment and staff invitations (S17), remote audit (S19), invitations pending (S9).
- **Medicine alarms (P12):** local phone notifications for prescribed doses.
- **Settings:** `PUSH_SEND`, `EXPO_ACCESS_TOKEN`, `NOTIFY_*` (`backend/.env.example`).
- **Tests:** `backend/tests/test_notifications.py` (medicine alarms and their test were removed on 2026-12-24); hook events in `tests/test_brief_routes.py`.
- **Not yet done:** a test on a real phone.

**Status:** **Sent** = the app creates it today. **Partly** = something exists but is missing a piece listed in the row. **Not sent** = nothing is built.

**Channels:**
- **In-app:** a row on the Notifications screen and the bell count. This is the only channel that works today. People see it only when they open the app.
- **Push:** a phone alert while the app is closed. **Not built:** the app never registers the phone and nothing sends a push.
- **Email:** works, but is used only for sign-in codes, password reset and invitations.
- **Saved but unused:** `/preferences` stores notification toggles (`visit_push`, `visit_remind_days`, `med_push`, `reminder_hours_before` …), but nothing that sends a notification reads them. UCTSM schedule commands also compute create/update/cancel notification intents (`command_impact.notification_intents`) that nothing delivers.

Spreadsheet version: [notifications-sheet-2026-12-21.xlsx](notifications-sheet-2026-12-21.xlsx).

**Privacy rule for push and email:** the lock screen can be seen by others. Push text never names the trial, the condition, the drug or (for staff) the patient's name. Staff alerts use the patient's study ID; the details appear only after opening the app. The wording below follows this rule.

"Doctor" below means the PI or sub-investigator. Unless a row says PI only, PI and CRC rows go to both.

---

## 1. Patient

| # | When | Title | Short message | How | Status today |
|---|---|---|---|---|---|
| P1 | Patient accepts the invitation and is enrolled | Welcome to the study | You're enrolled. Your visit schedule is in the app. | In-app | **Not sent** |
| P2 | 7 days before a visit | Visit next week | Study visit on {Tue 30 Dec}. Open the app for details. | In-app + push | **Partly:** one reminder appears once the visit is up to 14 days away (UCTSM and brief patients). It is not sent at 7 days, and there's no push. |
| P3 | 1 day before, at 6 pm | Visit tomorrow | Study visit tomorrow{ at 9:30}. {Fast from midnight.} | Push | **Not sent** |
| P4 | Morning of the visit | Visit today | Study visit today{ at 9:30}. | Push | **Not sent** |
| P5 | Phone or remote visit, day before | Study call tomorrow | Your study team will contact you tomorrow. | In-app + push | **Partly:** the reminder already says "Your study team is expected to contact you". There's no day-before timing and no push. |
| P6 | Visit window opens | Visit window open | Your visit can be booked from {date} to {date}. | In-app | **Partly:** the reminder records it, but its title never changes after it is first created. |
| P7 | Last day of the window | Last day for your visit | Today is the last day for this visit. Contact your study team. | Push | **Not sent** |
| P8 | Visit missed (window passed, not recorded) | Missed visit | It looks like a visit was missed. Your study team will contact you. | In-app | **Partly:** says "Overdue:" only if the reminder is first created after the window has passed. |
| P9 | Visit date moved (by the schedule or by staff) | Visit date changed | Your visit moved from {date} to {date}. | In-app + push | **Partly:** the old reminder is withdrawn and a new one is added. Nothing says the date changed. |
| P10 | Visit cancelled (event, end of study) | Visit cancelled | Your visit on {date} is no longer needed. | In-app | **Partly:** the reminder is withdrawn silently. |
| P11 | Preparation needed (fasting, bring diary, hold a medicine) | Prepare for your visit | {Fast for 8 hours before your visit.} | In-app with P3 | **Not sent** |
| P12 | Medicine time (patient's own reminders) | Time for your medicine | Time for {name}. | Local alarm on the phone | **Not sent:** reminders are saved (`/reminders`), but no alarm ever goes off. |
| P13 | Message from the study team | New message | You have a new message from your study team. | Push | **Partly:** chat has its own unread badge. No notification and no push. |
| P14 | Participation ended (completed, withdrawn) | Study participation ended | Thank you. {Your follow-up call is on {date}.} | In-app | **Not sent** |
| P15 | Consent must be signed again (protocol amendment) | Please contact your study team | There's an update to the study you need to review. | In-app + push | **Not sent** |
| P16 | No reply 2 days after a missed visit | We'd like to hear from you | Please contact your study team about your visit. | Push | **Not sent** |

## 2. PI and CRC (site staff)

| # | When | Who | Title | Short message | How | Status today |
|---|---|---|---|---|---|---|
| S1 | Every morning at 7 am, if anything is due | CRC, PI | Today at your site | {3} visits today, {2} overdue, {1} question to answer. | Push + in-app | **Partly:** the dashboard task lists show all of this, but nothing is sent. |
| S2 | Visit became overdue (window passed, not recorded) | CRC, PI | Visit overdue | {Subject 1003}: {Week 4} window ended {date}. | In-app + push | **Partly:** on the dashboard and in Needs Attention. No notification. |
| S3 | Window closes today | CRC | Window closes today | {Subject 1003}: last day for {Week 4}. | Push | **Partly:** dashboard only. |
| S4 | Visit date passed and no outcome recorded | CRC | Record visit outcome | {Subject 1003}: record {Week 4} as done or missed. | In-app | **Not sent** |
| S5 | Tomorrow's visits not yet confirmed with the patient | CRC | Confirm tomorrow's visits | {2} visits tomorrow to confirm. | In-app | **Not sent:** there's no booking or confirmation feature (see the earlier note on visit times). |
| S6 | The schedule needs an answer (brief decision, e.g. "response at Week 12?") | PI, CRC | Answer needed | {Subject 1003}: answer needed at {Week 12}. | In-app + push | **Partly:** on the dashboard task list. No notification. |
| S7 | An event date is still missing (e.g. a resume date) | CRC | Date to enter | {Subject 1003}: enter the {resume} date. | In-app | **Not sent:** shown only on the patient screen as "Still to enter". |
| S8 | Patient accepted the invitation | CRC, PI | Patient enrolled | {Subject 1003} accepted and is enrolled in {protocol ID}. | In-app | **Not sent** |
| S9 | Invitation not accepted after 3 days, or expiring | CRC | Invitation pending | {Subject 1003} hasn't accepted yet. Expires {date}. | In-app | **Not sent** |
| S10 | CRC logs a safety event (SAE, pregnancy, withdrawal, early stop) | PI only | Event to review | {Pregnancy} logged for {Subject 1003} by {CRC name}. | Push + in-app, high priority | **Not sent** |
| S11 | Event changed the schedule (visits added, stopped or moved) | CRC, PI | Schedule changed | {Subject 1003}: {2 visits added, 3 cancelled} after {event}. | In-app | **Not sent** |
| S12 | Patient missed 2 visits in a row | PI only | Patient may be lost to follow-up | {Subject 1003} missed {Week 8} and {Week 12}. | In-app + push | **Not sent** |
| S13 | Protocol analysis finished, or waiting for questions (Add Trial) | Person who uploaded | Protocol ready / questions waiting | {protocol ID}: schedule ready to review. | In-app + push | **Partly:** the dashboard asks "This trial is not saved" once per sign-in. No notification when the job finishes. |
| S14 | Template check failed after upload | Person who uploaded | Schedule needs review | {protocol ID}: the schedule check found {4} problems. | In-app | **Not sent** |
| S15 | New schedule version saved; enrolled patients could move | PI | New schedule version | {protocol ID} v{3}: {5} patients can move to it. | In-app | **Not sent** |
| S16 | New chat message | CRC, PI | New message | New message from {name}. | Push | **Partly:** chat unread badge only. |
| S17 | Added to a trial, or role changed in the delegation log | CRC, PI | Added to trial | You were added to {protocol ID} as {CRC}. | In-app + email | **Not sent** |
| S18 | Organisation admin edits or removes your member profile | CRC, PI | Team profile updated / Organization access removed | (current wording) | In-app | **Sent** |
| S19 | Remote audit: query, CAPA or document request assigned to the site | CRC, PI | Audit item for your site | {Query} on {protocol ID} due {date}. | In-app + push | **Not sent** |
| S20 | Trial access request (PI is the organisation's trial owner) | PI (owner) | Trial access request · {protocol ID} | {Org} requested full access to this trial. | In-app | **Sent** |
| S21 | Weekly summary, Monday | PI | This week | {12} visits due, {2} overdue, {1} enrolled. | Email or in-app | **Not sent** |

## 3. Already sent to other users (for completeness)

| What | Who gets it | Status |
|---|---|---|
| Admin broadcast (now or scheduled) | Chosen users | **Sent** (its log says "Push" but only an in-app row is made) |
| Reply from the admin team to a broadcast reply | That user | **Sent** |
| Support ticket note and status change | Ticket owner | **Sent** |
| "Action needed on your account" (admin alert) | Affected user | **Sent** |
| Trial creation request approved or declined | Requester | **Sent** |
| Trial access granted or declined | Requesting organisation | **Sent** |
| Ownership transfer asked, accepted or declined | Org admins | **Sent** |
| Schedule review shared, approved or flagged | Reviewer, sponsor | **Sent, old schedules only:** brief trials no longer create review tasks. |

## 4. Summary

- **Sent today (in-app only):** the patient visit reminder (one per visit, from 14 days before), plus admin, support, access and team messages. None of these reach a phone while the app is closed.
- **Partly there:** most staff items (S1–S3, S6) are already worked out for the dashboard. They just aren't turned into notifications.
- **Missing, most important first:**
  1. **Push notifications** (register the phone with Expo, send from the server). Without push, every reminder depends on the patient opening the app.
  2. **Patient reminders at 7 days, 1 day and the same day** (P2–P4) and "visit date changed / cancelled" (P9, P10).
  3. **PI safety-event alert** (S10) and **staff overdue / window-closing alerts** (S2, S3, plus the S1 daily summary).
  4. **Medicine alarms** (P12): the reminders are saved, but no alarm ever goes off.
  5. Enrolment, invitation and schedule-change notices (P1, S8, S9, S11).
- **Needs a decision first:**
  - P3, P4 and S5 need booked visit times. Brief visits have dates only.
  - The reminder times (7 days / 1 day / 6 pm / 7 am) and quiet hours. UCTSM already has per-patient settings for lead days and quiet hours (`reminder_records.py`). Brief reminders don't use them yet.
  - Whether patients get email or SMS as well as push. The app can already send email and SMS for sign-in codes.
