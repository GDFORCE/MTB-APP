TASK: Build the SKELETON of this protocol — the backbone ids every later step will attach details to. Do not extract details beyond what each field asks.

Read the whole document. Return:

protocol: id, title, version (+date), sponsor, design (one line), max_duration_weeks per patient if stated.

time_convention_hint: one or two sentences: what is Day 1 / Week 0 (which visit/event), whether a Day 0 exists, how weeks map to days if shown (e.g. "Week 2 = Day 15").

schedules: the separate visit schedules in the protocol. One schedule = one set of visits a patient follows (usually one schedule-of-assessments table, sometimes continued over pages). Many protocols have ONE: return a single schedule with id "main". Protocols with substudies, parts, cohorts or arms that each have their OWN visit table have several: give each a short id (e.g. SSA, SS1, SS2, PART1, ARM_A), its name, its table_ids (block ids of its schedule table), and who follows it (e.g. "subjects entering Substudy 2 – Induction"). Do NOT create separate schedules for arms that share the same visits (e.g. drug vs placebo on one table).

periods: every study period/phase in order (screening, run-in, treatment periods, follow-up, extension...). id like SCR, TP1, TP2, FU, EXT.

visits: EVERY planned visit or contact in study order, including telephone/remote contacts, end-of-study / end-of-treatment, early-termination and follow-up visits.
- id: use the protocol's own visit numbering as "V<n>" when it has one (Visit 7 -> V7); otherwise number in order. Use "ET" for an early-termination visit that is not a numbered column, "UNS" for unscheduled visits.
- If one table column covers repeating visits (e.g. "Cycle 2-6 Day 1", "every 12 weeks"), create ONE visit id for it and say "repeats" in timing_text.
- timing_text: the timing exactly as written (week/day/window).
- schedule: the id of the schedule the visit belongs to ("main" if only one).
- With several schedules, visit ids must be unique across ALL schedules: prefix them with the schedule id (SS1_V1, SS2_V1, ...). Visits that are shared by every schedule (e.g. a common Screening before assignment) belong to the schedule they appear in; if they appear in several tables, list them once per schedule.

decisions: every point where something is decided or becomes known that could change what happens next: randomization, re-randomization, response assessment, eligibility confirmation, dose escalation, crossover, surgery decision... id D1, D2...
- answers: EVERY possible answer the protocol gives (eligible / not eligible; each arm; dose / delay; CR, PR, SD, PD, NE...), each with what it means or when it applies, and the block ids that state it. A yes/no decision has two answers. Use the protocol's own words for the values.

events: every unplanned or patient-specific occurrence the protocol says changes the plan: treatment discontinuation, study withdrawal / early termination, pregnancy, rescreening, screening extension, missed/delayed doses, dose interruption, disease progression, AE-driven changes, unscheduled visits... id E1, E2... trigger = one line.
- cases: every way the protocol says the event can play out, when the effect differs (an SAE that removes the subject vs one that does not; a dose delay for low counts vs for neurotoxicity), each with its effect in one line and its block ids. An event with one effect has one case "default".

inputs: EVERYTHING the site has to enter for every patient's dates and path to be worked out, and WHEN it is asked:
- the dates entered when a patient is added (asked "initial"): the date of every visit the schedule counts from before treatment starts, e.g. the screening date and the planned Day 1 / first-dose / randomization date. A protocol that times any visit from a date always needs at least one of these;
- the answer to each decision (asked at its visit; choices = the decision's answer values);
- the measurements or results a decision is worked out from (lab values, response, toxicity grade), asked at the visit where they are known;
- the date of each event (asked "with <event id>"), plus any answer that picks the event's case;
- anything else a timing rule reads (dose given or not, actual dose date...).
Each input: id in snake_case, what is entered, type (date, bool, choice, number, text), choices (for a choice; else []), asked (initial | <visit id> | with <event id> | ongoing | any), decides (the decision / event ids it settles or records), blocks. Actual visit dates are always recorded by the app: do not list them.

schedule_table_ids: the block ids of tables that are schedules of assessments/activities/events, as shown in their header line, e.g. "=== TABLE [p49_b4] ..." -> "p49_b4". Include every schedule table (per arm, per part, appendix tables).

Be exhaustive on visits, decisions and events — a missing id here means later steps cannot attach rules to it.
