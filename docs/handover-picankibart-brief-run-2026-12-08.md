# Handover: Picankibart protocol brief run (8 Dec 2026)

## Update, 8 Dec 2026 afternoon: finished by hand, saved in the local app
- No paid calls. Claude wrote the 70 missing narrative rule batches (`brief/claude_answers/rules.json`) and the
  patient paths (`paths.json`, 40 paths), and the real pipeline ran on them through `claude_answers/offline_llm.py`
  (narrative + handoff done, 0 open errors). The template `brief/template/schedule.py` was written by hand
  (source `claude_answers/schedule.py`). App check: **passed** - 259/259 rules act, 245/245 shown at their visits,
  40/40 paths, nominal dates 7/7.
- Saved to local `mtb_local_dev` with `claude_answers/save_to_local_app.py`: trial `3e55475a-0f99-4538-afe3-9b7f2e431a76`
  (PI `pi@mtb.app`). Demo patient `PCK-DEMO-001` "Demo Patient (Picankibart)" (`add_demo_patient.py`, inserted
  directly because the invite API would send a real SMS): V1-V3 done, next V4 21 Dec 2026 (18-24 Dec).
- Fix found on the way: rule ids written with spaces (`[V8 V9 E11 E12]`) were not tied to their visits by the check
  (`template_runner.parse_rules`); fixed, test in `brief_engine/tests/test_template_writer.py`.
- Later fixes (same day): saved views now always carry `warnings`/`dropped`/`conflicts` (the trial screen crashed on
  `view.warnings.length`); while the first dose is on hold, V3-V9 show planned dates from the proposed baseline_date
  (template updated in place in `trial_briefs`, check still 259/259).
- Path simulation added to the check (`template_runner.simulate`): 208 made-up patients, 0 problems after fixing one
  template bug it found (an event after a done EOS rewrote the EOS date). Results: `brief/template/simulation.json`.
- The Add Trial job file still says "failed" (no credits); the saved trial does not depend on it.

## Where it stopped
- Upload: `Picankibart_CTO_Psorisis_05Dec2025_Final (1) (1).pdf` (Phase 3 single-arm psoriasis study, 200 mg SC at
  weeks 0, 4, 8, 20; 9 visits; up to 28 weeks), uploaded in Add Trial by the local PI account (user `2a542114…`).
- Engine: brief (`ADD_TRIAL_ENGINE=brief`). Job `5266ad7efcb14ea3ac627442a59e7a97`, file SHA-256
  `4658c7cefb3167fb5c86c902118fd95f745a442f8adeff61bd62942c53aa0ef5`.
- Stopped at 12:28 in stage 5 (narrative, "Writing the brief"): **OpenAI account out of credits** (`no_credits`).
- Spent: about $1.22 (19 model calls; `brief/costs.jsonl`).

| Stage | State |
|---|---|
| 1 Read pages, 2 visits/tables/rules, 3 merge + fix | done |
| 4 Reviewer questions | done: 21 answered (32 conflicts found, 11 settled by the AI) |
| 5 Narrative (brief.md) | stopped; 6 batches saved in `brief/narrative_parts/` |
| 6 Schedule template | not started |

## Answers given (on the owner's request, by Claude, from the protocol)
Saved in `brief/50_answers.json` (copy: `D:\mtb_backups\picankibart-2026-12-08\picankibart_answers.json`).
Submitted through `POST /api/brief/jobs/{id}/answers` as the uploading PI, with a 10-minute token from the local
backend's key. C1 custom: V1 from 29 days to 1 day before actual V2 (Table 1 Days -28 to 0, Day 1 = first dose).
C3 0, C4 0, C5 0, C6 0, C8 2, C9 1, C10 2, C11 1, C12 1, C13 0, C14 0, C15 0, C16 1, C17 0, C18 0, C19 1, C20 1,
C21 2, C22 0, C32 0. C8, C10-C13 pick one side of an internal protocol conflict (stricter rule or the detailed
criterion); worth a sponsor clarification.

## Where everything is
- Work folder (the app reads this): `.tmp/flowmap-uploads/4658c7ce…/brief/` and job `.tmp/flowmap-uploads/jobs/5266ad7e….json`.
- Backup copy of both (plus answers and the schedule page): `D:\mtb_backups\picankibart-2026-12-08\`.
- Protocol schedule read by hand from Table 1 (pages 15-17), as a page: https://claude.ai/artifact/1uENbFUDeQgNDLwprAkm5W
  (source `index.html` in the backup folder). Use it to check the template's dates.

## To resume
1. Add OpenAI credits (about $5 covers the rest of the narrative and the template with its 2 fix rounds).
2. Start MongoDB (`D:\mtb_mongo\bin\mongod.exe --replSet rs0 ...`), `backend/start-backend-local.cmd`, and for the phone
   `frontend/start-expo-lan.cmd` (PC IP was 192.168.1.5 on 8 Dec).
3. Upload the same PDF again in Add Trial: finished stages, answers and narrative batches are reused, only missing
   batches are paid for, then the template is written and checked (every rule must act and be shown at its visit).
4. Compare the template's dates with the schedule page; then save the trial.

If the work folder was cleaned, copy `D:\mtb_backups\picankibart-2026-12-08\4658c7ce…` back to `.tmp/flowmap-uploads/`
before step 3.

## Open follow-ups
- Too many reviewer questions: 10 of the 21 were eligibility-only and 4 had "leave to site" as the answer. Proposed fix
  (not built): eligibility conflicts become site notes, "leave to site/flag" questions are dropped to notes, both
  listed in the report. Would have cut this protocol to about 7 questions.
- Same-session changes (not committed): every rule must take effect and be shown at its visit
  (`template_runner.check_rules`), writer fix rounds (`BRIEF_TEMPLATE_FIX_ROUNDS`), visit conditions in the patient
  view, logging an event from a visit. See `docs/brief-engine-2026-12-07.md` (2026-12-08 sections).
