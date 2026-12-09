# Why the flow map still does not represent protocols (debug, 2026-11-30)

Follows [flowmap-detailed-debug-2026-11-28.md](flowmap-detailed-debug-2026-11-28.md). This pass looks at everything
produced since: the CORONARY run of 29 November (`.tmp/coronary-assistant-2026-11-29`), the browser walkthrough's
SYN-DRAW trial (`.tmp/mtb-browser-walkthrough`), and commit `cc1c332` (schedule-table activities, flow map as the
Add Trial default). The CORONARY map was run through the follower with new patients its author never wrote.
Nothing was changed in code. No paid calls were made.

## 1. The main reason: the real AI has never drawn a single map

Every flow map on this machine was typed by Codex or by a test script, then played back through a fake model
client:

| Run | Who wrote the map | Evidence |
|---|---|---|
| ChemoID (4 uploads), NCT01399736, NCT01757288, NCT02365467 | Codex (28 Nov) | call files have empty `usage` |
| CORONARY (29 Nov) | Codex: `coronary_map.py` and `requirements.psv`, served by `run_assisted.py` | provider `codex-assistant-local` |
| SYN-DRAW, browser walkthrough (29 Nov) | the test script `full_client()` from `tests/test_flowmap_draw.py` (`demo_server.py`) | usage is the fixture's round 1000/200 tokens |
| NCT01852942 | conditions only, by the real AI (394, 4 calls missing). **Never drawn** | seeded in `.tmp/flowmap-uploads/2767a3f7…` |

So the question "does the flow map represent protocols?" has never been tested. What has been tested is whether
Codex's hand-made maps do, and they are partial: CORONARY has 98 conditions for 44 pages (2.2 per page), against 7.4
per page from the real AI on NCT01852942.

It is easy to miss this. Most of the fake runs' call files say `"model": "gpt-6-sol"`, the real model's name,
although no model answered them.

## 2. Why the hand-made maps still come out "green"

The pipeline marks its own work. Every green signal is computed from what the drawer said about itself:

| Signal | CORONARY | What it hides |
|---|---|---|
| "Blocking problems left: 0, approvable: True" | yes | 35 of 98 requirements (36%) are `unclear`, sent to a question. 10 of the 12 questions are wired to nothing (`unused_question`, non-blocking, `check.py:210`). A requirement parked on an unused question is simply not in the schedule |
| "Participant checks 43/43 matched" | yes | The checks were written by the map's author, and compare target dates only. They pass while every visit already attended shows red "Overdue" (§3a) |
| Schedule-table columns linked | 10 of 10 | An unlinked column (a missing visit) would only be a warning (`check.py:519`, `:526`) |
| "Ready for the reviewer: yes" | yes | The reviewer gets 12 questions. Nothing tells them that 36% of the protocol is outside the map |

## 3. What staff and patients would see on CORONARY

Found by running the follower (`python -m app.flowmap follow`) with new records: phone Year 1, no discharge yet,
surgery on 31 August.

| # | Sees | Protocol | Cause | Kind |
|---|---|---|---|---|
| a | **Every visit that already happened shows red "Overdue"**: pre-op, randomisation, surgery, post-op Days 1 and 2, discharge. The patient app lists them as scheduled | These steps *are* the events staff recorded (surgery date, discharge date) | Recording the surgery date does not mark the surgery step done. Staff must enter it a second time (`follow.py` `_finish`: only `statuses` mark a step done) | Engine / design |
| b | **MoCA, Trail Making, DSST and EuroQoL listed at 5 visits for every patient** | "they are not mandatory. Centers will have the option … the decision to do the tests or not be made with the participants before randomization" (p18) | Table activities have no condition. The doubt went to Q3, which is attached to nothing | Schema gap + drawing |
| c | **"Year 1 telephone follow-up" lists Creatinine. The final telephone visit lists Creatinine and ECG.** The patient app shows a phone call with a blood test and an ECG | Phone follow-ups replace clinic visits (p18). A phone call cannot draw blood | Substitute steps were given the clinic column's activities, and nothing asks what a phone version does | Drawing + schema gap |
| d | A task "Five-year adverse-event data collection cutoff" is **"due" from the day of surgery, for 5 years**, and is still there 2 years after the final visit (final 2029-01-09, task 2031-01-09) | "Data on adverse events will be collected until 5 years after surgery" (p18): a period, not a task | A TASK is due from its anchor to its date (`follow.py` `DUE_BY_STEPS`). Nothing checks a step dated after the participant's last visit | Drawing + checker |
| e | Surgery on 31 Aug: Month 6 shows "waiting: month-end rule", **and no question to answer** | No month-end convention is stated, so waiting is right | **Bug.** The follower reports Q2 as `affectsThisSchedule: false`. It only counts needs that start with "reviewer question" (`follow.py:1349`), and a convention need is worded "month-end rule …". `FlowmapPatientView` shows only questions with that flag | Follower bug |
| f | A patient who dies or withdraws keeps annual calls until the common end | Death and loss to follow-up appear only in the analysis sections (p24 "censored at last follow-up", disposed as `not_scheduling`) | The map has inputs only for what the protocol states as a schedule rule. No end-of-participation input exists, as kit's fixed event `CHECKLIST` does | Design gap |

Correct: the telephone substitution for one clinic visit, the annual calls stopping at the common end, and Year 1
counting from surgery.

## 4. Still open from 28 November

These need the real AI and an independent answer key. No deterministic check can find them:
- ChemoID: an anchor was guessed when the protocol does not state one, and "can be discontinued" was drawn as a
  STOP.
- Lung: early stop loses the 30-day and long-term follow-up. Chest CT, brain CT and QoL visits are missing.
- ChemoID: Arm 2 regimen headers contradict their bullets, and the consolidation call that would catch it never ran.

## 5. The causes, stage by stage

| Stage | Cause | Effect |
|---|---|---|
| Drawing | **Never run with the real model.** All maps are hand-made, and hand-made maps cover 3–15× less | Nobody knows what a real upload produces |
| Proof and checker | Self-graded: `unclear` plus unused questions pass; scenarios are written by the map's author and check targets only; missing columns are warnings | Partial maps look approvable |
| Schema | No condition on an activity (optional or only-if tests); a substitute visit's procedures are not its own; no period end (only TASK or STEP); no universal end events | b, c, d, f cannot be drawn right even by a perfect drawer |
| Follower | An anchor event does not complete its own step; convention questions are not flagged as affecting the schedule | a, e |
| Demo | The walkthrough replays a test fixture | The browser demo shows nothing about real protocols |

## 6. What would fix it, in order

1. **Code fixes, no AI, about a day.**
   - Flag convention questions as affecting the schedule (e).
   - Let a step whose anchor *is* the recorded event count as done on that date, unless staff say otherwise (a).
   - Add checker warnings for a TASK or step dated after the participant's last visit (d), and for a substitute
     step that inherits table activities (c).
2. **Make "approvable" mean "represented."**
   - An `unclear` requirement whose question is wired to nothing should block approval.
   - Report the share of requirements that are actually implemented next to "0 blockers."
3. **Schema additions** (owner decision): activity conditions (`if`, reusing COMPARE), a substitute step's own
   activities, a PERIOD end instead of a task, and a fixed end-of-participation checklist like kit's. Without these,
   b, c, d and f stay wrong for any drawer.
4. **Answer key required for approval** (gate 4 from 28 Nov). It must be written by someone other than the map's
   author, and check statuses as well as dates.
5. **One real paid run.** NCT01852942 is seeded, at about $4.20. It is the only way to learn whether the real drawer
   represents protocols. Every result so far is from hand-made maps.
6. **Label fake runs honestly.** Write the fake client's name as the model in call files, never `gpt-6-sol`.

## 7. Follow-up: rules extracted, paths lost in the flow chart (fixed the same day)

The owner's observation: every rule is extracted, but the flow chart does not show all the cases and paths. The
condition list is not where they are lost. The loss happens between the list and the map, in seven places.

### Where the paths were lost

| # | Where | What happened | Proof |
|---|---|---|---|
| 1 | Follower | A condition on a scheduled visit (`appliesTo`, `when` or `condition`) was ignored, so "only for women of childbearing potential" or "if the centre does the optional tests" became a visit for everyone. The checker passed it | CORONARY Month 6 with a condition, participant opted out: still `upcoming` |
| 2 | Follower | A **BRANCH** arrow ("if A do X, otherwise Y") passed the checker; the follower only noted "Arrow kind BRANCH is not built." | 0 blocking problems; nothing happened |
| 3 | Follower | An arrow aimed at anything but exactly `{"step"}` or `{"lane"}` (`{"all": true}`, a list of steps, a step with extra keys) matched nothing | STOP on withdrawal with those targets: Month 6 stayed `upcoming` |
| 4 | Traceability | Any existing item was accepted as "implementing" a case. A branch, an exception or a triggered rule ("Pregnancy", "AST > 1.5 × ULN") could point at a visit everyone gets and count as drawn | All 5 hand-made runs: most implemented rules point only at unconditional visits |
| 5 | Traceability | Two branches of one condition could point at the same items, so the fork was not in the map | not checked |
| 6 | Merge | When a group tried to change an item it did not own (adding a condition to a frame visit), the change was refused but its "implements" was still accepted | code path in `merge.apply` |
| 7 | Review loop | A requirement parked as `unclear` stayed unclear after the reviewer answered its question: only pending values were redrawn | `Drawer.problems` |

Also, each group request saw only item names. It could not see what the arrows fire from and change, or what the
linked conditions in other groups are. The flowchart did not draw what a visit counts from when that differs from its
lane's start (discharge date, study end).

The five hand-made maps happen to avoid 1–3, because whoever typed them knew the engine. A real AI run would hit them.
On the real NCT01852942 list, all 748 requirement ids are now path-checked: 105 cases (38 branches, 43 branch actions
and 24 exceptions) plus 643 rules with a stated trigger.

### What changed

| Fix | Where |
|---|---|
| A step's `appliesTo` is followed like a lane's: false → `not_applicable`, unknown → `waiting` with what it needs | `follow.py` `_finish` |
| BRANCH is expanded into one arrow per case plus `otherwise` (`NOT ANY`), each keeping `branchOf`; a BRANCH without cases blocks | `library.expand_branches` |
| The checker blocks what the follower would ignore: `condition_not_read` (step `condition`/`when`, lane `condition`/`when`, arrow `appliesTo`), `arrow_not_run` (NEXT, FORK, … used as arrows), `target_not_read` | `check.py`, `keywords.FIRED_ARROWS`/`TARGET_KEYS` |
| Case checks, all blocking and sent back to the AI in the correction rounds: `case_not_drawn` (branch, branch action, exception on items everyone gets), `branches_not_separate`, `case_not_declared` (triggered rule on everyone's items without `"case": "schedule"`), `case_not_connected` (declared case not read by its items), `change_not_applied` (refused change; the correction may now make it), `answered_question` (unclear + answered) | `merge.trace_problems` |
| `implements` may be `{"items", "case"}`; BRANCH cases are addressable as `arrows.<fork>__<case>`; a disposition in scope replaces an earlier implementation | `merge.apply` |
| Group tasks show arrow ends, what steps and lanes count from, `appliesTo` flags, and the linked conditions in brief | `run.map_index`, `run.linked`, `prompts.task_group` |
| Instructions fm-4: rule 8 "every case is its own path" | `prompts.py` |
| The report lists "Rules drawn on every participant's schedule" (each with its trigger, for the reviewer) and "Not in the schedule yet"; the proof counts cases drawn as paths | `run._report_md`, `run._proof` |
| The flowchart shows "only if …" on lanes and steps, "counts from" links, each BRANCH case, and SET-ANCHOR and DOSE-STEP rules | `graph.py` |

Tests: 21 new tests (`test_flowmap.py`, `test_flowmap_draw.py`). All flow-map suites pass: 166 backend (route and
e2e suites on the local replica set) and 22 frontend. The NCT01852942 drawing estimate is unchanged at about $3.97
(`--plan`, no calls).

### What this does not fix

- Whether the real AI follows rule 8 is unknown until a paid run. The checks make a lost path a blocking problem that
  goes back to the AI, not a silent loss. A path still unfixed after 2 rounds blocks approval.
- `"case": "schedule"` is the drawer's own claim. A reviewer catches a wrong claim from the listed triggers; no
  program can.
- §3 a, c and d above (visit done twice, phone visits inheriting tests, a task due for 5 years) are separate and still
  open. §3 f is fixed in §8.

## 8. The end of participation (fixed the same day)

Every participant can stop taking part at any time, whether or not the protocol says so. So this is built into
every map, not drawn by the AI (`backend/app/flowmap/participation.py`).

**The built-in input `participation_ended`.**
- `library.expand` adds it to every map, including maps already approved and patients already enrolled. No
  migration is needed.
- It holds the date, a required `reason` and optional `details`. The reasons are death, consent_withdrawn,
  lost_to_follow_up, investigator_decision, sponsor_or_study_stopped, screen_failure and other; other needs details.
- The PI or CRC records it, once per participant.
- A map may not define its own (`reserved_input`), and a study-level record may not use it.

**What it does** (`Follower._end_participation`):
- From its date, every occurrence not yet recorded is cancelled with `ended: true`, and so is anything still waiting
  for a date.
- Once the date has come, an open visit dated before it is cancelled too. A visit left overdue from before the end
  stays overdue, for staff to record.
- What the map starts because of the end is kept, for example an early-termination visit (an ADD arrow from the
  input with a condition on `reason`).
- The result carries `participation`.
- Recorded by mistake, it is undone by a correction with `state: "invalid"` and a reason, so the original stays on
  the record.

**Screens:**
- Staff Record tab: an "End of participation" section, then a banner and an undo with a reason.
- Patient list: status "Ended", and no overdue visit from before the end offered as the next visit.
- Patient app: cancelled visits after the end are not listed.

**Drawing:** fm-4 tells the AI the input exists. The AI draws only what the protocol says happens at the end.
Stopping treatment while follow-up continues is not the end of participation.

Example, CORONARY: a participant dies on 2 May 2026, after Day 30 was done. Month 6, Year 1, the annual calls, the
final visit and the 5-year AE task are all cancelled.

Tests: 7 new (`test_flowmap.py`, `test_flowmap_record.py`, `test_flowmap_patient_routes.py`,
`flowmap-patient-rows.test.ts`). All pass: 173 backend and 23 frontend, and `tsc -p tsconfig.flowmap-check.json` is
clean.

## Files used

- `.tmp/coronary-assistant-2026-11-29/`: `run_assisted.py`, `coronary_map.py`, `requirements.psv`,
  `step1/flowmap/map.json`, `review/problems.json`, `review/questions.json`, `participants/`, `p18.txt`,
  `p19.txt`.
- `.tmp/mtb-browser-walkthrough/demo_server.py`, `trial-preflight/`.
- `backend/app/flowmap/follow.py` (`_finish`, `_window`, line 1349), `check.py` (lines 210, 519, 526),
  `activities.py`.
- `frontend/src/features/flowmap/patientRows.ts`, `FlowmapPatientView.tsx`.
- Follower inputs for §3: the session scratchpad (records `phone_y1`, `nodisch`, `monthend`, study end 2029-01-09).
