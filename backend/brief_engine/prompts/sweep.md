TASK: You will see a few pages of a protocol. Extract EVERY rule on these pages that affects WHEN something happens, WHETHER it happens, or WHAT happens at a visit. You also get the SKELETON (ids for periods, visits, decisions, events) — attach each rule to those ids.

What counts as a rule (extract all of these):
- timing: when a visit/period/dose happens; "Day 1 is ...", "Week 12 visit", "within 7 days of", "prior to", "after".
- window: allowed deviation ("±3 days", "visit window", "may be performed up to 3 days before").
- condition: something happens only if X ("only for females of childbearing potential", "if eosinophils > 2xULN", "if clinically indicated", "for patients in Arm B").
- repeat / stop: "every 4 weeks", "until progression", "total of 6 doses", "until Week 40".
- event_effect: what changes when an event happens (discontinuation, withdrawal, pregnancy, AE, progression, missed dose, rescreening): which visits continue, which stop, which new visit appears, from which date.
- dosing: dose timing, number of doses, order relative to assessments, observation after dose.
- activity: which assessments at which visit, and their order/timing within a visit.
- screening / eligibility_timing: screening length, run-in, re-testing, rescreening, extensions.
- period: start/end definitions of study periods.
- conflict_hint: text that seems to contradict another rule you know of (state both).

For each rule:
- blocks: the [block ids] that state it (1-3 ids). Only ids that appear in these pages.
- applies_to: skeleton ids it concerns (visits, events, decisions, periods). Empty list only if it is study-wide.
- when: the condition/trigger in plain words ("always" if unconditional).
- then: the effect in plain words, keeping exact numbers.
- changes_dates: "yes" if it moves, adds or removes a visit date; "no" if it only changes what is done; "unknown" if unclear.
- new_entity: if the rule involves a visit, event or decision that is NOT in the skeleton, name it here (e.g. "Early termination visit"). Otherwise null.

Do NOT extract: background science, statistics, drug storage, eligibility criteria content (unless it has timing), safety reporting procedures (unless they change visits), administrative text.

Recall matters more than precision: if unsure whether something is a scheduling rule, include it. Duplicates across pages are fine — they will be merged. If the pages contain no rules, return an empty list.
