TASK (merge part B2 — CONFLICTS AND ACCOUNTING): Above you have STRUCTURE (part A), SKELETON, TABLE RESULTS, all RULES, LOGIC (part B1, already final), plus two lists computed by code:
- RULES NOT YET USED: rules not cited anywhere in parts A or B1.
- SKELETON IDS NOT IN THE BRIEF: skeleton events/decisions that part B1 did not keep.

Fill:
- conflicts: create one whenever (a) two rules disagree, (b) a case the protocol itself creates (a branch, event, decision or limit it names) but gives no outcome for, (c) the protocol is silent on something the date engine needs (e.g. targets from actual baseline vs previous visit), (d) an impossible/inconsistent value (e.g. "Day 0" when no Day 0 exists), (e) an event note in part B1 says the text uses one term for two different events. Read ALL rules and both parts, not only the unused rules. Give side_a / side_b with text + src when two sources disagree, an assumption to use until a human decides.
  needs_human = true ONLY if the answer changes a visit date or window, whether a visit happens, the dosing schedule, or which schedule/visits a patient follows. Everything else (which test, lab method, consent wording, sample timing within a visit, counselling, reporting) gets needs_human = false: keep the assumption, so the brief stays complete without asking the reviewer. Aim for few, decisive questions.
  ASK ONLY WHAT THE PROTOCOL DOES NOT ANSWER. Before setting needs_human = true, look for the answer in every rule, table footnote and definition (not only the two passages that seem to disagree). If the protocol settles it, the reviewer is NOT asked: set needs_human = false, make the assumption the protocol's answer and put the passage that settles it in side_b (or side_a). The protocol settles it when:
  - a footnote, note or later section states the case directly (e.g. "subjects who discontinue early complete EOT as soon as possible and return 4 weeks later for EOS" answers which visits a discontinued subject still has);
  - a general rule covers the case once it is applied: a reason listed under a general rule falls under that rule (e.g. "Sponsor's decision" listed among withdrawal reasons -> the withdrawal rule's visits apply);
  - two statements agree once you do the arithmetic: count before calling numbers inconsistent (Day 1 to Day 14 inclusive is 14 days = 2 completed weeks, so "Week 2 = Day 14" agrees with "week = completed weeks of treatment").
  needs_human = true only when no text gives the answer: the app needs a number or date the protocol does not give ("as soon as possible", "promptly (eg, 48-72 hours)", "two or three times weekly"), or two statements still disagree after reading both in full. In `issue`, say what the protocol leaves open, in one line.
  STAY INSIDE THE PROTOCOL. Cover every case the protocol states, and only those. Do not create a conflict for a
  case the protocol rules out or never raises: if it says cycles start at T5, do not ask what happens if they do not;
  if a visit always follows another, do not ask what happens when it does not. Late, missed or out-of-window visits,
  dates already in the past, data that cannot be matched, a trial suspended or ended, amendments and re-consent are
  handled by the app for every protocol (staff record what happened): never a conflict unless the protocol gives that
  case its own schedule effect, and then only when that effect is unclear.
  SAME RULE WRITTEN SEVERAL WAYS. When the protocol states one rule in several places with different words or numbers,
  count the passages: use the reading most of them give (needs_human = false, assumption = that reading, the majority
  passages in side_a and the others in side_b). If they are evenly split, use the dedicated detailed section over a
  summary, synopsis, schema or abstract (needs_human = false). Ask only when the split is even and no detailed section
  decides it.
  For every conflict also write a multiple-choice question for the reviewer:
  - question: one plain sentence a clinical reviewer can answer without reading the protocol, e.g. "When should the EOS visit happen for a patient who stops treatment but stays in the study?"
  - options: 2-4 concrete, mutually exclusive answers that each tell the programmer exactly what to do with the dates, e.g. "Keep EOS at Week 40 (Day 281) as planned", "EOS 4 weeks after the last dose". options[0] MUST be the same as the assumption. Do not add an "Other" option (the UI always allows a typed answer).
  - answer: null, resolved_by: null.
- not_scheduling: for each rule in RULES NOT YET USED that does not change any date, visit, dosing or participation (background, analysis, storage, reporting, duplicate...), give its rule_id and a short reason (e.g. "storage condition", "duplicate of r_p53_2"). A rule you cite in a conflict's side src is used: do not list it here.
  Do NOT put a rule here when it does change dates, visits, dosing or participation and belongs in a relation, decision, event or input: leave it out. It will be reported as unplaced and placed by the fix-up step.
- dropped: for each id in SKELETON IDS NOT IN THE BRIEF that was rightly left out, give the id and the reason (e.g. "reporting only (SUSAR expedited reporting); no change to visits or dosing", "merged into E4: same event, the skeleton listed it twice"). If an id was left out by MISTAKE (it changes visits, dosing or participation), do NOT list it: it will be reported and restored by the fix-up step.

Do not change parts A or B1.
