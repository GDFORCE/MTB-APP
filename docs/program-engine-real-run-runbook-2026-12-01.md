# Testing the schedule program on a real protocol (runbook)

1 December 2026. Add Trial now reads a new protocol with the **schedule program** engine by default
(`ADD_TRIAL_ENGINE=program`):
- step 2 writes the **rule book**: visits, inputs and every if-then rule, with quotes;
- step 3 turns it into **one Python program** for the protocol, checked against tests written separately from the
  protocol;
- every patient's dates are worked out on the server by that program, from what the site enters.

Trials already saved with kit or a flow map keep working as before.

Code: `backend/program_routes.py`, `backend/app/protocol_v3/schedule/service.py`, `frontend/src/features/program/`.

## 0. What it costs

| Step | Calls | Estimate |
|---|---|---|
| Reading the pages | LlamaParse once per file (only when `LLAMA_CLOUD_API_KEY` is set) | billed by LlamaParse |
| Step 2, rule book | about 38 for NCT01852942 | about **$1.72** at the Flex price (up to $2.93 if reasoning doubles the output). Not measured yet. |
| Step 3, program | about 7: tests, cover, write, judge and fix rounds | known once the rule book exists: `python -m app.protocol_v3.schedule <step-1 folder> --plan` |

- This path runs **no condition list and no flow map**.
- Uploading the same PDF again reuses every saved reply, so nothing is paid twice.

## 1. Before starting (free)

1. Start MongoDB:
   `D:\mtb_mongo\bin\mongod.exe --replSet rs0 --bind_ip 127.0.0.1 --port 27017 --dbpath D:\mtb_mongo\data --logpath D:\mtb_mongo\log\mongod.log --logappend`
2. Check readiness: `cd backend`, then `python -m app.flowmap.preflight`, and look for **Ready for a real run**.
3. Optional, a free estimate for step 2:

   ```powershell
   python -m app.protocol_v3 <protocol.pdf> --out D:\mtb_tmp2\dry\step1 --pages-only --no-llamaparse
   python -m app.protocol_v3.visits D:\mtb_tmp2\dry\step1 --plan
   ```

4. Make sure the OpenAI account has at least $10 of credit.
5. Close what you can: with less than about 1 GB of free memory, the sandbox's 5-second limit can stop the program on
   a slow machine.

## 2. Start the app

- **Backend:** `backend\start-backend-local.cmd`. Leave `ADD_TRIAL_ENGINE` unset for the schedule program. Set it to
  `flowmap` before starting to go back to flow maps.
- **Frontend:** start it as usual (README).

## 3. Add the trial (sponsor, CRO or PI)

1. Add trial → protocol ID → upload the PDF → **Analyse protocol**. Three stages show:
   - Reading every page;
   - Finding every visit, input and rule;
   - Writing and testing the schedule program.

   A long protocol can take 30 minutes or more. If the server restarts, upload the same file again: what was already
   read is reused.
2. **Trial details** → Looks right.
3. **Review the schedule program:**
   - A green **Ready for use**, or an amber **Not ready** with each reason.
   - **What the protocol does not state:** answer each one. These are settings, not dates.
   - **Tests:** how many of the independently written tests pass, the failures left, and what the judge decided.
   - **A typical participant:** check these dates against the protocol's schedule table. This is the glance that
     matters.
   - **Show the rule book:** every visit with its timing in the protocol's words and its page, what the site enters,
     and every rule.
4. **Approve schedule program and save trial.** This is enabled only when everything is in order and every setting
   is answered; the server checks again. Otherwise use **Save as a draft**.

## 4. Finish a draft later

Trial → **Visit schedule** → **Schedule program version N**:
1. Answer the settings.
2. **Save answers.** Every saved test runs again on the server, with no AI.
3. **Approve.**

Changing an answer after approval makes a new draft version. Enrolled patients stay on the version they were enrolled
on.

## 5. Enrol a patient (PI or CRC)

1. Add Patient → the trial → name and contact.
2. **Visit schedule:** enter the screening date if it has taken place, and anything decided at the start. The schedule
   the server works out appears underneath.
3. Review → **Send invitation**. The patient accepts as usual.

## 6. Record what happens (PI or CRC)

Patients → the patient → **Record** tab:
- **A visit took place:** done or missed, with its date.
- **Something happened:** a date, a decision, an answer or a value, as the rule book defines it.

The **Schedule** tab is worked out again by the server after every save. **Remove** corrects a mistake; the server
keeps the record it replaced (`patient_program_revisions`). The patient sees their dated visits in the patient app.

## 7. What to look at when testing

- Does the typical participant's calendar match the protocol's schedule table?
- Are the questions real doubts, or things the protocol does state?
- The rule book's open problems (from step 2), and anything the test writer found missing from the rule book.
- The full reports on disk, under `<FLOWMAP_WORK_DIR>\<file sha256>\step1\`:
  - `visits\visits.md`, the rule book;
  - `schedule\report.md`, the tests, the judge and the typical calendars;
  - `schedule\schedule.py`, the program itself.

## 8. If something goes wrong

- **"… did not finish":** the stage and its reason are shown. It is often a lack of OpenAI credit (`no_credits`). Fix
  it, then upload the same file again.
- **Not ready for use:** read the reasons. A failing test is either the program, the test or the rule book; the
  judge's decision says which.
- **409 when approving or enrolling:** the message says what blocks it.

## 9. Not there yet

- Reminders and push for schedule-program patients (the flow map has none either).
- Moving a patient to a newer program version.
- A browser walkthrough of these screens.
- Scoring the rule book's rules against the 94-requirement answer key (`visit_path_score.py` does not read rules yet).
- Re-running only step 3 from the screen. It can only be done from the command line:
  `python -m app.protocol_v3.schedule <step-1 folder>`.
