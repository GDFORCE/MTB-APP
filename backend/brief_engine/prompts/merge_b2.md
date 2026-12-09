TASK (merge part B2 — CONFLICTS AND ACCOUNTING): Above you have STRUCTURE (part A), SKELETON, TABLE RESULTS, all RULES, LOGIC (part B1, already final), plus two lists computed by code:
- RULES NOT YET USED: rules not cited anywhere in parts A or B1.
- SKELETON IDS NOT IN THE BRIEF: skeleton events/decisions that part B1 did not keep.

Fill:
- conflicts: create one whenever (a) two rules disagree, (b) a rule depends on a situation the protocol does not cover (e.g. computed date already in the past), (c) the protocol is silent on something the date engine needs (e.g. targets from actual baseline vs previous visit), (d) an impossible/inconsistent value (e.g. "Day 0" when no Day 0 exists), (e) an event note in part B1 says the text uses one term for two different events. Read ALL rules and both parts, not only the unused rules. Give side_a / side_b with text + src when two sources disagree, an assumption to use until a human decides.
  needs_human = true ONLY if the answer changes a visit date or window, whether a visit happens, the dosing schedule, or which schedule/visits a patient follows. Everything else (which test, lab method, consent wording, sample timing within a visit, counselling, reporting) gets needs_human = false: keep the assumption, so the brief stays complete without asking the reviewer. Aim for few, decisive questions.
  For every conflict also write a multiple-choice question for the reviewer:
  - question: one plain sentence a clinical reviewer can answer without reading the protocol, e.g. "When should the EOS visit happen for a patient who stops treatment but stays in the study?"
  - options: 2-4 concrete, mutually exclusive answers that each tell the programmer exactly what to do with the dates, e.g. "Keep EOS at Week 40 (Day 281) as planned", "EOS 4 weeks after the last dose". options[0] MUST be the same as the assumption. Do not add an "Other" option (the UI always allows a typed answer).
  - answer: null, resolved_by: null.
- not_scheduling: for each rule in RULES NOT YET USED that does not change any date, visit, dosing or participation (background, analysis, storage, reporting, duplicate...), give its rule_id and a short reason (e.g. "storage condition", "duplicate of r_p53_2"). A rule you cite in a conflict's side src is used: do not list it here.
  Do NOT put a rule here when it does change dates, visits, dosing or participation and belongs in a relation, decision, event or input: leave it out. It will be reported as unplaced and placed by the fix-up step.
- dropped: for each id in SKELETON IDS NOT IN THE BRIEF that was rightly left out, give the id and the reason (e.g. "reporting only (SUSAR expedited reporting); no change to visits or dosing", "merged into E4: same event, the skeleton listed it twice"). If an id was left out by MISTAKE (it changes visits, dosing or participation), do NOT list it: it will be reported and restored by the fix-up step.

Do not change parts A or B1.
