# Executable rules from the Condition Inventory — build record (Issues 5–10, phases 1–2)

27 November 2026. Builds the approved [design](protocol-v3-executable-rules-design-2026-11-27.md) under its
[approval](protocol-v3-executable-rules-approval-2026-11-27.md). **No paid AI calls were made.** Phase 3 (one live
NCT01852942 run) is not started: it needs your authorization, OpenAI credit, and a finished inventory first.

## 1. What exists now

New code only, in `backend/app/protocol_v3/rulegen/`. No existing file was changed: not the v3 schema, the engine, the
inventory stage, the app or the database.

| File | Does |
|---|---|
| `inventory.py` | Stable ids for every action, branch and exception (`C###.A##`, `C###.B##`, `C###.B##.A##`, `C###.X##`); groups of related conditions |
| `checks.py` | The deterministic checks (section 3 below) |
| `prompts.py` | The cached shared prefix: instructions, v3 schema, an engine capability list read from the schema, examples, the base definition in compact form. The group and correction tasks come last |
| `merge.py` | Applies replies. It refuses anything a reply may not touch and logs every change, with the "before" state |
| `run.py` | Groups in order → global checks → at most 2 correction rounds → reports. Saved replies are reused; `--plan` gives the estimate |
| `__main__.py` | The command line, below |

```
python -m app.protocol_v3.rulegen <step-1 folder> --base <definition.json> [--inventory ...] [--out ...]
        [--plan | --no-calls] [--max-rounds 2] [--group-target 15]
python -m app.protocol_v3.rulegen --check <definition.json>
```

**Outputs:**
- `definition.json`: the v3 definition, with the frame and activities kept and the generated inputs, activities, rules
  and open items added;
- `inputs.json`: every input a rule reads, with:
  - its type and who records it;
  - when it is collected;
  - which conditions asked for it;
  - whether it is new, extended or from the base;
  - what happens while it is missing;
- `traceability.json` and `.md`: one row per requirement id. Each row traces the quotation → input → rule → affected
  item, with the disposition and status;
- `reports/`:
  - coverage;
  - problems, initial and final;
  - corrections (rounds and history);
  - unresolved;
  - unsupported;
  - schedule reconciliation;
  - usage: estimated and actual, generation and correction apart.

## 2. Phase 1 demonstration on the 25 November NCT01852942 rules (free)

`--check` on `D:/mtb_tmp/protocol-v3-runs/NCT01852942-2026-11-25/live-run/protocol.v3.json` finds:
- the **8 rules that can never act**, because each has a `pending` placeholder in its condition or `appliesWhen`:
  - `r_escalate_later`;
  - `r_persistent_related_event`;
  - `r_persistent_grade2_rash`;
  - `r_gardasil_toxicity`;
  - `r_dsm_expedited`, `r_daids_expedited` and `r_irb_expedited`;
  - `r_study_halt`;
- the **3 event-only activities no rule starts**: `pregnancy_suspected_test`, `unscheduled_visit` and
  `poststudy_event_reporting`;
- one note: a study-level rule triggered by the participant-level withdrawal input.

The checks therefore catch the known failures before any generation.

**Plan for the live run (`--plan`, no calls):**
- 27 groups for the 394 conditions and 748 requirement ids;
- shared prefix 22,320 tokens;
- estimated **$2.69**: generation $2.42 and corrections $0.27, with reasoning included at the measured 5% of output.

## 3. Checks

**Each problem names:**
- its category;
- the affected object;
- the requirement ids;
- whether it is critical. A critical problem that is left open blocks approval.

**Critical:**
- invalid object (schema), invalid reference, `pending` in a rule;
- an operator that does not suit the input's type, a field the input lacks;
- an input that cannot be recorded or derived, or a decision with no role to record it;
- an event-only activity no reachable rule starts;
- a missing action, branch, exception or disposition, or a disposition naming nothing or something that does not
  exist;
- a stated timing with no span, a month written as days or weeks, hours written as days, a stated window that has no
  window;
- duplicate inputs (including one assessment split into one input per visit) and duplicate rules;
- a new input no rule reads; a new input that does not say what happens while it is missing (`wait` or `ask`), or
  is to be asked for while no rule asks for it;
- the engine cannot load the definition with an empty record, or with a record that fills every input;
- an input that does not fit the participant record format.

**Notes (not critical):**
- scope mismatch;
- absence assumed from no record (see section 5);
- an activity whose timing waits on an open item.

**Requirements disposed `unresolved` or `unsupported`** become blocking open items, so they stay visible and the
template cannot be approved with them.

## 4. Added while building (within the approved design)

- **Groups:** conditions are ordered by section first. Conditions added by the inventory review come last in the
  inventory but now join their own section. A remainder under 6 joins the group before it in the same section
  (35 → 27 groups for NCT01852942).
- **Base rules:** the 21 old rules are replaced. The precedence entries and open items that referred only to them are
  dropped, and listed in the reconciliation report. Generation may write new precedence entries.
- **Corrections:**
  - only what a problem names can change. For a requirement-level problem, that is the objects implementing that
    requirement. A repeated original, or the conditions behind an input, come **read only**;
  - changing anything else needs a `dependencyChanges` entry with a reason;
  - a reply can remove a duplicate or unused object, but only one this stage generated and a problem named.
- **Problems with no requirement id** (an activity no rule starts) travel in the request of the group whose
  requirement text best matches the activity's name, or in any request with room. They cost no extra call.
- **Generation:** a group may set dispositions only for its own requirement ids.
- **Live runs refuse an unfinished inventory.** The NCT01852942 inventory says `run.complete: false`, so a live run
  stops before any call; `--plan` and `--no-calls` still work. This applies your decision that the inventory is
  finished first.
- **Replies:** a reply cut short, or not readable as JSON, is recorded as a failed call and requested again on the
  next run. Only readable saved replies are reused. The prewarm runs only on a fresh run.

## 5. Limitations found (nothing changed; for your decision)

- **The app does not use v3.** Generated inputs are consumable by the backend engine through the participant record
  only; no screen shows or records them.
- **The engine treats no record as "did not happen" once a period has passed** (`event_presence` with `absent`). It
  does not read `confirmedCompleteBy`. The checks flag every such use as a visible note; they do not block approval.
  Making the engine wait for a confirmation would be an engine change and needs your approval.
- **Month and year spans must state what happens to a day the target month lacks** (`missingDay`: the schema
  requires it). When the protocol does not say, the expected answer is `review`, never a guess.
- **Base activities with a `pending` timing** (7 in NCT01852942, each tied to an open item) stay pending. The model
  sees them and may fill one only when a requirement states the missing part.
- **83 inventory action mentions of visits or activities do not match an activity id or label** by name. The
  reconciliation report lists them; most are wording differences, not missing visits.
- **Structural coverage does not prove clinical correctness.** Scenario testing is the next stage.

## 6. Tests

`tests/test_protocol_v3_rulegen.py` has 30 tests, using a synthetic inventory and scripted replies. They cover the 25
situations of requirement section 13:

| # | Situation | Test |
|---:|---|---|
| 1–3 | New input, reused input, one input shared by several rules | `test_new_reused_and_shared_inputs` |
| 4 | Repeated assessments as separate records; split per visit flagged | `test_generated_definition_runs_in_the_engine_with_recorded_inputs`, `test_repeated_assessment_split_per_visit_is_flagged` |
| 5 | Study-level event | `test_generated_definition_runs_in_the_engine_with_recorded_inputs` |
| 6 | Unlinked input | `test_unlinked_input_gets_its_binding` |
| 7 | Event visit without trigger | `test_untriggered_event_visit_gets_a_rule` |
| 8 | Several actions | `test_complete_reply_set_needs_no_correction_call` |
| 9, 10, 25 | Missing action generated alone; successful rules kept | `test_missing_action_is_generated_alone_and_successful_rules_are_kept` |
| 11 | Several branches | `test_complete_reply_set_needs_no_correction_call` |
| 12, 21 | Missing branch; several problems in one request | `test_missing_branch_and_action_repaired_in_one_request` |
| 13 | Cohort exception | `test_generated_definition_runs_in_the_engine_with_recorded_inputs` |
| 14 | Unresolved or false mapping | `test_false_mapping_is_a_problem` |
| 15 | Missing window | `test_stated_window_and_timing_must_be_represented` |
| 16 | Calendar months vs days | `test_month_interval_written_as_days_is_corrected` |
| 17 | Missing information vs negative result | `test_missing_information_is_not_a_negative_result` |
| 18 | Correction adding an invalid reference | `test_correction_introducing_an_invalid_reference_is_caught_and_fixed` |
| 19 | Correction adding a duplicate rule | `test_correction_introducing_a_duplicate_rule_is_caught`, `test_duplicate_is_removed_in_the_next_round_and_the_original_stays_read_only` |
| 20 | Unsupported requirement | `test_unsupported_requirement_stays_visible_and_is_never_retried` |
| 22 | Complete set, no correction call | `test_complete_reply_set_needs_no_correction_call` |
| 23 | Retry limit | `test_correction_that_keeps_failing_stops_at_the_round_limit` |
| 24 | Resume | `test_interrupted_run_resumes_from_saved_replies`, `test_a_cut_short_reply_is_reported_and_called_again_next_time` |

**Also tested:**
- usage reported per stage;
- `--plan` makes no call;
- `--no-calls` rebuilds from saved replies;
- a live run refuses an unfinished inventory;
- a group cannot dispose another group's requirements;
- base rule replacement;
- `--check` on the 25 November rules (skipped where that file is absent);
- existing templates: the showcase and the S‑103 draft.

**Regression, before and after the build:**

| Check | Before | After |
|---|---|---|
| Protocol v3 tests (parse, conditions, pipeline, engine) | 75 passed | 75 passed (105 with the new 30, in one session) |
| S‑103 engine probes | 96/105 | 96/105, identical item by item (all 9 failures are the 2 known engine gaps) |

## 7. Next steps (each needs your authorization; OpenAI credit is currently exhausted)

1. Finish the NCT01852942 inventory: `python -m app.protocol_v3.conditions .tmp/condition-inventory/nct01852942/step1
   --instructions ci-1`, about $0.25.
2. Run `--plan` again on the finished inventory, then make the phase 3 live run, about $2.7:
   `python -m app.protocol_v3.rulegen .tmp/condition-inventory/nct01852942/step1 --base
   D:/mtb_tmp/protocol-v3-runs/NCT01852942-2026-11-25/live-run/protocol.v3.json`.
3. Review the run: coverage, corrections, what stayed unresolved, a hand check of sampled rules against their
   quotations, and estimated against actual cost.
