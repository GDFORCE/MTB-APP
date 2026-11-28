# Kit extraction schema: final version (proposal)

Prepared 25 November 2026. **Status: proposal.** No code uses it yet. Today the AI is given
`prompts.SCHEMA` (call it v1: `_prompt_text.py` extended in `prompts.py`, checked by `normalize.py`,
run by `frontend/src/features/kit/schedule.ts`). This document is the single shape everything read
from a protocol PDF should end up in. It keeps every v1 element that works, removes the places where v1
had two ways to say one thing, and adds what the 25 November measurement showed v1 cannot hold.

## Why a new version

Recorded AI replies for the seven bench protocols (BP11-301 and SYN-01 to SYN-06) were replayed
through the current clean-up and engine (run `run-05-replay-current`, no model calls):
**1,162 / 1,196 checks pass**. The visit grid, windows and assessment table are right. All 34 failures
and the 47 "cannot represent / approximated" points are conditional, "if this happens" behaviour:

| Loss | Points / findings | Cause in v1 |
|---|---|---|
| Effect meant for one occurrence applied to every later one | ~8 points, 3 protocols | Rule effects always run "from the trigger date on" |
| Cross-check / events check saw an error but could not fix it | 9 points, 5 protocols | Each stage has its own small list of fields it may change (anchors, event visits and scheduled-visit anchors are out of reach) |
| End-of-study visit "4 weeks after the last dose" dated from the event | BP11 ET01, ET02 | `count_from` is in the prompt and kept by clean-up, but the engine never reads it; the AI also wrote `anchor`, which event visits ignore |
| Times in hours ("48–72 h", "within 24 h") | 4 points | Offsets and windows are days only |
| Windows measured from another date; conditional ranges and durations | 4 points | Window is only ± around the visit's own target |
| Calendar months, business days, first Monday after | 6 points, 6 findings | Days only (pattern handlers added 18 Nov, not in these replies) |
| "Two consecutive missed visits → withdrawn" not raised at all | 1 finding | Triggers are only an anchor date or a logged event |
| Topics never looked at (diary Day −7 convention, late dose) | 5 not raised, 2 only in notes | Nothing makes the AI answer each standard topic |
| Branch chosen by an extra question instead of the date | 7 findings (SYN-05) | Two ways to separate branches; unanswered question = nothing fires |

## Design rules

1. **One way to say each thing.** Every "counted from" is one `from` date reference (v1 had `anchor`,
   `relative_to`, `follows`, `follows_occurrence`, `count_from`). Everything an event changes is a rule
   (v1 had event `visits`/`ends_schedule`/`sets_anchor`/`keeps_visits` *and* rules for the same thing).
2. **Unknown is `null` plus an open point.** Nothing is defaulted: no window → `null` with
   `stated: false`; no count → `null`; no starting dose → `null`.
3. **Every element carries `source`** with the page and a verbatim quote of at most 300 characters.
4. **Units are explicit.** Every length of time is a `Span`. A bare number still means days.
5. **What changes a date, an assessment or who is asked something must be executable.** Text fields
   (`effect`, `note`, `instructions`) are for people and never change the schedule.
6. **Every standard topic gets an answer** (`topics`), so "not in the protocol" is recorded and
   differs from "nobody looked".
7. **One correction language** (`Patch`) for review answers, the cross-check and the events check, so a
   later stage can fix anything an earlier one wrote.

## The schema

Same notation as v1 (`/* */` comments are instructions to the AI). `NEW` marks what v1 lacks;
`CHANGED` marks a v1 element said differently.

```text
{
  "protocol": {"title": string, "number": string|null, "version": string|null, "amendment": string|null,
     "date": string|null /* issue date as printed */, "sponsor": string|null, "phase": string|null,
     "indication": string|null, "registry_ids": [{"registry": "NCT"|"EudraCT"|"CTRI"|"ISRCTN"|string, "id": string}],
     "design_summary": string /* 2-3 sentences */},

  "design": {                                                                            /* NEW (descriptive) */
     "type": "parallel"|"crossover"|"single_arm"|"factorial"|"basket"|"umbrella"|"adaptive"|"other",
     "blinding": "open"|"single"|"double"|"triple"|null,
     "randomisation": null | {"ratio": string|null, "stratified_by": [string]},
     "parts": [{"id": string, "label": string, "description": string}] /* Part A/B, cohorts, sub-studies, extension */},
  "arms": [{"id": string, "name": string, "description": string,
     "blinded": boolean /* NEW: the assignment is stored but never shown to blinded roles */}],

  "procedures": [Procedure]          /* NEW: one entry per schedule-table row; visits refer to them by id */,
  "questions": [Question],
  "anchors": [Anchor],
  "visits": [Visit]                  /* scheduled visits: the schedule-table columns plus visits only the text defines */,
  "measures": [Measure],
  "doses": [Dose],
  "events": [Event]                  /* what staff log; what each one changes is in rules */,
  "rules": [Rule],
  "obligations": [Obligation]        /* NEW: deadlines that are not visits (SAE report within 24 h) */,
  "phases": [Phase], "study_events": [StudyEvent]        /* study-wide, as v1 */,
  "pattern_rules": [PatternRule]     /* last resort: a timing rule nothing above can hold, as v1 */,

  "topics": [Topic]                  /* NEW: every standard topic answered */,
  "schedule_table_pages": [number],
  "sections": [{"section": string, "pages": [number, number], "status": "modelled"|"no_schedule_content"|"not_read"}] /* NEW */,
  "open_points": [OpenPoint],
  "review_questions": [ReviewQuestion],
  "notes": [string] /* background only; anything that changes a date, an assessment or a question is an open point */
}

── Shared types ─────────────────────────────────────────────────────────────────────────────────

Span = number /* days */
     | {"value": number, "unit": "minute"|"hour"|"day"|"week"|"business_day"|"calendar_month"|"calendar_year"}   /* NEW */
     /* "Day 30" = 30; "6 weeks" = 42; "48 h" = {"value": 48, "unit": "hour"}; calendar_month only when the
        protocol means the calendar ("same date each month"), never for "Month 1 = Day 30" */

Source = {"page": number, "quote": string /* verbatim, <= 300 chars */, "section": string|null,
          "table": string|null, "footnote": string|null}                                   /* CHANGED: v1 had a free string */

DateRef = {"anchor": anchorId}
        | {"visit": visitId, "n": number|"same"|"previous"|"last", "date": "actual"|"planned"}
              /* "actual" = the recorded date once there is one, the planned date until then */
        | {"event": eventId, "n": number|"first"|"last"}
        | {"trigger": true}       /* inside a rule: the date of the rule's trigger */           /* NEW, replaces count_from */

Window = {"before": Span|null, "after": Span|null, "stated": boolean}
         /* null both sides + stated false = the protocol gives no window; 0 only for "exactly on that day" */

Align = null
      | {"weekday": "mon"|"tue"|"wed"|"thu"|"fri"|"sat"|"sun", "direction": "on_or_after"|"on_or_before"|"nearest"}  /* NEW */
      | {"non_working_day": "next"|"previous"|"nearest", "holidays": "national"|"site"|"none"}                         /* NEW */

Condition = {"question": questionId, "in": [value]}
          | {"question": questionId, "op": "="|"!="|"<"|"<="|">"|">=", "value": number|string}
          | {"any": [Condition]} | {"not": Condition}
          | {"event": eventId, "happened": boolean, "before": DateRef|null}
          | {"visit": visitId, "n": number|null, "status": "done"|"missed"|"not_done", "consecutive": number|null}  /* consecutive NEW */
          | {"measure": measureId, "limit": Limit, "at": DateRef|null}       /* NEW: values usable in visit/procedure conditions */
          | {"count": {"event": eventId} | {"visit": visitId, "status": "missed"|"done"},
             "between": {"from": DateRef, "to": DateRef|null}, "op": "="|">="|">"|"<="|"<", "value": number}     /* NEW */
          /* rules only: */
          | {"event_question": questionId, "in": [value]}
          | {"timing": {"from": DateRef, "min": Span|null, "max": Span|null}}   /* when the trigger happened */
          | {"occurrence": number}                                              /* the nth time the trigger happens */
          /* Branches of one trigger that the date tells apart use "timing", never a new event question */

Limit = {"measure": measureId, "op": "<"|"<="|">"|">=", "value": number|null, "baseline_factor": number|null,
         "of": "latest"|"worst_here"|"worst_so_far"} | {"any": [Limit]}

Trigger = {"anchor": anchorId}                     /* that date becomes known */
        | {"event": eventId}                       /* staff log it */
        | {"visit": visitId|"any", "n": number|null, "status": "done"|"missed"|"late",
           "consecutive": number|null /* "two consecutive missed" = 2 */, "late_by": Span|null}       /* NEW */
        | {"measure": measureId, "limit": Limit, "at_visit": visitId|null}                             /* NEW */
        | {"answer": questionId, "in": [value]}    /* a decision answered during the study */          /* NEW */

Scope = "all_after"          /* default: every matching occurrence after the trigger date */
      | "this"               /* only the occurrence that triggered it */                              /* NEW */
      | "next"               /* only the next occurrence */                                            /* NEW */
      | {"next_n": number} | {"until": DateRef}                                                        /* NEW */

Effect = (one of the following, each with optional "scope": Scope)
   {"do": "stop_visits", "visits": [visitId]|"all", "keep": [visitId], "same_day": "keep"|"cancel"}
   {"do": "end_participation", "keep": [visitId], "trigger_is_last_dose": boolean}
        /* withdrawal, death, early termination; trigger_is_last_dose = v1 stop_is_last_dose */
   {"do": "add_visit", "visit": Visit}          /* timing.from usually {"trigger": true} or the last-dose anchor */
   {"do": "stop_procedures", "visits": [visitId]|"all", "procedures": [procedureId]}
   {"do": "add_procedures", "visits": [visitId]|"all", "procedures": [ProcedureUse]}
   {"do": "reschedule", "visits": [visitId]|"triggering", "to": "asap"|{"offset": Span}, "shift_later": boolean}  /* NEW */
   {"do": "change_timing", "visits": [visitId], "every": Span|null, "window": Window|null}                         /* NEW */
   {"do": "set_anchor", "anchor": anchorId}    /* v1 event sets_anchor and rule starts */
   {"do": "set_answers", "answers": {questionId: value}}   /* crossover */
   {"do": "pause", "visits": [visitId], "resume": DateRef|null, "mode": "shift"|"skip"}
   {"do": "dose_change", "dose": doseId, "step": number|null, "to": levelId|null, "stop": boolean}
   {"do": "restart", "from_anchor": anchorId, "new_participant_id": boolean}   /* rescreening */                    /* NEW */
   {"do": "start_obligation", "obligation": obligationId}                                                         /* NEW */

Patch = {"op": "set"|"add"|"remove", "path": string /* "visits[c1d1].timing.window", "rules[stop_tx].effects[0].keep" */,
         "value": any, "reason": string, "source": Source|null}                                        /* NEW: one language */

── Objects ──────────────────────────────────────────────────────────────────────────────────────

Procedure = {"id": string, "name": string /* row label as printed */,
   "category": "consent"|"eligibility"|"history"|"exam"|"vitals"|"ecg"|"lab"|"pk"|"pd"|"imaging"|"questionnaire"
              |"diary"|"dosing"|"dispense"|"return"|"ae_review"|"conmed_review"|"other",
   "footnotes": [string], "source": Source}

ProcedureUse = procedureId
   | {"id": procedureId, "if": [Condition], "need": "required"|"if_indicated"|"optional",
      "reuse_within": Span|null /* "results within 72 h may be used" */, "within_before": Span|null /* own limit before the visit */,
      "fasting": boolean|null, "note": string|null, "source": Source|null}

Question = {"id": string, "label": string /* 1-3 words */, "text": string /* <= 60 chars */,
   "scope": "participant"|"study"|"decision", "ask_at": null | {"visit": visitId, "n": number|null} | {"anchor": anchorId},
   "kind": "choice"|"boolean"|"number", "unit": string|null /* NEW */, "options": [{"value": string, "label": string}],
   "help": string /* <= 90 chars */, "default": null /* never invented */, "answer_roles": ["pi"]|null,
   "blinded": boolean /* NEW: hidden assignment */, "source": Source}

Anchor = {"id": string, "label": string, "kind": "start"|"relative"|"ask"|"last_visit",
   "from": DateRef|null, "offset": Span|null              /* CHANGED: v1 relative_to + offset_days */,
   "offset_stated": boolean, "set_by": null | {"visit": visitId} | {"event": eventId}   /* CHANGED: v1 set_by_visit / event sets_anchor */,
   "question": string|null, "optional": boolean, "scope": "participant"|"study", "date_basis": "planned"|"confirmed",
   "ranges": [{"from": DateRef, "min": Span|null, "max": Span|null, "if": [Condition]}]
        /* CHANGED: v1 range; first matching applies ("28 days, or 42 if the diary was repeated") */,
   "estimates": [{"when": [Condition], "from": DateRef, "offset": Span}],
   "last_of": [visitId], "last_with": [procedureId], "is_day1": boolean, "day_zero": boolean,
   "source": Source}

Visit = {"id": string, "code": string, "name": string, "section": string /* as printed: Screening, Cycle 1, Follow-up */,
   "modality": "site"|"phone"|"home"|"remote"|"video",
   "modality_alternatives": [{"modality": string, "if": [Condition], "note": string|null}]   /* NEW: "telephone if unable to attend" */,
   "timing": {"from": DateRef, "offset": Span, "window": Window, "align": Align,
              "constraints": [{"from": DateRef, "min": Span|null, "max": Span|null}]   /* NEW: "baseline within 3 days before actual C1D1" */},
                                                    /* CHANGED: v1 anchor, offset_days, window_*, follows, follows_occurrence, count_from */
   "include_if": [Condition],
   "repeat": null | Repeat,
   "procedures": [ProcedureUse] /* every assessment the table marks for this visit, nothing else */,
   "timepoints": [Timepoint],
   "periods": [{"label": string, "kind": "confinement"|"diary"|"device"|"other", "length": Span, "if": [Condition]}]
        /* CHANGED: v1 duration_days, now several per visit and conditional */,
   "instructions": [{"text": string, "if": [Condition], "kind": "prep"|"order"|"timing"|"dose"|"other", "source": Source|null}],
   "prep": null | {"fasting": Span|null, "hold_medication": [string], "bring": [string], "notes": [string]},
   "check": null | Check,
   "arrive_before": null | {"visit": visitId, "before": Span},
   "min_gap": null | {"after": visitId|null, "gap": Span},
   "combine_with": [{"visit": visitId, "date": "adaptive"|"fixed"}],
   "asap_if_past": boolean,
   "source": Source}

Repeat = {"every": Span, "chain": boolean /* next counts from the previous ACTUAL date */,
   "count": number|null, "count_question": questionId|null, "start_n": number,
   "label_pattern": string, "code_pattern": string,
   "stages": [{"every": Span, "until": Span|null}],
   "stop_at": [{"anchor": anchorId} | {"event": eventId} | {"check_met": true} | {"after": Span}]
        /* CHANGED: v1 until_anchor, until_check, max_days; whichever comes first; {"event"} = "until the pregnancy outcome" */,
   "open_ended": boolean, "show_ahead": number|null,
   "max_delay": Span|null /* what happens beyond it is a rule with trigger {"visit", "status": "late", "late_by"} */,
   "adaptive": null | Adaptive /* as v1 */,
   "overrides": [{"n": [number], "every": number|null, "from": number|null, "to": number|null,
                  "add": [ProcedureUse], "remove": [procedureId],
                  "window": Window|null, "modality": string|null, "skip": boolean /* NEW */, "note": string|null}]}

Timepoint = {"label": string, "ref": "dose"|"dose_start"|"dose_end"|"meal"|"check_in" /* NEW: infusion start vs end */,
   "offset_min": number, "window_before_min": number, "window_after_min": number,
   "procedures": [ProcedureUse], "if": [Condition], "source": Source|null}

Check = {"id": string, "text": string /* yes/no with the threshold */, "help": string|null,
   "recheck": Span|null, "max_wait": Span|null, "on_timeout": "stop"|"warn", "stop_visits": [visitId],
   "measures": [measureId], "limits": [Limit],
   "dose_changes": [{"if": [Limit|{"held": {"op": string, "value": Span}}], "dose": doseId, "step": number|null,
                     "to": levelId|null, "stop": boolean, "occurrence": number|null, "and_later": boolean}],
   "actions": [{"if": [Limit], "do": "give"|"reduce"|"skip"|"hold", "percent": number|null, "dose": doseId|null}],
   "source": Source|null}

Measure = {"id": string, "label": string, "unit": string|null, "kind": "value"|"grade"|"boolean",
   "worse": "lower"|"higher"|null, "baseline": string|null}

Dose = {"id": string, "label": string, "levels": [{"id": string, "label": string, "drop_visits": [visitId]}],
   "start": levelId|null, "visits": [visitId], "regimen": "at_visit"|"daily_between_visits"|"other" /* NEW */,
   "below_lowest": "stop"|"warn", "stop_visits": [visitId], "source": Source|null}

Event = {"id": string, "label": string, "category": TopicId|null, "repeatable": boolean,
   "questions": [{"id": string, "label": string, "text": string, "kind": "choice"|"boolean"|"number", "options": [...]}],
   "record_roles": ["pi"]|null, "site_actions": [string], "source": Source}
   /* CHANGED: what the event does (visits it adds, ending participation, the date it sets) is in rules */

Rule = {"id": string, "label": string /* <= 40 chars */, "when": Trigger, "if": [Condition], "effects": [Effect],
   "allowed": null | {"from": DateRef, "min": Span|null, "max": Span|null, "not_on_visit": visitId|null},
   "blocks": [ruleId], "effect": string /* <= 160 chars, for staff */, "source": Source}
   /* CHANGED: v1 flat stop_visits / stop_all / keeps_visits / starts / pause / set_answers / dose_changes /
      stop_procedures / add_procedures become entries of "effects" */

Obligation = {"id": string, "label": string /* "Report the SAE to the sponsor" */, "when": Trigger, "due": Span,
   "who": "site"|"pi"|"sponsor"|"participant", "repeat": null | {"every": Span, "stop_at": [...]} /* "until resolved" */,
   "source": Source}                                                                                       /* NEW */

Topic = {"topic": TopicId, "status": "modelled"|"no_schedule_change"|"not_in_protocol"|"unclear",
         "ids": [string] /* the elements that model it */, "source": Source|null}                   /* NEW */
TopicId = "pregnancy"|"consent_withdrawal"|"treatment_discontinuation"|"early_termination"|"death"|"lost_to_follow_up"
   |"serious_adverse_event"|"dose_interruption"|"dose_change"|"disease_progression"|"overdose"|"rescue_medication"
   |"unscheduled_visit"|"screen_failure"                                    /* the 14 of today's events check */
   |"rescreening"|"missed_visit"|"late_or_delayed_dose"|"visit_window_convention"|"day_numbering"
   |"end_of_study_definition"|"follow_up_after_discontinuation"|"ae_follow_up"|"reporting_deadlines"
   |"pk_sampling"|"diaries"|"dispensing_and_returns"|"fasting_and_preparation"|"study_wide_end"     /* NEW */

PatternRule, Adaptive, Phase, StudyEvent = as v1 (pattern_rules with calc v1 "program"; repeat.adaptive; phases; study_events)

OpenPoint = {"id": string, "kind": "cannot_represent"|"approximated"|"ambiguous"|"conflict"|"not_stated",
   "text": string /* <= 200 chars */, "affects": [string], "used": string /* what the schedule does meanwhile */, "source": Source}

ReviewQuestion = {"id": string, "text": string, "why": string, "recommended": string,
   "options": [{"value": string, "label": string, "patches": [Patch]}]}       /* CHANGED: any path, not a fixed field list */
```

## What goes where

| In the protocol | Element |
|---|---|
| Title page, version, amendment, registry number | `protocol` |
| Design, blinding, randomisation, parts, cohorts | `design`, `arms` (descriptive) |
| Schedule-table rows (assessments) | `procedures` |
| Schedule-table columns (visits), day and window | `visits[].timing` |
| Marks in the table, footnote conditions ("WOCBP only") | `visits[].procedures` with `if` |
| "Cycle n Day 1 every 21 days", "every 8 weeks then every 12" | `repeat` (`every`, `stages`, `chain`) |
| "Until progression", "up to 2 years", "until the outcome" | `repeat.stop_at` |
| Different assessments at some cycles ("CT every 3rd cycle") | `repeat.overrides` |
| Screening range, Day 1, randomisation, surgery date | `anchors` (`ask` with `ranges`) |
| "30 days after the last dose" | anchor `last_visit` + visit `timing.from` |
| Arm, cohort, age, childbearing potential | `questions` scope participant |
| Country or site option | `questions` scope study |
| Responder at Week 16, eligible for extension | `questions` scope decision with `ask_at` |
| PK sampling, timed post-dose assessments | `timepoints` (`ref` dose / dose start / dose end) |
| Confinement, diary periods | `periods` |
| Fasting, medication to hold, what to bring | `prep` |
| "Questionnaires before other assessments", fed/fasted by sequence | `instructions` |
| Go/no-go before dosing ("ANC ≥ 1.0") | `check` with `measures` and `limits` |
| Dose-modification table, dose levels | `doses` and `check.dose_changes` / `actions` |
| Pregnancy, withdrawal, SAE, progression, unscheduled visit | `events` + `rules` with `when: {event}` |
| Missed visit, two missed in a row, late cycle | `rules` with `when: {visit, status}` |
| Lab value crosses a limit → extra visits | `rules` with `when: {measure}` |
| "This dose only", "at the next infusion only" | effect `scope` |
| Rescreening | effect `restart` |
| SAE report within 24 h, follow AE until resolved | `obligations` |
| Last participant completes Week 12 → everyone ends | `study_events`, `phases` |
| Calendar months, business days, first Monday after | `Span` units and `Align` |
| Anything still not representable | `pattern_rules` (calc v1), else `open_points` |
| What the protocol leaves open or contradicts | `open_points`, `review_questions` |
| Which standard topics were checked | `topics`, `sections` |

## Changes from v1

| v1 | Final | Why |
|---|---|---|
| `anchor` + `offset_days`, `follows`, `follows_occurrence`, event-visit `count_from` | `timing.from` (DateRef) + `offset` | One way to say "counted from"; the AI used `anchor` where `count_from` was meant (BP11) |
| `window_before`, `window_after`, `window_stated` | `timing.window` | Hours allowed; "not stated" kept |
| `duration_days` | `periods[]` with `if` | Several per visit, conditional diary (SYN-03) |
| `repeat.every_days`, `until_anchor`, `until_check`, `max_days` | `repeat.every`, `stop_at` | Units; stop on an event |
| anchor `relative_to`, `range`, `set_by_visit`; event `sets_anchor` | `from`, `ranges[]` with `if`, `set_by` | Conditional range (BP11 diary repeat) |
| event `visits`, `ends_schedule`, `keeps_visits`, `sets_anchor` | rules with `effects` | One place for what an event changes |
| rule flat fields (`stop_visits`, `stop_all`, `starts`, `pause`, ...) | `effects[]`, each with `scope` | One-occurrence effects |
| `source` string, rule `quote`/`page` | `Source` on every element | Provenance everywhere |
| procedure names repeated per visit | `procedures` catalogue + ids | `stop_procedures` matched names exactly; a different spelling did nothing |
| review patch field list; cross-check `corrections`; events-check `remove_*`/`add_tests` | `Patch` | Any stage can fix any field (9 points) |
| `event_check` checklist (14 events) | `topics` (28) | Diary convention, late dose and missed-visit handling were never raised |

`normalize` should accept both shapes during the change and convert v1 into the final shape. Patient
records do not change: visit keys (`<visit>#n`, `ev.<event>.<visit>#n`, `se.<confirmation>.<visit>#1`)
stay as they are, and patients stay pinned to their `kit_model_version`.

## Rollout

1. **Engine bug first, no schema change:** make `schedule.ts` count event-added visits from
   `count_from` (today ignored at line 994). Fixes BP11 ET01/ET02.
2. **`Patch` for the cross-check and events check:** 9 open points in the bench were errors a later stage saw but could not correct.
3. **`timing.from` / `DateRef` and `Span` in `normalize`**, converted to v1 for the engine at first;
   then hour units and `Align` in the engine (retires most `CALENDAR_MONTHS`/`BUSINESS_DAYS`/`WEEKDAY` pattern rules).
4. **`effects[]` with `scope`, and the new triggers** (`visit` status with `consecutive`/`late_by`,
   `measure`, `answer`): engine work in `schedule.ts`, mirrored in `normalize`.
5. **`topics` checklist** in the model and events prompts.
6. **`procedures` catalogue, `periods`, `obligations`, `design`.**
7. After each step: `npm run test:kit`, the kit backend tests and the bench
   (`scripts/kit_bench_all.py <run> --replay run-03-prompts`; a fresh `--run` with the new prompt costs about
   25 model requests).

Consider giving the model a JSON Schema (`response_format: json_schema`) generated from this document
instead of `json_object`, so shape errors are refused before clean-up. Check the provider's limits on
nesting and `anyOf` first.

## Deliberately left out

- Dose amounts (mg/m², weight-based doses): `doses` holds levels only.
- Randomisation and allocation logic: `design.randomisation` is descriptive; the arm is a question.
- Kit and supply inventory: dispensing and returns are `procedures` with categories `dispense`/`return`.
- Automatic detection of study-wide events: confirmed by the study team, as today.
- Clinical judgement: "if clinically indicated" stays `need: "if_indicated"`; nothing decides it for staff.
