# Protocol brief engine: runbook (2026-12-07)

The default engine for Add Trial. A protocol PDF becomes a **Protocol Brief**, which the reviewer completes by
answering multiple-choice questions. The AI then writes the trial's **schedule template** (`schedule.py`) from the
brief. The trial is saved with both. Each patient's visit dates are worked out by the saved
template from what the site enters.

`ADD_TRIAL_ENGINE=brief` is the default. `program` and `flowmap` are still selectable, and trials saved with them
keep working. A trial uses one engine only.

## Flow

```
Add Trial: upload PDF ──► POST /api/brief/analyze (a job; paid AI calls start here)
  parse (LlamaParse, or the PDF's own text) ─► skeleton ─► tables + sweep ─► merge A, B1, B2 ─► checks + fix-up
  ─► QUESTIONS (job status "questions") ──► reviewer answers in the Questions step ──► POST /brief/jobs/{id}/answers
  ─► apply answers ─► narrative batches ─► handoff (brief.md, brief.json, report.md)
  ─► template: the strong model writes schedule.py and returns writer notes
  ─► job "done": the review screen (Overview, Visits, What the site enters, Events, Decisions, Answers, Report)
Save trial ──► PUT /trials/{id}/brief: status "ready" when a template exists or "template_missing"
Add Patient ──► GET /trials/{id}/brief/enrolment + POST .../preview ──► POST /patients/invite {brief, brief_version}
Patient screens ──► GET/PUT /patients/{id}/brief ; patient app ──► GET /me/brief (every read runs the template)
```

## Setup
- `backend/.env`:
  - `OPENAI_API_KEY` is required.
  - `LLAMA_CLOUD_API_KEY` is strongly recommended. Without it, schedule tables are read as plain text and lose their layout.
- Optional:
  - `ADD_TRIAL_ENGINE=brief|program|flowmap`
  - `MODEL_STRONG` / `MODEL_CHEAP` (default `gpt-6.2-sol` / `gpt-6.1-terra`)
  - `LLM_TIMEOUT=600`
  - `BRIEF_TEMPLATE_RUN_TIMEOUT=20`
- `pip install -r backend/requirements.txt` (adds `pypdf` and `PyYAML`).
- Work folders live under `FLOWMAP_WORK_DIR` (by the PDF's SHA-256), in `<sha>/brief/`. Re-uploading the same PDF
  reuses every finished stage, so nothing is paid twice.

The narrative batches are sized from the records in the reviewed brief. Rule batches finish before the patient-path
batches so the paths can refer to the assembled rule IDs. Each batch is saved under `narrative_parts/` and reuses
completed entries when retried. Changing the reviewed brief changes which checkpoints apply.

## Cost and time (S-103, 100 pages, measured with the standalone pipeline)
- Brief: about $1.6 and 15–25 minutes.
- Template: one model call per generation. The earlier per-call estimate was roughly $0.3–0.5.

## Safety of the template
The template is AI-written code, so it is never imported into the server process. Before it is used:
- `template_runner.validate` reads the source first. It allows imports only from a small standard-library list, and
  refuses open/eval/exec/compile/globals/input/setattr, dunder attributes and global/nonlocal.
- The template then runs with a restricted `__import__`, in a separate isolated process (`python -I`), with a time
  limit (20 s per patient read).

This is a strong safeguard, not a proof, and memory is not capped on Windows. In production, run the same commands
inside an OS-level sandbox as well (for example a container with no network).

## Open-ended protocols: visits appear as time passes
Protocols with no fixed end ("every 21 days until progression", "follow-up every 12 weeks until death") work like this:
- Each patient read runs the template with today's date and `horizon_days` (`BRIEF_HORIZON_DAYS`, default 182).
- The template generates each series occurrence by occurrence, up to today + horizon, and stops at its stop event.
  Later occurrences appear as time passes.
- Recording an actual visit, or an event such as progression or death, updates the series on the next read.

Tests: `tests/test_brief_open_ended.py`, with cycles every 21 days until progression, then follow-up every 84 days
until death.

Limit: at most 200 recorded occurrences per visit (the program engine's `LIMITS`).

## Regenerating the template
Use **Regenerate template** on the Add Trial review or the saved protocol brief to write a new copy from the same
brief. A saved brief needs a template file for enrolment. Existing templates can be used regardless of any previous
check verdict. Schedule previews and patient reads report execution errors from the sandbox.

## Tests
- `cd backend && python -m pytest -q tests/test_brief_routes.py tests/test_program_routes.py tests/test_flowmap_trial_routes.py tests/test_flowmap_patient_routes.py`
- `cd backend/brief_engine && python -X utf8 -m pytest -q tests`
- `cd frontend && npx tsc -p tsconfig.brief-check.json`

## Not done yet
- No live run in the app: the routes are tested with a scripted pipeline, and the real sandbox runs real templates.
- No browser or phone walkthrough.
- `server.py` could not be imported here because MongoDB Atlas DNS was unreachable from this machine at the time.

## 2026-12-07: batched narrative and the first finished run without credits

- The narrative (the brief.md the coder reads) is written in batches sized from the protocol's own records (`brief_engine/narrative.py`). Each record carries `must_name` (its id, every decision value, event case, arm and every input that drives it); an entry missing one is asked again with the reason, up to 3 tries, then the step stops instead of writing an incomplete brief. Finished batches are saved under `<run>/narrative_parts/`, so a rerun asks only for what is missing.
- The Valiant Mona LSA upload (work folder `.tmp/flowmap-uploads/f4661c97…/brief`, which had timed out on the one-call narrative) was finished by Claude Code with no paid calls: the narrative answers are in `claude_answers/rules.json` and `paths.json`, fed through the real pipeline by `claude_answers/offline_llm.py` (so the completeness check ran on them). Result: 172 S-rules, 16 paths, 0 open errors.
- `template/schedule.py` was written by hand from that brief.md. The app's check passes (S-rules 172/172, paths 16/16, nominal dates 5/5), and every example patient was run. The choices made where the brief is thin are in `template/status.json` → `notes`.
- To see it in the app, upload the same PDF in Add Trial. Every stage and the template are reused, so no model call is made.

## 2026-12-08: every protocol rule implemented and shown at its visit

Problem (owner): the brief captures every rule of the protocol, but the template did not represent them all. Measured
on the two templates written so far, by running every example patient: Valiant 56 of 172 S-rules ever took effect
(116 existed only as a `# S<n>` comment), e6a4… 81 of 152; no visit listed the conditions that apply to it. The old
check passed both, because a comment counted as coverage.

Now:
- **Check** (`template_runner.check_rules`): every S-rule must take effect for at least one example patient
  (`PATH_EXAMPLES`, or its own `RULE_EXAMPLES["S<n>"]` patient, where it must act): on a visit's `rules`, as a met/always
  condition, in a flag, a pending input or `ended.rules`. `SKIPPED` is reported as not implemented. Every visit row in
  every example must list, in `conditions`, the state of every rule that concerns it (named in the rule's brackets, a
  `V4-V7` range, or a decision asked at that visit): `met`, `not_met`, `waiting` (note names the input) or `always`.
- **Writer** (`template_writer.py`): write, check, and while rules are missing send the report and the code back, up to
  `BRIEF_TEMPLATE_FIX_ROUNDS` (default 2) more calls; the copy closest to complete is kept. Each extra call costs about
  as much as the first write. The verdict is in `template/status.json` → `check` and on the review screen. It still
  never blocks use (owner's decision of 2026-12-07).
- **Patient schedule**: `brief_service.normalize` adds `conditions` to every visit: all rules that concern it, with the
  template's state, or `not_shown` when the template left one out (so a gap is visible, never hidden). Tap a visit in
  the staff patient view to see them grouped (Applies, Waiting, Not shown by template, Always, Not met); rows carry
  "N rules" and a red "N not shown by template" tag.
- `python backend/brief_engine/engine_cli.py recheck <run_dir>` re-checks a saved template (no model call).
- Tests: `tests/test_brief_open_ended.py` (check + conditions), `brief_engine/tests/test_template_writer.py` (fix
  rounds), frontend `npm run test:brief`.
- Not done: the two existing templates have not been regenerated (that is a paid call each, up to 3 with the fix
  rounds). The external coder kit (`codegen/check_coverage.py`, `coder_prompt.md`, vendored) still uses the old tag check.

### Logging an event at a visit (2026-12-08)
Staff (PI/CRC) tap a visit on the patient's schedule. Under its rules and the Record box there is
"+ Something happened at <visit>". It opens the event form inside that visit:
- "For this visit in the protocol" lists first the events that the rules for this visit name (each visit condition
  now carries `events`, from the rule's brackets). The protocol's other events follow, grouped as before (Ends the
  schedule / Adds or changes visits / Other), so any event can still be logged.
- The day defaults to the visit's date (the date typed in Record if there is one, else the visit's actual or target
  date) and can be changed. The event's own questions are asked as before.
- The "+ Event" button at the top still logs an event that is not tied to a visit.
The record is unchanged: an event is saved as its date (plus its answers), so the schedule works the same either way.

### Gemini instead of OpenAI (2026-12-08)
- `BRIEF_LLM_PROVIDER=gemini` (or only `GEMINI_API_KEY` set) makes the brief engine call Gemini through its
  OpenAI-compatible endpoint (`brief_engine/llm.py`); the rest of the pipeline is unchanged. One strong model
  (`MODEL_STRONG`, default `gemini-pro-latest`) and one cheap one (`MODEL_CHEAP`, default `gemini-flash-latest`).
- If Gemini refuses an answer format's JSON Schema (it takes only part of it), that call is repeated as plain JSON with
  the schema in the instructions and validated with the same pydantic model; later calls of that type go straight there.
- Costs: Gemini prices are not built in; set `BRIEF_PRICES` (JSON, USD per 1M tokens) or the screen shows $0.
- Errors: "prepayment credits are depleted" shows as no credits; "API key not valid" as a bad key.
- The local `backend/.env` is set to Gemini. The key there on 8 Dec had no prepaid credits (402), so a key with
  credits is still needed. Restart the backend after changing `.env`.

### New-patient check and path simulation (2026-12-08)
After the rule check, `template_runner.check_detail` runs two more parts (no AI, nothing stored):
- **Enrolment** (`check_enrolment`): a patient with only the enrolment date inputs must get a date on every fixed-day
  visit. A dose or eligibility hold never removes later dates. Found because Picankibart patients saw no Week 4 date.
- **Simulation** (`simulate`): made-up patients for every path:
  1. routine, attending one fixed visit at a time on its nominal date;
  2. every answer of every decision whose input is a choice or yes/no, given before its visit;
  3. every event at every stage (before the first visit, after each one), once per answer it carries (max 6).

  It **fails** on a crash, a fixed visit missing once dates can be worked out (repeating series excepted), an attended
  visit not shown done, an event changing a done visit dated before it, a target outside its window, or fixed visits
  out of order. It lists **to review**: the brief's `changes_dates` contradicted by the patients, and decisions it
  cannot try (free text or worked out from other entries).
  Every patient's answer goes to `template/simulation.json`; `status.json` keeps `{patients, problems, review}`; the
  problems are in the report the writer gets back in its fix rounds.

Picankibart: 208 made-up patients, 0 problems. The first run found one template bug (stopping treatment after a done
end-of-study visit rewrote its date), now fixed. To review: D5 (stacked holds hide its effect), D8/D9/D11/D12 (free text
or derived from the withdrawal date, covered by the E12 runs), E8 (its linked stop-date input triggers E11's rules).

## 2026-12-09: brief.md carries everything, brief.json is an index, the writer works from the text

Owner's prompt: [brief-full-detail-coder-prompt-2026-12-09.md](brief-full-detail-coder-prompt-2026-12-09.md). Changes
to the vendored brief_extractor (the pipeline is no longer "unchanged" in these files):

- **`schema.py`:** every brief record (time_convention, schedules, periods, arms, dosing, visits, activities, relations,
  decisions, events, inputs) has `more: [{what, text, pages}]`. It holds logic the fields cannot hold, in full, with
  `what` in the AI's own words (no closed list). It is required in the model's schema (strict outputs ask for it), and
  records saved before it existed load with `[]`.
- **Merge steps (`prompts/merge_a.md`, `merge_b1.md`):** they fill `more` and never shorten logic to fit a field.
- **`output.py`:**
  - Part B of brief.md shows every `more` item.
  - `report.md` counts them per kind ("Kept in `more`").
  - The handoff writes `protocol_pages.json` (each page as the pipeline read it plus LlamaParse's text).
- **Narrative (`prompts/narrative.md`, `narrative.py`):**
  - brief.md is the complete description: "if something does not fit the JSON fields, write it here in full; never
    shorten it to fit".
  - Rules carry `more` items in full, one rule per schedule/arm/path case.
  - A new batched step, `narrative_where`, writes one entry per input (where and when it is asked on each
    schedule/arm/path), visit (what dates it, where it happens) and event (what it changes on each path). It goes in
    the section "Where each question is asked, what dates each visit, what each event changes".
  - Each entry must name its id. With several schedules, an input or event entry must name every schedule, or say it
    is the same on every schedule. Otherwise the entry is asked again (up to 3 tries), then the step stops.
  - `checks.narrative_coverage` requires the new section.
- **Template writer (`template_writer.py`):**
  - The request is the instructions + brief.md + the whole brief.json (compact) + the protocol pages: the whole
    protocol when it fits `BRIEF_TEMPLATE_PROTOCOL_TOKENS` (default 60000), else every page the brief cites.
  - What was sent, with token counts, goes to `template/request.json` and `status.json` `request`.
  - Measured (o200k tokens). The instructions are about 2.6k in every request.

    | Protocol | Before (instructions + brief.md) | brief.json | Pages sent | Total after |
    |---|---|---|---|---|
    | ARENA | 36k | 51k | cited pages only: 39 of 191, 44k (whole protocol 151k) | about 132k |
    | MDMA | 18k | 21k | whole protocol, 38k | about 78k |
    | Picankibart | 51k | 36k | whole protocol, 15k | about 103k |

  - `prompts/template_writer.md` says the JSON is an index that may be narrow or wrong, and that the text wins. It
    asks the writer to check every input, visit, rule and event against brief.md and the pages before coding.
  - The template must define `BRIEF_DISAGREEMENTS = [{item, json_says, text_says, page, quote, used}]` (`[]` when
    none).
  - Template rows may give `activities` (the procedures for this patient at that occurrence).
  - Everything the app shows per patient comes from the template's answer.
- **Check (`template_runner.py`):**
  - `BRIEF_DISAGREEMENTS` missing, incomplete, or with a quote not found on its page (whole words, ignoring markup
    and block ids, `...` allowed) **fails**. Each item is listed to review, and so is every `more` item.
  - Both go into `status.json` (`check.rules.disagreements`, `check.rules.more`), `walkthrough.md` and the review
    screen.
  - New path checks:
    - fail: a planned row whose `counted_from` (new optional row field, what the template counted it from for this
      patient) is a visit that is not_applicable or cancelled on that path, or an event/entry not entered;
    - to review (once per visit): a planned visit dated after every visit brief.json's `relations` count it from,
      all of them not happening on that path. Relations are only an index: the first version of this check failed
      on them and was wrong (screening "counted" from baseline in the JSON, ARENA's SS3-M direct entrants);
    - fail: at the end of a whole path, a fixed-day visit still on the path with no date and no `pending_inputs`
      entry naming it.
  - `check <schedule.py> <brief.md> <brief.json> [<protocol_pages.json>]`. `template_writer.run_check`,
    `engine_cli recheck` and `brief_service.check_template` pass the pages when the run has them, building them
    from `01_parse.json` on first use.
- **App:**
  - `brief_service.normalize` takes a visit's `activities` from the template row when given, else from the brief.
  - It passes `askedAt`/`notAsked` from the template as before.
  - The review screen shows the disagreements (with "NOT found on that page") and the `more` items.
- **Still read from brief.json fields, with no per-patient answer yet:**
  - Add Patient's start questions (input `stage == "initial"`, `brief_service.enrolment`);
  - timeline sections (visit `period`);
  - the visit order (brief visit order);
  - which inputs are event-only (event `inputs`);
  - which events can be logged at a visit (events named by that visit's rules);
  - the trial-level brief tabs (BriefViews: input stage, decisions), which describe the brief itself.
- **Tests:** `brief_engine/tests/test_brief_full_detail.py` uses a synthetic protocol: a response asked at Week 4 in
  arm A but Week 8 in arm B, and a follow-up 30 days after whichever of two events comes first.
  - The template written from the JSON shape fails: arm B is never asked, and `BRIEF_DISAGREEMENTS` is missing.
  - The one written from the text passes.
  - A quote not on its page fails.
  - The writer request and the narrative where-check are tested too.

### Recheck of every saved template (2026-12-09, `engine_cli.py recheck`, no model calls)

"Before" is the status.json each folder had. Many of those were made before the missed-visit and whole-path checks
existed, so the difference is not only this change. Every template now fails because none defines
`BRIEF_DISAGREEMENTS`. Problems are simulation problems.

| Folder | Trial (saved version) | Before: passed / problems / review | After: problems / review | Notes |
|---|---|---|---|---|
| 018c02df | BP11-301 A1 e426916a (v1) | yes / 0 / 2 | 0 / 2 | |
| 0bec25c8 | CR150-16 08bc4d69 (v1) | yes / 0 / 1 | 0 / 2 | |
| 205398f7 | 191622-140 8c40927a (v1) | yes / 0 / 0 | 0 / 0 | |
| 20ace644 | HDCS1701 dd67505d (v1) | yes / 0 / 0 | 0 / 0 | |
| 3f9fe326 | CORONARY eb82c9a4 (v1) | yes / 0 / 0 | 0 / 0 | |
| 450635b8 | S-103 845e521f (v1) | yes / 0 / 2 | 0 / 2 | |
| 4658c7ce | Picankibart (no saved trial) | yes / 0 / 6 | **2440** / 31 | hold check (added earlier on 2026-12-09 for MDMA): the first dose is on hold for every new patient (eligibility pending) while Weeks 4-24 stay `planned` |
| 487237ce | P16 a5bd7d71 (v1) | yes / 0 / 0 | 0 / 0 | |
| 513b32b6 | 677/19 be97fae5 (v1) | yes / 0 / 0 | 0 / 0 | |
| 6169a79a | NCS-CT-006 d816ca94 (v1) | yes / 0 / 1 | 0 / 1 | |
| 62dda7e9 | ChemoID 925a9b48 (v1) | yes / 0 / 3 | 0 / 4 | |
| 714c973f | CR178-17 4c6ec8c3 (v1) | yes / 0 / 1 | 0 / 2 | |
| 88696586 | CLR_10_13 1317e477 (v1) | yes / 0 / 0 | 0 / 0 | |
| 95b01ec4 | ARENA 38a1b7b0 + 735d8cc6 (v2) | yes / 0 / 8 | 0 / 9 | new review: SS3_MFD is dated on the SS2-I path, but brief.json counts it only from SS1_W14 (the JSON is narrower than the protocol) |
| b9ebef80 | THARROS b6dfbe6b (v3) | yes / 0 / 0 | 0 / 0 | |
| ba4e5b25 | 0598-17 4eb4a0d1 (v3) | yes / 0 / 0 | 0 / 0 | |
| c4da274b | MDMA 47578701 (v2) | yes / 0 / 4 | 0 / 4 | |
| ccb14dac | GS-US-320-0110 f4255643 (v1) | yes / 0 / 0 | 0 / 0 | |
| d25475c4 | MK-0663 34248c1d (v1) | yes / 0 / 0 | 0 / 0 | |
| d92c8f82 | SPIL e95b2974 (v3) | yes / 0 / 0 | 0 / 0 | |
| e6a4c455 | KUMC (no saved trial) | no | no | already failing (rules not shown at visits) |
| e86f03d5 | CRD/09 c76b6f7e (v1) | yes / 0 / 1 | 0 / 6 | new review: V10 stays planned after a withdrawal cancels V7, its only listed source |
| f4661c97 | Medtronic (no saved trial) | no | 376 / 78 | already failing (rules not shown at visits); simulation now also runs: fixed visits missing after an ineligible answer, done visits rewritten by events, 4 fixed visits undated at a path's end |

`more` items: 0 everywhere. Those briefs were written before `more` existed.

## Speed fixes (2026-12-22)

- Long OpenAI answers are streamed (`llm.STREAM_STAGES`, now also `template` and the skeleton calls), with `BRIEF_STREAM_TIMEOUT` (1800 s) on the whole answer.
- Every failed attempt goes to `<run>/failed_calls.jsonl`. Rate limits are waited out up to 10 times, counted apart from the 4 ordinary retries; no credit fails at once.
- The skeleton details are two calls side by side (`skeleton_logic`, `skeleton_inputs`; `BRIEF_DETAILS=one` = the single call), each saved. A choice input with no choices that decides one id gets that decision's answers or event's cases by code (`schema.join_skeleton`).
- Fix rounds stop when a round changes nothing, or after `BRIEF_TEMPLATE_STALL`=2 rounds in a row without improvement (0 = off).
- `MAX_PARALLEL` is 30 (was 15); protocol-test requests run 4-8 at once, sized to 80% of `BRIEF_TPM` (default 1,000,000 = OpenAI Build tier, the owner's; Launch 4,000,000).
- Tests `brief_engine/tests/test_speed_fixes.py`; older tests run with `BRIEF_DETAILS=one`. Not run with a paid call yet.
